#requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$InstallRoot,
    [Parameter(Mandatory=$true)][string]$DataRoot
)
Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

# Permite recuperar el registro del servicio web si un paso posterior falla.
$appServiceWasRemoved = $false
$backup = $null
$migrationFailed = $false

function Assert-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $p = New-Object Security.Principal.WindowsPrincipal($id)
    if (-not $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "La reinstalación necesita permisos de administrador."
    }
}
function Read-EnvFile([string]$Path) {
    $result = @{}
    foreach ($line in Get-Content -LiteralPath $Path) {
        $s = ([string]$line).Trim()
        if (-not $s -or $s.StartsWith("#")) { continue }
        if ($s -match '^([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
            $v = $Matches[2].Trim()
            if ($v.Length -ge 2 -and (($v.StartsWith('"') -and $v.EndsWith('"')) -or ($v.StartsWith("'") -and $v.EndsWith("'")))) {
                $v = $v.Substring(1, $v.Length - 2)
            }
            $result[$Matches[1]] = $v
        }
    }
    return $result
}
function Invoke-Script([string]$Path, [string[]]$ArgsList) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "Falta el script: $Path" }
    & "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File $Path @ArgsList
    if ($LASTEXITCODE -ne 0) { throw "Falló $([IO.Path]::GetFileName($Path)); código $LASTEXITCODE." }
}
function Get-ExeFromService([string]$PathName) {
    $m = [regex]::Match($PathName, '^\s*"(?<p>[^"]+\.exe)"|^\s*(?<p>.+?\.exe)(?:\s|$)', 'IgnoreCase')
    if (-not $m.Success) { throw "No se puede identificar el ejecutable del servicio." }
    [IO.Path]::GetFullPath($m.Groups["p"].Value)
}
function Backup-Database([string]$Engine, [string]$EngineRoot, [string]$BackupDir, [hashtable]$Env) {
    foreach ($key in @("DB_HOST","DB_PORT","DB_NAME","DB_USER","DB_PASSWORD")) {
        if (-not $Env.ContainsKey($key) -or [string]::IsNullOrWhiteSpace([string]$Env[$key])) { throw "Falta $key en .env; no se puede respaldar la base de datos." }
    }
    $dump = if ($Engine -eq "mariadb") { Join-Path $EngineRoot "bin\mariadb-dump.exe" } else { Join-Path $EngineRoot "bin\mysqldump.exe" }
    if (-not (Test-Path -LiteralPath $dump -PathType Leaf)) {
        $dump = Join-Path $EngineRoot "bin\mysqldump.exe"
        if (-not (Test-Path -LiteralPath $dump -PathType Leaf)) { throw "No se encuentra la herramienta de volcado SQL del motor." }
    }
    $secretDir = Join-Path (Split-Path -Parent $BackupDir) "secrets"
    $cnf = Join-Path $secretDir ("reinstalacion-" + [Guid]::NewGuid().ToString("N") + ".cnf")
    $out = Join-Path $BackupDir ("pre-reinstalacion-" + (Get-Date -Format "yyyyMMdd-HHmmss-fff") + ".sql")
    $nl = [Environment]::NewLine
    $body = "[client]$nl" + "user=$($Env.DB_USER)$nl" + "password=$($Env.DB_PASSWORD)$nl" + "host=$($Env.DB_HOST)$nl" + "port=$($Env.DB_PORT)$nl" + "protocol=tcp$nl"
    try {
        [IO.File]::WriteAllText($cnf, $body, (New-Object System.Text.UTF8Encoding($false)))
        & "$env:SystemRoot\System32\icacls.exe" $cnf "/inheritance:r" "/grant:r" "*S-1-5-18:F" "*S-1-5-32-544:F" | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "No se pudo proteger el archivo temporal de credenciales." }
        $dumpArguments = @("--defaults-extra-file=$cnf", "--single-transaction", "--quick", "--routines", "--events", "--triggers", "--hex-blob", "--default-character-set=utf8mb4", "--databases", $Env.DB_NAME, "--result-file=$out")
        if ($Engine -eq "mysql") {
            $dumpArguments += "--set-gtid-purged=OFF"
            $dumpArguments += "--no-tablespaces"
        }
        & $dump @dumpArguments
        if ($LASTEXITCODE -ne 0) { throw "Falló la copia de seguridad SQL; código $LASTEXITCODE." }
        if (-not (Test-Path -LiteralPath $out -PathType Leaf)) { throw "No se ha creado la copia SQL." }
        $item = Get-Item -LiteralPath $out
        if ($item.Length -lt 1024) { throw "La copia SQL es demasiado pequeña ($($item.Length) bytes)." }
        $reader = [IO.File]::OpenText($out)
        try {
            $head = $reader.ReadLine()
            $found = $false
            for ($i=0; $i -lt 100 -and $null -ne $head; $i++) {
                if ($head -match '(?i)(CREATE DATABASE|CREATE TABLE|INSERT INTO|DROP TABLE|-- MySQL dump|-- MariaDB dump)') { $found = $true; break }
                $head = $reader.ReadLine()
            }
        } finally { $reader.Dispose() }
        if (-not $found) { throw "La copia SQL no contiene cabecera o sentencias reconocibles." }

        # Registrar integridad y procedencia sin incluir credenciales.
        $hash = (Get-FileHash -LiteralPath $out -Algorithm SHA256).Hash.ToLowerInvariant()
        $manifestPath = "$out.json"
        $manifest = [ordered]@{
            formato = 1
            fecha_utc = [DateTime]::UtcNow.ToString("o")
            motor = $Engine
            base_datos = [string]$Env.DB_NAME
            archivo_sql = [IO.Path]::GetFileName($out)
            tamano_bytes = [long]$item.Length
            sha256 = $hash
        }
        [IO.File]::WriteAllText(
            $manifestPath,
            ($manifest | ConvertTo-Json -Depth 3),
            (New-Object System.Text.UTF8Encoding($false))
        )

        $manifestCheck = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json -ErrorAction Stop
        $hashCheck = (Get-FileHash -LiteralPath $out -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($manifestCheck.sha256 -ne $hash -or $hashCheck -ne $hash -or [long]$manifestCheck.tamano_bytes -ne $item.Length) {
            throw "No se ha podido verificar el manifiesto de integridad de la copia SQL."
        }

        Write-Host "Copia previa verificada: $out ($($item.Length) bytes). SHA-256: $hash" -ForegroundColor Green
        Write-Host "Manifiesto de integridad: $manifestPath"
        return $out
    }
    finally {
        $body = $null
        if (Test-Path -LiteralPath $cnf) { Remove-Item -LiteralPath $cnf -Force -ErrorAction SilentlyContinue }
    }
}

try {
    Assert-Admin
    $InstallRoot = [IO.Path]::GetFullPath($InstallRoot).TrimEnd('\')
    $DataRoot = [IO.Path]::GetFullPath($DataRoot).TrimEnd('\')
    $expectedInstall = [IO.Path]::GetFullPath((Join-Path $env:ProgramFiles "MiProyectoERP")).TrimEnd('\')
    $expectedData = [IO.Path]::GetFullPath((Join-Path $env:ProgramData "MiProyectoERP")).TrimEnd('\')
    if (-not [string]::Equals($InstallRoot,$expectedInstall,[StringComparison]::OrdinalIgnoreCase)) { throw "InstallRoot no coincide con la ruta oficial." }
    if (-not [string]::Equals($DataRoot,$expectedData,[StringComparison]::OrdinalIgnoreCase)) { throw "DataRoot no coincide con la ruta protegida." }

    $envFile = Join-Path $DataRoot ".env"
    $erpFile = Join-Path $DataRoot "erp.json"
    $dbDir = Join-Path $DataRoot "database"
    foreach ($f in @($envFile,$erpFile,(Join-Path $dbDir "my.ini"))) {
        if (-not (Test-Path -LiteralPath $f -PathType Leaf)) { throw "Instalación existente incompleta: falta $f. No se iniciará una instalación nueva." }
    }
    foreach ($d in @("database","media","backups","secrets")) {
        if (-not (Test-Path -LiteralPath (Join-Path $DataRoot $d) -PathType Container)) { throw "Falta la carpeta de datos $d." }
    }

    $e = Read-EnvFile $envFile
    $c = Get-Content -LiteralPath $erpFile -Raw | ConvertFrom-Json -ErrorAction Stop
    $engine = ([string]$c.motor).ToLowerInvariant()
    $mode = ([string]$c.modo).ToLowerInvariant()
    if ($engine -notin @("mariadb","mysql") -or $mode -notin @("monopuesto","servidor")) { throw "Motor o modalidad no válidos en erp.json." }
    if ($e.DB_ENGINE -ne $engine) { throw "DB_ENGINE no coincide entre .env y erp.json." }
    if ($e.DB_NAME -ne "miproyecto_erp" -or $e.DB_USER -ne "miproyecto_app" -or $e.DB_HOST -ne "127.0.0.1") {
        throw "DB_NAME, DB_USER o DB_HOST no coinciden con la configuración soportada de MiProyectoERP."
    }
    if ($c.data_root -and -not [string]::Equals([IO.Path]::GetFullPath([string]$c.data_root),$DataRoot,[StringComparison]::OrdinalIgnoreCase)) {
        throw "data_root de erp.json no coincide con DataRoot."
    }
    if ($e.ERP_DATA_DIR -and -not [string]::Equals([IO.Path]::GetFullPath($e.ERP_DATA_DIR),$DataRoot,[StringComparison]::OrdinalIgnoreCase)) { throw "ERP_DATA_DIR no coincide con DataRoot." }
    $dbService = if ($engine -eq "mariadb") { "MiProyectoERP-MariaDB" } else { "MiProyectoERP-MySQL" }
    if ($c.servicio_base_datos -ne $dbService) { throw "El servicio de base de datos no coincide con el motor." }
    if ($c.servicio_aplicacion -and $c.servicio_aplicacion -ne "MiProyectoERP") { throw "El servicio de aplicación guardado no coincide." }
    $port = 0
    if (-not [int]::TryParse([string]$e.DB_PORT,[ref]$port) -or $port -lt 1024 -or $port -gt 65535 -or [int]$c.puerto_base_datos -ne $port) { throw "El puerto de base de datos no es válido o no coincide." }
    if (-not (Get-ChildItem -LiteralPath $dbDir -Force | Where-Object { $_.Name -ne "my.ini" } | Select-Object -First 1)) { throw "La carpeta database no contiene datos existentes; se cancela para no inicializar una base vacía." }

    $engineRoot = if ($engine -eq "mariadb") { Join-Path $InstallRoot "mariadb\mariadb-11.4.14-winx64" } else { Join-Path $InstallRoot "mysql\mysql-8.4.13.1-winx64" }
    $serverScripts = Join-Path $InstallRoot "scripts\servidor"
    $dbScripts = Join-Path $InstallRoot "scripts\base-datos"
    $appScripts = Join-Path $InstallRoot "scripts\aplicacion"
    $winsw = Join-Path $InstallRoot "servicio\MiProyectoERPService.exe"
    if (-not (Test-Path -LiteralPath $winsw -PathType Leaf)) { throw "No se encuentra WinSW en la instalación." }
    if (-not (Test-Path -LiteralPath (Join-Path $engineRoot "bin\mysqld.exe") -PathType Leaf)) { throw "No se encuentra el motor seleccionado en InstallRoot." }

    # Detener y verificar la aplicación antes de reconstruir el servicio DB o crear
    # la copia previa. Así se evita que el ERP siga escribiendo mientras se respalda.
    $appSvcBeforeBackup = Get-CimInstance Win32_Service -Filter "Name='MiProyectoERP'" -ErrorAction Stop
    if ($null -ne $appSvcBeforeBackup) {
        $actualAppBeforeBackup = Get-ExeFromService ([string]$appSvcBeforeBackup.PathName)
        if (-not [string]::Equals($actualAppBeforeBackup,[IO.Path]::GetFullPath($winsw),[StringComparison]::OrdinalIgnoreCase)) {
            throw "MiProyectoERP apunta a otro ejecutable; no se modificará."
        }
        if ($appSvcBeforeBackup.State -ne "Stopped") {
            Stop-Service -Name "MiProyectoERP" -Force -ErrorAction Stop
            (Get-Service "MiProyectoERP").WaitForStatus([ServiceProcess.ServiceControllerStatus]::Stopped,[TimeSpan]::FromSeconds(45))
        }
    }

    Write-Host "Instalación existente validada: $engine / $mode." -ForegroundColor Cyan
    Invoke-Script (Join-Path $serverScripts "reconstruir_servicio_base_datos.ps1") @("-Motor",$engine,"-InstallRoot",$InstallRoot,"-DataRoot",$DataRoot)
    $backup = Backup-Database $engine $engineRoot (Join-Path $DataRoot "backups") $e

    $appSvc = Get-CimInstance Win32_Service -Filter "Name='MiProyectoERP'" -ErrorAction Stop
    if ($null -ne $appSvc) {
        $actualExe = Get-ExeFromService ([string]$appSvc.PathName)
        if (-not [string]::Equals($actualExe,[IO.Path]::GetFullPath($winsw),[StringComparison]::OrdinalIgnoreCase)) { throw "MiProyectoERP apunta a otro ejecutable; no se modificará." }
        if ($appSvc.State -ne "Stopped") {
            Stop-Service -Name "MiProyectoERP" -Force -ErrorAction Stop
            (Get-Service "MiProyectoERP").WaitForStatus([ServiceProcess.ServiceControllerStatus]::Stopped,[TimeSpan]::FromSeconds(45))
        }
        Push-Location (Split-Path -Parent $winsw)
        try {
            & $winsw uninstall
            $appServiceWasRemoved = ($null -eq (Get-CimInstance Win32_Service -Filter "Name='MiProyectoERP'" -ErrorAction SilentlyContinue))
            if ($LASTEXITCODE -ne 0) { throw "WinSW no pudo retirar temporalmente MiProyectoERP." }
        } finally { Pop-Location }
        for ($i=0; $i -lt 30; $i++) {
            if (-not (Get-CimInstance Win32_Service -Filter "Name='MiProyectoERP'" -ErrorAction SilentlyContinue)) { break }
            Start-Sleep -Milliseconds 500
        }
        # La eliminación del servicio puede tardar unos instantes. Marcarlo
        # recuperable solo después de confirmar que Windows ya no lo registra.
        $appServiceWasRemoved = ($null -eq (Get-CimInstance Win32_Service -Filter "Name='MiProyectoERP'" -ErrorAction SilentlyContinue))
        if (-not $appServiceWasRemoved) { throw "No se pudo retirar el servicio MiProyectoERP." }
    }

    $appHost = if ($mode -eq "servidor") { "0.0.0.0" } else { "127.0.0.1" }
    $appPort = [int]$c.puerto_aplicacion
    if ($appPort -lt 1024 -or $appPort -gt 65535) { throw "Puerto de aplicación no válido." }
    try {
    Invoke-Script (Join-Path $appScripts "inicializar_aplicacion.ps1") @("-InstallRoot",$InstallRoot,"-DataRoot",$DataRoot,"-EnvFile",$envFile,"-CargarDatosMaestros:$false")
    }
    catch {
        $migrationFailed = $true
        throw
    }
    Invoke-Script (Join-Path $serverScripts "generar_servicio.ps1") @("-InstallRoot",$InstallRoot,"-DataRoot",$DataRoot,"-ServerHost",$appHost,"-ServerPort","$appPort")
    Push-Location (Split-Path -Parent $winsw)
    try {
        & $winsw install
        if ($LASTEXITCODE -ne 0) { throw "WinSW no pudo registrar el servicio MiProyectoERP." }
    } finally { Pop-Location }
    Set-Service -Name "MiProyectoERP" -StartupType Manual -ErrorAction Stop

    Invoke-Script (Join-Path $serverScripts "configurar_permisos_servicios.ps1") @("-Servicios","MiProyectoERP",$dbService,"-DataRoot",$DataRoot)
    Invoke-Script (Join-Path $serverScripts "proteger_datos.ps1") @("-InstallRoot",$InstallRoot,"-DataRoot",$DataRoot,"-Motor",$engine)
    Invoke-Script (Join-Path $serverScripts "crear_acceso_directo_servidor.ps1") @("-InstallRoot",$InstallRoot,"-DataRoot",$DataRoot)

    Write-Host "REINSTALACIÓN COMPLETADA. Datos y configuración conservados." -ForegroundColor Green
    Write-Host "Copia previa verificada: $backup"
    Write-Host "El servicio web queda en inicio Manual; el motor de base de datos permanece disponible."
}
catch {
    $originalError = $_
    Write-Host "ERROR DURANTE LA REINSTALACIÓN SEGURA: $($originalError.Exception.Message)" -ForegroundColor Red

    # Si el fallo se produjo después de crear la copia previa, dejar un
    # registro explícito para recuperar la base de datos de forma controlada.
    # Nunca restaurar automáticamente: podría sobrescribir operaciones nuevas.
    if ($migrationFailed -and $backup -and (Test-Path -LiteralPath $backup -PathType Leaf)) {
        try {
            $manifestPath = "$backup.json"
            if (Test-Path -LiteralPath $manifestPath -PathType Leaf) {
                $manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json -ErrorAction Stop
                $recoveryNotice = [ordered]@{
                    formato = 1
                    estado = "RECUPERACION_MANUAL_REQUERIDA"
                    fecha_utc = [DateTime]::UtcNow.ToString("o")
                    error = [string]$originalError.Exception.Message
                    motor = $engine
                    base_datos = [string]$e.DB_NAME
                    copia_sql = [IO.Path]::GetFileName($backup)
                    manifiesto = [IO.Path]::GetFileName($manifestPath)
                    sha256 = [string]$manifest.sha256
                    instruccion = "Mantener MiProyectoERP detenido. Revisar el fallo y ejecutar recuperar_base_datos.ps1 con -ConfirmRestore solo si se acepta volver exactamente al estado de la copia."
                }
                $noticePath = Join-Path (Split-Path -Parent $backup) ("RECUPERACION_REQUERIDA-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".json")
                [IO.File]::WriteAllText($noticePath, ($recoveryNotice | ConvertTo-Json -Depth 4), (New-Object System.Text.UTF8Encoding($false)))
                Write-Warning "Se ha dejado el aviso de recuperación: $noticePath"
            }
        }
        catch {
            Write-Warning "No se pudo crear el aviso de recuperación: $($_.Exception.Message)"
        }
    }

    # Si el servicio anterior ya se retiró y la reinstalación no llegó al final,
    # volver a registrarlo con el XML disponible. No se inicia automáticamente:
    # la base de datos y los datos empresariales no se restauran ni se alteran aquí.
    if ($appServiceWasRemoved) {
        try {
            $registeredService = Get-CimInstance Win32_Service -Filter "Name='MiProyectoERP'" -ErrorAction SilentlyContinue
            if ($null -eq $registeredService) {
                $serviceXml = Join-Path (Split-Path -Parent $winsw) "MiProyectoERPService.xml"
                if (-not (Test-Path -LiteralPath $serviceXml -PathType Leaf)) {
                    throw "No existe el XML del servicio para recuperar su registro: $serviceXml"
                }

                Push-Location (Split-Path -Parent $winsw)
                try {
                    & $winsw install
                    if ($LASTEXITCODE -ne 0) {
                        throw "WinSW install devolvió el código $LASTEXITCODE al recuperar el servicio."
                    }
                } finally {
                    Pop-Location
                }
            }

            Set-Service -Name "MiProyectoERP" -StartupType Manual -ErrorAction Stop
            $recovered = Get-Service -Name "MiProyectoERP" -ErrorAction Stop
            if ($recovered.Status -ne "Stopped") {
                Stop-Service -Name "MiProyectoERP" -Force -ErrorAction Stop
                $recovered = Get-Service -Name "MiProyectoERP" -ErrorAction Stop
                $recovered.WaitForStatus([ServiceProcess.ServiceControllerStatus]::Stopped,[TimeSpan]::FromSeconds(45))
            }
            Write-Warning "Se ha recuperado el registro del servicio web. Permanece detenido; revisa el error anterior antes de volver a iniciarlo."
        }
        catch {
            Write-Warning "ATENCIÓN: no se pudo recuperar el registro del servicio MiProyectoERP: $($_.Exception.Message)"
        }
    }

    throw $originalError
}

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("mariadb", "mysql")]
    [string]$Motor,
    [Parameter(Mandatory = $true)]
    [string]$InstallRoot,
    [Parameter(Mandatory = $true)]
    [string]$DataRoot
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

function Get-EnvValue {
    param([string]$Path, [string]$Name)
    $line = Get-Content -LiteralPath $Path |
        Where-Object { $_ -match "^\s*$([regex]::Escape($Name))\s*=" } |
        Select-Object -Last 1
    if ($null -eq $line) { return $null }
    return (($line -split "=", 2)[1]).Trim().Trim('"').Trim("'")
}

function Invoke-Sc {
    param([string[]]$Arguments)
    $output = & "$env:SystemRoot\System32\sc.exe" @Arguments 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "sc.exe ha fallado: $($output -join ' ')"
    }
}

function Get-ServiceExecutable {
    param([string]$PathName)
    $match = [regex]::Match($PathName, '^\s*"(?<path>[^"]+\.exe)"|^\s*(?<path>.+?\.exe)(?:\s|$)', 'IgnoreCase')
    if (-not $match.Success) { throw "No se puede interpretar el ejecutable del servicio." }
    return [IO.Path]::GetFullPath($match.Groups["path"].Value)
}

try {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Este proceso necesita permisos de administrador."
    }

    $InstallRoot = [IO.Path]::GetFullPath($InstallRoot)
    $DataRoot = [IO.Path]::GetFullPath($DataRoot)
    $expectedRoot = [IO.Path]::GetFullPath((Join-Path $env:ProgramData "MiProyectoERP"))
    if (-not [string]::Equals($DataRoot, $expectedRoot, [StringComparison]::OrdinalIgnoreCase)) {
        throw "DataRoot no coincide con la ubicación protegida esperada."
    }

    $envFile = Join-Path $DataRoot ".env"
    $erpFile = Join-Path $DataRoot "erp.json"
    $databaseDir = Join-Path $DataRoot "database"
    $configFile = Join-Path $databaseDir "my.ini"
    $secretFile = if ($Motor -eq "mariadb") {
        Join-Path $DataRoot "secrets\mariadb-root.dpapi"
    } else {
        Join-Path $DataRoot "secrets\mysql-root.dpapi"
    }

    foreach ($file in @($envFile, $erpFile, $configFile, $secretFile)) {
        if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
            throw "Falta el archivo requerido: $file. No se ha modificado nada."
        }
    }

    $envEngine = Get-EnvValue $envFile "DB_ENGINE"
    $envPortText = Get-EnvValue $envFile "DB_PORT"
    $envDataRoot = Get-EnvValue $envFile "ERP_DATA_DIR"
    $erp = Get-Content -LiteralPath $erpFile -Raw | ConvertFrom-Json -ErrorAction Stop

    if ($envEngine -ne $Motor -or $erp.motor -ne $Motor) {
        throw "El motor solicitado no coincide con .env y erp.json."
    }

    $port = 0
    if (-not [int]::TryParse([string]$envPortText, [ref]$port) -or $port -lt 1024 -or $port -gt 65535) {
        throw "DB_PORT no contiene un puerto válido."
    }
    if ([int]$erp.puerto_base_datos -ne $port) {
        throw "El puerto de .env no coincide con erp.json."
    }
    if ($envDataRoot -and -not [string]::Equals(
        [IO.Path]::GetFullPath($envDataRoot.Replace("/", "\")),
        $DataRoot,
        [StringComparison]::OrdinalIgnoreCase
    )) {
        throw "ERP_DATA_DIR no coincide con DataRoot."
    }

    $serviceName = if ($Motor -eq "mariadb") { "MiProyectoERP-MariaDB" } else { "MiProyectoERP-MySQL" }
    if ($erp.servicio_base_datos -ne $serviceName) {
        throw "El nombre del servicio de erp.json no coincide con el motor."
    }

    $engineRoot = if ($Motor -eq "mariadb") {
        Join-Path $InstallRoot "mariadb\mariadb-11.4.14-winx64"
    } else {
        Join-Path $InstallRoot "mysql\mysql-8.4.13.1-winx64"
    }
    $serverExe = Join-Path $engineRoot "bin\mysqld.exe"
    foreach ($item in @($engineRoot, $serverExe, $databaseDir)) {
        if (-not (Test-Path -LiteralPath $item)) { throw "No se encuentra: $item" }
    }

    $configText = Get-Content -LiteralPath $configFile -Raw
    $baseForConfig = $engineRoot.Replace("\", "/")
    $dataForConfig = $databaseDir.Replace("\", "/")
    foreach ($pattern in @(
        "(?im)^\s*basedir\s*=\s*$([regex]::Escape($baseForConfig))\s*$",
        "(?im)^\s*datadir\s*=\s*$([regex]::Escape($dataForConfig))\s*$",
        "(?im)^\s*port\s*=\s*$port\s*$",
        "(?im)^\s*bind-address\s*=\s*127\.0\.0\.1\s*$"
    )) {
        if ($configText -notmatch $pattern) {
            throw "database\my.ini no coincide con motor, datos, puerto o bind-address. No se modificará."
        }
    }

    $service = Get-CimInstance Win32_Service -Filter "Name='$serviceName'" -ErrorAction Stop
    if ($null -eq $service) {
        Write-Host "Registrando $serviceName sin inicializar el directorio de datos..." -ForegroundColor Cyan
        # --install-manual registra el servicio; no ejecuta la inicialización de la base de datos.
        if ($Motor -eq "mysql") {
            # MySQL 8.4 exige --install-manual antes del nombre del servicio
            # y --defaults-file después del nombre.
            & $serverExe --install-manual $serviceName "--defaults-file=$configFile"
        }
        else {
            # MariaDB exige las opciones --defaults-file al principio.
            & $serverExe "--defaults-file=$configFile" --install-manual $serviceName
        }
        if ($LASTEXITCODE -ne 0) { throw "El motor no pudo registrar el servicio (código $LASTEXITCODE)." }
        $service = Get-CimInstance Win32_Service -Filter "Name='$serviceName'" -ErrorAction Stop
        if ($null -eq $service) { throw "Windows no muestra el servicio después del registro." }
    }

    $actualExe = Get-ServiceExecutable ([string]$service.PathName)
    if (-not [string]::Equals($actualExe, [IO.Path]::GetFullPath($serverExe), [StringComparison]::OrdinalIgnoreCase)) {
        throw "El servicio existente apunta a otro ejecutable. No se modificará."
    }
    if ($service.PathName -notmatch [regex]::Escape($configFile)) {
        throw "El servicio existente no utiliza el my.ini de DataRoot. No se modificará."
    }

    $account = "NT SERVICE\$serviceName"
    Invoke-Sc @("config", $serviceName, "start=", "demand")
    Invoke-Sc @("config", $serviceName, "obj=", $account, "password=", "")

    $icacls = Join-Path $env:SystemRoot "System32\icacls.exe"
    & $icacls $DataRoot /grant "$($account):(X)" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "No se pudo conceder acceso de recorrido a DataRoot." }
    & $icacls $databaseDir /grant "$($account):(OI)(CI)M" /T /C | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "No se pudieron conceder permisos sobre database." }
    & $icacls $engineRoot /grant "$($account):(OI)(CI)RX" /T /C | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "No se pudieron conceder permisos de ejecución al motor." }

    $service = Get-CimInstance Win32_Service -Filter "Name='$serviceName'" -ErrorAction Stop
    if ($service.StartName -ne $account) { throw "La cuenta de servicio no coincide tras configurarla." }
    if ($service.State -ne "Running") { Start-Service -Name $serviceName -ErrorAction Stop }

    $deadline = (Get-Date).AddSeconds(90)
    do {
        $service = Get-CimInstance Win32_Service -Filter "Name='$serviceName'" -ErrorAction Stop
        if ($service.State -eq "Stopped") { throw "El servicio se ha detenido durante el arranque." }
        if ($service.State -eq "Running") {
            $listener = Get-NetTCPConnection -LocalAddress "127.0.0.1" -LocalPort $port -State Listen -ErrorAction SilentlyContinue
            if ($listener) {
                Write-Host "$serviceName recuperado. Puerto 127.0.0.1:$port verificado." -ForegroundColor Green
                return
            }
        }
        Start-Sleep -Seconds 2
    } while ((Get-Date) -lt $deadline)

    throw "Tiempo agotado esperando $serviceName en 127.0.0.1:$port."
}
catch {
    Write-Host "ERROR AL RECUPERAR EL SERVICIO DE BASE DE DATOS" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    throw
}


[CmdletBinding()]
param(
    [ValidateSet("mariadb", "mysql")]
    [string]$Motor = "mariadb",

    [ValidateSet("monopuesto", "servidor")]
    [string]$Modo = "monopuesto",

    [ValidateRange(1024, 65535)]
    [int]$PuertoBaseDatos = 3308,

    [ValidateRange(1024, 65535)]
    [int]$PuertoAplicacion = 8000,

    [string]$InstallRoot = (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent),

    [string]$DataRoot = "$env:ProgramData\MiProyectoERP"
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2.0

# ============================================================
# RUTAS Y CONFIGURACION
# ============================================================

$InstallRoot = [System.IO.Path]::GetFullPath($InstallRoot)
$DataRoot = [System.IO.Path]::GetFullPath($DataRoot)

$ScriptsRoot = Join-Path $InstallRoot "scripts"
$ServerScripts = Join-Path $ScriptsRoot "servidor"
$DatabaseScripts = Join-Path $ScriptsRoot "base-datos"
$ApplicationScripts = Join-Path $ScriptsRoot "aplicacion"

$EnvFile = Join-Path $DataRoot ".env"
$ConfigFile = Join-Path $DataRoot "erp.json"
$DatabaseDirectory = Join-Path $DataRoot "database"

$LogDirectory = Join-Path $DataRoot "logs"
$LogFile = Join-Path $LogDirectory (
    "instalacion_{0}.log" -f (Get-Date -Format "yyyyMMdd_HHmmss")
)

$DatabaseService = switch ($Motor) {
    "mariadb" { "MiProyectoERP-MariaDB" }
    "mysql"   { "MiProyectoERP-MySQL" }
}

$ApplicationService = "MiProyectoERP"

$ApplicationServiceInstalled = $false

$RootPasswordText = $null
$AppPasswordText = $null
$DjangoSecretText = $null
$EnvContent = $null

$RootPassword = $null
$AppPassword = $null

# ============================================================
# REGISTRO
# ============================================================

function Write-Log {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Message,

        [ValidateSet("INFO", "WARNING", "ERROR")]
        [string]$Level = "INFO"
    )

    $Line = "{0} [{1}] {2}" -f (
        Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    ), $Level, $Message

    try {
        Add-Content `
            -LiteralPath $LogFile `
            -Value $Line `
            -Encoding UTF8
    }
    catch {
        Write-Warning "No se pudo escribir en el registro: $($_.Exception.Message)"
    }
}

function Write-Step {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Message
    )

    Write-Host ""
    Write-Host "==================================================" -ForegroundColor DarkCyan
    Write-Host $Message -ForegroundColor Cyan
    Write-Host "==================================================" -ForegroundColor DarkCyan

    Write-Log -Message $Message
}

# ============================================================
# EJECUCION DE SCRIPTS AUXILIARES
# ============================================================

function Invoke-InstallerScript {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path,

        [hashtable]$Arguments = @{}
    )

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "No se encuentra el script: $Path"
    }

    Write-Host "Ejecutando: $Path" -ForegroundColor Gray
    Write-Log -Message "Ejecutando script auxiliar: $Path"

    try {
        & $Path @Arguments

        if (-not $?) {
            throw "El script auxiliar ha terminado con errores: $Path"
        }
    }
    catch {
        Write-Log -Level ERROR -Message (
            "Error en script auxiliar: $Path. " +
            $_.Exception.ToString()
        )

        throw
    }
}

# ============================================================
# CONTRASEÑAS
# ============================================================

function New-RandomPassword {
    param(
        [ValidateRange(16, 256)]
        [int]$Length = 48
    )

    $Alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789_-"
    $Result = New-Object System.Text.StringBuilder
    $Random = [System.Security.Cryptography.RandomNumberGenerator]::Create()

    try {
        $Buffer = New-Object byte[] 1
        $MaxAcceptedByte = 256 - (256 % $Alphabet.Length)

        while ($Result.Length -lt $Length) {
            $Random.GetBytes($Buffer)
            $Value = [int]$Buffer[0]

            if ($Value -ge $MaxAcceptedByte) {
                continue
            }

            [void]$Result.Append($Alphabet[$Value % $Alphabet.Length])
        }
    }
    finally {
        if ($null -ne $Random) {
            $Random.Dispose()
        }
    }

    return $Result.ToString()
}

function ConvertTo-SecureValue {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Value
    )

    return ConvertTo-SecureString `
        -String $Value `
        -AsPlainText `
        -Force
}

# ============================================================
# COMPROBACIONES DE PUERTOS
# ============================================================

function Test-PortAvailable {
    param(
        [Parameter(Mandatory = $true)]
        [int]$Port
    )

    $Listeners = @(
        Get-NetTCPConnection `
            -State Listen `
            -LocalPort $Port `
            -ErrorAction SilentlyContinue
    )

    if ($Listeners.Count -gt 0) {
        return $false
    }

    $TcpListener = $null

    try {
        $TcpListener = New-Object System.Net.Sockets.TcpListener(
            [System.Net.IPAddress]::Loopback,
            $Port
        )

        $TcpListener.Start()

        return $true
    }
    catch {
        return $false
    }
    finally {
        if ($null -ne $TcpListener) {
            $TcpListener.Stop()
        }
    }
}

# ============================================================
# DIRECCIONES DE RED
# ============================================================

function Get-ServerAddresses {
    $Addresses = @(
        "127.0.0.1",
        "localhost",
        [System.Net.Dns]::GetHostName()
    )

    if ($Modo -eq "servidor") {
        $PhysicalIndexes = @{}

        try {
            Get-NetAdapter -Physical -ErrorAction Stop |
                Where-Object {
                    $_.Status -eq "Up"
                } |
                ForEach-Object {
                    $PhysicalIndexes[[int]$_.ifIndex] = $true
                }
        }
        catch {
            Write-Log -Level WARNING -Message (
                "No se pudieron consultar los adaptadores físicos: " +
                $_.Exception.Message
            )
        }

        $IPv4 = @(
            Get-NetIPAddress `
                -AddressFamily IPv4 `
                -ErrorAction SilentlyContinue |
                Where-Object {
                    $_.IPAddress -ne "127.0.0.1" -and
                    $_.IPAddress -notlike "169.254.*" -and
                    $_.AddressState -eq "Preferred" -and
                    $PhysicalIndexes.ContainsKey([int]$_.InterfaceIndex)
                } |
                Select-Object -ExpandProperty IPAddress -Unique
        )

        $Addresses += $IPv4
    }

    return @(
        $Addresses |
            Where-Object { $_ } |
            Sort-Object -Unique
    )
}

# ============================================================
# VALIDAR Y ARRANCAR EL SERVICIO DE BASE DE DATOS
# ============================================================

function Start-ERPDatabaseService {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Motor,

        [Parameter(Mandatory = $true)]
        [string]$ServiceName,

        [Parameter(Mandatory = $true)]
        [ValidateRange(1024, 65535)]
        [int]$Port,

        [ValidateRange(1, 600)]
        [int]$TimeoutSeconds = 60
    )

    $ExpectedService = switch ($Motor) {
        "mariadb" { "MiProyectoERP-MariaDB" }
        "mysql"   { "MiProyectoERP-MySQL" }
        default   { throw "Motor de base de datos no válido: $Motor" }
    }

    if ($ServiceName -ne $ExpectedService) {
        throw "El servicio no corresponde al motor seleccionado."
    }

    switch ($Motor) {
        "mariadb" {
            $ExpectedExecutable = Join-Path `
                $InstallRoot `
                "mariadb\mariadb-11.4.14-winx64\bin\mysqld.exe"
        }

        "mysql" {
            $ExpectedExecutable = Join-Path `
                $InstallRoot `
                "mysql\mysql-8.4.13.1-winx64\bin\mysqld.exe"
        }
    }

    $ExpectedExecutable = [System.IO.Path]::GetFullPath(
        $ExpectedExecutable
    )

    if (-not (Test-Path -LiteralPath $ExpectedExecutable -PathType Leaf)) {
        throw "No se encuentra el ejecutable esperado: $ExpectedExecutable"
    }

    $ServiceInfo = Get-CimInstance `
        -ClassName Win32_Service `
        -Filter "Name='$ServiceName'" `
        -ErrorAction Stop

    if ($null -eq $ServiceInfo) {
        throw "No existe el servicio $ServiceName."
    }

    $BinaryPath = [string]$ServiceInfo.PathName

    if ([string]::IsNullOrWhiteSpace($BinaryPath)) {
        throw "El servicio no tiene una ruta de ejecutable configurada."
    }

    $ExecutableMatch = [regex]::Match(
        $BinaryPath,
        '^\s*"(?<path>[^"]+\.exe)"|^\s*(?<path>.+?\.exe)(?:\s|$)',
        [System.Text.RegularExpressions.RegexOptions]::IgnoreCase
    )

    if (-not $ExecutableMatch.Success) {
        throw "No se puede interpretar la ruta del ejecutable del servicio."
    }

    $ActualExecutable = [System.IO.Path]::GetFullPath(
        $ExecutableMatch.Groups["path"].Value
    )

    if (-not [string]::Equals(
        $ActualExecutable,
        $ExpectedExecutable,
        [System.StringComparison]::OrdinalIgnoreCase
    )) {
        throw "El servicio $ServiceName apunta a un ejecutable distinto del instalado: $ActualExecutable"
    }

    Write-Log -Message "Ejecutable del servicio verificado: $ActualExecutable"

    $Service = Get-Service -Name $ServiceName -ErrorAction Stop

    if ($Service.Status -eq "Stopped") {
        Write-Log -Message "Iniciando servicio $ServiceName."
        Start-Service -Name $ServiceName -ErrorAction Stop
    }
    elseif ($Service.Status -ne "Running") {
        throw "El servicio $ServiceName está en un estado no válido: $($Service.Status)"
    }

    $Deadline = (Get-Date).AddSeconds($TimeoutSeconds)

    do {
        $ServiceInfo = Get-CimInstance `
            -ClassName Win32_Service `
            -Filter "Name='$ServiceName'" `
            -ErrorAction Stop

        if ($null -eq $ServiceInfo) {
            throw "Ha desaparecido el servicio $ServiceName."
        }

        if ($ServiceInfo.State -eq "Stopped") {
            throw "El servicio $ServiceName se ha detenido durante el arranque."
        }

        if ($ServiceInfo.State -eq "Running") {
            $ProcessId = [int]$ServiceInfo.ProcessId

            if ($ProcessId -le 0) {
                throw "El servicio $ServiceName no tiene un PID válido."
            }

            $ProcessInfo = Get-CimInstance `
                -ClassName Win32_Process `
                -Filter "ProcessId=$ProcessId" `
                -ErrorAction Stop

            if ($null -eq $ProcessInfo) {
                throw "No se encuentra el proceso del servicio $ServiceName."
            }

            $ProcessExecutable = [string]$ProcessInfo.ExecutablePath

            if ([string]::IsNullOrWhiteSpace($ProcessExecutable)) {
                throw "No se puede verificar el ejecutable del proceso de base de datos."
            }

            $ProcessExecutable = [System.IO.Path]::GetFullPath(
                $ProcessExecutable
            )

            if (-not [string]::Equals(
                $ProcessExecutable,
                $ExpectedExecutable,
                [System.StringComparison]::OrdinalIgnoreCase
            )) {
                throw "El proceso del servicio no corresponde al motor instalado."
            }

            $Listeners = @(
                Get-NetTCPConnection `
                    -State Listen `
                    -LocalPort $Port `
                    -ErrorAction SilentlyContinue |
                Where-Object {
                    $_.LocalAddress -eq "127.0.0.1" -and
                    [int]$_.OwningProcess -eq $ProcessId
                }
            )

            if ($Listeners.Count -gt 0) {
                Write-Log -Message (
                    "Servicio $ServiceName iniciado. " +
                    "Puerto $Port verificado. PID: $ProcessId"
                )

                return
            }
        }

        Start-Sleep -Seconds 1

    } while ((Get-Date) -lt $Deadline)

    throw "Tiempo agotado esperando el servicio $ServiceName y su puerto TCP $Port."
}

# ============================================================
# PROTEGER ARCHIVO .ENV
# ============================================================

function Protect-EnvFile {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path
    )

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "No existe el archivo .env que se debe proteger."
    }

    $Identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $UserSid = $Identity.User.Value

    $Icacls = Join-Path $env:SystemRoot "System32\icacls.exe"

    if (-not (Test-Path -LiteralPath $Icacls -PathType Leaf)) {
        throw "No se encuentra icacls.exe."
    }

    $AclArguments = @(
        $Path,
        "/inheritance:r",
        "/grant:r",
        "*S-1-5-18:(F)",
        "*S-1-5-32-544:(F)",
        "*${UserSid}:(F)"
    )

    & $Icacls @AclArguments | Out-Null

    if ($LASTEXITCODE -ne 0) {
        throw "No se han podido proteger los permisos del archivo .env."
    }

    Write-Log -Message "Permisos restrictivos aplicados al archivo .env."
}

# ============================================================
# RETIRAR SERVICIO DE APLICACION SI FALLA LA INSTALACION
# ============================================================

function Remove-ApplicationServiceSafely {
    $ServiceExecutable = Join-Path `
        $InstallRoot `
        "servicio\MiProyectoERPService.exe"

    if (-not (Test-Path -LiteralPath $ServiceExecutable -PathType Leaf)) {
        Write-Log -Level WARNING -Message (
            "No se puede comprobar WinSW para retirar el servicio."
        )

        return
    }

    try {
        $ServiceInfo = Get-CimInstance `
            -ClassName Win32_Service `
            -Filter "Name='$ApplicationService'" `
            -ErrorAction SilentlyContinue

        if ($null -eq $ServiceInfo) {
            return
        }

        $BinaryPath = [string]$ServiceInfo.PathName

        $ExecutableMatch = [regex]::Match(
            $BinaryPath,
            '^\s*"(?<path>[^"]+\.exe)"|^\s*(?<path>.+?\.exe)(?:\s|$)',
            [System.Text.RegularExpressions.RegexOptions]::IgnoreCase
        )

        if (-not $ExecutableMatch.Success) {
            Write-Warning "No se puede verificar la ruta del servicio. No se modificará."
            return
        }

        $ActualExecutable = [System.IO.Path]::GetFullPath(
            $ExecutableMatch.Groups["path"].Value
        )

        $ExpectedExecutable = [System.IO.Path]::GetFullPath(
            $ServiceExecutable
        )

        if (-not [string]::Equals(
            $ActualExecutable,
            $ExpectedExecutable,
            [System.StringComparison]::OrdinalIgnoreCase
        )) {
            Write-Warning "El servicio existente no coincide con el WinSW de esta instalación. No se modificará."

            Write-Log -Level WARNING -Message (
                "Se ha evitado retirar un servicio cuya ruta no coincide."
            )

            return
        }

        Write-Host "Retirando el servicio de aplicación creado durante esta instalación..." -ForegroundColor Yellow

        $Service = Get-Service `
            -Name $ApplicationService `
            -ErrorAction SilentlyContinue

        if ($null -ne $Service -and $Service.Status -ne "Stopped") {
            Stop-Service `
                -Name $ApplicationService `
                -Force `
                -ErrorAction Stop
        }

        $ServiceDirectory = Split-Path -Parent $ServiceExecutable

        Push-Location $ServiceDirectory

        try {
            & $ServiceExecutable uninstall

            if ($LASTEXITCODE -ne 0) {
                Write-Log -Level WARNING -Message (
                    "WinSW uninstall devolvió el código $LASTEXITCODE."
                )
            }
        }
        finally {
            Pop-Location
        }

        $RemainingService = Get-Service `
            -Name $ApplicationService `
            -ErrorAction SilentlyContinue

        if ($null -ne $RemainingService) {
            & sc.exe delete $ApplicationService | Out-Null
        }

        $Deadline = (Get-Date).AddSeconds(15)

        do {
            $RemainingService = Get-Service `
                -Name $ApplicationService `
                -ErrorAction SilentlyContinue

            if ($null -eq $RemainingService) {
                break
            }

            Start-Sleep -Seconds 1

        } while ((Get-Date) -lt $Deadline)

        if ($null -eq $RemainingService) {
            Write-Log -Message "Servicio de aplicación retirado tras el fallo."
            Write-Host "Servicio de aplicación retirado."
        }
        else {
            Write-Warning "Windows todavía muestra el servicio. Será necesario revisar su estado."

            Write-Log -Level WARNING -Message (
                "No se pudo confirmar la retirada del servicio de aplicación."
            )
        }
    }
    catch {
        Write-Warning "No se pudo retirar automáticamente el servicio de aplicación: $($_.Exception.Message)"

        Write-Log -Level WARNING -Message (
            "Error retirando servicio de aplicación: " +
            $_.Exception.ToString()
        )
    }
}

# ============================================================
# INSTALACION
# ============================================================

try {
    # --------------------------------------------------------
    # VALIDAR ADMINISTRADOR
    # --------------------------------------------------------

    $CurrentIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()

    $Principal = New-Object Security.Principal.WindowsPrincipal(
        $CurrentIdentity
    )

    if (-not $Principal.IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator
    )) {
        throw "Ejecuta este instalador como administrador."
    }

    # --------------------------------------------------------
    # PREPARAR DIRECTORIOS
    # --------------------------------------------------------

    if (-not (Test-Path -LiteralPath $InstallRoot -PathType Container)) {
        throw "No existe la carpeta de instalación: $InstallRoot"
    }

    if (-not (Test-Path -LiteralPath $DataRoot -PathType Container)) {
        New-Item -ItemType Directory -Path $DataRoot -Force |
            Out-Null
    }

    if (-not (Test-Path -LiteralPath $LogDirectory -PathType Container)) {
        New-Item -ItemType Directory -Path $LogDirectory -Force |
            Out-Null
    }

    Write-Step "PREPARANDO LA INSTALACION DE MIPROYECTO ERP"

    Write-Log -Message "Motor seleccionado: $Motor"
    Write-Log -Message "Modo seleccionado: $Modo"
    Write-Log -Message "Carpeta de instalación: $InstallRoot"
    Write-Log -Message "Carpeta de datos: $DataRoot"
    Write-Log -Message "Puerto de base de datos: $PuertoBaseDatos"
    Write-Log -Message "Puerto de aplicación: $PuertoAplicacion"

    # --------------------------------------------------------
    # VALIDACIONES INICIALES
    # --------------------------------------------------------

    if ($PuertoBaseDatos -eq $PuertoAplicacion) {
        throw "Los puertos de base de datos y aplicación no pueden coincidir."
    }

    if (Test-Path -LiteralPath $EnvFile) {
        throw "Ya existe un archivo .env. No se sobrescribirá."
    }

    if (Test-Path -LiteralPath $ConfigFile) {
        throw "Ya existe erp.json. No se sobrescribirá."
    }

    if (Get-Service -Name $DatabaseService -ErrorAction SilentlyContinue) {
        throw "Ya existe el servicio $DatabaseService. No se modificará."
    }

    if (Get-Service -Name $ApplicationService -ErrorAction SilentlyContinue) {
        throw "Ya existe el servicio $ApplicationService. No se modificará."
    }

    if (-not (Test-PortAvailable -Port $PuertoBaseDatos)) {
        throw "El puerto de base de datos $PuertoBaseDatos ya está ocupado."
    }

    if (-not (Test-PortAvailable -Port $PuertoAplicacion)) {
        throw "El puerto de aplicación $PuertoAplicacion ya está ocupado."
    }

    # --------------------------------------------------------
    # COMPROBAR ARCHIVOS NECESARIOS
    # --------------------------------------------------------

    Write-Step "COMPROBANDO LOS ARCHIVOS DE INSTALACION"

    $SelectedInitializer = switch ($Motor) {
        "mariadb" {
            Join-Path $DatabaseScripts "inicializar_mariadb.ps1"
        }

        "mysql" {
            Join-Path $DatabaseScripts "inicializar_mysql.ps1"
        }
    }

    $RequiredFiles = @(
        (Join-Path $InstallRoot "python\python.exe"),
        (Join-Path $InstallRoot "aplicacion\manage.py"),
        (Join-Path $InstallRoot "servicio\MiProyectoERPService.exe"),
        (Join-Path $InstallRoot "configuracion\MiProyectoERPService.xml"),
        $SelectedInitializer,
        (Join-Path $DatabaseScripts "crear_base_erp.ps1"),
        (Join-Path $ApplicationScripts "inicializar_aplicacion.ps1"),
        (Join-Path $ServerScripts "generar_servicio.ps1"),
        (Join-Path $ServerScripts "guardar_configuracion.ps1"),
        (Join-Path $ServerScripts "configurar_permisos_servicios.ps1"),
        (Join-Path $ServerScripts "proteger_datos.ps1"),
        (Join-Path $ServerScripts "crear_acceso_directo_servidor.ps1")
    )

    foreach ($RequiredFile in $RequiredFiles) {
        if (-not (Test-Path -LiteralPath $RequiredFile -PathType Leaf)) {
            throw "Falta un archivo necesario: $RequiredFile"
        }
    }

    switch ($Motor) {
        "mariadb" {
            $DatabaseExecutable = Join-Path `
                $InstallRoot `
                "mariadb\mariadb-11.4.14-winx64\bin\mysqld.exe"
        }

        "mysql" {
            $DatabaseExecutable = Join-Path `
                $InstallRoot `
                "mysql\mysql-8.4.13.1-winx64\bin\mysqld.exe"
        }
    }

    if (-not (Test-Path -LiteralPath $DatabaseExecutable -PathType Leaf)) {
        throw "No se encuentra el ejecutable del motor seleccionado: $DatabaseExecutable"
    }

    # --------------------------------------------------------
    # COMPROBAR DIRECTORIO DE DATOS
    # --------------------------------------------------------

    if (Test-Path -LiteralPath $DatabaseDirectory -PathType Container) {
        $ExistingFiles = @(
            Get-ChildItem -LiteralPath $DatabaseDirectory -Force
        )

        if ($ExistingFiles.Count -gt 0) {
            throw "La carpeta database no está vacía. No se modificará."
        }
    }

    # --------------------------------------------------------
    # CREDENCIALES
    # --------------------------------------------------------

    Write-Step "GENERANDO CREDENCIALES DE INSTALACION"

    $RootPasswordText = New-RandomPassword -Length 48
    $AppPasswordText = New-RandomPassword -Length 48
    $DjangoSecretText = New-RandomPassword -Length 64

    $RootPassword = ConvertTo-SecureValue -Value $RootPasswordText
    $AppPassword = ConvertTo-SecureValue -Value $AppPasswordText

    # --------------------------------------------------------
    # CONFIGURACION DE DJANGO Y RED
    # --------------------------------------------------------

    Write-Step "PREPARANDO LA CONFIGURACION DE RED"

    if ($Modo -eq "servidor") {
        $ServerHost = "0.0.0.0"
    }
    else {
        $ServerHost = "127.0.0.1"
    }

    $AllowedHosts = @(Get-ServerAddresses)

    $CsrfOrigins = @(
        foreach ($Address in $AllowedHosts) {
            "http://${Address}:$PuertoAplicacion"
        }
    )

    $DataRootForEnv = $DataRoot.Replace("\", "/")

    $EnvContent = @"
DB_ENGINE=$Motor
DB_HOST=127.0.0.1
DB_NAME=miproyecto_erp
DB_PASSWORD=$AppPasswordText
DB_PORT=$PuertoBaseDatos
DB_USER=miproyecto_app
DJANGO_ALLOWED_HOSTS=$($AllowedHosts -join ',')
DJANGO_CSRF_TRUSTED_ORIGINS=$($CsrfOrigins -join ',')
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=$DjangoSecretText
ERP_DATA_DIR=$DataRootForEnv
LANGUAGE_CODE=es
TIME_ZONE=Europe/Madrid
"@

    # --------------------------------------------------------
    # INICIALIZAR MOTOR
    # --------------------------------------------------------

    if ($Motor -eq "mariadb") {
        Write-Step "INICIALIZANDO MARIADB"
    }
    else {
        Write-Step "INICIALIZANDO MYSQL"
    }

    Invoke-InstallerScript `
        -Path $SelectedInitializer `
        -Arguments @{
            DatabaseRoot = $InstallRoot
            DataRoot = $DataRoot
            Port = $PuertoBaseDatos
            RootPassword = $RootPassword
        }

    # --------------------------------------------------------
    # ARRANCAR Y ESPERAR MOTOR
    # --------------------------------------------------------

    Write-Step "ARRANCANDO EL MOTOR DE BASE DE DATOS"

    Start-ERPDatabaseService `
        -Motor $Motor `
        -ServiceName $DatabaseService `
        -Port $PuertoBaseDatos `
        -TimeoutSeconds 60

    # --------------------------------------------------------
    # CREAR BASE DE DATOS Y USUARIO
    # --------------------------------------------------------

    Write-Step "CREANDO BASE DE DATOS Y USUARIO ERP"

    Invoke-InstallerScript `
        -Path (Join-Path $DatabaseScripts "crear_base_erp.ps1") `
        -Arguments @{
            Motor = $Motor
            DatabaseRoot = $InstallRoot
            Port = $PuertoBaseDatos
            RootPassword = $RootPassword
            AppPassword = $AppPassword
        }

    # --------------------------------------------------------
    # CREAR Y PROTEGER .ENV
    # --------------------------------------------------------

    Write-Step "GUARDANDO CREDENCIALES DE DJANGO"

    # Crear primero el archivo vacío.
    # Proteger sus permisos antes de escribir secretos.

    $FileStream = [System.IO.File]::Open(
        $EnvFile,
        [System.IO.FileMode]::CreateNew,
        [System.IO.FileAccess]::Write,
        [System.IO.FileShare]::None
    )

    $FileStream.Dispose()

    Protect-EnvFile -Path $EnvFile

    [System.IO.File]::WriteAllText(
        $EnvFile,
        $EnvContent,
        [System.Text.UTF8Encoding]::new($false)
    )

    Write-Log -Message "Archivo .env creado y protegido correctamente."

    # --------------------------------------------------------
    # INICIALIZAR DJANGO
    # --------------------------------------------------------

    Write-Step "INICIALIZANDO LA APLICACION DJANGO"

    Invoke-InstallerScript `
        -Path (Join-Path $ApplicationScripts "inicializar_aplicacion.ps1") `
        -Arguments @{
            InstallRoot = $InstallRoot
            DataRoot = $DataRoot
            EnvFile = $EnvFile
            CargarDatosMaestros = $true
        }

    # --------------------------------------------------------
    # GENERAR CONFIGURACION WINSW
    # --------------------------------------------------------

    Write-Step "GENERANDO EL SERVICIO DE APLICACION"

    Invoke-InstallerScript `
        -Path (Join-Path $ServerScripts "generar_servicio.ps1") `
        -Arguments @{
            InstallRoot = $InstallRoot
            DataRoot = $DataRoot
            ServerHost = $ServerHost
            ServerPort = $PuertoAplicacion
        }

    $ServiceDirectory = Join-Path $InstallRoot "servicio"
    $ServiceExecutable = Join-Path `
        $ServiceDirectory `
        "MiProyectoERPService.exe"

    if (-not (Test-Path -LiteralPath $ServiceExecutable -PathType Leaf)) {
        throw "No se encuentra WinSW: $ServiceExecutable"
    }

    # --------------------------------------------------------
    # INSTALAR SERVICIO WINSW
    # --------------------------------------------------------

    Write-Step "REGISTRANDO EL SERVICIO DE APLICACION"

    Push-Location $ServiceDirectory

    try {
        # Se marca antes de ejecutar install.
        # Si la instalación falla parcialmente, se verificará
        # la ruta real antes de intentar retirar el servicio.

        $ApplicationServiceInstalled = $true

        & $ServiceExecutable install

        if ($LASTEXITCODE -ne 0) {
            throw "WinSW no pudo instalar el servicio. Código: $LASTEXITCODE"
        }
    }
    finally {
        Pop-Location
    }

    # Comprobar que Windows ha registrado el servicio esperado.

    $ApplicationServiceInfo = Get-CimInstance `
        -ClassName Win32_Service `
        -Filter "Name='$ApplicationService'" `
        -ErrorAction Stop

    if ($null -eq $ApplicationServiceInfo) {
        throw "WinSW terminó, pero Windows no muestra el servicio $ApplicationService."
    }

    Set-Service `
        -Name $ApplicationService `
        -StartupType Manual `
        -ErrorAction Stop

    # --------------------------------------------------------
    # GUARDAR CONFIGURACION
    # --------------------------------------------------------

    Write-Step "GUARDANDO LOS PARAMETROS DE INSTALACION"

    Invoke-InstallerScript `
        -Path (Join-Path $ServerScripts "guardar_configuracion.ps1") `
        -Arguments @{
            Motor = $Motor
            Modo = $Modo
            PuertoBaseDatos = $PuertoBaseDatos
            PuertoAplicacion = $PuertoAplicacion
            DataRoot = $DataRoot
        }

    # --------------------------------------------------------
    # PERMISOS
    # --------------------------------------------------------

    Write-Step "CONFIGURANDO PERMISOS DE SERVICIOS"

    Invoke-InstallerScript `
        -Path (Join-Path $ServerScripts "configurar_permisos_servicios.ps1") `
        -Arguments @{
            Servicios = @($DatabaseService, $ApplicationService)
            UsuariosAdicionales = @("S-1-5-32-545")
            DataRoot = $DataRoot
        }

    # --------------------------------------------------------
    # PROTEGER DATOS
    # --------------------------------------------------------

    Write-Step "PROTEGIENDO LOS DATOS Y CREDENCIALES DEL ERP"

    Invoke-InstallerScript `
        -Path (Join-Path $ServerScripts "proteger_datos.ps1") `
        -Arguments @{
            InstallRoot = $InstallRoot
            DataRoot = $DataRoot
            Motor = $Motor
        }

    # --------------------------------------------------------
    # ACCESO DIRECTO
    # --------------------------------------------------------

    Write-Step "CREANDO ACCESO DIRECTO"

    Invoke-InstallerScript `
        -Path (Join-Path $ServerScripts "crear_acceso_directo_servidor.ps1") `
        -Arguments @{
            InstallRoot = $InstallRoot
            DataRoot = $DataRoot
        }

    # --------------------------------------------------------
    # FINALIZACION
    # --------------------------------------------------------

    Write-Step "INSTALACION COMPLETADA"

    Write-Host "Motor: $Motor"
    Write-Host "Modo: $Modo"
    Write-Host "Puerto de base de datos: $PuertoBaseDatos"
    Write-Host "Puerto de aplicación: $PuertoAplicacion"
    Write-Host "Servicio de base de datos: $DatabaseService"
    Write-Host "Servicio de aplicación: $ApplicationService"
    Write-Host ""
    Write-Host "El servicio de aplicación queda en inicio Manual."
    Write-Host "El motor de base de datos permanece encendido."
    Write-Host "Para iniciar el ERP se utilizará el acceso directo."

    Write-Log -Message "Instalación completada correctamente."
    Write-Log -Message "El motor de base de datos permanece encendido."
}
catch {
    $ErrorMessage = $_.Exception.ToString()

    Write-Host ""
    Write-Host "ERROR DURANTE LA INSTALACION" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red

    Write-Log -Level ERROR -Message "ERROR DURANTE LA INSTALACION"
    Write-Log -Level ERROR -Message $ErrorMessage

    if ($ApplicationServiceInstalled) {
        Remove-ApplicationServiceSafely
    }

    Write-Host ""
    Write-Host "Los datos y el servicio de base de datos no se eliminarán automáticamente."
    Write-Host "Si la instalación quedó incompleta, conserva el registro para revisar el error."

    Write-Host ""
    Write-Host "Registro de instalación: $LogFile" -ForegroundColor Yellow

    throw
}
finally {
    # No se detiene MariaDB/MySQL.
    # El motor debe permanecer encendido después de la instalación.

    if ($null -ne $RootPassword) {
        $RootPassword.Dispose()
    }

    if ($null -ne $AppPassword) {
        $AppPassword.Dispose()
    }

    $RootPasswordText = $null
    $AppPasswordText = $null
    $DjangoSecretText = $null
    $EnvContent = $null

    $RootPassword = $null
    $AppPassword = $null
}

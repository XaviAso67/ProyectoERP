
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"

# ============================================================
# CONFIGURACION
# ============================================================

$InstallRoot = "C:\Program Files\MiProyectoERP"
$DataRoot = "C:\ProgramData\MiProyectoERP"

$Motor = "mariadb"
$Modo = "monopuesto"

$DatabaseService = "MiProyectoERP-MariaDB"
$ApplicationService = "MiProyectoERP"

$DatabasePort = 3308
$ApplicationPort = 8000
$ServerHost = "127.0.0.1"

# IMPORTANTE:
# Los scripts auxiliares estÃ¡n en Program Files,
# no en la carpeta del instalador.

$ScriptsRoot = Join-Path $InstallRoot "scripts"
$ServerScripts = Join-Path $ScriptsRoot "servidor"
$DatabaseScripts = Join-Path $ScriptsRoot "base-datos"

$CreateDatabaseScript = Join-Path $DatabaseScripts "crear_base_erp.ps1"
$InitializeApplicationScript = Join-Path $ServerScripts "inicializar_aplicacion.ps1"
$SaveConfigurationScript = Join-Path $ServerScripts "guardar_configuracion.ps1"
$GenerateServiceScript = Join-Path $ServerScripts "generar_servicio.ps1"
$ConfigurePermissionsScript = Join-Path $ServerScripts "configurar_permisos_servicios.ps1"
$ProtectDataScript = Join-Path $ServerScripts "proteger_datos.ps1"
$CreateShortcutScript = Join-Path $ServerScripts "crear_acceso_directo_servidor.ps1"

$MariaDir = Join-Path $InstallRoot "mariadb\mariadb-11.4.14-winx64"

$Client = Join-Path $MariaDir "bin\mariadb.exe"
$ServiceExecutable = Join-Path $MariaDir "bin\mysqld.exe"
$ServiceConfig = Join-Path $DataRoot "database\my.ini"

$RootSecretFile = Join-Path $DataRoot "secrets\mariadb-root.dpapi"
$EnvFile = Join-Path $DataRoot ".env"
$ErpConfig = Join-Path $DataRoot "erp.json"

$WinSW = Join-Path $InstallRoot "servicio\MiProyectoERPService.exe"
$WinSWConfig = Join-Path $InstallRoot "servicio\MiProyectoERPService.xml"

$DatabaseName = "miproyecto_erp"
$DatabaseUser = "miproyecto_app"

# ============================================================
# FUNCIONES GENERALES
# ============================================================

function Write-Step {
    param([string]$Message)

    Write-Host ""
    Write-Host "============================================================" -ForegroundColor DarkGray
    Write-Host $Message -ForegroundColor Cyan
    Write-Host "============================================================" -ForegroundColor DarkGray
}

function Assert-Administrator {

    $Identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $Principal = [Security.Principal.WindowsPrincipal]::new($Identity)

    if (-not $Principal.IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator
    )) {
        throw "Ejecuta este script desde PowerShell como administrador."
    }
}

function Assert-RequiredFile {

    param([string]$Path)

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "No se encuentra el archivo necesario: $Path"
    }
}

function Get-SecureRandomPassword {

    param([int]$Length = 48)

    $Characters = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789_-"
    $Bytes = New-Object byte[] $Length
    $Generator = [System.Security.Cryptography.RandomNumberGenerator]::Create()

    try {

        $Generator.GetBytes($Bytes)
        $Result = New-Object System.Text.StringBuilder

        foreach ($Byte in $Bytes) {
            [void]$Result.Append(
                $Characters[[int]$Byte % $Characters.Length]
            )
        }

        return $Result.ToString()
    }
    finally {

        [Array]::Clear($Bytes, 0, $Bytes.Length)
        $Generator.Dispose()
    }
}

function ConvertTo-ProtectedSecureString {

    param([string]$Value)

    return ConvertTo-SecureString -String $Value -AsPlainText -Force
}

# ============================================================
# RECUPERAR CONTRASEÃ‘A ROOT
# ============================================================

function Get-DatabaseRootPassword {

    Add-Type -AssemblyName System.Security

    $ProtectedBytes = $null
    $SecretBytes = $null
    $Entropy = $null
    $Password = $null

    try {

        $ProtectedBytes = [System.IO.File]::ReadAllBytes($RootSecretFile)

        $Entropy = [System.Text.Encoding]::UTF8.GetBytes(
            "MiProyectoERP-MariaDB-Root-v1"
        )

        $SecretBytes = [System.Security.Cryptography.ProtectedData]::Unprotect(
            $ProtectedBytes,
            $Entropy,
            [System.Security.Cryptography.DataProtectionScope]::LocalMachine
        )

        $Password = [System.Text.Encoding]::UTF8.GetString($SecretBytes)

        return ConvertTo-ProtectedSecureString -Value $Password
    }
    finally {

        if ($SecretBytes) {
            [Array]::Clear($SecretBytes, 0, $SecretBytes.Length)
        }

        if ($ProtectedBytes) {
            [Array]::Clear($ProtectedBytes, 0, $ProtectedBytes.Length)
        }

        if ($Entropy) {
            [Array]::Clear($Entropy, 0, $Entropy.Length)
        }

        $Password = $null
    }
}

# ============================================================
# COMPROBAR PUERTO MARIADB
# ============================================================

function Test-DatabasePort {

    $Connection = [System.Net.Sockets.TcpClient]::new()
    $Async = $null

    try {

        $Async = $Connection.BeginConnect(
            "127.0.0.1",
            $DatabasePort,
            $null,
            $null
        )

        $Connected = $Async.AsyncWaitHandle.WaitOne(1000, $false)

        return ($Connected -and $Connection.Connected)
    }
    finally {

        if ($Async -and $Async.AsyncWaitHandle) {
            $Async.AsyncWaitHandle.Close()
        }

        $Connection.Close()
    }
}

# ============================================================
# ARRANCAR SERVICIO MARIADB EXISTENTE
# ============================================================

function Start-ExistingDatabaseService {

    $Service = Get-CimInstance Win32_Service `
        -Filter "Name='$DatabaseService'"

    if (-not $Service) {
        throw "No existe el servicio MariaDB esperado: $DatabaseService"
    }

    if (-not $Service.PathName) {
        throw "El servicio MariaDB no tiene una ruta de ejecutable vÃ¡lida."
    }

    Assert-RequiredFile $ServiceExecutable

    # Validar ejecutable.

    $ExpectedPath = [System.IO.Path]::GetFullPath($ServiceExecutable)
    $ServicePath = [string]$Service.PathName

    if ($ServicePath -notmatch '^\s*"([^"]+)"') {
        throw "No se puede validar la ruta del ejecutable del servicio MariaDB."
    }

    $ActualPath = [System.IO.Path]::GetFullPath($Matches[1])

    if (-not [string]::Equals(
        $ExpectedPath,
        $ActualPath,
        [System.StringComparison]::OrdinalIgnoreCase
    )) {
        throw "El servicio MariaDB apunta a un ejecutable distinto del instalado."
    }

    # Validar configuraciÃ³n.

    $ExpectedConfigArgument = "--defaults-file=$ServiceConfig"

    if ($ServicePath.IndexOf(
        $ExpectedConfigArgument,
        [System.StringComparison]::OrdinalIgnoreCase
    ) -lt 0) {
        throw "El servicio MariaDB no utiliza el archivo de configuraciÃ³n esperado."
    }

    # Arrancar si estÃ¡ detenido.

    if ($Service.State -ne "Running") {

        Start-Service -Name $DatabaseService -ErrorAction Stop

        # Registrar inmediatamente el arranque.
        $script:DatabaseStartedByScript = $true
    }

    # Esperar a que el servicio y el puerto estÃ©n disponibles.

    $Deadline = (Get-Date).AddSeconds(60)

    while ((Get-Date) -lt $Deadline) {

        $CurrentService = Get-Service `
            -Name $DatabaseService `
            -ErrorAction Stop

        if (
            $CurrentService.Status -eq "Running" -and
            (Test-DatabasePort)
        ) {
            Write-Host "MariaDB estÃ¡ funcionando correctamente en el puerto $DatabasePort." -ForegroundColor Green
            return
        }

        Start-Sleep -Seconds 1
    }

    throw "MariaDB no ha iniciado correctamente en el puerto $DatabasePort."
}

# ============================================================
# DETENER SERVICIO MARIADB
# ============================================================

function Stop-ExistingDatabaseService {

    $Service = Get-Service `
        -Name $DatabaseService `
        -ErrorAction SilentlyContinue

    if ($Service -and $Service.Status -ne "Stopped") {

        Stop-Service -Name $DatabaseService -ErrorAction Stop

        $Service.WaitForStatus(
            [System.ServiceProcess.ServiceControllerStatus]::Stopped,
            [TimeSpan]::FromSeconds(30)
        )
    }
}

# ============================================================
# EJECUTAR SCRIPTS AUXILIARES
# ============================================================

function Invoke-RequiredScript {

    param(
        [Parameter(Mandatory = $true)]
        [string]$Path,

        [Parameter(Mandatory = $true)]
        [hashtable]$Arguments
    )

    Assert-RequiredFile $Path

    Write-Host "Ejecutando: $(Split-Path -Leaf $Path)" -ForegroundColor Gray

    & $Path @Arguments

    $InvocationSucceeded = $?

    if (-not $InvocationSucceeded) {
        throw "Ha fallado el script auxiliar: $Path"
    }
}

# ============================================================
# CREAR .ENV CON PERMISOS RESTRICTIVOS
# ============================================================

function New-ProtectedEnvFile {

    param(
        [Parameter(Mandatory = $true)]
        [string]$Path,

        [Parameter(Mandatory = $true)]
        [string]$Content
    )

    $Encoding = New-Object System.Text.UTF8Encoding($false)
    $Bytes = $Encoding.GetBytes($Content)

    $FileCreated = $false
    $Stream = $null

    try {

        # 1. Crear el archivo vacÃ­o sin sobrescribir.

        $Stream = [System.IO.File]::Open(
            $Path,
            [System.IO.FileMode]::CreateNew,
            [System.IO.FileAccess]::Write,
            [System.IO.FileShare]::None
        )

        $FileCreated = $true

        $Stream.Dispose()
        $Stream = $null

        # 2. Obtener SID autorizados.

        $CurrentSid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User

        $SystemSid = [System.Security.Principal.SecurityIdentifier]::new(
            "S-1-5-18"
        )

        $AdministratorsSid = [System.Security.Principal.SecurityIdentifier]::new(
            "S-1-5-32-544"
        )

        # 3. Crear ACL sin herencia.

        $Acl = New-Object System.Security.AccessControl.FileSecurity

        $Acl.SetAccessRuleProtection($true, $false)

        $Rights = [System.Security.AccessControl.FileSystemRights]::FullControl
        $Allow = [System.Security.AccessControl.AccessControlType]::Allow

        foreach ($Sid in @(
            $CurrentSid,
            $SystemSid,
            $AdministratorsSid
        )) {

            $Rule = [System.Security.AccessControl.FileSystemAccessRule]::new(
                $Sid,
                $Rights,
                $Allow
            )

            [void]$Acl.AddAccessRule($Rule)
        }

        # 4. Aplicar permisos antes de escribir credenciales.

        Set-Acl -LiteralPath $Path -AclObject $Acl

        # 5. Escribir contenido con el archivo protegido.

        $Stream = [System.IO.File]::Open(
            $Path,
            [System.IO.FileMode]::Open,
            [System.IO.FileAccess]::Write,
            [System.IO.FileShare]::None
        )

        $Stream.Write($Bytes, 0, $Bytes.Length)
        $Stream.Flush()

        $Stream.Dispose()
        $Stream = $null
    }
    catch {

        # Cerrar primero el archivo para permitir su eliminaciÃ³n.

        if ($Stream) {
            $Stream.Dispose()
            $Stream = $null
        }

        if ($FileCreated -and (Test-Path -LiteralPath $Path)) {
            Remove-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
        }

        throw
    }
    finally {

        if ($Stream) {
            $Stream.Dispose()
        }

        if ($Bytes) {
            [Array]::Clear($Bytes, 0, $Bytes.Length)
        }
    }
}

# ============================================================
# PROCESO DE RECUPERACION
# ============================================================

$DatabaseStartedByScript = $false
$ApplicationServiceInstalledByScript = $false

$RootPassword = $null
$AppPassword = $null
$AppPasswordPlain = $null
$DjangoSecret = $null
$EnvContent = $null

try {

    Write-Step "RECUPERACION DE MIPROYECTO ERP"

    Assert-Administrator

    # --------------------------------------------------------
    # 1. COMPROBAR ARCHIVOS Y ESTADO
    # --------------------------------------------------------

    Write-Step "1/9 - COMPROBANDO ARCHIVOS"

    foreach ($Path in @(
        $Client,
        $ServiceExecutable,
        $ServiceConfig,
        $RootSecretFile,
        $CreateDatabaseScript,
        $InitializeApplicationScript,
        $SaveConfigurationScript,
        $GenerateServiceScript,
        $ConfigurePermissionsScript,
        $ProtectDataScript,
        $CreateShortcutScript,
        $WinSW
    )) {
        Assert-RequiredFile $Path
    }

    if (Test-Path -LiteralPath $EnvFile) {
        throw "Ya existe .env. No se sobrescribirÃ¡."
    }

    if (Test-Path -LiteralPath $ErpConfig) {
        throw "Ya existe erp.json. No se sobrescribirÃ¡."
    }

    $ExistingApplicationService = Get-Service `
        -Name $ApplicationService `
        -ErrorAction SilentlyContinue

    if ($ExistingApplicationService) {
        throw "Ya existe el servicio web $ApplicationService. No se modificarÃ¡."
    }

    # --------------------------------------------------------
    # 2. VALIDAR CONFIGURACION MARIADB
    # --------------------------------------------------------

    Write-Step "2/9 - VALIDANDO MARIADB"

    $DatabaseConfiguration = Get-Content `
        -LiteralPath $ServiceConfig `
        -Raw

    if ($DatabaseConfiguration -notmatch '(?m)^\s*port\s*=\s*3308\s*$') {
        throw "El archivo my.ini no tiene configurado el puerto 3308."
    }

    if ($DatabaseConfiguration -notmatch '(?m)^\s*bind-address\s*=\s*127\.0\.0\.1\s*$') {
        throw "MariaDB no estÃ¡ configurado para escuchar exclusivamente en localhost."
    }

    if (Test-DatabasePort) {
        throw "El puerto 3308 ya estÃ¡ ocupado antes de iniciar el servicio."
    }

    # --------------------------------------------------------
    # 3. ARRANCAR SERVICIO MARIADB EXISTENTE
    # --------------------------------------------------------

    Write-Step "3/9 - ARRANCANDO MARIADB"

    Start-ExistingDatabaseService

    # --------------------------------------------------------
    # 4. CREAR BASE DE DATOS Y USUARIO ERP
    # --------------------------------------------------------

    Write-Step "4/9 - CREANDO BASE DE DATOS ERP"

    $RootPassword = Get-DatabaseRootPassword

    $AppPasswordPlain = Get-SecureRandomPassword -Length 48

    $AppPassword = ConvertTo-ProtectedSecureString `
        -Value $AppPasswordPlain

    Invoke-RequiredScript `
        -Path $CreateDatabaseScript `
        -Arguments @{
            Motor = $Motor
            DatabaseRoot = $InstallRoot
            Port = $DatabasePort
            RootPassword = $RootPassword
            AppPassword = $AppPassword
        }

    # --------------------------------------------------------
    # 5. CREAR ARCHIVO .ENV
    # --------------------------------------------------------

    Write-Step "5/9 - GENERANDO CONFIGURACION DE LA APLICACION"

    $DjangoSecret = Get-SecureRandomPassword -Length 64

    $EnvContent = @"
DB_ENGINE=mariadb
DB_HOST=127.0.0.1
DB_PORT=$DatabasePort
DB_NAME=$DatabaseName
DB_USER=$DatabaseUser
DB_PASSWORD=$AppPasswordPlain
DJANGO_SECRET_KEY=$DjangoSecret
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost
DJANGO_CSRF_TRUSTED_ORIGINS=http://127.0.0.1:$ApplicationPort,http://localhost:$ApplicationPort
ERP_DATA_DIR=$DataRoot
LANGUAGE_CODE=es
TIME_ZONE=Europe/Madrid
"@

    New-ProtectedEnvFile `
        -Path $EnvFile `
        -Content $EnvContent

    $EnvContent = $null

    # --------------------------------------------------------
    # 6. INICIALIZAR DJANGO
    # --------------------------------------------------------

    Write-Step "6/9 - INICIALIZANDO DJANGO"

    Invoke-RequiredScript `
        -Path $InitializeApplicationScript `
        -Arguments @{
            InstallRoot = $InstallRoot
            DataRoot = $DataRoot
            EnvFile = $EnvFile
            CargarDatosMaestros = $true
        }

    # --------------------------------------------------------
    # 7. GUARDAR CONFIGURACION Y GENERAR SERVICIO
    # --------------------------------------------------------

    Write-Step "7/9 - GENERANDO CONFIGURACION DEL SERVIDOR"

    Invoke-RequiredScript `
        -Path $SaveConfigurationScript `
        -Arguments @{
            Motor = $Motor
            Modo = $Modo
            PuertoBaseDatos = $DatabasePort
            PuertoAplicacion = $ApplicationPort
            DataRoot = $DataRoot
        }

    Invoke-RequiredScript `
        -Path $GenerateServiceScript `
        -Arguments @{
            InstallRoot = $InstallRoot
            DataRoot = $DataRoot
            ServerHost = $ServerHost
            ServerPort = $ApplicationPort
        }

    Assert-RequiredFile $WinSWConfig

    # --------------------------------------------------------
    # 8. INSTALAR SERVICIO WEB
    # --------------------------------------------------------

    Write-Step "8/9 - INSTALANDO SERVICIO WEB"

    Push-Location (Split-Path -Parent $WinSW)

    try {

        & $WinSW install

        if ($LASTEXITCODE -ne 0) {
            throw "WinSW no ha podido instalar el servicio MiProyectoERP."
        }
    }
    finally {
        Pop-Location
    }

    $ApplicationServiceInstalledByScript = $true

    $InstalledService = Get-Service `
        -Name $ApplicationService `
        -ErrorAction Stop

    Set-Service `
        -Name $ApplicationService `
        -StartupType Manual

    $InstalledService = Get-Service -Name $ApplicationService

    if ($InstalledService.Status -ne "Stopped") {

        Stop-Service -Name $ApplicationService -Force

        $InstalledService.WaitForStatus(
            [System.ServiceProcess.ServiceControllerStatus]::Stopped,
            [TimeSpan]::FromSeconds(30)
        )
    }

    # --------------------------------------------------------
    # 9. PERMISOS, PROTECCION Y ACCESO DIRECTO
    # --------------------------------------------------------

    Write-Step "9/9 - CONFIGURANDO PERMISOS Y PROTECCION"

    Invoke-RequiredScript `
        -Path $ConfigurePermissionsScript `
        -Arguments @{
            Servicios = @(
                $ApplicationService,
                $DatabaseService
            )
            DataRoot = $DataRoot
        }

    Invoke-RequiredScript `
        -Path $ProtectDataScript `
        -Arguments @{
            InstallRoot = $InstallRoot
            DataRoot = $DataRoot
            Motor = $Motor
        }

    Invoke-RequiredScript `
        -Path $CreateShortcutScript `
        -Arguments @{
            InstallRoot = $InstallRoot
            DataRoot = $DataRoot
        }

    # --------------------------------------------------------
    # FINALIZACION
    # --------------------------------------------------------

    Write-Step "RECUPERACION COMPLETADA"

    Write-Host "Base de datos ERP: creada" -ForegroundColor Green
    Write-Host "Usuario de aplicaciÃ³n: creado" -ForegroundColor Green
    Write-Host "Django: inicializado" -ForegroundColor Green
    Write-Host "PGC: comprobado y cargado si estaba vacÃ­o" -ForegroundColor Green
    Write-Host "ConfiguraciÃ³n: guardada" -ForegroundColor Green
    Write-Host "Servicio web: instalado en modo Manual" -ForegroundColor Green
    Write-Host "Permisos: configurados" -ForegroundColor Green
    Write-Host "Datos: protegidos" -ForegroundColor Green
    Write-Host "Acceso directo: creado" -ForegroundColor Green

    Write-Host ""
    Write-Host "No vuelvas a ejecutar el instalador original." -ForegroundColor Yellow
    Write-Host "El servicio web todavÃ­a no se ha iniciado."
}
catch {

    Write-Host ""
    Write-Host "ERROR DURANTE LA RECUPERACION" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red

    if ($ApplicationServiceInstalledByScript) {
        Write-Warning "El servicio web pudo quedar instalado. No vuelvas a ejecutar la recuperaciÃ³n sin comprobarlo."
    }

    throw
}
finally {

    if ($DatabaseStartedByScript) {

        try {
            Stop-ExistingDatabaseService
            Write-Host "MariaDB detenida correctamente." -ForegroundColor Green
        }
        catch {
            Write-Warning "No se ha podido detener MariaDB automÃ¡ticamente. Comprueba el servicio."
        }
    }

    $RootPassword = $null
    $AppPassword = $null
    $AppPasswordPlain = $null
    $DjangoSecret = $null
    $EnvContent = $null
}

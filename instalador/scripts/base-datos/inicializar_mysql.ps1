
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$DatabaseRoot,

    [Parameter(Mandatory = $true)]
    [string]$DataRoot,

    [Parameter(Mandatory = $true)]
    [ValidateRange(1024, 65535)]
    [int]$Port,

    [Parameter(Mandatory = $true)]
    [System.Security.SecureString]$RootPassword
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

# ============================================================
# CONFIGURACION
# ============================================================

$ServiceName = "MiProyectoERP-MySQL"
$ServiceAccount = "NT SERVICE\$ServiceName"

$DatabaseRoot = [System.IO.Path]::GetFullPath($DatabaseRoot)
$DataRoot = [System.IO.Path]::GetFullPath($DataRoot)

$MySqlDir = Join-Path $DatabaseRoot "mysql\mysql-8.4.13.1-winx64"
$MySqlBin = Join-Path $MySqlDir "bin"

$Server = Join-Path $MySqlBin "mysqld.exe"
$Client = Join-Path $MySqlBin "mysql.exe"

$DatabaseDir = Join-Path $DataRoot "database"
$ConfigFile = Join-Path $DatabaseDir "my.ini"

$SecretDir = Join-Path $DataRoot "secrets"
$SecretFile = Join-Path $SecretDir "mysql-root.dpapi"

$BootstrapConfigFile = Join-Path $DataRoot (
    "mysql-bootstrap-" + [Guid]::NewGuid().ToString("N") + ".ini"
)

$BootstrapClientConfig = $null
$FinalClientConfig = $null
$SqlFile = $null

$ServiceCreated = $false
$ServiceStarted = $false

$FinalPassword = $null
$PasswordBytes = $null
$ProtectedBytes = $null
$Entropy = $null

$Utf8 = New-Object System.Text.UTF8Encoding($false)

# ============================================================
# FUNCIONES
# ============================================================

function ConvertFrom-SecureStringLocal {
    param(
        [Parameter(Mandatory = $true)]
        [System.Security.SecureString]$Value
    )

    $Pointer = [IntPtr]::Zero

    try {
        $Pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Value)
        return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($Pointer)
    }
    finally {
        if ($Pointer -ne [IntPtr]::Zero) {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Pointer)
        }
    }
}

function Set-ProtectedAcl {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path,

        [Parameter(Mandatory = $true)]
        [bool]$IsDirectory
    )

    $Identity = [Security.Principal.WindowsIdentity]::GetCurrent()

    $SystemSid = New-Object Security.Principal.SecurityIdentifier(
        [Security.Principal.WellKnownSidType]::LocalSystemSid,
        $null
    )

    $AdminSid = New-Object Security.Principal.SecurityIdentifier(
        [Security.Principal.WellKnownSidType]::BuiltinAdministratorsSid,
        $null
    )

    if ($IsDirectory) {
        $Acl = New-Object System.Security.AccessControl.DirectorySecurity

        $Inheritance = (
            [System.Security.AccessControl.InheritanceFlags]::ContainerInherit -bor
            [System.Security.AccessControl.InheritanceFlags]::ObjectInherit
        )
    }
    else {
        $Acl = New-Object System.Security.AccessControl.FileSecurity
        $Inheritance = [System.Security.AccessControl.InheritanceFlags]::None
    }

    $Acl.SetAccessRuleProtection($true, $false)

    $Rights = [System.Security.AccessControl.FileSystemRights]::FullControl
    $Propagation = [System.Security.AccessControl.PropagationFlags]::None
    $Allow = [System.Security.AccessControl.AccessControlType]::Allow

    foreach ($Sid in @($Identity.User, $SystemSid, $AdminSid)) {
        $Rule = New-Object System.Security.AccessControl.FileSystemAccessRule(
            $Sid,
            $Rights,
            $Inheritance,
            $Propagation,
            $Allow
        )

        $Acl.AddAccessRule($Rule)
    }

    Set-Acl -LiteralPath $Path -AclObject $Acl
}

function New-ProtectedFile {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path
    )

    New-Item -ItemType File -Path $Path -Force | Out-Null
    Set-ProtectedAcl -Path $Path -IsDirectory $false
}

function Grant-ServiceDatabasePermissions {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Account
    )

    $Icacls = Join-Path $env:SystemRoot "System32\icacls.exe"

    # Permitir atravesar DataRoot.
    & $Icacls $DataRoot /grant "$($Account):(X)" | Out-Null

    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo conceder acceso de recorrido a DataRoot."
    }

    # Acceso de modificación al datadir y a my.ini.
    & $Icacls $DatabaseDir /grant "$($Account):(OI)(CI)M" /T /C | Out-Null

    if ($LASTEXITCODE -ne 0) {
        throw "No se pudieron conceder permisos sobre database."
    }

    # Lectura y ejecución de los binarios de MySQL.
    & $Icacls $MySqlDir /grant "$($Account):(OI)(CI)RX" /T /C | Out-Null

    if ($LASTEXITCODE -ne 0) {
        throw "No se pudieron conceder permisos de ejecución sobre MySQL."
    }
}

function Set-ServiceVirtualAccount {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Name,

        [Parameter(Mandatory = $true)]
        [string]$Account
    )

    & "$env:SystemRoot\System32\sc.exe" config $Name `
        "obj= $Account" "password= " | Out-Null

    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo configurar la cuenta virtual del servicio $Name."
    }

    $ServiceInfo = Get-CimInstance Win32_Service `
        -Filter "Name='$Name'" `
        -ErrorAction Stop

    if ($ServiceInfo.StartName -ne $Account) {
        throw "La cuenta del servicio no coincide. Esperada: $Account. Actual: $($ServiceInfo.StartName)"
    }
}

function Wait-MySQL {
    param(
        [int]$TimeoutSeconds = 90
    )

    $Deadline = (Get-Date).AddSeconds($TimeoutSeconds)

    do {
        $Service = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue

        if ($Service -and $Service.Status -eq "Running") {
            $Listener = Get-NetTCPConnection `
                -LocalAddress "127.0.0.1" `
                -LocalPort $Port `
                -State Listen `
                -ErrorAction SilentlyContinue

            if ($Listener) {
                return
            }
        }

        Start-Sleep -Seconds 2
    }
    while ((Get-Date) -lt $Deadline)

    throw "MySQL no ha iniciado correctamente en 127.0.0.1:$Port."
}

function Test-PortAvailable {
    param(
        [Parameter(Mandatory = $true)]
        [int]$PortNumber
    )

    $Listeners = @(
        Get-NetTCPConnection `
            -LocalPort $PortNumber `
            -State Listen `
            -ErrorAction SilentlyContinue
    )

    return ($Listeners.Count -eq 0)
}

function Write-MySQLConfig {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path
    )

    $MySqlDirConfig = $MySqlDir -replace '\\', '/'
    $DatabaseDirConfig = $DatabaseDir -replace '\\', '/'

    $Config = @"
[mysqld]
basedir=$MySqlDirConfig
datadir=$DatabaseDirConfig
port=$Port
bind-address=127.0.0.1
mysqlx=0
character-set-server=utf8mb4
collation-server=utf8mb4_unicode_ci
default-storage-engine=InnoDB
"@

    [System.IO.File]::WriteAllText($Path, $Config, $Utf8)
}

# ============================================================
# INICIALIZACION
# ============================================================

try {
    Write-Host ""
    Write-Host "============================================"
    Write-Host " INICIALIZACION DE MYSQL 8.4.13"
    Write-Host "============================================"

    # --------------------------------------------------------
    # ADMINISTRADOR
    # --------------------------------------------------------

    $Identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $Principal = New-Object Security.Principal.WindowsPrincipal($Identity)

    if (-not $Principal.IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator
    )) {
        throw "Se necesitan permisos de administrador."
    }

    # --------------------------------------------------------
    # EJECUTABLES
    # --------------------------------------------------------

    if (-not (Test-Path -LiteralPath $DatabaseRoot -PathType Container)) {
        throw "No existe la carpeta del motor: $DatabaseRoot"
    }

    foreach ($Executable in @($Server, $Client)) {
        if (-not (Test-Path -LiteralPath $Executable -PathType Leaf)) {
            throw "No se encuentra el ejecutable requerido: $Executable"
        }
    }

    # --------------------------------------------------------
    # PROTEGER INSTALACIONES EXISTENTES
    # --------------------------------------------------------

    if (Get-Service -Name $ServiceName -ErrorAction SilentlyContinue) {
        throw "Ya existe el servicio $ServiceName. No se modificará."
    }

    if (Test-Path -LiteralPath $SecretFile) {
        throw "Ya existe el archivo de credenciales. No se sobrescribirá."
    }

    if (Test-Path -LiteralPath $ConfigFile) {
        throw "Ya existe database\my.ini. No se sobrescribirá."
    }

    if (Test-Path -LiteralPath $BootstrapConfigFile) {
        throw "Ya existe el archivo temporal de inicialización."
    }

    if (Test-Path -LiteralPath $DatabaseDir) {
        $ExistingFiles = @(Get-ChildItem -LiteralPath $DatabaseDir -Force)

        if ($ExistingFiles.Count -gt 0) {
            throw "El directorio de datos ya contiene archivos. No se modificará."
        }
    }

    if (-not (Test-PortAvailable -PortNumber $Port)) {
        throw "El puerto $Port está ocupado. No se modificará ningún servicio."
    }

    # --------------------------------------------------------
    # CONTRASEÑA ROOT
    # --------------------------------------------------------

    $FinalPassword = ConvertFrom-SecureStringLocal -Value $RootPassword

    if ($FinalPassword -notmatch '^[A-Za-z0-9_-]{32,128}$') {
        throw "La contraseña root debe tener entre 32 y 128 caracteres válidos."
    }

    # --------------------------------------------------------
    # DIRECTORIOS
    # --------------------------------------------------------

    New-Item -ItemType Directory -Path $DataRoot -Force | Out-Null
    New-Item -ItemType Directory -Path $DatabaseDir -Force | Out-Null
    New-Item -ItemType Directory -Path $SecretDir -Force | Out-Null

    Set-ProtectedAcl -Path $SecretDir -IsDirectory $true

    # --------------------------------------------------------
    # CONFIGURACION TEMPORAL
    # --------------------------------------------------------

    Write-Host "Preparando configuración temporal..."

    Write-MySQLConfig -Path $BootstrapConfigFile

    # --------------------------------------------------------
    # INICIALIZAR MYSQL
    # --------------------------------------------------------

    Write-Host "Inicializando archivos de MySQL..."

    & $Server `
        "--defaults-file=$BootstrapConfigFile" `
        --initialize-insecure `
        --console

    if ($LASTEXITCODE -ne 0) {
        throw "MySQL no pudo inicializar los archivos. Código: $LASTEXITCODE"
    }

    $InitializedFiles = @(Get-ChildItem -LiteralPath $DatabaseDir -Force)

    if ($InitializedFiles.Count -eq 0) {
        throw "MySQL terminó la inicialización, pero el directorio de datos está vacío."
    }

    # --------------------------------------------------------
    # CONFIGURACION DEFINITIVA
    # --------------------------------------------------------

    Write-Host "Instalando configuración definitiva..."

    Move-Item `
        -LiteralPath $BootstrapConfigFile `
        -Destination $ConfigFile `
        -ErrorAction Stop

    if (-not (Test-Path -LiteralPath $ConfigFile -PathType Leaf)) {
        throw "No se ha creado database\my.ini."
    }

    # --------------------------------------------------------
    # ARCHIVOS TEMPORALES PROTEGIDOS
    # --------------------------------------------------------

    $UniqueId = [Guid]::NewGuid().ToString("N")
    $TempDirectory = [System.IO.Path]::GetTempPath()

    $BootstrapClientConfig = Join-Path $TempDirectory "mysql_bootstrap_$UniqueId.cnf"
    $FinalClientConfig = Join-Path $TempDirectory "mysql_final_$UniqueId.cnf"
    $SqlFile = Join-Path $TempDirectory "mysql_password_$UniqueId.sql"

    New-ProtectedFile -Path $BootstrapClientConfig
    New-ProtectedFile -Path $FinalClientConfig
    New-ProtectedFile -Path $SqlFile

    # --------------------------------------------------------
    # CONFIGURACION CLIENTE INICIAL
    # --------------------------------------------------------

    $BootstrapOptions = @"
[client]
user=root
host=127.0.0.1
port=$Port
protocol=tcp
default-character-set=utf8mb4
"@

    [System.IO.File]::WriteAllText(
        $BootstrapClientConfig,
        $BootstrapOptions,
        $Utf8
    )

    # --------------------------------------------------------
    # REGISTRAR SERVICIO
    # --------------------------------------------------------

    Write-Host "Registrando el servicio Windows..."

    & $Server `
        --install-manual `
        $ServiceName `
        "--defaults-file=$ConfigFile"

    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo registrar el servicio MySQL. Código: $LASTEXITCODE"
    }

    $Service = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue

    if (-not $Service) {
        throw "MySQL no ha registrado el servicio esperado."
    }

    $ServiceCreated = $true

    Set-Service -Name $ServiceName -StartupType Manual

    # --------------------------------------------------------
    # CUENTA VIRTUAL Y PERMISOS
    # --------------------------------------------------------

    Set-ServiceVirtualAccount `
        -Name $ServiceName `
        -Account $ServiceAccount

    Grant-ServiceDatabasePermissions -Account $ServiceAccount

    # --------------------------------------------------------
    # SQL DE CONTRASEÑA DEFINITIVA
    # --------------------------------------------------------

    $Sql = "ALTER USER 'root'@'localhost' IDENTIFIED BY '$FinalPassword';"

    [System.IO.File]::WriteAllText($SqlFile, $Sql, $Utf8)

    # --------------------------------------------------------
    # ARRANCAR MYSQL
    # --------------------------------------------------------

    Write-Host "Iniciando temporalmente el servicio..."

    Start-Service -Name $ServiceName
    $ServiceStarted = $true

    Wait-MySQL -TimeoutSeconds 90

    # --------------------------------------------------------
    # ESTABLECER CONTRASEÑA
    # --------------------------------------------------------

    Write-Host "Estableciendo la contraseña definitiva..."

    Get-Content -LiteralPath $SqlFile -Raw -Encoding UTF8 |
        & $Client "--defaults-extra-file=$BootstrapClientConfig" --batch

    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo establecer la contraseña definitiva de MySQL."
    }

    # --------------------------------------------------------
    # VERIFICAR CONTRASEÑA
    # --------------------------------------------------------

    $FinalOptions = @"
[client]
user=root
password=$FinalPassword
host=127.0.0.1
port=$Port
protocol=tcp
default-character-set=utf8mb4
"@

    [System.IO.File]::WriteAllText(
        $FinalClientConfig,
        $FinalOptions,
        $Utf8
    )

    & $Client `
        "--defaults-extra-file=$FinalClientConfig" `
        --batch `
        --execute="SELECT VERSION();"

    if ($LASTEXITCODE -ne 0) {
        throw "No se ha podido verificar la contraseña definitiva de MySQL."
    }

    # --------------------------------------------------------
    # DPAPI LOCALMACHINE
    # --------------------------------------------------------

    Write-Host "Protegiendo credenciales..."

    Add-Type -AssemblyName System.Security

    $PasswordBytes = [System.Text.Encoding]::UTF8.GetBytes($FinalPassword)

    $Entropy = [System.Text.Encoding]::UTF8.GetBytes(
        "MiProyectoERP-MySQL-Root-v1"
    )

    $ProtectedBytes = [System.Security.Cryptography.ProtectedData]::Protect(
        $PasswordBytes,
        $Entropy,
        [System.Security.Cryptography.DataProtectionScope]::LocalMachine
    )

    [System.IO.File]::WriteAllBytes($SecretFile, $ProtectedBytes)

    Set-ProtectedAcl -Path $SecretFile -IsDirectory $false

    [Array]::Clear($PasswordBytes, 0, $PasswordBytes.Length)
    $PasswordBytes = $null

    [Array]::Clear($ProtectedBytes, 0, $ProtectedBytes.Length)
    $ProtectedBytes = $null

    # --------------------------------------------------------
    # DETENER SERVICIO
    # --------------------------------------------------------

    Write-Host "Deteniendo temporalmente MySQL..."

    Stop-Service -Name $ServiceName -ErrorAction Stop
    $ServiceStarted = $false

    Set-Service -Name $ServiceName -StartupType Manual

    $Service = Get-Service -Name $ServiceName

    if ($Service.Status -ne "Stopped") {
        throw "MySQL no ha quedado detenido."
    }

    # --------------------------------------------------------
    # COMPROBACIONES FINALES
    # --------------------------------------------------------

    if (-not (Test-Path -LiteralPath $ConfigFile -PathType Leaf)) {
        throw "No existe la configuración definitiva database\my.ini."
    }

    if (-not (Test-Path -LiteralPath $SecretFile -PathType Leaf)) {
        throw "No se ha guardado la credencial protegida de MySQL."
    }

    Write-Host ""
    Write-Host "============================================"
    Write-Host " MYSQL INICIALIZADO CORRECTAMENTE"
    Write-Host "============================================" -ForegroundColor Green

    Write-Host "Servicio: $ServiceName"
    Write-Host "Cuenta: $ServiceAccount"
    Write-Host "Estado: $($Service.Status)"
    Write-Host "Inicio: Manual"
    Write-Host "Puerto: $Port"
    Write-Host "Dirección: 127.0.0.1"
    Write-Host "Motor: $MySqlDir"
    Write-Host "Datos: $DatabaseDir"
    Write-Host "Configuración: $ConfigFile"
    Write-Host "Credencial root: protegida mediante DPAPI"
}
catch {
    Write-Host ""
    Write-Host "ERROR AL INICIALIZAR MYSQL:" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red

    if ($ServiceCreated -and $ServiceStarted) {
        try {
            Stop-Service -Name $ServiceName -Force -ErrorAction Stop
            $ServiceStarted = $false
        }
        catch {
            Write-Warning "No se pudo detener MySQL: $($_.Exception.Message)"
        }
    }

    if ($ServiceCreated) {
        try {
            Set-Service -Name $ServiceName -StartupType Manual
        }
        catch {
            Write-Warning "No se pudo establecer el inicio manual."
        }
    }

    throw
}
finally {
    foreach ($File in @(
        $BootstrapConfigFile,
        $BootstrapClientConfig,
        $FinalClientConfig,
        $SqlFile
    )) {
        if ($File -and (Test-Path -LiteralPath $File -PathType Leaf)) {
            Remove-Item -LiteralPath $File -Force -ErrorAction SilentlyContinue
        }
    }

    if ($PasswordBytes) {
        [Array]::Clear($PasswordBytes, 0, $PasswordBytes.Length)
    }

    if ($ProtectedBytes) {
        [Array]::Clear($ProtectedBytes, 0, $ProtectedBytes.Length)
    }

    $FinalPassword = $null
}

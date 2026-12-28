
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

$ServiceName = "MiProyectoERP-MariaDB"
$ServiceAccount = "NT SERVICE\$ServiceName"

$DatabaseRoot = [System.IO.Path]::GetFullPath($DatabaseRoot)
$DataRoot = [System.IO.Path]::GetFullPath($DataRoot)

$MariaDir = Join-Path $DatabaseRoot "mariadb\mariadb-11.4.14-winx64"
$MariaBin = Join-Path $MariaDir "bin"

$Installer = Join-Path $MariaBin "mariadb-install-db.exe"
$Client = Join-Path $MariaBin "mariadb.exe"
$Server = Join-Path $MariaBin "mysqld.exe"

$DatabaseDir = Join-Path $DataRoot "database"
$ConfigFile = Join-Path $DatabaseDir "my.ini"
$SecretDir = Join-Path $DataRoot "secrets"
$SecretFile = Join-Path $SecretDir "mariadb-root.dpapi"

$BootstrapConfig = $null
$FinalConfig = $null
$SqlFile = $null

$ServiceCreated = $false
$ServiceStarted = $false

$BootstrapPassword = $null
$FinalPassword = $null
$SecretBytes = $null
$ProtectedBytes = $null
$Entropy = $null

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

function Grant-ServiceDatabasePermissions {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Account,

        [Parameter(Mandatory = $true)]
        [string]$Directory
    )

    # Permitir atravesar DataRoot.
    & "$env:SystemRoot\System32\icacls.exe" `
        $DataRoot /grant "$($Account):(X)" | Out-Null

    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo conceder acceso de recorrido a DataRoot."
    }

    # El servicio necesita modificar los archivos de su base de datos.
    & "$env:SystemRoot\System32\icacls.exe" `
        $Directory /grant "$($Account):(OI)(CI)M" /T /C | Out-Null

    if ($LASTEXITCODE -ne 0) {
        throw "No se pudieron conceder permisos sobre el directorio de MariaDB."
    }

    # Permitir ejecutar los binarios del motor.
    & "$env:SystemRoot\System32\icacls.exe" `
        $MariaDir /grant "$($Account):(OI)(CI)RX" /T /C | Out-Null

    if ($LASTEXITCODE -ne 0) {
        throw "No se pudieron conceder permisos de lectura y ejecución al motor."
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

function New-TemporaryPassword {
    $Bytes = New-Object byte[] 32
    $Rng = [Security.Cryptography.RandomNumberGenerator]::Create()

    try {
        $Rng.GetBytes($Bytes)
        return [BitConverter]::ToString($Bytes).Replace("-", "")
    }
    finally {
        $Rng.Dispose()
        [Array]::Clear($Bytes, 0, $Bytes.Length)
    }
}

function New-ProtectedFile {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path
    )

    New-Item -ItemType File -Path $Path -Force | Out-Null
    Set-ProtectedAcl -Path $Path -IsDirectory $false
}

function Wait-MariaDB {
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

    throw "MariaDB no ha iniciado en 127.0.0.1:$Port."
}

function Test-PortAvailable {
    param([int]$PortNumber)

    $Listeners = @(
        Get-NetTCPConnection `
            -LocalPort $PortNumber `
            -State Listen `
            -ErrorAction SilentlyContinue
    )

    return ($Listeners.Count -eq 0)
}

# ============================================================
# INICIALIZACION
# ============================================================

try {
    Write-Host ""
    Write-Host "============================================"
    Write-Host " INICIALIZACION DE MARIADB 11.4.14"
    Write-Host "============================================"

    # Administrador.
    $Identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $Principal = New-Object Security.Principal.WindowsPrincipal($Identity)

    if (-not $Principal.IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator
    )) {
        throw "Se necesitan permisos de administrador."
    }

    # Rutas.
    if (-not (Test-Path -LiteralPath $DatabaseRoot -PathType Container)) {
        throw "No existe la carpeta del motor: $DatabaseRoot"
    }

    foreach ($Executable in @($Installer, $Client, $Server)) {
        if (-not (Test-Path -LiteralPath $Executable -PathType Leaf)) {
            throw "No se encuentra el ejecutable requerido: $Executable"
        }
    }

    # No modificar instalaciones existentes.
    $ExistingService = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue

    if ($ExistingService) {
        throw "Ya existe el servicio $ServiceName. No se modificará."
    }

    if (Test-Path -LiteralPath $SecretFile) {
        throw "Ya existen credenciales de MariaDB. No se sobrescribirán."
    }

    if (Test-Path -LiteralPath $ConfigFile) {
        throw "Ya existe my.ini. No se sobrescribirá."
    }

    if (Test-Path -LiteralPath $DatabaseDir) {
        $ExistingFiles = @(Get-ChildItem -LiteralPath $DatabaseDir -Force)

        if ($ExistingFiles.Count -gt 0) {
            throw "El directorio de datos contiene archivos. No se inicializará."
        }
    }

    if (-not (Test-PortAvailable -PortNumber $Port)) {
        throw "El puerto $Port está ocupado. No se modificará ningún servicio."
    }

    # Contraseña.
    $FinalPassword = ConvertFrom-SecureStringLocal -Value $RootPassword

    if ($FinalPassword -notmatch '^[A-Za-z0-9_-]{32,128}$') {
        throw "La contraseña root debe tener entre 32 y 128 caracteres válidos."
    }

    # Directorios.
    New-Item -ItemType Directory -Path $DataRoot -Force | Out-Null
    New-Item -ItemType Directory -Path $DatabaseDir -Force | Out-Null
    New-Item -ItemType Directory -Path $SecretDir -Force | Out-Null

    Set-ProtectedAcl -Path $SecretDir -IsDirectory $true

    # Temporales protegidos.
    $BootstrapPassword = New-TemporaryPassword
    $UniqueId = [Guid]::NewGuid().ToString("N")
    $TempDirectory = [System.IO.Path]::GetTempPath()

    $BootstrapConfig = Join-Path $TempDirectory "maria_bootstrap_$UniqueId.cnf"
    $FinalConfig = Join-Path $TempDirectory "maria_final_$UniqueId.cnf"
    $SqlFile = Join-Path $TempDirectory "maria_password_$UniqueId.sql"

    New-ProtectedFile -Path $BootstrapConfig
    New-ProtectedFile -Path $FinalConfig
    New-ProtectedFile -Path $SqlFile

    $Utf8 = New-Object System.Text.UTF8Encoding($false)

    # Configuración definitiva en la ubicación que utiliza proteger_datos.ps1.
    $Template = @"
[mysqld]
basedir=$($MariaDir -replace '\\','/')
datadir=$($DatabaseDir -replace '\\','/')
port=$Port
bind-address=127.0.0.1
character-set-server=utf8mb4
collation-server=utf8mb4_unicode_ci
default-storage-engine=InnoDB
"@

    [System.IO.File]::WriteAllText(
        $ConfigFile,
        $Template,
        $Utf8
    )

    Write-Host "Configuración creada: $ConfigFile"

    # Inicializar motor.
    Write-Host "Inicializando los archivos de MariaDB..."

    & $Installer `
        "--datadir=$DatabaseDir" `
        "--config=$ConfigFile" `
        "--port=$Port" `
        "--service=$ServiceName" `
        "--password=$BootstrapPassword"

    if ($LASTEXITCODE -ne 0) {
        throw "mariadb-install-db devolvió el código $LASTEXITCODE."
    }

    $Service = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue

    if (-not $Service) {
        throw "No se ha registrado el servicio esperado de MariaDB."
    }

    $ServiceCreated = $true

    Set-Service -Name $ServiceName -StartupType Manual

    # Configurar cuenta virtual y permisos antes del primer arranque.
    Set-ServiceVirtualAccount `
        -Name $ServiceName `
        -Account $ServiceAccount

    Grant-ServiceDatabasePermissions `
        -Account $ServiceAccount `
        -Directory $DatabaseDir

    # Configuración temporal del cliente.
    $BootstrapOptions = @"
[client]
user=root
password=$BootstrapPassword
host=127.0.0.1
port=$Port
protocol=tcp
default-character-set=utf8mb4
"@

    [System.IO.File]::WriteAllText(
        $BootstrapConfig,
        $BootstrapOptions,
        $Utf8
    )

    $Sql = "ALTER USER 'root'@'localhost' IDENTIFIED BY '$FinalPassword';"

    [System.IO.File]::WriteAllText(
        $SqlFile,
        $Sql,
        $Utf8
    )

    # Arrancar temporalmente.
    Write-Host "Iniciando temporalmente MariaDB..."

    Start-Service -Name $ServiceName
    $ServiceStarted = $true

    Wait-MariaDB -TimeoutSeconds 90

    # Contraseña definitiva.
    Write-Host "Configurando la contraseña definitiva..."

    Get-Content -LiteralPath $SqlFile -Raw -Encoding UTF8 |
        & $Client "--defaults-extra-file=$BootstrapConfig" --batch

    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo establecer la contraseña definitiva."
    }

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
        $FinalConfig,
        $FinalOptions,
        $Utf8
    )

    & $Client "--defaults-extra-file=$FinalConfig" --batch --execute="SELECT VERSION();"

    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo verificar la contraseña definitiva."
    }

    # DPAPI LocalMachine.
    Add-Type -AssemblyName System.Security

    $SecretBytes = [System.Text.Encoding]::UTF8.GetBytes($FinalPassword)
    $Entropy = [System.Text.Encoding]::UTF8.GetBytes(
        "MiProyectoERP-MariaDB-Root-v1"
    )

    $ProtectedBytes = [System.Security.Cryptography.ProtectedData]::Protect(
        $SecretBytes,
        $Entropy,
        [System.Security.Cryptography.DataProtectionScope]::LocalMachine
    )

    [System.IO.File]::WriteAllBytes($SecretFile, $ProtectedBytes)

    Set-ProtectedAcl -Path $SecretFile -IsDirectory $false

    [Array]::Clear($SecretBytes, 0, $SecretBytes.Length)
    [Array]::Clear($ProtectedBytes, 0, $ProtectedBytes.Length)

    # Detener y dejar inicio manual.
    Stop-Service -Name $ServiceName -ErrorAction Stop
    $ServiceStarted = $false

    Set-Service -Name $ServiceName -StartupType Manual

    $Service = Get-Service -Name $ServiceName

    if ($Service.Status -ne "Stopped") {
        throw "MariaDB no ha quedado detenido."
    }

    Write-Host ""
    Write-Host "============================================"
    Write-Host " MARIADB INICIALIZADO CORRECTAMENTE"
    Write-Host "============================================" -ForegroundColor Green

    Write-Host "Servicio: $ServiceName"
    Write-Host "Cuenta: $ServiceAccount"
    Write-Host "Estado: $($Service.Status)"
    Write-Host "Inicio: Manual"
    Write-Host "Puerto: $Port"
    Write-Host "Dirección: 127.0.0.1"
    Write-Host "Configuración: $ConfigFile"
    Write-Host "Datos: $DatabaseDir"
    Write-Host "Credencial root: DPAPI LocalMachine"
}
catch {
    Write-Host ""
    Write-Host "ERROR AL INICIALIZAR MARIADB" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red

    if ($ServiceCreated -and $ServiceStarted) {
        try {
            Stop-Service -Name $ServiceName -Force -ErrorAction Stop
            $ServiceStarted = $false
        }
        catch {
            Write-Warning "No se pudo detener el servicio: $($_.Exception.Message)"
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
    foreach ($File in @($BootstrapConfig, $FinalConfig, $SqlFile)) {
        if ($File -and (Test-Path -LiteralPath $File -PathType Leaf)) {
            Remove-Item -LiteralPath $File -Force -ErrorAction SilentlyContinue
        }
    }

    if ($SecretBytes) {
        [Array]::Clear($SecretBytes, 0, $SecretBytes.Length)
    }

    if ($ProtectedBytes) {
        [Array]::Clear($ProtectedBytes, 0, $ProtectedBytes.Length)
    }

    $BootstrapPassword = $null
    $FinalPassword = $null
    $Entropy = $null
}

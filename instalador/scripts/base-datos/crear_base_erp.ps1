
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("mariadb", "mysql")]
    [string]$Motor,

    [Parameter(Mandatory = $true)]
    [ValidateNotNullOrEmpty()]
    [string]$DatabaseRoot,

    [Parameter(Mandatory = $true)]
    [ValidateRange(1024, 65535)]
    [int]$Port,

    [Parameter(Mandatory = $true)]
    [System.Security.SecureString]$RootPassword,

    [Parameter(Mandatory = $true)]
    [System.Security.SecureString]$AppPassword
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2.0

$DatabaseName = "miproyecto_erp"
$AppUser = "miproyecto_app"
$HostName = "127.0.0.1"

$ServiceName = if ($Motor -eq "mariadb") {
    "MiProyectoERP-MariaDB"
}
else {
    "MiProyectoERP-MySQL"
}

$rootPlain = $null
$appPlain = $null
$rootConfigFile = $null
$sqlFile = $null
$client = $null
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)

# ------------------------------------------------------------
# CONVERTIR SECURESTRING
# ------------------------------------------------------------

function ConvertFrom-SecureStringLocal {
    param(
        [Parameter(Mandatory = $true)]
        [System.Security.SecureString]$Value
    )

    $pointer = [IntPtr]::Zero

    try {
        $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Value)

        return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
    }
    finally {
        if ($pointer -ne [IntPtr]::Zero) {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
        }
    }
}

# ------------------------------------------------------------
# CREAR ARCHIVOS TEMPORALES CON ACL RESTRINGIDA
# ------------------------------------------------------------

function New-ProtectedTemporaryFile {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path
    )

    New-Item -ItemType File -Path $Path -ErrorAction Stop |
        Out-Null

    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()

    $systemSid = New-Object `
        -TypeName System.Security.Principal.SecurityIdentifier `
        -ArgumentList ([Security.Principal.WellKnownSidType]::LocalSystemSid, $null)

    $administratorsSid = New-Object `
        -TypeName System.Security.Principal.SecurityIdentifier `
        -ArgumentList ([Security.Principal.WellKnownSidType]::BuiltinAdministratorsSid, $null)

    $acl = New-Object System.Security.AccessControl.FileSecurity

    $acl.SetAccessRuleProtection($true, $false)

    $rights = [System.Security.AccessControl.FileSystemRights]::FullControl
    $inheritance = [System.Security.AccessControl.InheritanceFlags]::None
    $propagation = [System.Security.AccessControl.PropagationFlags]::None
    $allow = [System.Security.AccessControl.AccessControlType]::Allow

    foreach ($sid in @($identity.User, $systemSid, $administratorsSid)) {

        $rule = New-Object `
            -TypeName System.Security.AccessControl.FileSystemAccessRule `
            -ArgumentList ($sid, $rights, $inheritance, $propagation, $allow)

        $acl.AddAccessRule($rule)
    }

    Set-Acl -LiteralPath $Path -AclObject $acl -ErrorAction Stop

    $aclVerificada = Get-Acl -LiteralPath $Path

    if (-not $aclVerificada.AreAccessRulesProtected) {
        throw "No se pudo proteger la ACL del archivo temporal: $Path"
    }
}

# ------------------------------------------------------------
# COMPROBAR SERVICIO Y PROCESO QUE ESCUCHA EN EL PUERTO
# ------------------------------------------------------------

function Test-DatabaseService {
    param(
        [Parameter(Mandatory = $true)]
        [string]$NombreServicio,

        [Parameter(Mandatory = $true)]
        [string]$EjecutableEsperado,

        [Parameter(Mandatory = $true)]
        [int]$Puerto
    )

    $servicio = Get-CimInstance `
        -ClassName Win32_Service `
        -Filter "Name='$NombreServicio'" `
        -ErrorAction Stop

    if (-not $servicio) {
        throw "No existe el servicio esperado: $NombreServicio"
    }

    if ($servicio.State -ne "Running") {
        throw "El servicio $NombreServicio no está iniciado."
    }

    if ($servicio.ProcessId -le 0) {
        throw "El servicio $NombreServicio no tiene un proceso válido."
    }

    # Obtener la ruta del ejecutable registrado en el servicio.
    $rutaServicio = $null

    if ($servicio.PathName -match '^\s*"([^"]+)"') {
        $rutaServicio = $Matches[1]
    }
    elseif ($servicio.PathName -match '^\s*(\S+)') {
        $rutaServicio = $Matches[1]
    }

    if ([string]::IsNullOrWhiteSpace($rutaServicio)) {
        throw "No se pudo determinar el ejecutable del servicio $NombreServicio."
    }

    $rutaServicio = [System.IO.Path]::GetFullPath($rutaServicio)
    $rutaEsperada = [System.IO.Path]::GetFullPath($EjecutableEsperado)

    if (-not [string]::Equals(
        $rutaServicio,
        $rutaEsperada,
        [StringComparison]::OrdinalIgnoreCase
    )) {
        throw "El servicio $NombreServicio utiliza un ejecutable inesperado: $rutaServicio"
    }

    # Comprobar que el PID del servicio es el propietario del puerto.
    $listeners = @(
        Get-NetTCPConnection `
            -LocalAddress $HostName `
            -LocalPort $Puerto `
            -State Listen `
            -ErrorAction SilentlyContinue
    )

    if ($listeners.Count -eq 0) {
        throw "No hay ningún motor escuchando en ${HostName}:$Puerto."
    }

    $pidServicio = [int]$servicio.ProcessId

    $listenerCorrecto = @(
        $listeners |
        Where-Object {
            [int]$_.OwningProcess -eq $pidServicio
        }
    )

    if ($listenerCorrecto.Count -eq 0) {
        throw "El puerto $Puerto no pertenece al servicio $NombreServicio. No se conectará a otro motor."
    }

    # Verificar también el ejecutable del proceso.
    $proceso = Get-CimInstance `
        -ClassName Win32_Process `
        -Filter "ProcessId=$pidServicio" `
        -ErrorAction Stop

    if (-not $proceso -or -not $proceso.ExecutablePath) {
        throw "No se pudo verificar el proceso del servicio $NombreServicio."
    }

    $rutaProceso = [System.IO.Path]::GetFullPath($proceso.ExecutablePath)

    if (-not [string]::Equals(
        $rutaProceso,
        $rutaEsperada,
        [StringComparison]::OrdinalIgnoreCase
    )) {
        throw "El proceso que escucha en el puerto no corresponde al ejecutable esperado."
    }

    return $true
}

# ------------------------------------------------------------
# EJECUTAR CONSULTA SQL
# ------------------------------------------------------------

function Invoke-DatabaseQuery {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Consulta
    )

    $salida = & $script:client `
        "--defaults-extra-file=$script:rootConfigFile" `
        "--batch" `
        "--skip-column-names" `
        "--protocol=TCP" `
        "--host=$script:HostName" `
        "--port=$script:Port" `
        "--user=root" `
        "--execute=$Consulta" 2>&1

    $codigo = $LASTEXITCODE

    if ($codigo -ne 0) {
        throw "Error SQL (código $codigo): $($salida -join ' ')"
    }

    return $salida
}

# ------------------------------------------------------------
# INICIO
# ------------------------------------------------------------

try {
    Write-Host "============================================"
    Write-Host " CONFIGURACION DE LA BASE DE DATOS DEL ERP"
    Write-Host "============================================"

    # --------------------------------------------------------
    # COMPROBAR PRIVILEGIOS
    # --------------------------------------------------------

    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()

    $principal = New-Object `
        -TypeName Security.Principal.WindowsPrincipal `
        -ArgumentList $identity

    if (-not $principal.IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator
    )) {
        throw "Se necesitan permisos de administrador."
    }

    # --------------------------------------------------------
    # RESOLVER RUTAS DEL MOTOR
    # --------------------------------------------------------

    $DatabaseRoot = [System.IO.Path]::GetFullPath($DatabaseRoot)

    if (-not (Test-Path -LiteralPath $DatabaseRoot -PathType Container)) {
        throw "No existe la carpeta de instalación: $DatabaseRoot"
    }

    if ($Motor -eq "mariadb") {

        $motorRoot = Join-Path $DatabaseRoot "mariadb\mariadb-11.4.14-winx64"
    }
    else {

        $motorRoot = Join-Path $DatabaseRoot "mysql\mysql-8.4.13.1-winx64"
    }

    $client = Join-Path $motorRoot "bin\mysql.exe"

    if ($Motor -eq "mariadb") {
        $client = Join-Path $motorRoot "bin\mariadb.exe"
    }

    $servidor = Join-Path $motorRoot "bin\mysqld.exe"

    if (-not (Test-Path -LiteralPath $client -PathType Leaf)) {
        throw "No se encuentra el cliente del motor: $client"
    }

    if (-not (Test-Path -LiteralPath $servidor -PathType Leaf)) {
        throw "No se encuentra el ejecutable del servidor: $servidor"
    }

    # --------------------------------------------------------
    # COMPROBAR SERVICIO, PROCESO Y PUERTO
    # --------------------------------------------------------

    Write-Host ""
    Write-Host "Verificando servicio y puerto..." -ForegroundColor Cyan

    Test-DatabaseService `
        -NombreServicio $ServiceName `
        -EjecutableEsperado $servidor `
        -Puerto $Port |
        Out-Null

    Write-Host "Servicio verificado: $ServiceName" -ForegroundColor Green
    Write-Host "Puerto verificado: ${HostName}:$Port" -ForegroundColor Green

    # --------------------------------------------------------
    # RECUPERAR Y VALIDAR CONTRASEÑAS
    # --------------------------------------------------------

    $rootPlain = ConvertFrom-SecureStringLocal -Value $RootPassword
    $appPlain = ConvertFrom-SecureStringLocal -Value $AppPassword

    $passwordPattern = '^[A-Za-z0-9_-]{32,128}$'

    if ($rootPlain -notmatch $passwordPattern) {
        throw "La contraseña de administrador no cumple el formato esperado."
    }

    if ($appPlain -notmatch $passwordPattern) {
        throw "La contraseña de aplicación no cumple el formato esperado."
    }

    if ($rootPlain -ceq $appPlain) {
        throw "Las contraseñas de administrador y aplicación deben ser diferentes."
    }

    # --------------------------------------------------------
    # CREAR ARCHIVOS TEMPORALES PROTEGIDOS
    # --------------------------------------------------------

    $tempDirectory = [System.IO.Path]::GetTempPath()
    $uniqueId = [Guid]::NewGuid().ToString("N")

    $rootConfigFile = Join-Path `
        $tempDirectory `
        "miproyecto-root-$uniqueId.cnf"

    $sqlFile = Join-Path `
        $tempDirectory `
        "miproyecto-sql-$uniqueId.sql"

    New-ProtectedTemporaryFile -Path $rootConfigFile
    New-ProtectedTemporaryFile -Path $sqlFile

    # --------------------------------------------------------
    # CONFIGURACION TEMPORAL DE ROOT
    # --------------------------------------------------------

    $rootConfig = @"
[client]
user=root
password=$rootPlain
host=$HostName
port=$Port
protocol=tcp
default-character-set=utf8mb4
"@

    [System.IO.File]::WriteAllText(
        $rootConfigFile,
        $rootConfig,
        $utf8NoBom
    )

    $rootConfig = $null

    # --------------------------------------------------------
    # COMPROBAR QUE NO EXISTEN OBJETOS PREVIOS
    # --------------------------------------------------------

    Write-Host ""
    Write-Host "Comprobando si ya existe la base de datos o el usuario..."

    $checkQuery = @"
SELECT CONCAT(
    (SELECT COUNT(*) FROM information_schema.schemata
     WHERE schema_name = '$DatabaseName'),
    '|',
    (SELECT COUNT(*) FROM mysql.user
     WHERE User = '$AppUser' AND Host = '$HostName')
);
"@

    $checkOutput = Invoke-DatabaseQuery -Consulta $checkQuery

    $checkResult = ([string]($checkOutput | Select-Object -Last 1)).Trim()

    if ($checkResult -notmatch '^(\d+)\|(\d+)$') {
        throw "El motor devolvió un resultado inesperado al comprobar la base de datos."
    }

    $databaseExists = [int]$Matches[1]
    $userExists = [int]$Matches[2]

    if ($databaseExists -gt 0 -or $userExists -gt 0) {
        throw "Ya existe la base de datos $DatabaseName o el usuario $AppUser. No se modificará ninguno."
    }

    # --------------------------------------------------------
    # GENERAR SQL DE CREACION
    # --------------------------------------------------------

    $sql = @"
CREATE DATABASE $DatabaseName
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

CREATE USER '$AppUser'@'$HostName'
    IDENTIFIED BY '$appPlain';

GRANT ALL PRIVILEGES ON $DatabaseName.*
    TO '$AppUser'@'$HostName';

FLUSH PRIVILEGES;
"@

    [System.IO.File]::WriteAllText(
        $sqlFile,
        $sql,
        $utf8NoBom
    )

    # Liberar contraseñas en texto claro de las variables.
    $sql = $null
    $rootPlain = $null
    $appPlain = $null

    # --------------------------------------------------------
    # EJECUTAR CREACION
    # --------------------------------------------------------

    Write-Host ""
    Write-Host "Creando base de datos y usuario de aplicación..."

    $sqlContenido = Get-Content `
        -LiteralPath $sqlFile `
        -Raw `
        -Encoding UTF8

    $salidaCreacion = $sqlContenido |
        & $client `
            "--defaults-extra-file=$rootConfigFile" `
            "--batch" `
            "--protocol=TCP" `
            "--host=$HostName" `
            "--port=$Port" `
            "--user=root" 2>&1

    $exitCode = $LASTEXITCODE

    $sqlContenido = $null

    if ($exitCode -ne 0) {
        throw "El motor devolvió el código $exitCode al crear la base de datos o el usuario. Comprueba el estado antes de volver a intentarlo. No se eliminarán objetos automáticamente."
    }

    # --------------------------------------------------------
    # VERIFICAR RESULTADO
    # --------------------------------------------------------

    Write-Host "Verificando base de datos, usuario y puerto..."

    $verifyQuery = @"
SELECT CONCAT(
    (SELECT COUNT(*) FROM information_schema.schemata
     WHERE schema_name = '$DatabaseName'),
    '|',
    (SELECT COUNT(*) FROM mysql.user
     WHERE User = '$AppUser' AND Host = '$HostName'),
    '|',
    @@port
);
"@

    $verifyOutput = Invoke-DatabaseQuery -Consulta $verifyQuery

    $verifyResult = ([string]($verifyOutput | Select-Object -Last 1)).Trim()

    if ($verifyResult -notmatch '^(\d+)\|(\d+)\|(\d+)$') {
        throw "El motor devolvió un resultado inesperado durante la verificación."
    }

    $databaseVerified = [int]$Matches[1]
    $userVerified = [int]$Matches[2]
    $portVerified = [int]$Matches[3]

    if ($databaseVerified -ne 1) {
        throw "La base de datos no aparece correctamente creada."
    }

    if ($userVerified -ne 1) {
        throw "El usuario de aplicación no aparece correctamente creado."
    }

    if ($portVerified -ne $Port) {
        throw "El motor informa de un puerto diferente al esperado."
    }

    # --------------------------------------------------------
    # COMPROBAR PRIVILEGIOS DEL USUARIO
    # --------------------------------------------------------

    $grantQuery = "SHOW GRANTS FOR '$AppUser'@'$HostName';"

    $grantOutput = Invoke-DatabaseQuery -Consulta $grantQuery

    $grantText = $grantOutput -join "`n"

    if (
        $grantText -notmatch [regex]::Escape("$DatabaseName") -or
        $grantText -notmatch '(?i)GRANT'
    ) {
        throw "No se pudieron verificar los permisos del usuario sobre la base de datos."
    }

    # --------------------------------------------------------
    # RESUMEN
    # --------------------------------------------------------

    Write-Host ""
    Write-Host "============================================"
    Write-Host " BASE DE DATOS CREADA Y VERIFICADA"
    Write-Host "============================================" -ForegroundColor Green

    Write-Host "Motor: $Motor"
    Write-Host "Servicio: $ServiceName"
    Write-Host "Base de datos: $DatabaseName"
    Write-Host "Usuario: $AppUser"
    Write-Host "Servidor: $HostName"
    Write-Host "Puerto: $Port"
    Write-Host "Permisos: base de datos del ERP."
}
catch {
    Write-Host ""
    Write-Host "ERROR AL CONFIGURAR LA BASE DE DATOS:" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red

    throw
}
finally {

    $rootPlain = $null
    $appPlain = $null
    $rootConfig = $null
    $sql = $null
    $sqlContenido = $null

    if (
        $rootConfigFile -and
        (Test-Path -LiteralPath $rootConfigFile)
    ) {
        Remove-Item `
            -LiteralPath $rootConfigFile `
            -Force `
            -ErrorAction SilentlyContinue
    }

    if (
        $sqlFile -and
        (Test-Path -LiteralPath $sqlFile)
    ) {
        Remove-Item `
            -LiteralPath $sqlFile `
            -Force `
            -ErrorAction SilentlyContinue
    }
}

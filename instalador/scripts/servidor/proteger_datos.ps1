
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$InstallRoot,

    [Parameter(Mandatory = $true)]
    [string]$DataRoot,

    [Parameter(Mandatory = $true)]
    [ValidateSet("mariadb", "mysql")]
    [string]$Motor
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2.0

$sidSystem = "S-1-5-18"
$sidAdministrators = "S-1-5-32-544"
$sidUsers = "S-1-5-32-545"

function Invoke-Icacls {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$Arguments
    )

    $result = & "$env:SystemRoot\System32\icacls.exe" @Arguments 2>&1
    $exitCode = $LASTEXITCODE

    if ($exitCode -ne 0) {
        throw "Error de icacls (codigo $exitCode): $($result -join ' ')"
    }

    return $result
}

function Get-RuleSid {
    param(
        [Parameter(Mandatory = $true)]
        $Rule
    )

    try {
        return $Rule.IdentityReference.Translate(
            [System.Security.Principal.SecurityIdentifier]
        ).Value
    }
    catch {
        return $Rule.IdentityReference.Value
    }
}

function Test-AllowRule {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path,

        [Parameter(Mandatory = $true)]
        [string]$Sid,

        [Parameter(Mandatory = $true)]
        [System.Security.AccessControl.FileSystemRights]$Rights
    )

    $acl = Get-Acl -LiteralPath $Path

    foreach ($rule in $acl.Access) {
        if (
            (Get-RuleSid -Rule $rule) -eq $Sid -and
            $rule.AccessControlType -eq
                [System.Security.AccessControl.AccessControlType]::Allow -and
            (($rule.FileSystemRights -band $Rights) -eq $Rights)
        ) {
            return $true
        }
    }

    return $false
}

function Test-Administrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)

    return $principal.IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator
    )
}

try {
    # --------------------------------------------------------
    # 1. VALIDAR PERMISOS DE EJECUCION
    # --------------------------------------------------------

    if (-not (Test-Administrator)) {
        throw "Este script debe ejecutarse como administrador."
    }

    # --------------------------------------------------------
    # 2. VALIDAR RUTAS
    # --------------------------------------------------------

    if ([string]::IsNullOrWhiteSpace($InstallRoot)) {
        throw "InstallRoot no es una ruta valida."
    }

    if ([string]::IsNullOrWhiteSpace($DataRoot)) {
        throw "DataRoot no es una ruta valida."
    }

    $InstallRoot = [System.IO.Path]::GetFullPath($InstallRoot).TrimEnd('\')
    $DataRoot = [System.IO.Path]::GetFullPath($DataRoot).TrimEnd('\')

    if ($DataRoot -eq [System.IO.Path]::GetPathRoot($DataRoot).TrimEnd('\')) {
        throw "No se permite proteger la raiz de una unidad."
    }

    if ($InstallRoot -eq [System.IO.Path]::GetPathRoot($InstallRoot).TrimEnd('\')) {
        throw "InstallRoot no puede ser la raiz de una unidad."
    }

    if (-not (Test-Path -LiteralPath $InstallRoot -PathType Container)) {
        throw "No existe la carpeta de instalacion: $InstallRoot"
    }

    if (-not (Test-Path -LiteralPath $DataRoot -PathType Container)) {
        throw "No existe la carpeta de datos: $DataRoot"
    }

    $ConfigFile = Join-Path $DataRoot "erp.json"
    $DatabaseDirectory = Join-Path $DataRoot "database"
    $DatabaseConfig = Join-Path $DatabaseDirectory "my.ini"

    if (-not (Test-Path -LiteralPath $ConfigFile -PathType Leaf)) {
        throw "No existe erp.json. No se modificaran los permisos."
    }

    if (-not (Test-Path -LiteralPath $DatabaseDirectory -PathType Container)) {
        throw "No existe la carpeta database."
    }

    if (-not (Test-Path -LiteralPath $DatabaseConfig -PathType Leaf)) {
        throw "No existe database\my.ini."
    }

    # --------------------------------------------------------
    # 3. IDENTIFICAR EL MOTOR Y SU SERVICIO
    # --------------------------------------------------------

    switch ($Motor) {
        "mariadb" {
            $DatabaseService = "MiProyectoERP-MariaDB"
            $ExpectedExecutable = "mariadb\mariadb-11.4.14-winx64\bin\mysqld.exe"
        }

        "mysql" {
            $DatabaseService = "MiProyectoERP-MySQL"
            $ExpectedExecutable = "mysql\mysql-8.4.13.1-winx64\bin\mysqld.exe"
        }

        default {
            throw "Motor de base de datos no valido."
        }
    }

    $service = Get-CimInstance Win32_Service -Filter "Name='$DatabaseService'"

    if ($null -eq $service) {
        throw "No existe el servicio $DatabaseService."
    }

    $ExpectedAccount = "NT SERVICE\$DatabaseService"

    if ($service.StartName -ne $ExpectedAccount) {
        throw "La cuenta del servicio no coincide. Esperada: $ExpectedAccount. Actual: $($service.StartName)"
    }

    # --------------------------------------------------------
    # 4. VALIDAR EJECUTABLE DEL SERVICIO
    # --------------------------------------------------------

    $ExpectedExecutablePath = [System.IO.Path]::GetFullPath(
        (Join-Path $InstallRoot $ExpectedExecutable)
    )

    if (-not (Test-Path -LiteralPath $ExpectedExecutablePath -PathType Leaf)) {
        throw "No existe el ejecutable esperado: $ExpectedExecutablePath"
    }

    $ExecutableMatch = [regex]::Match(
        $service.PathName,
        '^\s*"(?<path>[^"]+\.exe)"|^\s*(?<path>.+?\.exe)(?:\s|$)',
        [System.Text.RegularExpressions.RegexOptions]::IgnoreCase
    )

    if (-not $ExecutableMatch.Success) {
        throw "No se pudo identificar el ejecutable del servicio."
    }

    $ActualExecutablePath = [System.IO.Path]::GetFullPath(
        $ExecutableMatch.Groups["path"].Value
    )

    if (-not [string]::Equals(
        $ActualExecutablePath,
        $ExpectedExecutablePath,
        [System.StringComparison]::OrdinalIgnoreCase
    )) {
        throw "El ejecutable del servicio no coincide. Esperado: $ExpectedExecutablePath. Actual: $ActualExecutablePath"
    }

    # --------------------------------------------------------
    # 5. RESOLVER SID DE LA CUENTA DEL MOTOR
    # --------------------------------------------------------

    $serviceAccount = New-Object System.Security.Principal.NTAccount(
        $ExpectedAccount
    )

    $serviceSid = $serviceAccount.Translate(
        [System.Security.Principal.SecurityIdentifier]
    ).Value

    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $installerSid = $identity.User.Value

    Write-Host ""
    Write-Host "PROTECCION DE DATOS DE MIPROYECTO ERP" -ForegroundColor Cyan
    Write-Host "Motor: $Motor"
    Write-Host "Servicio: $DatabaseService"
    Write-Host "Cuenta: $ExpectedAccount"
    Write-Host "SID: $serviceSid"
    Write-Host "Carpeta: $DataRoot"

    # --------------------------------------------------------
    # 6. RETIRAR PERMISOS EXPLICITOS DE USUARIOS
    # --------------------------------------------------------

    Write-Host ""
    Write-Host "Retirando permisos explicitos de Usuarios..." -ForegroundColor Yellow

    Invoke-Icacls -Arguments @(
        $DataRoot,
        "/remove:g",
        "*$sidUsers",
        "/T",
        "/C"
    ) | Out-Null

    # --------------------------------------------------------
    # 7. PROTEGER LA CARPETA PRINCIPAL
    # --------------------------------------------------------

    Write-Host "Configurando permisos de la carpeta principal..."

    Invoke-Icacls -Arguments @(
        $DataRoot,
        "/inheritance:r"
    ) | Out-Null

    $rootGrants = @(
        ('*{0}:(OI)(CI)F' -f $sidSystem),
        ('*{0}:(OI)(CI)F' -f $sidAdministrators),
        ('*{0}:(OI)(CI)F' -f $installerSid),
        ('*{0}:(X)' -f $sidUsers),
        ('*{0}:(X)' -f $serviceSid)
    )

    $grantArguments = @($DataRoot, "/grant:r") + $rootGrants

    Invoke-Icacls -Arguments $grantArguments | Out-Null

    # --------------------------------------------------------
    # 8. CONCEDER CONTROL TOTAL AL MOTOR EN DATABASE
    # --------------------------------------------------------

    Write-Host "Configurando permisos de database..."

    Invoke-Icacls -Arguments @(
        $DatabaseDirectory,
        "/grant:r",
        ('*{0}:(OI)(CI)F' -f $serviceSid)
    ) | Out-Null

    # --------------------------------------------------------
    # 9. PERMITIR LECTURA DE ERP.JSON A USUARIOS
    # --------------------------------------------------------

    Write-Host "Configurando lectura de erp.json..."

    Invoke-Icacls -Arguments @(
        $ConfigFile,
        "/grant:r",
        ('*{0}:(R)' -f $sidUsers)
    ) | Out-Null

    # --------------------------------------------------------
    # 10. VERIFICAR PERMISOS DE LA RAIZ
    # --------------------------------------------------------

    Write-Host "Verificando permisos..."

    $rootAcl = Get-Acl -LiteralPath $DataRoot

    $rootUserRules = @(
        $rootAcl.Access | Where-Object {
            (Get-RuleSid -Rule $_) -eq $sidUsers -and
            $_.AccessControlType -eq
                [System.Security.AccessControl.AccessControlType]::Allow
        }
    )

    if ($rootUserRules.Count -ne 1) {
        throw "No se ha podido verificar el permiso de Usuarios en la raiz."
    }

    $rootRights = $rootUserRules[0].FileSystemRights

    if (
        ($rootRights -band [System.Security.AccessControl.FileSystemRights]::ExecuteFile) -eq 0 -or
        ($rootRights -band [System.Security.AccessControl.FileSystemRights]::ListDirectory) -ne 0 -or
        ($rootRights -band [System.Security.AccessControl.FileSystemRights]::WriteData) -ne 0
    ) {
        throw "Los permisos de Usuarios en la raiz no son los esperados."
    }

    # --------------------------------------------------------
    # 11. VERIFICAR LECTURA DE ERP.JSON
    # --------------------------------------------------------

    if (-not (Test-AllowRule `
        -Path $ConfigFile `
        -Sid $sidUsers `
        -Rights ([System.Security.AccessControl.FileSystemRights]::ReadData))) {
        throw "Usuarios no tiene permiso de lectura sobre erp.json."
    }

    if (Test-AllowRule `
        -Path $ConfigFile `
        -Sid $sidUsers `
        -Rights ([System.Security.AccessControl.FileSystemRights]::WriteData)) {
        throw "Usuarios tiene permisos de escritura no permitidos sobre erp.json."
    }

    # --------------------------------------------------------
    # 12. VERIFICAR PERMISOS DEL MOTOR
    # --------------------------------------------------------

    if (-not (Test-AllowRule `
        -Path $DatabaseDirectory `
        -Sid $serviceSid `
        -Rights ([System.Security.AccessControl.FileSystemRights]::FullControl))) {
        throw "$DatabaseService no tiene control total sobre database."
    }

    if (-not (Test-AllowRule `
        -Path $DatabaseConfig `
        -Sid $serviceSid `
        -Rights ([System.Security.AccessControl.FileSystemRights]::FullControl))) {
        throw "$DatabaseService no tiene control total sobre database\my.ini."
    }

    if (-not (Test-AllowRule `
        -Path $DataRoot `
        -Sid $serviceSid `
        -Rights ([System.Security.AccessControl.FileSystemRights]::ExecuteFile))) {
        throw "$DatabaseService no puede atravesar la carpeta principal."
    }

    # --------------------------------------------------------
    # 13. RESULTADO
    # --------------------------------------------------------

    Write-Host ""
    Write-Host "PROTECCION CONFIGURADA CORRECTAMENTE" -ForegroundColor Green
    Write-Host ""
    Write-Host "SYSTEM: control total"
    Write-Host "Administradores: control total"
    Write-Host "Instalador: control total"
    Write-Host "Usuarios: atravesar raiz y leer erp.json"
    Write-Host "${DatabaseService}: atravesar raiz y control total sobre database"
    Write-Host ""
    Write-Host "Carpeta protegida: $DataRoot"
}
catch {
    Write-Host ""
    Write-Host "ERROR AL PROTEGER LOS DATOS:" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    throw
}

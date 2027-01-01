#requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$InstallRoot,
    [Parameter(Mandatory=$true)][string]$DataRoot,
    [Parameter(Mandatory=$true)][ValidateSet("mariadb","mysql")][string]$Motor,
    [Parameter(Mandatory=$true)][ValidateSet("monopuesto","servidor")][string]$Modo,
    [switch]$ValidateOnly
)
Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

function Get-ServiceExe([string]$PathName) {
    $m = [regex]::Match($PathName,'^\s*"(?<p>[^"]+\.exe)"|^\s*(?<p>.+?\.exe)(?:\s|$)','IgnoreCase')
    if (-not $m.Success) { throw "No se puede identificar el ejecutable de un servicio existente." }
    [IO.Path]::GetFullPath($m.Groups["p"].Value)
}
try {
    $id=[Security.Principal.WindowsIdentity]::GetCurrent()
    $principal=New-Object Security.Principal.WindowsPrincipal($id)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw "Se necesitan permisos de administrador." }
    $InstallRoot=[IO.Path]::GetFullPath($InstallRoot)
    $DataRoot=[IO.Path]::GetFullPath($DataRoot)
    $expectedInstall=[IO.Path]::GetFullPath((Join-Path $env:ProgramFiles "MiProyectoERP"))
    $expectedData=[IO.Path]::GetFullPath((Join-Path $env:ProgramData "MiProyectoERP"))
    if (-not [string]::Equals($InstallRoot,$expectedInstall,[StringComparison]::OrdinalIgnoreCase)) { throw "InstallRoot no coincide con la instalación oficial." }
    if (-not [string]::Equals($DataRoot,$expectedData,[StringComparison]::OrdinalIgnoreCase)) { throw "DataRoot no coincide con la ubicación protegida." }

    $envFile=Join-Path $DataRoot ".env"
    $erpFile=Join-Path $DataRoot "erp.json"
    if (-not (Test-Path -LiteralPath $envFile -PathType Leaf) -or -not (Test-Path -LiteralPath $erpFile -PathType Leaf)) {
        throw "No existe una instalación completa que se pueda reinstalar conservando los datos."
    }
    $envEngine=(Get-Content -LiteralPath $envFile | Where-Object { $_ -match '^\s*DB_ENGINE\s*=' } | Select-Object -Last 1) -replace '^\s*DB_ENGINE\s*=\s*',''
    $config=Get-Content -LiteralPath $erpFile -Raw | ConvertFrom-Json -ErrorAction Stop
    if ($envEngine.Trim().Trim('"').Trim("'") -ne $Motor -or $config.motor -ne $Motor) { throw "El motor seleccionado no coincide con la instalación existente." }
    if ($config.modo -ne $Modo) { throw "La modalidad seleccionada no coincide con la instalación existente." }
    if ($config.servicio_base_datos -ne $(if($Motor -eq "mariadb"){"MiProyectoERP-MariaDB"}else{"MiProyectoERP-MySQL"})) { throw "El servicio de base de datos guardado no coincide con el motor." }

    $dbService=if($Motor -eq "mariadb"){"MiProyectoERP-MariaDB"}else{"MiProyectoERP-MySQL"}
    $db=Get-CimInstance Win32_Service -Filter "Name='$dbService'" -ErrorAction Stop
    if ($null -ne $db) {
        $expectedDb=if($Motor -eq "mariadb"){Join-Path $InstallRoot "mariadb\mariadb-11.4.14-winx64\bin\mysqld.exe"}else{Join-Path $InstallRoot "mysql\mysql-8.4.13.1-winx64\bin\mysqld.exe"}
        $actualDb=Get-ServiceExe ([string]$db.PathName)
        if (-not [string]::Equals($actualDb,[IO.Path]::GetFullPath($expectedDb),[StringComparison]::OrdinalIgnoreCase)) { throw "El servicio de base de datos apunta a otro motor o instalación. No se modificará." }
    }
    foreach($other in @("MiProyectoERP-MariaDB","MiProyectoERP-MySQL")) {
        if($other -ne $dbService -and (Get-CimInstance Win32_Service -Filter "Name='$other'" -ErrorAction Stop)) {
            throw "Existe también el servicio $other. Se cancela para no tocar otra instalación."
        }
    }

    $app=Get-CimInstance Win32_Service -Filter "Name='MiProyectoERP'" -ErrorAction Stop
    if($null -ne $app) {
        $expectedApp=[IO.Path]::GetFullPath((Join-Path $InstallRoot "servicio\MiProyectoERPService.exe"))
        $actualApp=Get-ServiceExe ([string]$app.PathName)
        if(-not [string]::Equals($actualApp,$expectedApp,[StringComparison]::OrdinalIgnoreCase)) { throw "El servicio MiProyectoERP apunta a otra instalación." }
    }
    if($ValidateOnly) {
        Write-Host "Instalación existente compatible. Se conservarán los datos." -ForegroundColor Green
        exit 0
    }
    if($null -ne $app -and $app.State -ne "Stopped") {
        Stop-Service -Name "MiProyectoERP" -Force -ErrorAction Stop
        (Get-Service "MiProyectoERP").WaitForStatus([ServiceProcess.ServiceControllerStatus]::Stopped,[TimeSpan]::FromSeconds(45))
    }
    Write-Host "Servicio web detenido de forma segura. El motor de base de datos y sus datos no se han detenido ni modificado." -ForegroundColor Green
}
catch {
    Write-Host "No se puede preparar la reinstalación: $($_.Exception.Message)" -ForegroundColor Red
    throw
}

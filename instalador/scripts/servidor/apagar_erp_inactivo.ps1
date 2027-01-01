#requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$InstallRoot,
    [Parameter(Mandatory=$true)][string]$DataRoot
)
Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"
try {
    $InstallRoot = [IO.Path]::GetFullPath($InstallRoot)
    $DataRoot = [IO.Path]::GetFullPath($DataRoot)
    $expectedInstall = [IO.Path]::GetFullPath((Join-Path $env:ProgramFiles "MiProyectoERP"))
    $expectedData = [IO.Path]::GetFullPath((Join-Path $env:ProgramData "MiProyectoERP"))
    if (-not [string]::Equals($InstallRoot,$expectedInstall,[StringComparison]::OrdinalIgnoreCase) -or
        -not [string]::Equals($DataRoot,$expectedData,[StringComparison]::OrdinalIgnoreCase)) { throw "Rutas de instalación no autorizadas." }

    $now = Get-Date
    if ($now.Hour -lt 22) { exit 0 }
    $configPath = Join-Path $DataRoot "erp.json"
    $statePath = Join-Path $DataRoot "runtime\erp_activity.json"
    if (-not (Test-Path -LiteralPath $configPath -PathType Leaf) -or -not (Test-Path -LiteralPath $statePath -PathType Leaf)) { exit 0 }
    $config = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json -ErrorAction Stop
    $state = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json -ErrorAction Stop
    if ([int]$state.active_requests -gt 0) { exit 0 }
    $last = [DateTimeOffset]::Parse([string]$state.last_activity_utc).ToLocalTime()
    if (($now - $last.LocalDateTime).TotalMinutes -lt 5) { exit 0 }

    $service = Get-Service -Name "MiProyectoERP" -ErrorAction SilentlyContinue
    if ($null -eq $service -or $service.Status -ne "Running") { exit 0 }
    $connections = @(Get-NetTCPConnection -State Established -LocalPort ([int]$config.puerto_aplicacion) -ErrorAction SilentlyContinue)
    if ($connections.Count -gt 0) { exit 0 }

    # Segunda lectura justo antes de parar: una petición nueva reinicia el contador.
    Start-Sleep -Seconds 3
    $state = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json -ErrorAction Stop
    if ([int]$state.active_requests -gt 0) { exit 0 }
    $last = [DateTimeOffset]::Parse([string]$state.last_activity_utc).ToLocalTime()
    if (((Get-Date) - $last.LocalDateTime).TotalMinutes -lt 5) { exit 0 }
    $connections = @(Get-NetTCPConnection -State Established -LocalPort ([int]$config.puerto_aplicacion) -ErrorAction SilentlyContinue)
    if ($connections.Count -gt 0) { exit 0 }

    Stop-Service -Name "MiProyectoERP" -ErrorAction Stop
    (Get-Service "MiProyectoERP").WaitForStatus([ServiceProcess.ServiceControllerStatus]::Stopped,[TimeSpan]::FromSeconds(60))
    $logDir = Join-Path $DataRoot "logs"
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
    Add-Content -LiteralPath (Join-Path $logDir "apagado_inteligente.log") -Value ("{0} ERP detenido por inactividad; base de datos conservada." -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss")) -Encoding UTF8
}
catch {
    Write-Error "No se pudo completar la comprobación de apagado inteligente: $($_.Exception.Message)"
    exit 1
}

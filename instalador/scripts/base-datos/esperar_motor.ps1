
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("mariadb", "mysql")]
    [string]$Motor,

    [Parameter(Mandatory = $true)]
    [ValidateSet("MiProyectoERP-MariaDB", "MiProyectoERP-MySQL")]
    [string]$ServiceName,

    [Parameter(Mandatory = $true)]
    [ValidateRange(1024, 65535)]
    [int]$Port,

    [ValidateRange(5, 600)]
    [int]$TimeoutSeconds = 60
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2.0

function Get-ExpectedExecutable {
    param(
        [string]$SelectedMotor,
        [string]$Root
    )

    switch ($SelectedMotor) {
        "mariadb" {
            return [System.IO.Path]::GetFullPath(
                (Join-Path $Root "mariadb\mariadb-11.4.14-winx64\bin\mysqld.exe")
            )
        }

        "mysql" {
            return [System.IO.Path]::GetFullPath(
                (Join-Path $Root "mysql\mysql-8.4.13.1-winx64\bin\mysqld.exe")
            )
        }

        default {
            throw "Motor de base de datos no valido."
        }
    }
}

function Get-ServiceProcess {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Name,

        [Parameter(Mandatory = $true)]
        [string]$ExpectedExecutable
    )

    $serviceInfo = Get-CimInstance `
        -ClassName Win32_Service `
        -Filter "Name='$Name'" `
        -ErrorAction Stop

    if ($null -eq $serviceInfo) {
        throw "No existe el servicio $Name."
    }

    if ($serviceInfo.State -ne "Running") {
        throw "El servicio $Name no está en ejecución."
    }

    $binaryPath = [string]$serviceInfo.PathName

    if ([string]::IsNullOrWhiteSpace($binaryPath)) {
        throw "El servicio $Name no tiene ejecutable configurado."
    }

    $match = [regex]::Match(
        $binaryPath,
        '^\s*"(?<path>[^"]+\.exe)"|^\s*(?<path>.+?\.exe)(?:\s|$)',
        [System.Text.RegularExpressions.RegexOptions]::IgnoreCase
    )

    if (-not $match.Success) {
        throw "No se puede identificar el ejecutable del servicio $Name."
    }

    $actualExecutable = [System.IO.Path]::GetFullPath(
        $match.Groups["path"].Value
    )

    if (-not [string]::Equals(
        $actualExecutable,
        $ExpectedExecutable,
        [System.StringComparison]::OrdinalIgnoreCase
    )) {
        throw "El servicio $Name apunta a un ejecutable distinto del esperado: $actualExecutable"
    }

    $processId = [int]$serviceInfo.ProcessId

    if ($processId -le 0) {
        throw "El servicio $Name no tiene un PID válido."
    }

    $processInfo = Get-CimInstance `
        -ClassName Win32_Process `
        -Filter "ProcessId=$processId" `
        -ErrorAction Stop

    if ($null -eq $processInfo) {
        throw "No se encuentra el proceso del servicio $Name."
    }

    $processExecutable = [string]$processInfo.ExecutablePath

    if ([string]::IsNullOrWhiteSpace($processExecutable)) {
        throw "No se pudo obtener el ejecutable del proceso $processId."
    }

    $processExecutable = [System.IO.Path]::GetFullPath(
        $processExecutable
    )

    if (-not [string]::Equals(
        $processExecutable,
        $ExpectedExecutable,
        [System.StringComparison]::OrdinalIgnoreCase
    )) {
        throw "El proceso del servicio no corresponde al ejecutable autorizado."
    }

    return [PSCustomObject]@{
        ServiceName = $Name
        ProcessId = $processId
        Executable = $processExecutable
    }
}

function Test-DatabasePort {
    param(
        [Parameter(Mandatory = $true)]
        [int]$LocalPort,

        [Parameter(Mandatory = $true)]
        [int]$ExpectedProcessId
    )

    $listeners = @(
        Get-NetTCPConnection `
            -State Listen `
            -LocalPort $LocalPort `
            -ErrorAction SilentlyContinue |
        Where-Object {
            $_.LocalAddress -eq "127.0.0.1" -and
            [int]$_.OwningProcess -eq $ExpectedProcessId
        }
    )

    return ($listeners.Count -gt 0)
}

try {
    # ---------------------------------------------------------
    # 1. VALIDAR MOTOR Y SERVICIO
    # ---------------------------------------------------------

    $expectedService = switch ($Motor) {
        "mariadb" { "MiProyectoERP-MariaDB" }
        "mysql"   { "MiProyectoERP-MySQL" }
    }

    if ($ServiceName -ne $expectedService) {
        throw "El servicio indicado no corresponde al motor seleccionado."
    }

    # ---------------------------------------------------------
    # 2. VALIDAR INSTALACION Y EJECUTABLE
    # ---------------------------------------------------------

    $installRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
    $installRoot = [System.IO.Path]::GetFullPath($installRoot)

    $expectedExecutable = Get-ExpectedExecutable `
        -SelectedMotor $Motor `
        -Root $installRoot

    if (-not (Test-Path -LiteralPath $expectedExecutable -PathType Leaf)) {
        throw "No existe el ejecutable esperado: $expectedExecutable"
    }

    # ---------------------------------------------------------
    # 3. COMPROBAR SERVICIO Y PROCESO
    # ---------------------------------------------------------

    $processInfo = Get-ServiceProcess `
        -Name $ServiceName `
        -ExpectedExecutable $expectedExecutable

    Write-Host "Servicio verificado: $ServiceName"
    Write-Host "PID verificado: $($processInfo.ProcessId)"
    Write-Host "Ejecutable verificado: $($processInfo.Executable)"

    # ---------------------------------------------------------
    # 4. ESPERAR AL PUERTO TCP DEL PROCESO AUTORIZADO
    # ---------------------------------------------------------

    Write-Host ""
    Write-Host "Esperando conexión TCP en 127.0.0.1:$Port..."

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $available = $false

    do {
        # Volver a consultar el servicio para detectar reinicios
        # o cambios de PID durante la espera.

        $currentProcess = Get-ServiceProcess `
            -Name $ServiceName `
            -ExpectedExecutable $expectedExecutable

        if ($currentProcess.ProcessId -ne $processInfo.ProcessId) {
            throw "El PID del servicio ha cambiado durante la espera."
        }

        if (Test-DatabasePort `
            -LocalPort $Port `
            -ExpectedProcessId $currentProcess.ProcessId) {

            $available = $true
            break
        }

        Start-Sleep -Seconds 1

    } while ((Get-Date) -lt $deadline)

    if (-not $available) {
        throw "El motor no responde en 127.0.0.1:$Port mediante el proceso autorizado después de $TimeoutSeconds segundos."
    }

    # ---------------------------------------------------------
    # 5. RESULTADO
    # ---------------------------------------------------------

    Write-Host ""
    Write-Host "MOTOR $Motor DISPONIBLE CORRECTAMENTE" -ForegroundColor Green
    Write-Host "Servicio: $ServiceName"
    Write-Host "PID: $($processInfo.ProcessId)"
    Write-Host "Dirección: 127.0.0.1:$Port"
    Write-Host ""

    return $true
}
catch {
    Write-Host ""
    Write-Host "ERROR AL ESPERAR EL MOTOR DE BASE DE DATOS" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    throw
}

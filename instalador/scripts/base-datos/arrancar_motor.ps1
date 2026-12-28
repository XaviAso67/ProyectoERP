
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("mariadb", "mysql")]
    [string]$Motor,

    [Parameter(Mandatory = $true)]
    [ValidateSet("MiProyectoERP-MariaDB", "MiProyectoERP-MySQL")]
    [string]$ServiceName,

    [ValidateRange(1, 600)]
    [int]$TimeoutSeconds = 60
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2.0

try {
    # ---------------------------------------------------------
    # 1. DETERMINAR RUTAS Y SERVICIO AUTORIZADO
    # ---------------------------------------------------------

    $installRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
    $installRoot = [System.IO.Path]::GetFullPath($installRoot)

    switch ($Motor) {
        "mariadb" {
            $expectedService = "MiProyectoERP-MariaDB"
            $relativeExecutable = "mariadb\mariadb-11.4.14-winx64\bin\mysqld.exe"
        }

        "mysql" {
            $expectedService = "MiProyectoERP-MySQL"
            $relativeExecutable = "mysql\mysql-8.4.13.1-winx64\bin\mysqld.exe"
        }

        default {
            throw "Motor de base de datos no valido."
        }
    }

    if ($ServiceName -ne $expectedService) {
        throw "El servicio indicado no corresponde al motor seleccionado."
    }

    $expectedExecutable = [System.IO.Path]::GetFullPath(
        (Join-Path $installRoot $relativeExecutable)
    )

    if (-not (Test-Path -LiteralPath $expectedExecutable -PathType Leaf)) {
        throw "No se encuentra el ejecutable esperado: $expectedExecutable"
    }

    Write-Host "Motor seleccionado: $Motor"
    Write-Host "Servicio autorizado: $ServiceName"
    Write-Host "Ejecutable esperado: $expectedExecutable"

    # ---------------------------------------------------------
    # 2. CONSULTAR EL SERVICIO DE WINDOWS
    # ---------------------------------------------------------

    $serviceInfo = Get-CimInstance `
        -ClassName Win32_Service `
        -Filter "Name='$ServiceName'" `
        -ErrorAction Stop

    if ($null -eq $serviceInfo) {
        throw "No existe el servicio $ServiceName."
    }

    if ($serviceInfo.Name -ne $expectedService) {
        throw "El nombre del servicio no coincide con el autorizado."
    }

    # ---------------------------------------------------------
    # 3. COMPROBAR LA RUTA REAL DEL EJECUTABLE
    # ---------------------------------------------------------

    $binaryPath = [string]$serviceInfo.PathName

    if ([string]::IsNullOrWhiteSpace($binaryPath)) {
        throw "El servicio no tiene una ruta de ejecutable configurada."
    }

    $executableMatch = [regex]::Match(
        $binaryPath,
        '^\s*"(?<path>[^"]+\.exe)"|^\s*(?<path>.+?\.exe)(?:\s|$)',
        [System.Text.RegularExpressions.RegexOptions]::IgnoreCase
    )

    if (-not $executableMatch.Success) {
        throw "No se puede interpretar la ruta del ejecutable del servicio."
    }

    $actualExecutable = [System.IO.Path]::GetFullPath(
        $executableMatch.Groups["path"].Value
    )

    if (-not [string]::Equals(
        $actualExecutable,
        $expectedExecutable,
        [System.StringComparison]::OrdinalIgnoreCase
    )) {
        throw "El servicio apunta a un ejecutable distinto del instalado por MiProyecto ERP. Ruta encontrada: $actualExecutable"
    }

    Write-Host "Ruta del ejecutable verificada." -ForegroundColor Green

    # ---------------------------------------------------------
    # 4. INICIAR SOLO NUESTRO SERVICIO
    # ---------------------------------------------------------

    $service = Get-Service -Name $ServiceName -ErrorAction Stop

    if ($service.Status -eq [System.ServiceProcess.ServiceControllerStatus]::Running) {
        Write-Host "El servicio ya está iniciado."
    }
    elseif ($service.Status -eq [System.ServiceProcess.ServiceControllerStatus]::Stopped) {
        Write-Host "Iniciando $ServiceName..."
        Start-Service -Name $ServiceName -ErrorAction Stop
    }
    else {
        throw "El servicio está en un estado no válido para el arranque: $($service.Status)"
    }

    # ---------------------------------------------------------
    # 5. ESPERAR AL ARRANQUE Y VALIDAR SU PROCESO
    # ---------------------------------------------------------

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $processValidated = $false

    do {
        $serviceInfo = Get-CimInstance `
            -ClassName Win32_Service `
            -Filter "Name='$ServiceName'" `
            -ErrorAction Stop

        if ($null -eq $serviceInfo) {
            throw "El servicio $ServiceName ha desaparecido."
        }

        if ($serviceInfo.State -eq "Stopped") {
            throw "El servicio $ServiceName se ha detenido durante el arranque."
        }

        if (
            $serviceInfo.State -eq "Running" -and
            [int]$serviceInfo.ProcessId -gt 0
        ) {
            $serviceProcess = Get-CimInstance `
                -ClassName Win32_Process `
                -Filter "ProcessId=$([int]$serviceInfo.ProcessId)" `
                -ErrorAction Stop

            if ($null -eq $serviceProcess) {
                throw "No se encuentra el proceso asociado al servicio $ServiceName."
            }

            $processExecutable = [string]$serviceProcess.ExecutablePath

            if ([string]::IsNullOrWhiteSpace($processExecutable)) {
                throw "No se pudo obtener la ruta del proceso del servicio."
            }

            $processExecutable = [System.IO.Path]::GetFullPath(
                $processExecutable
            )

            if (-not [string]::Equals(
                $processExecutable,
                $expectedExecutable,
                [System.StringComparison]::OrdinalIgnoreCase
            )) {
                throw "El proceso del servicio no corresponde al ejecutable autorizado: $processExecutable"
            }

            $processValidated = $true
            break
        }

        Start-Sleep -Seconds 1

    } while ((Get-Date) -lt $deadline)

    if (-not $processValidated) {
        throw "Tiempo agotado esperando el arranque y la validación del proceso de $ServiceName."
    }

    # ---------------------------------------------------------
    # 6. RESULTADO
    # ---------------------------------------------------------

    Write-Host ""
    Write-Host "MOTOR $Motor INICIADO CORRECTAMENTE" -ForegroundColor Green
    Write-Host "Servicio: $ServiceName"
    Write-Host "PID: $($serviceInfo.ProcessId)"
    Write-Host "Ejecutable: $processExecutable"
    Write-Host ""

    return $true
}
catch {
    Write-Host ""
    Write-Host "ERROR AL ARRANCAR EL MOTOR DE BASE DE DATOS" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    throw
}

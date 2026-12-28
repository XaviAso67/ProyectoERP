
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$InstallRoot,

    [Parameter(Mandatory = $true)]
    [string]$DataRoot,

    [Parameter(Mandatory = $true)]
    [string]$EnvFile,

    [bool]$CargarDatosMaestros = $true
)

$ErrorActionPreference = "Stop"

$InstallRoot = [System.IO.Path]::GetFullPath($InstallRoot)
$DataRoot = [System.IO.Path]::GetFullPath($DataRoot)
$EnvFile = [System.IO.Path]::GetFullPath($EnvFile)

$python = Join-Path $InstallRoot "python\python.exe"
$appDir = Join-Path $InstallRoot "aplicacion"
$fixture = Join-Path $appDir "apps\accounting\fixtures\pgc_general.json"

# Guardar el entorno original del proceso que invoca este script.
$environmentVariables = @(
    "ERP_ENV_FILE",
    "ERP_DATA_DIR",
    "PYTHONUNBUFFERED"
)

$previousEnvironment = @{}

foreach ($name in $environmentVariables) {
    $item = Get-Item -LiteralPath "Env:\$name" -ErrorAction SilentlyContinue

    $previousEnvironment[$name] = @{
        Exists = ($null -ne $item)
        Value = if ($null -ne $item) { $item.Value } else { $null }
    }
}

function Restore-InstallerEnvironment {

    foreach ($name in $environmentVariables) {

        $previous = $previousEnvironment[$name]

        if ($previous.Exists) {
            Set-Item -LiteralPath "Env:\$name" -Value $previous.Value
        }
        else {
            Remove-Item -LiteralPath "Env:\$name" -ErrorAction SilentlyContinue
        }
    }
}

function Invoke-DjangoCommand {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$Arguments
    )

    Write-Host ""
    Write-Host "Ejecutando: python manage.py $($Arguments -join ' ')" -ForegroundColor Cyan

    & $python (Join-Path $appDir "manage.py") @Arguments

    $exitCode = $LASTEXITCODE

    if ($null -eq $exitCode -or $exitCode -ne 0) {
        throw "Ha fallado Django: $($Arguments -join ' ') (código $exitCode)."
    }
}

function Get-PGCStatus {

    $pythonCode = @"
import os
import sys
import traceback

try:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

    import django
    django.setup()

    from apps.accounting.models import ChartOfAccounts, ChartOfAccountsAccount

    chart = ChartOfAccounts.objects.filter(
        code="ES_PGC_GENERAL"
    ).first()

    if chart is None:
        print("PGC_CHART_EXISTS=0", flush=True)
        print("PGC_MASTER_COUNT=0", flush=True)
    else:
        count = ChartOfAccountsAccount.objects.filter(
            chart=chart
        ).count()

        print("PGC_CHART_EXISTS=1", flush=True)
        print("PGC_MASTER_COUNT=" + str(count), flush=True)

except Exception:
    traceback.print_exc(file=sys.stderr)
    sys.exit(1)
"@

    Write-Host "Consultando el plan contable en la base de datos..." -ForegroundColor Cyan

    $output = @(
        $pythonCode | & $python - 2>&1
    )

    $exitCode = $LASTEXITCODE

    if ($null -eq $exitCode -or $exitCode -ne 0) {

        Write-Host ""
        Write-Host "ERROR DETALLADO DE LA CONSULTA PYTHON:" -ForegroundColor Red

        foreach ($line in $output) {
            Write-Host ([string]$line) -ForegroundColor Red
        }

        throw "No se ha podido consultar el estado del PGC. Código Python: $exitCode."
    }

    $chartExists = $null
    $accountCount = $null

    foreach ($item in $output) {

        $line = ([string]$item).Trim()

        if ($line -match "^PGC_CHART_EXISTS=(\d+)$") {
            $chartExists = [int]$Matches[1]
        }

        if ($line -match "^PGC_MASTER_COUNT=(\d+)$") {
            $accountCount = [int]$Matches[1]
        }
    }

    if ($null -eq $chartExists -or $null -eq $accountCount) {

        Write-Host ""
        Write-Host "SALIDA RECIBIDA DE PYTHON:" -ForegroundColor Yellow

        foreach ($line in $output) {
            Write-Host ([string]$line) -ForegroundColor Yellow
        }

        throw "La consulta del PGC no ha devuelto un resultado válido."
    }

    return @{
        ChartExists = $chartExists
        AccountCount = $accountCount
    }
}

try {

    Write-Host "============================================"
    Write-Host " INICIALIZACIÓN DE MI PROYECTO ERP"
    Write-Host "============================================"

    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
        throw "No se encuentra Python: $python"
    }

    if (-not (Test-Path -LiteralPath $appDir -PathType Container)) {
        throw "No se encuentra la aplicación: $appDir"
    }

    if (-not (Test-Path -LiteralPath $EnvFile -PathType Leaf)) {
        throw "No se encuentra el archivo de configuración: $EnvFile"
    }

    if ($CargarDatosMaestros -and
        -not (Test-Path -LiteralPath $fixture -PathType Leaf)) {

        throw "No se encuentra el fichero de cuentas maestras del PGC: $fixture"
    }

    foreach ($folder in @(
        "media",
        "staticfiles",
        "backups",
        "logs",
        "database"
    )) {

        $path = Join-Path $DataRoot $folder

        New-Item -ItemType Directory -Path $path -Force |
            Out-Null
    }

    $env:ERP_ENV_FILE = $EnvFile
    $env:ERP_DATA_DIR = $DataRoot
    $env:PYTHONUNBUFFERED = "1"

    Push-Location $appDir

    try {

        Write-Host "`n[1/4] Comprobando configuración..."
        Invoke-DjangoCommand -Arguments @("check")

        Write-Host "`n[2/4] Aplicando migraciones..."
        Invoke-DjangoCommand -Arguments @("migrate", "--noinput")

        if ($CargarDatosMaestros) {

            Write-Host "`n[3/4] Comprobando datos maestros del PGC..."

            $pgcStatus = Get-PGCStatus

            if ($pgcStatus.ChartExists -eq 0) {

                Write-Host "No existe ES_PGC_GENERAL. Cargando el PGC..." -ForegroundColor Yellow

                Invoke-DjangoCommand -Arguments @(
                    "loaddata",
                    "pgc_general"
                )

                Write-Host "Verificando el PGC después de la carga..."

                $pgcStatus = Get-PGCStatus

                if (
                    $pgcStatus.ChartExists -ne 1 -or
                    $pgcStatus.AccountCount -le 0
                ) {

                    throw "El PGC se ha intentado cargar, pero no se ha podido verificar correctamente."
                }

                Write-Host (
                    "PGC cargado correctamente: {0} cuentas." -f
                    $pgcStatus.AccountCount
                ) -ForegroundColor Green
            }
            elseif ($pgcStatus.AccountCount -eq 0) {

                throw "Existe ES_PGC_GENERAL, pero no contiene cuentas. Se detiene la instalación para evitar conflictos con los datos existentes."
            }
            else {

                Write-Host (
                    "El PGC ya existe con {0} cuentas. Se conserva sin modificar." -f
                    $pgcStatus.AccountCount
                ) -ForegroundColor Green
            }
        }
        else {

            Write-Host "`n[3/4] Conservando los datos maestros existentes..."
        }

        Write-Host "`n[4/4] Recopilando archivos estáticos..."

        Invoke-DjangoCommand -Arguments @(
            "collectstatic",
            "--noinput"
        )
    }
    finally {

        Pop-Location
    }

    Write-Host ""
    Write-Host "============================================"
    Write-Host " INICIALIZACIÓN COMPLETADA CORRECTAMENTE"
    Write-Host "============================================" -ForegroundColor Green

    Write-Host "Aplicación: $appDir"
    Write-Host "Datos: $DataRoot"
    Write-Host "Datos maestros cargados: $CargarDatosMaestros"
}
catch {

    Write-Host ""
    Write-Host "ERROR DURANTE LA INICIALIZACIÓN:" -ForegroundColor Red
    Write-Host $_.Exception.ToString() -ForegroundColor Red

    throw
}
finally {

    Restore-InstallerEnvironment
}

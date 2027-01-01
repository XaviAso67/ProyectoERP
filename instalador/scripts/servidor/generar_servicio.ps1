
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$InstallRoot,

    [Parameter(Mandatory = $true)]
    [string]$DataRoot,

    [Parameter(Mandatory = $true)]
    [ValidateNotNullOrEmpty()]
    [string]$ServerHost,

    [ValidateRange(1024, 65535)]
    [int]$ServerPort = 8000
)

$ErrorActionPreference = "Stop"

try {
    Write-Host "============================================"
    Write-Host " GENERANDO SERVICIO DE MI PROYECTO ERP"
    Write-Host "============================================"

    $InstallRoot = [System.IO.Path]::GetFullPath($InstallRoot)
    $DataRoot = [System.IO.Path]::GetFullPath($DataRoot)

    $serviceDir = Join-Path $InstallRoot "servicio"
    $serviceExe = Join-Path $serviceDir "MiProyectoERPService.exe"
    $python = Join-Path $InstallRoot "python\python.exe"
    $appDir = Join-Path $InstallRoot "aplicacion"
    $envFile = Join-Path $DataRoot ".env"
    $logDir = Join-Path $DataRoot "logs"

    # Localizar la plantilla del servicio.
    $template = Join-Path $PSScriptRoot "..\..\configuracion\MiProyectoERPService.xml"

    if (-not (Test-Path -LiteralPath $template -PathType Leaf)) {
        throw "No se encuentra la plantilla XML: $template"
    }

    $template = (Resolve-Path -LiteralPath $template).Path

    # Comprobar todos los componentes necesarios.
    $requiredFiles = @(
        @{ Path = $serviceExe; Type = "Leaf"; Name = "Ejecutable WinSW" },
        @{ Path = $python; Type = "Leaf"; Name = "Python" },
        @{ Path = $envFile; Type = "Leaf"; Name = "Configuración ERP" },
        @{ Path = $template; Type = "Leaf"; Name = "Plantilla XML" },
        @{ Path = $appDir; Type = "Container"; Name = "Aplicación ERP" }
    )

    foreach ($item in $requiredFiles) {
        if (-not (Test-Path -LiteralPath $item.Path -PathType $item.Type)) {
            throw "No se encuentra $($item.Name): $($item.Path)"
        }
    }

    if ([string]::IsNullOrWhiteSpace($ServerHost)) {
        throw "La dirección del servidor no puede estar vacía."
    }

    if ($ServerHost -match '[\r\n]') {
        throw "La dirección del servidor contiene caracteres no válidos."
    }

    # Preparar directorios.
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
    New-Item -ItemType Directory -Path $serviceDir -Force | Out-Null

    # Leer plantilla original.
    $xml = Get-Content -LiteralPath $template -Raw

    # Sustituir variables de configuración.
    $replacements = @{
        "%ERP_PYTHON%" = $python
        "%ERP_APP_DIR%" = $appDir
        "%ERP_ENV_FILE%" = $envFile
        "%ERP_DATA_DIR%" = $DataRoot
        "%ERP_SERVER_HOST%" = $ServerHost
        "%ERP_SERVER_PORT%" = "$ServerPort"
        "%ERP_LOG_DIR%" = $logDir
    }

    foreach ($key in $replacements.Keys) {
        $escapedValue = [System.Security.SecurityElement]::Escape(
            [string]$replacements[$key]
        )

        $xml = $xml.Replace($key, $escapedValue)
    }

    # Comprobar que no quedan variables pendientes.
    if ($xml -match '%ERP_[A-Z0-9_]+%') {
        throw "La plantilla contiene variables sin sustituir."
    }

    # El servicio debe arrancar exclusivamente bajo petición.
    if ($xml -notmatch '(?i)<startmode>') {
        throw "La plantilla no contiene la etiqueta startmode."
    }

    $xml = [regex]::Replace(
        $xml,
        '(?i)<startmode>.*?</startmode>',
        '<startmode>Manual</startmode>'
    )

    # Eliminar inicio automático retrasado si estuviera presente.
    $xml = [regex]::Replace(
        $xml,
        '(?im)^\s*<delayedAutoStart>.*?</delayedAutoStart>\s*\r?\n?',
        ''
    )

    # Guardar XML generado.
    $destination = Join-Path $serviceDir "MiProyectoERPService.xml"

    [System.IO.File]::WriteAllText(
        $destination,
        $xml,
        [System.Text.UTF8Encoding]::new($false)
    )

    # Validar sintaxis XML.
    [xml]$validation = Get-Content -LiteralPath $destination -Raw

    if ($validation.service.id -ne "MiProyectoERP") {
        throw "La validación del identificador del servicio ha fallado."
    }

    if ($validation.service.startmode -ne "Manual") {
        throw "El servicio no ha quedado configurado en modo Manual."
    }

    if ($validation.service.executable -ne $python) {
        throw "El ejecutable configurado en el servicio no coincide con Python."
    }

    if ($validation.service.arguments -ne "run_server.py") {
        throw "Los argumentos del servicio no son correctos."
    }

    if ($validation.service.workingdirectory -ne $appDir) {
        throw "El directorio de trabajo del servicio no es correcto."
    }

    Write-Host ""
    Write-Host "Configuración del servicio generada correctamente." -ForegroundColor Green
    Write-Host "Servicio: MiProyectoERP"
    Write-Host "Ejecutable: $python"
    Write-Host "Inicio: Manual"
    Write-Host "Dirección: $ServerHost"
    Write-Host "Puerto: $ServerPort"
    Write-Host "Destino: $destination"

    # Comprobación periódica del apagado nocturno por inactividad.
    # Se ejecuta como SYSTEM para poder detener el servicio Windows.
    $idleScript = Join-Path $PSScriptRoot "apagar_erp_inactivo.ps1"
    if (-not (Test-Path -LiteralPath $idleScript -PathType Leaf)) {
        throw "No se encuentra el comprobador de apagado inteligente: $idleScript"
    }
    $taskName = "MiProyectoERP-ApagadoInteligente"
    $powershellExe = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
    $taskCommand = '"{0}" -NoProfile -ExecutionPolicy Bypass -File "{1}" -InstallRoot "{2}" -DataRoot "{3}"' -f $powershellExe,$idleScript,$InstallRoot,$DataRoot
    & "$env:SystemRoot\System32\schtasks.exe" /Create /TN $taskName /SC DAILY /ST 22:00 /RI 1 /DU 02:00 /TR $taskCommand /RU SYSTEM /RL HIGHEST /F | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo registrar la tarea programada de apagado inteligente."
    }
    Write-Host "Apagado inteligente: diario desde las 22:00, comprobación cada minuto y cinco minutos de inactividad."
}
catch {
    Write-Host ""
    Write-Host "ERROR AL GENERAR EL SERVICIO:" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    throw
}

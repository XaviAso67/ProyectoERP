
[CmdletBinding()]
param(
    [string]$InstallRoot = "$env:ProgramFiles\MiProyectoERP",

    [string]$DataRoot = "$env:ProgramData\MiProyectoERP"
)

$ErrorActionPreference = "Stop"

$shell = $null
$shortcut = $null

try {
    # Validar y normalizar las rutas.
    if ([string]::IsNullOrWhiteSpace($InstallRoot)) {
        throw "La ruta de instalación está vacía."
    }

    if ([string]::IsNullOrWhiteSpace($DataRoot)) {
        throw "La ruta de datos está vacía."
    }

    $InstallRoot = [System.IO.Path]::GetFullPath($InstallRoot)
    $DataRoot = [System.IO.Path]::GetFullPath($DataRoot)

    if (-not (Test-Path -LiteralPath $InstallRoot -PathType Container)) {
        throw "No existe la carpeta de instalación: $InstallRoot"
    }

    # Localizar el lanzador del cliente.
    $launcher = Join-Path $InstallRoot "scripts\cliente\abrir_erp_cliente.ps1"

    if (-not (Test-Path -LiteralPath $launcher -PathType Leaf)) {
        throw "No se encuentra el lanzador del cliente: $launcher"
    }

    # Comprobar la configuración del servidor.
    $configuracion = Join-Path $DataRoot "servidor.json"

    if (-not (Test-Path -LiteralPath $configuracion -PathType Leaf)) {
        throw "No existe la configuración del servidor: $configuracion. Ejecuta primero configurar_cliente.ps1."
    }

    # Comprobar que la configuración JSON se puede leer.
    $config = Get-Content -LiteralPath $configuracion -Raw -Encoding UTF8 |
        ConvertFrom-Json

    if (
        [string]::IsNullOrWhiteSpace([string]$config.servidor) -or
        $null -eq $config.puerto -or
        [string]::IsNullOrWhiteSpace([string]$config.url)
    ) {
        throw "La configuración del servidor está incompleta."
    }

    # Localizar Windows PowerShell.
    $powershell = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"

    if (-not (Test-Path -LiteralPath $powershell -PathType Leaf)) {
        throw "No se encuentra Windows PowerShell: $powershell"
    }

    # Obtener el escritorio común.
    $desktop = [Environment]::GetFolderPath(
        [Environment+SpecialFolder]::CommonDesktopDirectory
    )

    if ([string]::IsNullOrWhiteSpace($desktop)) {
        throw "No se pudo localizar el escritorio común de Windows."
    }

    if (-not (Test-Path -LiteralPath $desktop -PathType Container)) {
        New-Item -ItemType Directory -Path $desktop -Force |
            Out-Null
    }

    # Preparar la ruta del acceso directo.
    $shortcutPath = Join-Path $desktop "MiProyecto ERP.lnk"

    # Construir los argumentos del lanzador.
    $arguments = '-NoProfile -NoLogo -ExecutionPolicy Bypass -WindowStyle Hidden -File "' +
        $launcher +
        '" -DataRoot "' +
        $DataRoot +
        '"'

    # Crear o actualizar el acceso directo.
    $shell = New-Object -ComObject WScript.Shell

    $shortcut = $shell.CreateShortcut($shortcutPath)

    $shortcut.TargetPath = $powershell
    $shortcut.Arguments = $arguments
    $shortcut.WorkingDirectory = Split-Path -Parent $launcher
    $shortcut.Description = "Abrir MiProyecto ERP en el servidor configurado"
    $shortcut.IconLocation = "$env:SystemRoot\System32\shell32.dll,220"
    $shortcut.WindowStyle = 1

    $shortcut.Save()

    # Liberar el objeto del acceso directo.
    [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($shortcut)
    $shortcut = $null

    # Confirmar que se ha creado.
    if (-not (Test-Path -LiteralPath $shortcutPath -PathType Leaf)) {
        throw "No se ha podido confirmar la creación del acceso directo."
    }

    Write-Host ""
    Write-Host "ACCESO DIRECTO DEL CLIENTE CREADO CORRECTAMENTE" -ForegroundColor Green
    Write-Host "Ubicación: $shortcutPath"
    Write-Host "Lanzador: $launcher"
    Write-Host "Configuración: $configuracion"
    Write-Host "Servidor: $($config.servidor)"
    Write-Host "Puerto: $($config.puerto)"
    Write-Host "Datos: $DataRoot"
}
catch {
    Write-Host ""
    Write-Host "ERROR AL CREAR EL ACCESO DIRECTO:" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
finally {
    # Liberar los objetos COM incluso si ocurre un error.
    if ($null -ne $shortcut) {
        try {
            [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($shortcut)
        }
        catch {
        }
    }

    if ($null -ne $shell) {
        try {
            [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($shell)
        }
        catch {
        }
    }
}

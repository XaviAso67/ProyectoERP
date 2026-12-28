
param(
    [string]$InstallRoot = "$env:ProgramFiles\MiProyectoERP",
    [string]$DataRoot = "$env:ProgramData\MiProyectoERP"
)

$ErrorActionPreference = "Stop"

try {
    $InstallRoot = [System.IO.Path]::GetFullPath($InstallRoot)
    $DataRoot = [System.IO.Path]::GetFullPath($DataRoot)

    $launcher = Join-Path $InstallRoot "scripts\servidor\iniciar_erp.ps1"

    if (-not (Test-Path -LiteralPath $launcher -PathType Leaf)) {
        throw "No se encuentra el lanzador del servidor: $launcher"
    }

    $desktop = [Environment]::GetFolderPath("CommonDesktopDirectory")

    if ([string]::IsNullOrWhiteSpace($desktop)) {
        throw "No se pudo localizar el escritorio común de Windows."
    }

    if (-not (Test-Path -LiteralPath $desktop -PathType Container)) {
        throw "No existe el escritorio común: $desktop"
    }

    $shortcutPath = Join-Path $desktop "MiProyecto ERP.lnk"

    $powershell = Join-Path `
        $env:SystemRoot `
        "System32\WindowsPowerShell\v1.0\powershell.exe"

    if (-not (Test-Path -LiteralPath $powershell -PathType Leaf)) {
        throw "No se encuentra Windows PowerShell: $powershell"
    }

    $arguments = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' +
        $launcher + '" -DataRoot "' + $DataRoot + '"'

    $shell = New-Object -ComObject WScript.Shell

    try {
        $shortcut = $shell.CreateShortcut($shortcutPath)

        $shortcut.TargetPath = $powershell
        $shortcut.Arguments = $arguments
        $shortcut.WorkingDirectory = Split-Path -Parent $launcher
        $shortcut.Description = "Iniciar MiProyecto ERP en este servidor"
        $shortcut.IconLocation = "$env:SystemRoot\System32\shell32.dll,220"

        $shortcut.Save()
    }
    finally {
        if ($shortcut) {
            [void][Runtime.InteropServices.Marshal]::ReleaseComObject($shortcut)
        }

        if ($shell) {
            [void][Runtime.InteropServices.Marshal]::ReleaseComObject($shell)
        }
    }

    if (-not (Test-Path -LiteralPath $shortcutPath -PathType Leaf)) {
        throw "No se ha podido verificar la creación del acceso directo."
    }

    Write-Host "Acceso directo del servidor creado correctamente." -ForegroundColor Green
    Write-Host "Ubicación: $shortcutPath"
    Write-Host "Lanzador: $launcher"
    Write-Host "Datos: $DataRoot"
}
catch {
    Write-Host ""
    Write-Host "ERROR AL CREAR EL ACCESO DIRECTO DEL SERVIDOR:" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red

    throw
}

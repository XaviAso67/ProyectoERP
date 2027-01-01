[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$InstallRoot,

    [Parameter(Mandatory = $true)]
    [string]$DataRoot,

    [ValidateSet("monopuesto", "servidor", "cliente")]
    [string]$Modo,

    [switch]$EliminarDatos
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2.0

$InstallRoot = [System.IO.Path]::GetFullPath($InstallRoot).TrimEnd('\')
$DataRoot = [System.IO.Path]::GetFullPath($DataRoot).TrimEnd('\')

function Assert-Administrator {
    $Identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $Principal = New-Object Security.Principal.WindowsPrincipal($Identity)
    if (-not $Principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "La desinstalación necesita permisos de administrador."
    }
}

function Get-ServiceInfo {
    param([Parameter(Mandatory = $true)][string]$Name)
    return Get-CimInstance -ClassName Win32_Service -Filter "Name='$Name'" -ErrorAction SilentlyContinue
}

function Get-ServiceExecutable {
    param([Parameter(Mandatory = $true)][string]$PathName)
    $Match = [regex]::Match(
        $PathName,
        '^\s*"(?<path>[^"]+\.exe)"|^\s*(?<path>.+?\.exe)(?:\s|$)',
        [System.Text.RegularExpressions.RegexOptions]::IgnoreCase
    )
    if (-not $Match.Success) {
        throw "No se puede identificar el ejecutable del servicio: $PathName"
    }
    return [System.IO.Path]::GetFullPath($Match.Groups["path"].Value)
}

function Wait-ServiceRemoval {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [int]$TimeoutSeconds = 30
    )
    $Deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        if (-not (Get-ServiceInfo -Name $Name)) { return }
        Start-Sleep -Milliseconds 500
    } while ((Get-Date) -lt $Deadline)
    throw "Windows todavía registra el servicio $Name. No se continuará para evitar dejar un servicio huérfano."
}

function Stop-AndDeleteService {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string]$ExpectedExecutable,
        [string]$WinSWExecutable
    )

    $Info = Get-ServiceInfo -Name $Name
    if (-not $Info) {
        Write-Host "Servicio no instalado: $Name"
        return
    }

    $ActualExecutable = Get-ServiceExecutable -PathName ([string]$Info.PathName)
    $ExpectedExecutable = [System.IO.Path]::GetFullPath($ExpectedExecutable)

    if (-not [string]::Equals($ActualExecutable, $ExpectedExecutable, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "El servicio $Name apunta a otro ejecutable. No se modificará. Ruta detectada: $ActualExecutable"
    }

    if ($Info.State -ne "Stopped") {
        Write-Host "Deteniendo servicio $Name..."
        Stop-Service -Name $Name -Force -ErrorAction Stop
        $Service = Get-Service -Name $Name -ErrorAction Stop
        $Service.WaitForStatus([System.ServiceProcess.ServiceControllerStatus]::Stopped, [TimeSpan]::FromSeconds(60))
    }

    if (-not [string]::IsNullOrWhiteSpace($WinSWExecutable) -and (Test-Path -LiteralPath $WinSWExecutable -PathType Leaf)) {
        $ServiceDirectory = Split-Path -Parent $WinSWExecutable
        Push-Location $ServiceDirectory
        try {
            & $WinSWExecutable uninstall
            $ExitCode = $LASTEXITCODE
            if ($ExitCode -ne 0) {
                Write-Warning "WinSW uninstall devolvió $ExitCode; se comprobará y se intentará eliminar el servicio mediante Windows."
            }
        }
        finally {
            Pop-Location
        }
    }

    if (Get-ServiceInfo -Name $Name) {
        & "$env:SystemRoot\System32\sc.exe" delete $Name | Out-Host
        if ($LASTEXITCODE -ne 0) {
            throw "Windows no ha podido eliminar el servicio $Name. Código: $LASTEXITCODE"
        }
    }

    Wait-ServiceRemoval -Name $Name
    Write-Host "Servicio eliminado: $Name" -ForegroundColor Green
}

function Get-InstalledModeAndEngine {
    param([string]$RequestedMode)

    $ConfigFile = Join-Path $DataRoot "erp.json"
    $ClientConfigFile = Join-Path $DataRoot "servidor.json"
    $EnvFile = Join-Path $DataRoot ".env"
    $HasServerConfig = Test-Path -LiteralPath $ConfigFile -PathType Leaf
    $HasClientConfig = Test-Path -LiteralPath $ClientConfigFile -PathType Leaf

    if ($HasServerConfig -and $HasClientConfig) {
        throw "Hay configuración de cliente y de servidor en la misma carpeta de datos. No se modificará ningún servicio."
    }

    if ($HasServerConfig) {
        $StoredConfig = Get-Content -LiteralPath $ConfigFile -Raw | ConvertFrom-Json -ErrorAction Stop
        $ResolvedMode = [string]$StoredConfig.modo

        if ($ResolvedMode -notin @("monopuesto", "servidor")) {
            throw "La modalidad de erp.json no es válida: $ResolvedMode"
        }

        if (-not [string]::IsNullOrWhiteSpace($RequestedMode) -and $RequestedMode -ne $ResolvedMode) {
            throw "El modo del registro ($RequestedMode) no coincide con erp.json ($ResolvedMode). No se retirará ningún servicio."
        }

        if (-not (Test-Path -LiteralPath $EnvFile -PathType Leaf)) {
            throw "Falta .env en una instalación de servidor. No se retirará ningún servicio."
        }

        $EnvEngineLine = Get-Content -LiteralPath $EnvFile |
            Where-Object { $_ -match '^\s*DB_ENGINE\s*=' } |
            Select-Object -Last 1
        $EnvEngine = if ($EnvEngineLine) {
            (($EnvEngineLine -split "=", 2)[1]).Trim().Trim('"').Trim("'").ToLowerInvariant()
        } else { "" }

        $ResolvedEngine = ([string]$StoredConfig.motor).ToLowerInvariant()
        if ($ResolvedEngine -notin @("mariadb", "mysql") -or $EnvEngine -ne $ResolvedEngine) {
            throw "El motor de .env no coincide con erp.json. No se retirará ningún servicio."
        }

        $ExpectedService = if ($ResolvedEngine -eq "mariadb") { "MiProyectoERP-MariaDB" } else { "MiProyectoERP-MySQL" }
        if ([string]$StoredConfig.servicio_base_datos -ne $ExpectedService) {
            throw "El servicio de base de datos de erp.json no coincide con el motor."
        }

        return @{ Mode = $ResolvedMode; Engine = $ResolvedEngine }
    }

    if ($HasClientConfig) {
        if (-not [string]::IsNullOrWhiteSpace($RequestedMode) -and $RequestedMode -ne "cliente") {
            throw "El modo del registro ($RequestedMode) no coincide con la configuración de cliente."
        }

        $ServerArtifacts = (Test-Path -LiteralPath $EnvFile -PathType Leaf) -or
            ($null -ne (Get-ServiceInfo -Name "MiProyectoERP")) -or
            ($null -ne (Get-ServiceInfo -Name "MiProyectoERP-MariaDB")) -or
            ($null -ne (Get-ServiceInfo -Name "MiProyectoERP-MySQL"))

        if ($ServerArtifacts) {
            throw "La configuración de cliente comparte equipo con datos o servicios de servidor. No se modificará la instalación."
        }

        return @{ Mode = "cliente"; Engine = $null }
    }

    throw "No se puede identificar la modalidad instalada: faltan erp.json y servidor.json. No se retirará ningún servicio."
}

function Remove-PublicDesktopShortcut {
    $ShortcutPath = Join-Path $env:PUBLIC "Desktop\MiProyecto ERP.lnk"

    if (-not (Test-Path -LiteralPath $ShortcutPath -PathType Leaf)) {
        Write-Host "No hay acceso directo público que retirar."
        return
    }

    Remove-Item -LiteralPath $ShortcutPath -Force -ErrorAction Stop
    if (Test-Path -LiteralPath $ShortcutPath) {
        throw "No se pudo retirar el acceso directo público de MiProyecto ERP."
    }

    Write-Host "Acceso directo público eliminado." -ForegroundColor Green
}

function Remove-ServerFirewallRule {
    & "$env:SystemRoot\System32\netsh.exe" advfirewall firewall delete rule "name=MiProyectoERP-Servidor-TCP" | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "No se pudo confirmar la eliminación de la regla de firewall del ERP."
    }
}

function Remove-DataDirectorySafely {
    param([Parameter(Mandatory = $true)][string]$Path)

    $ExpectedRoot = [System.IO.Path]::GetFullPath((Join-Path $env:ProgramData "MiProyectoERP")).TrimEnd('\')
    if (-not [string]::Equals($Path, $ExpectedRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "La ruta de datos no coincide con la ubicación protegida esperada. No se borrará: $Path"
    }

    if (-not (Test-Path -LiteralPath $Path -PathType Container)) {
        Write-Host "No hay carpeta de datos que eliminar."
        return
    }

    $RootItem = Get-Item -LiteralPath $Path -Force
    if (($RootItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
        throw "La carpeta de datos es un punto de reanálisis. Se cancela el borrado."
    }

    $ReparsePoints = @(
        Get-ChildItem -LiteralPath $Path -Force -Recurse -ErrorAction Stop |
            Where-Object { ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 }
    )
    if ($ReparsePoints.Count -gt 0) {
        throw "Se han encontrado puntos de reanálisis dentro de los datos. No se borrará la carpeta para evitar afectar a otras ubicaciones."
    }

    Remove-Item -LiteralPath $Path -Recurse -Force -ErrorAction Stop
    if (Test-Path -LiteralPath $Path) {
        throw "No se ha podido confirmar la eliminación de $Path"
    }
    Write-Host "Datos empresariales eliminados por petición expresa." -ForegroundColor Yellow
}

try {
    Assert-Administrator

    $ExpectedDataRoot = [System.IO.Path]::GetFullPath((Join-Path $env:ProgramData "MiProyectoERP")).TrimEnd('\')
    $ExpectedInstallRoot = [System.IO.Path]::GetFullPath((Join-Path $env:ProgramFiles "MiProyectoERP")).TrimEnd('\')
    if (-not [string]::Equals($DataRoot, $ExpectedDataRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "DataRoot no coincide con la ubicación oficial de MiProyectoERP."
    }
    if (-not [string]::Equals($InstallRoot, $ExpectedInstallRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "InstallRoot no coincide con la ubicación oficial de MiProyectoERP."
    }

    $Installation = Get-InstalledModeAndEngine -RequestedMode $Modo
    $InstalledMode = [string]$Installation.Mode
    $InstalledEngine = [string]$Installation.Engine

    Write-Host "Modalidad detectada: $InstalledMode" -ForegroundColor Cyan
    if ($InstalledEngine) {
        Write-Host "Motor detectado: $InstalledEngine" -ForegroundColor Cyan
    }

    Write-Host "Desinstalando servicios de MiProyectoERP..." -ForegroundColor Cyan

    if ($InstalledMode -ne "cliente") {
        # Retirar la tarea programada del apagado inteligente junto con los servicios.
        & "$env:SystemRoot\System32\schtasks.exe" /Delete /TN "MiProyectoERP-ApagadoInteligente" /F 2>$null | Out-Null
        if ($LASTEXITCODE -ne 0) { Write-Host "No había tarea de apagado inteligente que retirar." }

        $WinSW = Join-Path $InstallRoot "servicio\MiProyectoERPService.exe"
        if (Get-ServiceInfo -Name "MiProyectoERP") {
            Stop-AndDeleteService -Name "MiProyectoERP" -ExpectedExecutable $WinSW -WinSWExecutable $WinSW
        }

        if ($InstalledEngine -eq "mariadb") {
            $DatabaseService = "MiProyectoERP-MariaDB"
            $DatabaseExecutable = Join-Path $InstallRoot "mariadb\mariadb-11.4.14-winx64\bin\mysqld.exe"
        }
        else {
            $DatabaseService = "MiProyectoERP-MySQL"
            $DatabaseExecutable = Join-Path $InstallRoot "mysql\mysql-8.4.13.1-winx64\bin\mysqld.exe"
        }

        if (Get-ServiceInfo -Name $DatabaseService) {
            Stop-AndDeleteService -Name $DatabaseService -ExpectedExecutable $DatabaseExecutable
        }
    }
    else {
        Write-Host "Modalidad cliente: no se buscarán ni modificarán servicios de base de datos."
    }

    if ($InstalledMode -eq "servidor") {
        Remove-ServerFirewallRule
    }

    Remove-PublicDesktopShortcut

    if ($EliminarDatos) {
        if ($InstalledMode -eq "cliente") {
            $ServerDataExists =
                (Test-Path -LiteralPath (Join-Path $DataRoot ".env") -PathType Leaf) -or
                (Test-Path -LiteralPath (Join-Path $DataRoot "erp.json") -PathType Leaf) -or
                ($null -ne (Get-ServiceInfo -Name "MiProyectoERP")) -or
                ($null -ne (Get-ServiceInfo -Name "MiProyectoERP-MariaDB")) -or
                ($null -ne (Get-ServiceInfo -Name "MiProyectoERP-MySQL"))

            if ($ServerDataExists) {
                throw "Se ha detectado una instalación monopuesto o servidor en esta carpeta de datos. El desinstalador cliente no puede eliminarla."
            }
        }
        Remove-DataDirectorySafely -Path $DataRoot
    }
    else {
        Write-Host "Se conserva íntegra la carpeta de datos, incluida la configuración y las credenciales: $DataRoot" -ForegroundColor Green
    }

    Write-Host "Desinstalación de servicios completada." -ForegroundColor Green
    exit 0
}
catch {
    Write-Host "ERROR DURANTE LA DESINSTALACIÓN:" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}

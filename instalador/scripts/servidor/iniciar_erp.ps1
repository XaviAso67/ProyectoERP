
[CmdletBinding()]
param(
    [string]$DataRoot = "$env:ProgramData\MiProyectoERP"
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2.0

function Show-ErpError {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Message
    )

    try {
        Add-Type -AssemblyName System.Windows.Forms -ErrorAction Stop

        [void][System.Windows.Forms.MessageBox]::Show(
            $Message,
            "MiProyecto ERP",
            [System.Windows.Forms.MessageBoxButtons]::OK,
            [System.Windows.Forms.MessageBoxIcon]::Error
        )
    }
    catch {
        Write-Host $Message -ForegroundColor Red
    }
}

function Get-ServiceInfo {
    param(
        [Parameter(Mandatory = $true)]
        [string]$ServiceName
    )

    $info = Get-CimInstance `
        -ClassName Win32_Service `
        -Filter "Name='$ServiceName'" `
        -ErrorAction Stop

    if ($null -eq $info) {
        throw "No existe el servicio $ServiceName."
    }

    return $info
}

function Get-ServiceExecutablePath {
    param(
        [Parameter(Mandatory = $true)]
        [string]$ServiceName
    )

    $info = Get-ServiceInfo -ServiceName $ServiceName
    $binaryPath = [string]$info.PathName

    if ([string]::IsNullOrWhiteSpace($binaryPath)) {
        throw "El servicio $ServiceName no tiene ejecutable configurado."
    }

    $match = [regex]::Match(
        $binaryPath,
        '^\s*"(?<path>[^"]+\.exe)"|^\s*(?<path>.+?\.exe)(?:\s|$)',
        [System.Text.RegularExpressions.RegexOptions]::IgnoreCase
    )

    if (-not $match.Success) {
        throw "No se puede identificar el ejecutable del servicio $ServiceName."
    }

    return [System.IO.Path]::GetFullPath(
        $match.Groups["path"].Value
    )
}

function Assert-ServiceExecutable {
    param(
        [Parameter(Mandatory = $true)]
        [string]$ServiceName,

        [Parameter(Mandatory = $true)]
        [string]$ExpectedPath
    )

    $actualPath = Get-ServiceExecutablePath -ServiceName $ServiceName
    $expectedFullPath = [System.IO.Path]::GetFullPath($ExpectedPath)

    if (-not [string]::Equals(
        $actualPath,
        $expectedFullPath,
        [System.StringComparison]::OrdinalIgnoreCase
    )) {
        throw "El servicio $ServiceName apunta a un ejecutable inesperado. Esperado: $expectedFullPath. Actual: $actualPath"
    }
}

function Start-ServiceAndWait {
    param(
        [Parameter(Mandatory = $true)]
        [string]$ServiceName,

        [ValidateRange(1, 600)]
        [int]$TimeoutSeconds = 60
    )

    $service = Get-Service -Name $ServiceName -ErrorAction Stop

    if ($service.Status -eq [System.ServiceProcess.ServiceControllerStatus]::Stopped) {
        Write-Host "Iniciando $ServiceName..."
        Start-Service -Name $ServiceName -ErrorAction Stop
    }
    elseif ($service.Status -ne [System.ServiceProcess.ServiceControllerStatus]::Running) {
        throw "El servicio $ServiceName está en un estado no válido: $($service.Status)"
    }

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)

    do {
        $service = Get-Service -Name $ServiceName -ErrorAction Stop

        if ($service.Status -eq [System.ServiceProcess.ServiceControllerStatus]::Running) {
            return
        }

        if ($service.Status -eq [System.ServiceProcess.ServiceControllerStatus]::Stopped) {
            throw "El servicio $ServiceName se ha detenido durante el arranque."
        }

        Start-Sleep -Seconds 1

    } while ((Get-Date) -lt $deadline)

    throw "Tiempo agotado esperando el servicio $ServiceName."
}

function Get-ServiceProcess {
    param(
        [Parameter(Mandatory = $true)]
        [string]$ServiceName,

        [Parameter(Mandatory = $true)]
        [string]$ExpectedExecutable
    )

    $info = Get-ServiceInfo -ServiceName $ServiceName

    if ($info.State -ne "Running") {
        throw "El servicio $ServiceName no está en ejecución."
    }

    $processId = [int]$info.ProcessId

    if ($processId -le 0) {
        throw "El servicio $ServiceName no tiene un PID válido."
    }

    $processInfo = Get-CimInstance `
        -ClassName Win32_Process `
        -Filter "ProcessId=$processId" `
        -ErrorAction Stop

    if ($null -eq $processInfo) {
        throw "No se encuentra el proceso del servicio $ServiceName."
    }

    $processExecutable = [string]$processInfo.ExecutablePath

    if ([string]::IsNullOrWhiteSpace($processExecutable)) {
        throw "No se puede obtener el ejecutable del proceso $processId."
    }

    $processExecutable = [System.IO.Path]::GetFullPath(
        $processExecutable
    )

    if (-not [string]::Equals(
        $processExecutable,
        $ExpectedExecutable,
        [System.StringComparison]::OrdinalIgnoreCase
    )) {
        throw "El proceso del servicio $ServiceName no corresponde al ejecutable autorizado."
    }

    return [PSCustomObject]@{
        ServiceName = $ServiceName
        ProcessId = $processId
        Executable = $processExecutable
    }
}

function Test-DatabasePort {
    param(
        [Parameter(Mandatory = $true)]
        [int]$Port,

        [Parameter(Mandatory = $true)]
        [int]$ExpectedProcessId
    )

    $listeners = @(
        Get-NetTCPConnection `
            -State Listen `
            -LocalPort $Port `
            -ErrorAction SilentlyContinue |
        Where-Object {
            $_.LocalAddress -eq "127.0.0.1" -and
            [int]$_.OwningProcess -eq $ExpectedProcessId
        }
    )

    return ($listeners.Count -gt 0)
}

function Wait-DatabasePort {
    param(
        [Parameter(Mandatory = $true)]
        [string]$ServiceName,

        [Parameter(Mandatory = $true)]
        [string]$ExpectedExecutable,

        [Parameter(Mandatory = $true)]
        [int]$Port,

        [ValidateRange(1, 600)]
        [int]$TimeoutSeconds = 60
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)

    do {
        $processInfo = Get-ServiceProcess `
            -ServiceName $ServiceName `
            -ExpectedExecutable $ExpectedExecutable

        if (Test-DatabasePort `
            -Port $Port `
            -ExpectedProcessId $processInfo.ProcessId) {

            return $processInfo
        }

        Start-Sleep -Seconds 1

    } while ((Get-Date) -lt $deadline)

    throw "La base de datos no responde en 127.0.0.1:$Port mediante el proceso autorizado."
}

function Test-ErpHttp {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Url
    )

    $response = $null

    try {
        $request = [System.Net.HttpWebRequest]::Create($Url)
        $request.Method = "GET"
        $request.Timeout = 3000
        $request.ReadWriteTimeout = 3000
        $request.AllowAutoRedirect = $false

        $response = $request.GetResponse()
        $status = [int]$response.StatusCode

        return ($status -ge 200 -and $status -lt 400)
    }
    catch [System.Net.WebException] {
        if ($null -ne $_.Exception.Response) {
            $response = $_.Exception.Response
            $status = [int]$response.StatusCode

            return ($status -ge 200 -and $status -lt 400)
        }

        return $false
    }
    finally {
        if ($null -ne $response) {
            $response.Close()
        }
    }
}

function Wait-ErpHttp {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Url,

        [ValidateRange(1, 600)]
        [int]$TimeoutSeconds = 90
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)

    do {
        if (Test-ErpHttp -Url $Url) {
            return
        }

        Start-Sleep -Seconds 1

    } while ((Get-Date) -lt $deadline)

    throw "El servicio web no responde correctamente en $Url."
}

try {
    # ---------------------------------------------------------
    # 1. RUTAS DE INSTALACION Y DATOS
    # ---------------------------------------------------------

    Write-Host "=========================================="
    Write-Host " INICIANDO MIPROYECTO ERP"
    Write-Host "=========================================="

    if ([string]::IsNullOrWhiteSpace($DataRoot)) {
        throw "DataRoot no es una ruta válida."
    }

    $InstallRoot = Split-Path -Parent $PSScriptRoot
    $InstallRoot = Split-Path -Parent $InstallRoot

    $InstallRoot = [System.IO.Path]::GetFullPath($InstallRoot)
    $DataRoot = [System.IO.Path]::GetFullPath($DataRoot)

    if (-not (Test-Path -LiteralPath $InstallRoot -PathType Container)) {
        throw "No existe la carpeta de instalación: $InstallRoot"
    }

    if (-not (Test-Path -LiteralPath $DataRoot -PathType Container)) {
        throw "No existe la carpeta de datos: $DataRoot"
    }

    $ConfigFile = Join-Path $DataRoot "erp.json"

    if (-not (Test-Path -LiteralPath $ConfigFile -PathType Leaf)) {
        throw "No existe la configuración del ERP: $ConfigFile"
    }

    # ---------------------------------------------------------
    # 2. LEER CONFIGURACION
    # ---------------------------------------------------------

    $Config = Get-Content `
        -LiteralPath $ConfigFile `
        -Raw `
        -Encoding UTF8 |
        ConvertFrom-Json -ErrorAction Stop

    if ($null -eq $Config -or $Config -is [array]) {
        throw "El contenido de erp.json no tiene el formato esperado."
    }

    foreach ($Property in @(
        "motor",
        "servicio_base_datos",
        "servicio_aplicacion",
        "puerto_base_datos",
        "puerto_aplicacion",
        "modo"
    )) {
        if ($null -eq $Config.PSObject.Properties[$Property]) {
            throw "Falta la propiedad '$Property' en erp.json."
        }
    }

    $Motor = [string]$Config.motor
    $DatabaseService = [string]$Config.servicio_base_datos
    $ApplicationService = [string]$Config.servicio_aplicacion
    $Modo = [string]$Config.modo

    # ---------------------------------------------------------
    # 3. VALIDAR PUERTOS
    # ---------------------------------------------------------

    $DatabasePort = 0
    $ApplicationPort = 0

    if (-not [int]::TryParse(
        [string]$Config.puerto_base_datos,
        [ref]$DatabasePort
    )) {
        throw "El puerto de base de datos no es válido."
    }

    if (-not [int]::TryParse(
        [string]$Config.puerto_aplicacion,
        [ref]$ApplicationPort
    )) {
        throw "El puerto de aplicación no es válido."
    }

    if ($DatabasePort -lt 1024 -or $DatabasePort -gt 65535) {
        throw "El puerto de base de datos está fuera de rango."
    }

    if ($ApplicationPort -lt 1024 -or $ApplicationPort -gt 65535) {
        throw "El puerto de aplicación está fuera de rango."
    }

    if ($DatabasePort -eq $ApplicationPort) {
        throw "Los puertos de base de datos y aplicación no pueden coincidir."
    }

    # ---------------------------------------------------------
    # 4. VALIDAR MODO Y SERVICIOS
    # ---------------------------------------------------------

    if ($ApplicationService -ne "MiProyectoERP") {
        throw "El nombre del servicio de aplicación no es válido."
    }

    if ($Modo -notin @("monopuesto", "servidor")) {
        throw "El modo de funcionamiento no es válido."
    }

    switch ($Motor) {
        "mariadb" {
            if ($DatabaseService -ne "MiProyectoERP-MariaDB") {
                throw "El servicio configurado no corresponde a MariaDB."
            }

            $DatabaseExecutable = Join-Path `
                $InstallRoot `
                "mariadb\mariadb-11.4.14-winx64\bin\mysqld.exe"
        }

        "mysql" {
            if ($DatabaseService -ne "MiProyectoERP-MySQL") {
                throw "El servicio configurado no corresponde a MySQL."
            }

            $DatabaseExecutable = Join-Path `
                $InstallRoot `
                "mysql\mysql-8.4.13.1-winx64\bin\mysqld.exe"
        }

        default {
            throw "Motor de base de datos desconocido: $Motor"
        }
    }

    $DatabaseExecutable = [System.IO.Path]::GetFullPath(
        $DatabaseExecutable
    )

    if (-not (Test-Path -LiteralPath $DatabaseExecutable -PathType Leaf)) {
        throw "No existe el ejecutable de base de datos: $DatabaseExecutable"
    }

    $ApplicationExecutable = Join-Path `
        $InstallRoot `
        "servicio\MiProyectoERPService.exe"

    if (-not (Test-Path -LiteralPath $ApplicationExecutable -PathType Leaf)) {
        throw "No se encuentra WinSW: $ApplicationExecutable"
    }

    # ---------------------------------------------------------
    # 5. VERIFICAR QUE LOS SERVICIOS PERTENECEN A LA INSTALACION
    # ---------------------------------------------------------

    Assert-ServiceExecutable `
        -ServiceName $DatabaseService `
        -ExpectedPath $DatabaseExecutable

    Assert-ServiceExecutable `
        -ServiceName $ApplicationService `
        -ExpectedPath $ApplicationExecutable

    Write-Host "Configuración verificada."
    Write-Host "Modo: $Modo"
    Write-Host "Motor: $Motor"
    Write-Host "Puerto de base de datos: $DatabasePort"
    Write-Host "Puerto de aplicación: $ApplicationPort"

    # ---------------------------------------------------------
    # 6. ARRANCAR BASE DE DATOS
    # ---------------------------------------------------------

    Write-Host ""
    Write-Host "Comprobando base de datos..."

    Start-ServiceAndWait `
        -ServiceName $DatabaseService `
        -TimeoutSeconds 60

    $DatabaseProcess = Wait-DatabasePort `
        -ServiceName $DatabaseService `
        -ExpectedExecutable $DatabaseExecutable `
        -Port $DatabasePort `
        -TimeoutSeconds 60

    Write-Host "Base de datos disponible." -ForegroundColor Green
    Write-Host "PID: $($DatabaseProcess.ProcessId)"

    # ---------------------------------------------------------
    # 7. ARRANCAR SERVICIO DE APLICACION
    # ---------------------------------------------------------

    Write-Host ""
    Write-Host "Comprobando servicio web..."

    Start-ServiceAndWait `
        -ServiceName $ApplicationService `
        -TimeoutSeconds 60

    # ---------------------------------------------------------
    # 8. ESPERAR RESPUESTA HTTP
    # ---------------------------------------------------------

    $Url = "http://127.0.0.1:$ApplicationPort/"

    Write-Host "Esperando respuesta HTTP: $Url"

    Wait-ErpHttp `
        -Url $Url `
        -TimeoutSeconds 90

    # ---------------------------------------------------------
    # 9. ABRIR APLICACION
    # ---------------------------------------------------------

    Write-Host ""
    Write-Host "ERP FUNCIONANDO CORRECTAMENTE" -ForegroundColor Green
    Write-Host "Abriendo: $Url"

    Start-Process -FilePath $Url

    return $true
}
catch {
    $Message = "No se ha podido iniciar MiProyecto ERP.`r`n`r`n" +
        $_.Exception.Message

    Show-ErpError -Message $Message

    throw
}

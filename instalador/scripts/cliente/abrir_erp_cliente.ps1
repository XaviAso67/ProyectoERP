
[CmdletBinding()]
param(
    [string]$DataRoot = "$env:ProgramData\MiProyectoERP"
)

$ErrorActionPreference = "Stop"

function Mostrar-Error {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Mensaje
    )

    try {
        Add-Type -AssemblyName System.Windows.Forms -ErrorAction Stop

        [System.Windows.Forms.MessageBox]::Show(
            $Mensaje,
            "MiProyecto ERP",
            [System.Windows.Forms.MessageBoxButtons]::OK,
            [System.Windows.Forms.MessageBoxIcon]::Error
        ) | Out-Null
    }
    catch {
        Write-Host "ERROR: $Mensaje" -ForegroundColor Red
    }
}

function Probar-ConexionServidor {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Servidor,

        [Parameter(Mandatory = $true)]
        [int]$Puerto,

        [int]$TiempoEsperaMs = 4000
    )

    $cliente = $null
    $resultado = $null

    try {
        $cliente = New-Object System.Net.Sockets.TcpClient

        $resultado = $cliente.BeginConnect(
            $Servidor,
            $Puerto,
            $null,
            $null
        )

        $conectado = $resultado.AsyncWaitHandle.WaitOne(
            $TiempoEsperaMs,
            $false
        )

        if (-not $conectado) {
            throw "Se agotó el tiempo de espera al conectar con el servidor."
        }

        $cliente.EndConnect($resultado)

        return $true
    }
    finally {
        if ($null -ne $resultado -and $null -ne $resultado.AsyncWaitHandle) {
            $resultado.AsyncWaitHandle.Close()
        }

        if ($null -ne $cliente) {
            $cliente.Close()
        }
    }
}

try {

    # ---------------------------------------------------------
    # 1. VALIDAR RUTA DE DATOS
    # ---------------------------------------------------------

    if ([string]::IsNullOrWhiteSpace($DataRoot)) {
        throw "La ruta de datos del cliente está vacía."
    }

    $DataRoot = [System.IO.Path]::GetFullPath($DataRoot)

    $archivo = Join-Path $DataRoot "servidor.json"

    if (-not (Test-Path -LiteralPath $archivo -PathType Leaf)) {
        throw "No existe la configuración del servidor. Contacta con el administrador."
    }

    # ---------------------------------------------------------
    # 2. LEER CONFIGURACIÓN
    # ---------------------------------------------------------

    $config = Get-Content `
        -LiteralPath $archivo `
        -Raw `
        -Encoding UTF8 |
        ConvertFrom-Json

    if ($null -eq $config) {
        throw "El archivo de configuración del servidor está vacío."
    }

    if (
        [string]::IsNullOrWhiteSpace([string]$config.servidor) -or
        $null -eq $config.puerto -or
        [string]::IsNullOrWhiteSpace([string]$config.url) -or
        [string]::IsNullOrWhiteSpace([string]$config.protocolo)
    ) {
        throw "El archivo de configuración del servidor está incompleto."
    }

    # ---------------------------------------------------------
    # 3. VALIDAR SERVIDOR
    # ---------------------------------------------------------

    $servidor = ([string]$config.servidor).Trim()

    if ($servidor.StartsWith("[") -and $servidor.EndsWith("]")) {
        $servidor = $servidor.Substring(
            1,
            $servidor.Length - 2
        )
    }

    if (
        [string]::IsNullOrWhiteSpace($servidor) -or
        $servidor -match '[/\\@?#\s]'
    ) {
        throw "El nombre o la dirección IP del servidor no es válida."
    }

    # ---------------------------------------------------------
    # 4. VALIDAR PUERTO
    # ---------------------------------------------------------

    $puerto = 0

    if (
        -not [int]::TryParse(
            [string]$config.puerto,
            [ref]$puerto
        ) -or
        $puerto -lt 1 -or
        $puerto -gt 65535
    ) {
        throw "El puerto configurado no es válido."
    }

    # ---------------------------------------------------------
    # 5. VALIDAR PROTOCOLO
    # ---------------------------------------------------------

    $protocolo = ([string]$config.protocolo).Trim().ToLowerInvariant()

    if ($protocolo -notin @("http", "https")) {
        throw "El protocolo configurado debe ser HTTP o HTTPS."
    }

    # ---------------------------------------------------------
    # 6. VALIDAR URL
    # ---------------------------------------------------------

    $uri = $null

    if (
        -not [System.Uri]::TryCreate(
            [string]$config.url,
            [System.UriKind]::Absolute,
            [ref]$uri
        )
    ) {
        throw "La dirección del ERP no es válida."
    }

    if (
        $uri.Scheme -ne $protocolo -or
        $uri.Port -ne $puerto -or
        $uri.UserInfo -ne "" -or
        -not [string]::IsNullOrWhiteSpace($uri.Query) -or
        -not [string]::IsNullOrWhiteSpace($uri.Fragment) -or
        $uri.AbsolutePath -ne "/"
    ) {
        throw "La dirección del ERP no coincide con la configuración del servidor."
    }

    if ([string]::IsNullOrWhiteSpace($uri.DnsSafeHost)) {
        throw "La dirección del servidor incluida en la URL no es válida."
    }

    # ---------------------------------------------------------
    # 7. COMPROBAR QUE EL SERVIDOR DE LA URL COINCIDE
    # ---------------------------------------------------------

    $hostUrl = $uri.DnsSafeHost.TrimEnd(".")
    $hostConfig = $servidor.TrimEnd(".")

    $ipUrl = $null
    $ipConfig = $null

    $urlEsIP = [System.Net.IPAddress]::TryParse(
        $hostUrl,
        [ref]$ipUrl
    )

    $configEsIP = [System.Net.IPAddress]::TryParse(
        $hostConfig,
        [ref]$ipConfig
    )

    if ($urlEsIP -or $configEsIP) {

        if (
            -not $urlEsIP -or
            -not $configEsIP -or
            -not $ipUrl.Equals($ipConfig)
        ) {
            throw "El servidor de la URL no coincide con el servidor configurado."
        }
    }
    else {

        if (
            -not [string]::Equals(
                $hostUrl,
                $hostConfig,
                [System.StringComparison]::OrdinalIgnoreCase
            )
        ) {
            throw "El nombre del servidor de la URL no coincide con la configuración."
        }
    }

    # ---------------------------------------------------------
    # 8. COMPROBAR DISPONIBILIDAD DEL SERVIDOR
    # ---------------------------------------------------------

    Write-Host ""
    Write-Host "Comprobando conexión con MiProyecto ERP..."

    $disponible = $false

    try {
        $disponible = Probar-ConexionServidor `
            -Servidor $hostUrl `
            -Puerto $puerto `
            -TiempoEsperaMs 4000
    }
    catch {
        throw "No se puede conectar con el servidor MiProyecto ERP.

Servidor: $servidor
Puerto: $puerto

Comprueba que el servidor está encendido, que el servicio ERP está iniciado y que el cortafuegos permite la conexión.

Detalle: $($_.Exception.Message)"
    }

    if (-not $disponible) {
        throw "El servidor MiProyecto ERP no está disponible."
    }

    # ---------------------------------------------------------
    # 9. ABRIR ERP EN EL NAVEGADOR PREDETERMINADO
    # ---------------------------------------------------------

    Write-Host "Servidor disponible." -ForegroundColor Green
    Write-Host "Abriendo MiProyecto ERP..."
    Write-Host $uri.AbsoluteUri

    Start-Process -FilePath $uri.AbsoluteUri

}
catch {

    $mensaje = $_.Exception.Message

    Write-Host ""
    Write-Host "ERROR AL ABRIR MIPROYECTO ERP:" -ForegroundColor Red
    Write-Host $mensaje -ForegroundColor Red

    Mostrar-Error -Mensaje $mensaje

    exit 1
}

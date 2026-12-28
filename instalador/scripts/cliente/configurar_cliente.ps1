
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [AllowEmptyString()]
    [string]$Servidor,

    [ValidateRange(1, 65535)]
    [int]$Puerto = 8000,

    [string]$DataRoot = "$env:ProgramData\MiProyectoERP"
)

$ErrorActionPreference = "Stop"

$temporal = $null

try {
    # ---------------------------------------------------------
    # 1. VALIDAR ENTRADAS
    # ---------------------------------------------------------

    if ([string]::IsNullOrWhiteSpace($Servidor)) {
        throw "Debes indicar el nombre o la IP del servidor."
    }

    if ([string]::IsNullOrWhiteSpace($DataRoot)) {
        throw "La ruta de datos no puede estar vacía."
    }

    $Servidor = $Servidor.Trim()
    $hostLimpio = $Servidor

    # ---------------------------------------------------------
    # 2. VALIDAR CORCHETES DE IPV6
    # ---------------------------------------------------------

    $entreCorchetes = $false

    if ($hostLimpio.StartsWith("[") -or $hostLimpio.EndsWith("]")) {

        if (
            -not $hostLimpio.StartsWith("[") -or
            -not $hostLimpio.EndsWith("]")
        ) {
            throw "La dirección IPv6 entre corchetes no es válida."
        }

        $entreCorchetes = $true

        $hostLimpio = $hostLimpio.Substring(
            1,
            $hostLimpio.Length - 2
        )
    }

    if ([string]::IsNullOrWhiteSpace($hostLimpio)) {
        throw "La dirección del servidor no es válida."
    }

    # ---------------------------------------------------------
    # 3. RECHAZAR PROTOCOLOS, RUTAS Y CARACTERES NO ADMITIDOS
    # ---------------------------------------------------------

    if ($hostLimpio -match '[/\\@?#\s]') {
        throw "Indica solamente el nombre o la IP del servidor, sin http:// ni rutas."
    }

    if ($hostLimpio -match '^https?://') {
        throw "Indica solamente el nombre o la IP del servidor, sin http:// ni rutas."
    }

    # ---------------------------------------------------------
    # 4. DETECTAR Y VALIDAR DIRECCIÓN IP
    # ---------------------------------------------------------

    $ip = $null

    $esIP = [System.Net.IPAddress]::TryParse(
        $hostLimpio,
        [ref]$ip
    )

    if ($entreCorchetes -and -not $esIP) {
        throw "Los corchetes solamente se admiten para direcciones IPv6."
    }

    if ($esIP) {

        # Los corchetes solo son necesarios para IPv6.
        if (
            $entreCorchetes -and
            $ip.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetworkV6
        ) {
            throw "Los corchetes solamente se admiten para direcciones IPv6."
        }

        $hostLimpio = $ip.ToString()
    }
    else {

        # -----------------------------------------------------
        # 5. VALIDAR NOMBRE DNS O NOMBRE DE EQUIPO
        # -----------------------------------------------------

        if ($hostLimpio.Contains(":")) {
            throw "La dirección IP indicada no es válida."
        }

        if ($hostLimpio.Length -gt 253) {
            throw "El nombre del servidor supera la longitud permitida."
        }

        # No permitir puntos consecutivos ni etiquetas vacías.
        $etiquetas = $hostLimpio.Split('.')

        foreach ($etiqueta in $etiquetas) {

            if (
                $etiqueta.Length -lt 1 -or
                $etiqueta.Length -gt 63 -or
                $etiqueta -notmatch '^[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?$'
            ) {
                throw "El nombre DNS o nombre del equipo no es válido."
            }
        }
    }

    # ---------------------------------------------------------
    # 6. CONSTRUIR URL
    # ---------------------------------------------------------

    if (
        $esIP -and
        $ip.AddressFamily -eq [System.Net.Sockets.AddressFamily]::InterNetworkV6
    ) {

        # Codificar el identificador de zona IPv6 si existe.
        $hostUrl = $hostLimpio.Replace("%", "%25")

        $url = "http://[$hostUrl]:$Puerto/"
    }
    else {
        $url = "http://${hostLimpio}:$Puerto/"
    }

    # Comprobar que la URL resultante es válida.
    $uri = $null

    if (
        -not [System.Uri]::TryCreate(
            $url,
            [System.UriKind]::Absolute,
            [ref]$uri
        )
    ) {
        throw "No se ha podido construir una dirección válida para el servidor."
    }

    if (
        $uri.Scheme -ne "http" -or
        $uri.Port -ne $Puerto
    ) {
        throw "La dirección construida no coincide con el servidor y puerto indicados."
    }

    # ---------------------------------------------------------
    # 7. NORMALIZAR CARPETA DE DATOS
    # ---------------------------------------------------------

    $DataRoot = [System.IO.Path]::GetFullPath($DataRoot)

    if (-not (Test-Path -LiteralPath $DataRoot -PathType Container)) {
        New-Item -ItemType Directory -Path $DataRoot -Force |
            Out-Null
    }

    # ---------------------------------------------------------
    # 8. PREPARAR CONFIGURACIÓN
    # ---------------------------------------------------------

    $configuracion = [ordered]@{
        servidor  = $hostLimpio
        puerto    = $Puerto
        url       = $url
        protocolo = "http"
    }

    $archivo = Join-Path $DataRoot "servidor.json"

    # Archivo temporal único para evitar colisiones.
    $temporal = Join-Path $DataRoot (
        "servidor.json." + [guid]::NewGuid().ToString("N") + ".tmp"
    )

    $json = $configuracion | ConvertTo-Json -Depth 5

    $utf8 = New-Object System.Text.UTF8Encoding($false)

    # ---------------------------------------------------------
    # 9. ESCRITURA SEGURA DEL JSON
    # ---------------------------------------------------------

    [System.IO.File]::WriteAllText(
        $temporal,
        $json,
        $utf8
    )

    if (Test-Path -LiteralPath $archivo -PathType Leaf) {

        # Sustitución del archivo conservando el anterior
        # si la operación de sustitución falla.
        [System.IO.File]::Replace(
            $temporal,
            $archivo,
            $null
        )

        $temporal = $null
    }
    else {

        [System.IO.File]::Move(
            $temporal,
            $archivo
        )

        $temporal = $null
    }

    # ---------------------------------------------------------
    # 10. COMPROBAR CONFIGURACIÓN GUARDADA
    # ---------------------------------------------------------

    if (-not (Test-Path -LiteralPath $archivo -PathType Leaf)) {
        throw "No se ha podido confirmar la creación de servidor.json."
    }

    $configuracionGuardada = Get-Content `
        -LiteralPath $archivo `
        -Raw `
        -Encoding UTF8 |
        ConvertFrom-Json

    if (
        [string]$configuracionGuardada.servidor -ne $hostLimpio -or
        [int]$configuracionGuardada.puerto -ne $Puerto -or
        [string]$configuracionGuardada.url -ne $url -or
        [string]$configuracionGuardada.protocolo -ne "http"
    ) {
        throw "La configuración guardada no coincide con los valores indicados."
    }

    # ---------------------------------------------------------
    # 11. RESULTADO
    # ---------------------------------------------------------

    Write-Host ""
    Write-Host "CONFIGURACIÓN DEL CLIENTE GUARDADA CORRECTAMENTE" -ForegroundColor Green
    Write-Host ""
    Write-Host "Archivo: $archivo"
    Write-Host "Servidor: $hostLimpio"
    Write-Host "Puerto: $Puerto"
    Write-Host "Protocolo: HTTP"
    Write-Host "Dirección ERP: $url"
    Write-Host ""

}
catch {

    Write-Host ""
    Write-Host "ERROR AL CONFIGURAR EL CLIENTE:" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red

    exit 1
}
finally {

    # Eliminar temporales si la operación no terminó correctamente.
    if (
        $null -ne $temporal -and
        (Test-Path -LiteralPath $temporal -PathType Leaf)
    ) {
        try {
            Remove-Item -LiteralPath $temporal -Force -ErrorAction SilentlyContinue
        }
        catch {
        }
    }
}

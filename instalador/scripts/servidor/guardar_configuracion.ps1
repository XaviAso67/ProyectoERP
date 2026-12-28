
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("mariadb", "mysql")]
    [string]$Motor,

    [Parameter(Mandatory = $true)]
    [ValidateSet("monopuesto", "servidor")]
    [string]$Modo,

    [Parameter(Mandatory = $true)]
    [ValidateRange(1024, 65535)]
    [int]$PuertoBaseDatos,

    [Parameter(Mandatory = $true)]
    [ValidateRange(1024, 65535)]
    [int]$PuertoAplicacion,

    [string]$DataRoot = "$env:ProgramData\MiProyectoERP"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ArchivoTemporal = $null

try {
    if ($PuertoBaseDatos -eq $PuertoAplicacion) {
        throw "Los puertos de base de datos y aplicación no pueden coincidir."
    }

    if ([string]::IsNullOrWhiteSpace($DataRoot)) {
        throw "DataRoot no puede estar vacío."
    }

    $DataRoot = [System.IO.Path]::GetFullPath($DataRoot)
    $ArchivoConfiguracion = Join-Path $DataRoot "erp.json"

    if (-not (Test-Path -LiteralPath $DataRoot -PathType Container)) {
        throw "No existe la carpeta de datos: $DataRoot"
    }

    if (Test-Path -LiteralPath $ArchivoConfiguracion) {
        throw "Ya existe erp.json. No se sobrescribirá."
    }

    switch ($Motor) {
        "mariadb" {
            $ServicioBaseDatos = "MiProyectoERP-MariaDB"
        }
        "mysql" {
            $ServicioBaseDatos = "MiProyectoERP-MySQL"
        }
    }

    $ServicioAplicacion = "MiProyectoERP"

    foreach ($NombreServicio in @(
        $ServicioBaseDatos,
        $ServicioAplicacion
    )) {
        $Servicio = Get-Service -Name $NombreServicio `
            -ErrorAction SilentlyContinue

        if ($null -eq $Servicio) {
            throw "No está instalado el servicio requerido: $NombreServicio"
        }
    }

    $Configuracion = [ordered]@{
        motor               = $Motor
        servicio_base_datos = $ServicioBaseDatos
        servicio_aplicacion = $ServicioAplicacion
        puerto_base_datos   = $PuertoBaseDatos
        puerto_aplicacion   = $PuertoAplicacion
        modo                = $Modo
    }

    $Json = $Configuracion | ConvertTo-Json -Depth 5
    $null = $Json | ConvertFrom-Json -ErrorAction Stop

    $ArchivoTemporal = Join-Path $DataRoot (
        "erp_" + [Guid]::NewGuid().ToString("N") + ".tmp"
    )

    $Codificacion = New-Object System.Text.UTF8Encoding($false)

    [System.IO.File]::WriteAllText(
        $ArchivoTemporal,
        $Json + [Environment]::NewLine,
        $Codificacion
    )

    # Verificar el archivo temporal.
    $Contenido = [System.IO.File]::ReadAllText(
        $ArchivoTemporal,
        $Codificacion
    )

    $Verificacion = $Contenido | ConvertFrom-Json -ErrorAction Stop

    if ($Verificacion.motor -ne $Motor -or
        $Verificacion.servicio_base_datos -ne $ServicioBaseDatos -or
        $Verificacion.servicio_aplicacion -ne $ServicioAplicacion -or
        [int]$Verificacion.puerto_base_datos -ne $PuertoBaseDatos -or
        [int]$Verificacion.puerto_aplicacion -ne $PuertoAplicacion -or
        $Verificacion.modo -ne $Modo) {
        throw "La verificación de erp.json no coincide con los parámetros."
    }

    # Publicar sin sobrescribir un archivo existente.
    [System.IO.File]::Move(
        $ArchivoTemporal,
        $ArchivoConfiguracion
    )

    $ArchivoTemporal = $null

    Write-Host "Configuración guardada correctamente." -ForegroundColor Green
    Write-Host "Archivo: $ArchivoConfiguracion"
    Write-Host "Motor: $Motor"
    Write-Host "Modo: $Modo"
    Write-Host "Servicio BD: $ServicioBaseDatos"
    Write-Host "Servicio ERP: $ServicioAplicacion"

    # No utilizar exit: este script se ejecuta desde otro PowerShell.
    return
}
catch {
    Write-Host "ERROR AL GUARDAR LA CONFIGURACIÓN" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red

    throw
}
finally {
    if ($ArchivoTemporal -and
        (Test-Path -LiteralPath $ArchivoTemporal -PathType Leaf)) {
        Remove-Item -LiteralPath $ArchivoTemporal -Force `
            -ErrorAction SilentlyContinue
    }
}

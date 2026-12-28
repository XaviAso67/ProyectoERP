
[CmdletBinding()]
param(
    [string[]]$Servicios = @(
        "MiProyectoERP",
        "MiProyectoERP-MariaDB",
        "MiProyectoERP-MySQL"
    ),

    [string[]]$UsuariosAdicionales = @(),

    [Parameter(Mandatory = $true)]
    [ValidateNotNullOrEmpty()]
    [string]$DataRoot
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2.0

$ServiciosPermitidos = @(
    "MiProyectoERP",
    "MiProyectoERP-MariaDB",
    "MiProyectoERP-MySQL"
)

# Derechos de servicio:
# LC = SERVICE_QUERY_STATUS       (0x0004)
# RP = SERVICE_START              (0x0010)
# LO = SERVICE_INTERROGATE        (0x0080)
$PermisosNecesarios = 0x0094

function Obtener-Sid {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Cuenta
    )

    try {
        if ($Cuenta -match '^S-\d(-\d+)+$') {
            $sid = New-Object `
                -TypeName System.Security.Principal.SecurityIdentifier `
                -ArgumentList $Cuenta

            return $sid.Value
        }

        $cuentaWindows = New-Object `
            -TypeName System.Security.Principal.NTAccount `
            -ArgumentList $Cuenta

        $sid = $cuentaWindows.Translate(
            [System.Security.Principal.SecurityIdentifier]
        )

        return $sid.Value
    }
    catch {
        throw "No se pudo identificar la cuenta '$Cuenta'. $($_.Exception.Message)"
    }
}

function Ejecutar-SC {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$Argumentos
    )

    $resultado = & "$env:SystemRoot\System32\sc.exe" @Argumentos 2>&1
    $codigoSalida = $LASTEXITCODE

    if ($codigoSalida -ne 0) {
        throw "Error ejecutando sc.exe ($codigoSalida): $($resultado -join ' ')"
    }

    return $resultado
}

function Obtener-Sddl {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Servicio
    )

    $salida = Ejecutar-SC -Argumentos @(
        "sdshow",
        $Servicio
    )

    $sddl = $salida |
        ForEach-Object { "$_".Trim() } |
        Where-Object { $_ -match '^D:' } |
        Select-Object -First 1

    if ([string]::IsNullOrWhiteSpace($sddl)) {
        throw "No se pudo obtener el descriptor de seguridad de $Servicio."
    }

    return $sddl
}

function Test-PermisosServicio {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Sddl,

        [Parameter(Mandatory = $true)]
        [string]$Sid
    )

    try {
        $descriptor = New-Object `
            -TypeName System.Security.AccessControl.RawSecurityDescriptor `
            -ArgumentList $Sddl

        foreach ($ace in $descriptor.DiscretionaryAcl) {

            if (
                $ace -is [System.Security.AccessControl.CommonAce] -and
                $ace.AceQualifier -eq
                    [System.Security.AccessControl.AceQualifier]::AccessAllowed -and
                $ace.SecurityIdentifier.Value -eq $Sid
            ) {
                if (($ace.AccessMask -band $PermisosNecesarios) -eq $PermisosNecesarios) {
                    return $true
                }
            }
        }

        return $false
    }
    catch {
        throw "No se pudo interpretar el descriptor de seguridad. $($_.Exception.Message)"
    }
}

function Agregar-PermisosServicio {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Sddl,

        [Parameter(Mandatory = $true)]
        [string[]]$Sids
    )

    $nuevoSddl = $Sddl

    foreach ($sid in $Sids) {

        if (-not (Test-PermisosServicio -Sddl $nuevoSddl -Sid $sid)) {

            $ace = "(A;;LCRPLO;;;$sid)"
            $posicionSacl = $nuevoSddl.IndexOf("S:")

            if ($posicionSacl -ge 0) {
                $nuevoSddl = $nuevoSddl.Insert(
                    $posicionSacl,
                    $ace
                )
            }
            else {
                $nuevoSddl += $ace
            }
        }
    }

    return $nuevoSddl
}

try {
    # --------------------------------------------------------
    # COMPROBAR PRIVILEGIOS
    # --------------------------------------------------------

    $identidad = [Security.Principal.WindowsIdentity]::GetCurrent()

    $principal = New-Object `
        -TypeName Security.Principal.WindowsPrincipal `
        -ArgumentList $identidad

    if (-not $principal.IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator
    )) {
        throw "Este script debe ejecutarse como administrador."
    }

    # --------------------------------------------------------
    # VALIDAR SERVICIOS
    # --------------------------------------------------------

    if (-not $Servicios -or $Servicios.Count -eq 0) {
        throw "No se ha indicado ningún servicio."
    }

    foreach ($servicio in $Servicios) {

        if ([string]::IsNullOrWhiteSpace($servicio)) {
            throw "Se ha indicado un nombre de servicio vacío."
        }

        if ($servicio -notin $ServiciosPermitidos) {
            throw "Servicio no autorizado: $servicio"
        }
    }

    $Servicios = @($Servicios | Select-Object -Unique)

    # --------------------------------------------------------
    # RESOLVER CUENTAS Y SID
    # --------------------------------------------------------

    $cuentas = @($identidad.Name) + @($UsuariosAdicionales)

    $cuentas = @(
        $cuentas |
        Where-Object {
            -not [string]::IsNullOrWhiteSpace($_)
        } |
        Select-Object -Unique
    )

    $sids = @(
        foreach ($cuenta in $cuentas) {
            Obtener-Sid -Cuenta $cuenta
        }
    ) | Select-Object -Unique

    if (-not $sids -or $sids.Count -eq 0) {
        throw "No se ha podido resolver ninguna cuenta de Windows."
    }

    # --------------------------------------------------------
    # PREPARAR DIRECTORIO DE RESPALDO
    # --------------------------------------------------------

    $DataRoot = [System.IO.Path]::GetFullPath($DataRoot)

    if (-not (Test-Path -LiteralPath $DataRoot -PathType Container)) {
        throw "No existe la carpeta de datos: $DataRoot"
    }

    $directorioLogs = Join-Path $DataRoot "logs"

    New-Item `
        -ItemType Directory `
        -Path $directorioLogs `
        -Force |
        Out-Null

    $fecha = Get-Date -Format "yyyyMMdd-HHmmss"

    $archivoRespaldo = Join-Path `
        $directorioLogs `
        "permisos-servicios-$fecha.txt"

    # --------------------------------------------------------
    # PREPARAR TODOS LOS SERVICIOS ANTES DE MODIFICARLOS
    # --------------------------------------------------------

    $serviciosPreparados = @()

    foreach ($servicio in $Servicios) {

        $servicioWindows = Get-Service `
            -Name $servicio `
            -ErrorAction SilentlyContinue

        if (-not $servicioWindows) {
            Write-Host "Servicio todavía no instalado: $servicio" `
                -ForegroundColor Yellow
            continue
        }

        $sddlOriginal = Obtener-Sddl -Servicio $servicio

        $sddlNuevo = Agregar-PermisosServicio `
            -Sddl $sddlOriginal `
            -Sids $sids

        $serviciosPreparados += [PSCustomObject]@{
            Nombre       = $servicio
            SddlOriginal = $sddlOriginal
            SddlNuevo    = $sddlNuevo
        }
    }

    if ($serviciosPreparados.Count -eq 0) {
        throw "No se ha encontrado ningún servicio instalado que configurar."
    }

    # --------------------------------------------------------
    # GUARDAR RESPALDO ANTES DE MODIFICAR
    # --------------------------------------------------------

    $respaldo = New-Object System.Collections.Generic.List[string]

    $respaldo.Add("MiProyectoERP - RESPALDO DE PERMISOS DE SERVICIOS")
    $respaldo.Add("Fecha: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')")
    $respaldo.Add("Equipo: $env:COMPUTERNAME")
    $respaldo.Add("Usuario: $($identidad.Name)")
    $respaldo.Add("")

    foreach ($elemento in $serviciosPreparados) {
        $respaldo.Add("SERVICIO: $($elemento.Nombre)")
        $respaldo.Add("SDDL ORIGINAL: $($elemento.SddlOriginal)")
        $respaldo.Add("")
    }

    [System.IO.File]::WriteAllLines(
        $archivoRespaldo,
        $respaldo.ToArray(),
        (New-Object System.Text.UTF8Encoding($false))
    )

    # --------------------------------------------------------
    # APLICAR PERMISOS
    # --------------------------------------------------------

    $serviciosModificados = New-Object System.Collections.Generic.List[object]

    try {

        foreach ($elemento in $serviciosPreparados) {

            Write-Host ""
            Write-Host "Comprobando permisos: $($elemento.Nombre)" `
                -ForegroundColor Cyan

            if ($elemento.SddlNuevo -ne $elemento.SddlOriginal) {

                Ejecutar-SC -Argumentos @(
                    "sdset",
                    $elemento.Nombre,
                    $elemento.SddlNuevo
                ) | Out-Null

                $serviciosModificados.Add($elemento)
            }

            # Verificar siempre, incluso si ya estaban configurados.
            $sddlVerificado = Obtener-Sddl -Servicio $elemento.Nombre

            foreach ($sid in $sids) {

                if (-not (Test-PermisosServicio `
                    -Sddl $sddlVerificado `
                    -Sid $sid
                )) {
                    throw "No se pudo verificar el permiso de inicio para $sid en $($elemento.Nombre)."
                }
            }

            Write-Host "Permisos verificados: $($elemento.Nombre)" `
                -ForegroundColor Green
        }
    }
    catch {

        $errorOriginal = $_.Exception.Message

        Write-Host ""
        Write-Host "ERROR. RESTAURANDO LOS SERVICIOS MODIFICADOS..." `
            -ForegroundColor Red

        # Restaurar en orden inverso para evitar dejar cambios parciales.
        for ($i = $serviciosModificados.Count - 1; $i -ge 0; $i--) {

            $elemento = $serviciosModificados[$i]

            try {
                Ejecutar-SC -Argumentos @(
                    "sdset",
                    $elemento.Nombre,
                    $elemento.SddlOriginal
                ) | Out-Null

                Write-Host "Permisos originales restaurados: $($elemento.Nombre)" `
                    -ForegroundColor Yellow
            }
            catch {
                Write-Host "ATENCIÓN: No se pudo restaurar $($elemento.Nombre): $($_.Exception.Message)" `
                    -ForegroundColor Red
            }
        }

        throw $errorOriginal
    }

    # --------------------------------------------------------
    # RESUMEN
    # --------------------------------------------------------

    Write-Host ""
    Write-Host "PERMISOS DE SERVICIOS CONFIGURADOS" `
        -ForegroundColor Green

    Write-Host ""
    Write-Host "Cuentas autorizadas:" -ForegroundColor Cyan

    foreach ($cuenta in $cuentas) {
        Write-Host " - $cuenta"
    }

    Write-Host ""
    Write-Host "Permisos concedidos:"
    Write-Host " - Consultar estado."
    Write-Host " - Interrogar servicio."
    Write-Host " - Iniciar servicio."

    Write-Host ""
    Write-Host "No se conceden permisos para detener o reconfigurar servicios."
    Write-Host ""
    Write-Host "Respaldo de seguridad: $archivoRespaldo"
}
catch {
    Write-Host ""
    Write-Host "ERROR AL CONFIGURAR PERMISOS:" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red

    throw
}

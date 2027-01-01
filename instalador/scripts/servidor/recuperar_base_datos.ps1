#requires -Version 5.1
[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$InstallRoot,[Parameter(Mandatory=$true)][string]$DataRoot,[Parameter(Mandatory=$true)][string]$BackupFile,[switch]$ConfirmRestore)
Set-StrictMode -Version 2.0
$ErrorActionPreference="Stop"
function Read-EnvFile([string]$Path){
 $v=@{};foreach($line in Get-Content -LiteralPath $Path){$s=([string]$line).Trim();if(-not $s -or $s.StartsWith("#")){continue};if($s -match '^([A-Za-z_][A-Za-z0-9_]*)=(.*)$'){$x=$Matches[2].Trim();if($x.Length -ge 2 -and (($x.StartsWith('"') -and $x.EndsWith('"')) -or ($x.StartsWith("'") -and $x.EndsWith("'")))){$x=$x.Substring(1,$x.Length-2)};$v[$Matches[1]]=$x}};return $v
}
function Invoke-SqlRestore([string]$Client,[string]$Cnf,[string]$SqlFile){
 $psi=New-Object System.Diagnostics.ProcessStartInfo;$psi.FileName=$Client;$psi.Arguments='--defaults-extra-file="'+$Cnf+'" --protocol=tcp';$psi.UseShellExecute=$false;$psi.CreateNoWindow=$true;$psi.RedirectStandardInput=$true;$psi.RedirectStandardOutput=$true;$psi.RedirectStandardError=$true
 $p=New-Object System.Diagnostics.Process;$p.StartInfo=$psi;if(-not $p.Start()){throw "No se pudo iniciar el cliente SQL."};$outTask=$p.StandardOutput.ReadToEndAsync();$errTask=$p.StandardError.ReadToEndAsync()
 try{$s=[IO.File]::OpenRead($SqlFile);try{$s.CopyTo($p.StandardInput.BaseStream)}finally{$s.Dispose()}}finally{$p.StandardInput.Close()}
 $p.WaitForExit();$err=$errTask.Result;if($p.ExitCode -ne 0){throw "Falló la restauración SQL ($($p.ExitCode)): $err"}
}
try{
 $id=[Security.Principal.WindowsIdentity]::GetCurrent();$pr=New-Object Security.Principal.WindowsPrincipal($id);if(-not $pr.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){throw "Se necesitan permisos de administrador."}
 $InstallRoot=[IO.Path]::GetFullPath($InstallRoot).TrimEnd('\');$DataRoot=[IO.Path]::GetFullPath($DataRoot).TrimEnd('\')
 $ei=[IO.Path]::GetFullPath((Join-Path $env:ProgramFiles "MiProyectoERP")).TrimEnd('\');$ed=[IO.Path]::GetFullPath((Join-Path $env:ProgramData "MiProyectoERP")).TrimEnd('\')
 if(-not [string]::Equals($InstallRoot,$ei,[StringComparison]::OrdinalIgnoreCase)){throw "InstallRoot no coincide con la ruta oficial."};if(-not [string]::Equals($DataRoot,$ed,[StringComparison]::OrdinalIgnoreCase)){throw "DataRoot no coincide con la ruta protegida."}
 $br=[IO.Path]::GetFullPath((Join-Path $DataRoot "backups")).TrimEnd('\')+'\';$BackupFile=[IO.Path]::GetFullPath($BackupFile);if(-not $BackupFile.StartsWith($br,[StringComparison]::OrdinalIgnoreCase)){throw "La copia debe estar en DataRoot\backups."};if(-not (Test-Path -LiteralPath $BackupFile -PathType Leaf)){throw "No existe la copia SQL."}
 $mp="$BackupFile.json";if(-not (Test-Path -LiteralPath $mp -PathType Leaf)){throw "Falta el manifiesto."};$m=Get-Content -LiteralPath $mp -Raw|ConvertFrom-Json -ErrorAction Stop;$hash=(Get-FileHash -LiteralPath $BackupFile -Algorithm SHA256).Hash.ToLowerInvariant();$size=(Get-Item -LiteralPath $BackupFile).Length
 if($m.formato -ne 1 -or $m.sha256 -ne $hash -or [long]$m.tamano_bytes -ne $size){throw "La copia no supera la verificación SHA-256/tamaño."}
 $envFile=Join-Path $DataRoot ".env";$erpFile=Join-Path $DataRoot "erp.json";if(-not (Test-Path -LiteralPath $envFile -PathType Leaf) -or -not (Test-Path -LiteralPath $erpFile -PathType Leaf)){throw "Falta .env o erp.json."}
 $e=Read-EnvFile $envFile;$c=Get-Content -LiteralPath $erpFile -Raw|ConvertFrom-Json -ErrorAction Stop;$engine=([string]$c.motor).ToLowerInvariant()
 if($engine -notin @("mariadb","mysql") -or $m.motor -ne $engine -or $m.base_datos -ne $e.DB_NAME){throw "El motor o la base de datos de la copia no coinciden."}
 foreach($k in @("DB_HOST","DB_PORT","DB_NAME","DB_USER","DB_PASSWORD")){if(-not $e.ContainsKey($k) -or [string]::IsNullOrWhiteSpace([string]$e[$k])){throw "Falta $k en .env."}};if($e.DB_HOST -ne "127.0.0.1"){throw "Solo se admite la base de datos local."}
 if(-not $ConfirmRestore){throw "Operación cancelada. Repite con -ConfirmRestore para solicitar confirmación explícita."}
 Write-Host "ATENCIÓN: se reemplazará la base de datos actual; se perderán cambios posteriores a esta copia." -ForegroundColor Yellow;Write-Host "Copia: $BackupFile";Write-Host "SHA-256: $hash"
 $answer=Read-Host "Escribe exactamente RESTAURAR BASE DE DATOS para continuar";if($answer -cne "RESTAURAR BASE DE DATOS"){throw "Confirmación no válida. No se ha restaurado nada."}
 $app=Get-Service -Name "MiProyectoERP" -ErrorAction SilentlyContinue;if($null -ne $app -and $app.Status -ne "Stopped"){Stop-Service -Name "MiProyectoERP" -Force -ErrorAction Stop;(Get-Service "MiProyectoERP").WaitForStatus([ServiceProcess.ServiceControllerStatus]::Stopped,[TimeSpan]::FromSeconds(60))}
 $db=if($engine -eq "mariadb"){"MiProyectoERP-MariaDB"}else{"MiProyectoERP-MySQL"};Start-Service -Name $db -ErrorAction Stop;(Get-Service $db).WaitForStatus([ServiceProcess.ServiceControllerStatus]::Running,[TimeSpan]::FromSeconds(60))
 $root=if($engine -eq "mariadb"){Join-Path $InstallRoot "mariadb\mariadb-11.4.14-winx64"}else{Join-Path $InstallRoot "mysql\mysql-8.4.13.1-winx64"};$client=Join-Path $root "bin\mysql.exe";if(-not (Test-Path -LiteralPath $client -PathType Leaf) -and $engine -eq "mariadb"){$client=Join-Path $root "bin\mariadb.exe"};if(-not (Test-Path -LiteralPath $client -PathType Leaf)){throw "No se encuentra el cliente SQL."}
 $cnf=Join-Path $DataRoot ("secrets\recuperacion-"+[Guid]::NewGuid().ToString("N")+".cnf");$nl=[Environment]::NewLine;$body="[client]"+$nl+"user=$($e.DB_USER)"+$nl+"password=$($e.DB_PASSWORD)"+$nl+"host=$($e.DB_HOST)"+$nl+"port=$($e.DB_PORT)"+$nl+"protocol=tcp"+$nl
 try{[IO.File]::WriteAllText($cnf,$body,(New-Object System.Text.UTF8Encoding($false)));& "$env:SystemRoot\System32\icacls.exe" $cnf "/inheritance:r" "/grant:r" "*S-1-5-18:F" "*S-1-5-32-544:F"|Out-Null;if($LASTEXITCODE -ne 0){throw "No se pudo proteger el archivo temporal de credenciales."};Invoke-SqlRestore -Client $client -Cnf $cnf -SqlFile $BackupFile}
 finally{$body=$null;if(Test-Path -LiteralPath $cnf){Remove-Item -LiteralPath $cnf -Force -ErrorAction SilentlyContinue}}
 Write-Host "Base de datos restaurada. El servicio web permanece detenido; comprueba el ERP antes de iniciarlo." -ForegroundColor Green;Write-Host "El motor de base de datos permanece encendido."
}catch{Write-Host "ERROR DE RECUPERACIÓN: $($_.Exception.Message)" -ForegroundColor Red;throw}

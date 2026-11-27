<#
Arrête l'instance PostgreSQL locale de WorkAdapt.

  .\scripts\stop-db.ps1
#>
param()

$ErrorActionPreference = 'Stop'

$pgHome = Join-Path $env:LOCALAPPDATA 'workadapt\pg16\pgsql'
$data = Join-Path $env:LOCALAPPDATA 'workadapt\pgdata'
$ctl = Join-Path $pgHome 'bin\pg_ctl.exe'

if (-not (Test-Path $ctl)) {
    Write-Output "PostgreSQL portable introuvable : rien à arrêter."
    exit 0
}

& $ctl -D $data status *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Output "PostgreSQL n'est pas démarré."
    exit 0
}

& $ctl -D $data -m fast stop
Write-Output "PostgreSQL arrêté."

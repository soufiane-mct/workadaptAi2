<#
Démarre l'instance PostgreSQL locale de WorkAdapt (installation portable).

  .\scripts\start-db.ps1

L'instance écoute sur le port 5433 : la 5432 est déjà occupée par une autre
installation PostgreSQL présente sur cette machine.
#>
param(
    [int]$Port = 5433
)

$ErrorActionPreference = 'Stop'

$pgHome = Join-Path $env:LOCALAPPDATA 'workadapt\pg16\pgsql'
$data = Join-Path $env:LOCALAPPDATA 'workadapt\pgdata'
$ctl = Join-Path $pgHome 'bin\pg_ctl.exe'

if (-not (Test-Path $ctl)) {
    throw "PostgreSQL portable introuvable dans $pgHome. Voir backend\README.md."
}

if (-not (Test-Path (Join-Path $data 'PG_VERSION'))) {
    throw "Base non initialisée dans $data. Voir backend\README.md."
}

& $ctl -D $data status *> $null
if ($LASTEXITCODE -eq 0) {
    Write-Output "PostgreSQL est déjà démarré (port $Port)."
    exit 0
}

& $ctl -D $data -l (Join-Path $data 'server.log') -o "-p $Port" start
if ($LASTEXITCODE -ne 0) {
    Get-Content (Join-Path $data 'server.log') -Tail 20
    throw "Démarrage de PostgreSQL impossible."
}

Write-Output "PostgreSQL démarré sur le port $Port."

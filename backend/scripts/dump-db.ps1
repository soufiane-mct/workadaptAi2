<#
Sauvegarde la base WorkAdapt (structure et données) dans un fichier SQL.

  .\scripts\dump-db.ps1                    # backend\backup\workadapt-AAAA-MM-JJ.sql
  .\scripts\dump-db.ps1 -Destination C:\sauvegardes\workadapt.sql

Les données vivent dans %LOCALAPPDATA%\workadapt\pgdata, hors du dépôt :
ce script est le filet de sécurité avant toute manipulation de la base.
#>
param(
    [string]$Destination,
    [switch]$SchemaOnly
)

$ErrorActionPreference = 'Stop'

$backendRoot = Split-Path -Parent $PSScriptRoot
$pgBin = Join-Path $env:LOCALAPPDATA 'workadapt\pg16\pgsql\bin'
$pgDump = Join-Path $pgBin 'pg_dump.exe'

if (-not (Test-Path $pgDump)) {
    Write-Output "pg_dump introuvable à $pgDump"
    exit 1
}

if (-not $Destination) {
    $folder = Join-Path $backendRoot 'backup'
    New-Item -ItemType Directory -Force -Path $folder | Out-Null
    $Destination = Join-Path $folder ("workadapt-{0}.sql" -f (Get-Date -Format 'yyyy-MM-dd'))
}

$env:PGPASSWORD = 'workadapt_dev'
$arguments = @(
    '-h', 'localhost',
    '-p', '5433',
    '-U', 'workadapt',
    '-d', 'workadapt',
    '--no-owner',
    '--no-privileges',
    '--clean',
    '--if-exists',
    '-f', $Destination
)
if ($SchemaOnly) {
    $arguments += '--schema-only'
}

Write-Output "Sauvegarde vers $Destination ..."
& $pgDump @arguments
if ($LASTEXITCODE -ne 0) {
    Write-Output "Échec de la sauvegarde (code $LASTEXITCODE)."
    exit $LASTEXITCODE
}

$taille = (Get-Item $Destination).Length
Write-Output ("Sauvegarde terminée : {0} ({1:N0} octets)." -f $Destination, $taille)
Write-Output 'Restauration : psql -h localhost -p 5433 -U workadapt -d workadapt -f <fichier.sql>'

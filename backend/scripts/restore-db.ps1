<#
Restaure une sauvegarde SQL dans une base PostgreSQL.

  .\scripts\restore-db.ps1 -File .\backup\workadapt-2026-12-12.sql
  .\scripts\restore-db.ps1 -File .\backup\workadapt.sql -Database workadapt_test -Force

La restauration est **destructive** : la sauvegarde produite par
`dump-db.ps1` contient les ordres de suppression et de recréation. Le
script refuse donc de restaurer dans une base existante sans `-Force`,
et il s'arrête au premier ordre en erreur (`ON_ERROR_STOP=1`) : une
restauration à moitié faite ne passe jamais pour une restauration
réussie.

À l'issue de la restauration, le script contrôle le résultat : nombre de
tables présentes et version du schéma enregistrée par Alembic.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$File,
    [string]$Database = 'workadapt',
    [int]$Port = 5433,
    [string]$User = 'workadapt',
    [switch]$Force
)

$ErrorActionPreference = 'Stop'

$backendRoot = Split-Path -Parent $PSScriptRoot
$pgBin = Join-Path $env:LOCALAPPDATA 'workadapt\pg16\pgsql\bin'
$psql = Join-Path $pgBin 'psql.exe'

if (-not (Test-Path $psql)) {
    Write-Output "psql introuvable à $psql"
    exit 1
}

if (-not (Test-Path $File)) {
    Write-Output "Fichier de sauvegarde introuvable : $File"
    exit 1
}

# Un nom de base est injecté dans une commande SQL : il ne peut contenir
# que des caractères alphanumériques et le tiret bas.
if ($Database -notmatch '^[A-Za-z_][A-Za-z0-9_]*$') {
    Write-Output "Nom de base invalide : $Database"
    exit 1
}

$env:PGPASSWORD = 'workadapt_dev'

function Invoke-Psql {
    param(
        [Parameter(Mandatory = $true)][string]$DatabaseName,
        [Parameter(Mandatory = $true)][string]$Query
    )
    & $psql -h localhost -p $Port -U $User -d $DatabaseName -tAc $Query
    return $LASTEXITCODE
}

$code = Invoke-Psql -DatabaseName 'postgres' -Query "SELECT 1 FROM pg_database WHERE datname = '$Database'"
if ($code -ne 0) {
    Write-Output "Connexion impossible à l'instance PostgreSQL (port $Port)."
    exit $code
}

$existe = (& $psql -h localhost -p $Port -U $User -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '$Database'")

if ("$existe".Trim() -eq '1' -and -not $Force) {
    Write-Output "La base $Database existe déjà : la restauration remplacerait son contenu."
    Write-Output "Relancez avec -Force si c'est bien l'intention."
    exit 1
}

if ("$existe".Trim() -ne '1') {
    Write-Output "Création de la base $Database ..."
    & $psql -h localhost -p $Port -U $User -d postgres -c "CREATE DATABASE `"$Database`""
    if ($LASTEXITCODE -ne 0) {
        Write-Output "Création de la base impossible (code $LASTEXITCODE)."
        exit $LASTEXITCODE
    }
}

Write-Output "Restauration de $File dans $Database ..."
& $psql -h localhost -p $Port -U $User -d $Database -v ON_ERROR_STOP=1 -q -f $File
if ($LASTEXITCODE -ne 0) {
    Write-Output "Échec de la restauration (code $LASTEXITCODE). La base est peut-être partielle."
    exit $LASTEXITCODE
}

$tables = (& $psql -h localhost -p $Port -U $User -d $Database -tAc "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'").Trim()
Write-Output ("Restauration terminée : {0} table(s) publique(s) dans {1}." -f $tables, $Database)

$version = & $psql -h localhost -p $Port -U $User -d $Database -tAc "SELECT version_num FROM alembic_version LIMIT 1" 2>$null
if ($LASTEXITCODE -eq 0 -and "$version".Trim() -ne '') {
    Write-Output ("Version du schéma enregistrée : {0}." -f "$version".Trim())
    Write-Output 'Contrôle : .\scripts\update-db.ps1 -Verifier'
} else {
    Write-Output "Version du schéma enregistrée : inconnue (table alembic_version absente)."
}

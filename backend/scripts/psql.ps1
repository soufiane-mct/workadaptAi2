<#
Ouvre un client psql sur la base WorkAdapt.

  .\scripts\psql.ps1
  .\scripts\psql.ps1 -Database workadapt_test
#>
param(
    [string]$Database = 'workadapt',
    [int]$Port = 5433
)

$ErrorActionPreference = 'Stop'

$pgHome = Join-Path $env:LOCALAPPDATA 'workadapt\pg16\pgsql'
$psql = Join-Path $pgHome 'bin\psql.exe'

if (-not (Test-Path $psql)) {
    throw "PostgreSQL portable introuvable dans $pgHome."
}

$env:PGPASSWORD = 'workadapt_dev'
& $psql -h 127.0.0.1 -p $Port -U workadapt -d $Database

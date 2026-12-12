<#
Installe l'instance PostgreSQL portable comme service Windows.

  .\scripts\install-db-service.ps1              # installe (PowerShell administrateur)
  .\scripts\install-db-service.ps1 -Remove      # désinstalle le service

Le service est enregistré avec `pg_ctl register`, démarré automatiquement,
et surveillé par le superviseur Windows : en cas d'arrêt inattendu, il
redémarre trois fois, avec une minute d'attente entre chaque tentative.

Droits requis : un PowerShell **élevé** est nécessaire pour enregistrer
un service. Le service est exécuté par le compte local système, qui doit
avoir accès au répertoire de données.

Ports : l'instance WorkAdapt écoute sur 5433, la 5432 étant déjà occupée
par une autre installation PostgreSQL sur les machines de démonstration.
#>
param(
    [string]$ServiceName = 'WorkAdaptPostgreSQL',
    [int]$Port = 5433,
    [string]$DataDirectory = "$env:LOCALAPPDATA\workadapt\pgdata",
    [switch]$Remove
)

$ErrorActionPreference = 'Stop'

$pgHome = Join-Path $env:LOCALAPPDATA 'workadapt\pg16\pgsql'
$ctl = Join-Path $pgHome 'bin\pg_ctl.exe'

if (-not (Test-Path $ctl)) {
    throw "PostgreSQL portable introuvable dans $pgHome. Voir backend\README.md."
}

if ($Remove) {
    Write-Output "Désinstallation du service $ServiceName ..."
    & $ctl unregister -N $ServiceName
    if ($LASTEXITCODE -ne 0) {
        throw "Désinstallation impossible (code $LASTEXITCODE)."
    }
    Write-Output "Service $ServiceName désinstallé."
    exit 0
}

if (-not (Test-Path (Join-Path $DataDirectory 'PG_VERSION'))) {
    throw "Base non initialisée dans $DataDirectory. Voir backend\README.md."
}

$deja = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
if ($deja) {
    Write-Output "Le service $ServiceName existe déjà."
    Write-Output "Utilisez -Remove pour le désinstaller avant de le réinstaller."
    exit 0
}

$admin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)
if (-not $admin) {
    throw "L'enregistrement d'un service exige un PowerShell administrateur."
}

Write-Output "Enregistrement du service $ServiceName (port $Port) ..."
& $ctl register -N $ServiceName -D $DataDirectory -S auto -o "-p $Port"
if ($LASTEXITCODE -ne 0) {
    throw "Enregistrement du service impossible (code $LASTEXITCODE)."
}

# Le superviseur Windows redémarre le service en cas d'échec : une base
# qui tombe ne doit pas rester down jusqu'à l'intervention d'un humain.
& sc.exe failure $ServiceName reset= 86400 actions= restart/60000/restart/60000/restart/60000 | Out-Null
& sc.exe failureflag $ServiceName 1 | Out-Null
& sc.exe description $ServiceName "Base PostgreSQL de WorkAdapt AI (mono-entreprise)" | Out-Null

Start-Service -Name $ServiceName
Write-Output "Service $ServiceName installé et démarré."
Write-Output "  .\scripts\stop-db.ps1 pour l'arrêter, .\scripts\start-db.ps1 pour le relancer."

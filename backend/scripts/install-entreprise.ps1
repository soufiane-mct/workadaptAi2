<#
Installe une nouvelle entreprise sur une base PostgreSQL.

  .\scripts\install-entreprise.ps1 -Nom "Entreprise SA" -EmailAdmin admin@exemple.fr
  .\scripts\install-entreprise.ps1 -Nom "Entreprise SA" -EmailAdmin admin@exemple.fr -CreerBase -Base workadapt_sa

Le script fait, dans l'ordre : création de la base si demandé, migrations
Alembic, création de l'organisation, écriture de la version initiale du
catalogue, provisionnement du compte administrateur, puis écriture du
fichier `.env` de l'installation (avec un secret de signature **généré**,
jamais une valeur par défaut).

Le mot de passe provisoire est affiché **une seule fois** : il doit être
changé à la première connexion. Ni la base, ni le journal d'audit, ni le
fichier `.env` n'en conservent la version en clair.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$Nom,
    [Parameter(Mandatory = $true)]
    [string]$EmailAdmin,
    [string]$Base = 'workadapt',
    [string]$EnvFile,
    [string]$NomAdmin,
    [switch]$CreerBase,
    [switch]$ForceSecret
)

$ErrorActionPreference = 'Stop'

$backendRoot = Split-Path -Parent $PSScriptRoot

$python = Join-Path $backendRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    $python = 'python'
}

if (-not $EnvFile) {
    $EnvFile = Join-Path $backendRoot '.env'
}

$arguments = @(
    '-m', 'tools.install_entreprise_t9',
    '--nom', $Nom,
    '--email-admin', $EmailAdmin,
    '--base', $Base,
    '--env', $EnvFile
)
if ($NomAdmin) {
    $arguments += @('--nom-admin', $NomAdmin)
}
if ($CreerBase) {
    $arguments += '--creer-base'
}
if ($ForceSecret) {
    $arguments += '--forcer-secret'
}

Push-Location $backendRoot
try {
    & $python @arguments
    $code = $LASTEXITCODE
}
finally {
    Pop-Location
}

if ($code -ne 0) {
    Write-Output "Installation unsuccessful (code $code)."
    exit $code
}

Write-Output ""
Write-Output "Installation de « $Nom » terminée."
Write-Output "Pensez à renseigner GROQ_API_KEY dans $EnvFile avant de lancer les agents."

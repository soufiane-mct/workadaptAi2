<#
Démarre la base WorkAdapt puis ouvre pgAdmin 4 avec la carte de connexion.

  .\scripts\open-pgadmin.ps1

Carte de connexion à saisir dans pgAdmin (Add New Server) :

    Host     : localhost
    Port     : 5433
    Database : workadapt
    User     : workadapt
    Password : workadapt_dev
#>
param()

$ErrorActionPreference = 'Stop'

$backendRoot = Split-Path -Parent $PSScriptRoot
$pgAdmin = 'C:\Program Files\PostgreSQL\18\pgAdmin 4\runtime\pgAdmin4.exe'

Write-Output 'Démarrage de PostgreSQL WorkAdapt...'
& (Join-Path $PSScriptRoot 'start-db.ps1')

Write-Output ''
Write-Output 'Connexion à saisir dans pgAdmin :'
Write-Output '  Host     : localhost'
Write-Output '  Port     : 5433'
Write-Output '  Database : workadapt'
Write-Output '  User     : workadapt'
Write-Output '  Password : workadapt_dev'
Write-Output ''

if (Test-Path $pgAdmin) {
    Start-Process $pgAdmin
    Write-Output "pgAdmin 4 ouvert depuis $pgAdmin"
} else {
    Write-Output "pgAdmin 4 non trouvé à l'emplacement attendu ($pgAdmin)."
    Write-Output 'Ouvre pgAdmin depuis le menu Démarrer, puis ajoute la connexion ci-dessus.'
}

Write-Output "Dossier du backend : $backendRoot"

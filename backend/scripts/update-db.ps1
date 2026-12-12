<#
Met à jour le schéma de la base : monte les migrations, ou redescend.

  .\scripts\update-db.ps1                       # applique toutes les migrations
  .\scripts\update-db.ps1 -Verifier             # applique, puis contrôle la dérive
  .\scripts\update-db.ps1 -Rollback -Steps 1    # redescend d'une version

Le contrôle de dérive (`alembic check`) est systématique après une
montée : il compare le schéma réel au code, et signale toute migration
manquante. Une dérive n'est pas un détail : c'est une base que le
prochain déploiement ne saura pas mettre à jour.

L'URL de la base vient de `backend\.env` (variable `DATABASE_URL`), sauf
si `-DatabaseUrl` en impose une autre.

Avant toute modification, l'état courant du schéma est affiché : c'est
le point de retour, et il doit être connu.
#>
param(
    [string]$Revision = 'head',
    [switch]$Rollback,
    [int]$Steps = 1,
    [switch]$Verifier,
    [string]$DatabaseUrl
)

$ErrorActionPreference = 'Stop'

$backendRoot = Split-Path -Parent $PSScriptRoot

$python = Join-Path $backendRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    $python = 'python'
}

if ($DatabaseUrl) {
    $env:DATABASE_URL = $DatabaseUrl
}

Push-Location $backendRoot
try {
    Write-Output 'État du schéma avant opération :'
    & $python -m alembic current
    if ($LASTEXITCODE -ne 0) {
        throw "Lecture de l'état du schéma impossible (code $LASTEXITCODE)."
    }

    if ($Rollback) {
        if ($Steps -lt 1) {
            throw 'Le nombre de versions à redescendre doit être au moins 1.'
        }
        $cible = '-{0}' -f $Steps
        Write-Output "Descente de $cible version(s) ..."
        & $python -m alembic downgrade $cible
    } else {
        Write-Output "Montée vers $Revision ..."
        & $python -m alembic upgrade $Revision
    }
    if ($LASTEXITCODE -ne 0) {
        throw "Opération de schéma impossible (code $LASTEXITCODE)."
    }

    Write-Output ''
    Write-Output 'État du schéma après opération :'
    & $python -m alembic current
    if ($LASTEXITCODE -ne 0) {
        throw "Lecture de l'état du schéma impossible (code $LASTEXITCODE)."
    }

    if (-not $Rollback -or $Verifier) {
        Write-Output ''
        Write-Output 'Contrôle de dérive entre le code et le schéma :'
        & $python -m alembic check
        if ($LASTEXITCODE -ne 0) {
            Write-Output 'Dérive détectée : le code et le schéma ne correspondent plus.'
            exit $LASTEXITCODE
        }
        Write-Output 'Aucune dérive : le schéma correspond au code.'
    }
}
finally {
    Pop-Location
}

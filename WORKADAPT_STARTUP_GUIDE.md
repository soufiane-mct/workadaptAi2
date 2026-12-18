# WORKADAPT AI — GUIDE DE DÉMARRAGE

Guide **exécutable** : chaque commande ci-dessous a été exécutée sur la machine de
référence (`C:\Users\LENOVO\Desktop\workadapt-agent`). Les ports sont ceux de cette
installation : **PostgreSQL 5433**, **API 8010**, **interface 4200**.

> Aucun secret n'est reproduit ici. Les valeurs de développement sont dans
> `backend/.env.example` ; le fichier `backend/.env` réel n'est **jamais** écrasé par
> une procédure de ce guide.

---

## 0. Vue d'ensemble : ce qui doit tourner

| Composant | Nécessaire pour | Sans lui |
|---|---|---|
| **PostgreSQL 16** (port 5433) | tout | l'API ne démarre pas |
| **API FastAPI** (port 8010) | l'interface en mode serveur | aucune donnée réelle |
| **Worker** (`python -m app.worker`) | l'IA, la veille, l'analyse quotidienne, la purge de rétention | les travaux restent « en attente » sans explication |
| **Interface Angular** | l'écran | — |
| **Collecteur local** (poste) | la collecte d'activité | la fiche se limite aux déclarations |

```
Navigateur ──► Interface Angular (4200) ──► API FastAPI (8010) ──► PostgreSQL (5433)
                                          ▲
                                          └── Worker (processus dédié) ──► Groq / Brave / Tavily
```

---

## 1. Prérequis

| Élément | Version vérifiée | Vérification |
|---|---|---|
| Python | 3.12 | `python --version` |
| Node.js | 26.x | `node --version` |
| PostgreSQL | 16 **portable** (sans droits admin, sans Docker) | `%LOCALAPPDATA%\workadapt\pg16\pgsql\bin\pg_ctl.exe` |
| Environnement backend | `backend\.venv` | `backend\.venv\Scripts\python.exe --version` |

Installation initiale de l'environnement Python (une seule fois) :

```powershell
cd C:\Users\LENOVO\Desktop\workadapt-agent\backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env      # ne pas écraser un .env existant
```

---

## 2. Démarrage complet, pas à pas

### 2.1 Base de données

```powershell
cd C:\Users\LENOVO\Desktop\workadapt-agent\backend
.\scripts\start-db.ps1            # port 5433 ; « déjà démarré » si elle l'est
```

Installation **définitive** comme service Windows (nécessite un **PowerShell
élevé** — droit administrateur) :

```powershell
# PowerShell administrateur
cd C:\Users\LENOVO\Desktop\workadapt-agent\backend
.\scripts\install-db-service.ps1
Get-Service WorkAdaptPostgreSQL     # doit afficher : Running
```

### 2.2 Schéma et jeu de démonstration

```powershell
cd C:\Users\LENOVO\Desktop\workadapt-agent\backend
.\.venv\Scripts\python.exe -m alembic upgrade head      # état attendu : d1e2f3a4b567 (head)
.\.venv\Scripts\python.exe -m alembic check             # attendu : « No new upgrade operations detected »
.\.venv\Scripts\python.exe -m app.db.seed                # jeu de démonstration (mot de passe Demo2026!)
```

`alembic upgrade head` est **idempotent** : appliqué sur une base à jour, il ne fait
rien. La migration `d1e2f3a4b567` ajoute deux colonnes (`revoked_at`,
`revoked_reason`) sur `certificates` — elle est additive et réversible.

### 2.3 API

```powershell
cd C:\Users\LENOVO\Desktop\workadapt-agent\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8010
```

Contrôles :

```powershell
Invoke-RestMethod http://localhost:8010/health    # base, worker, LLM, quotas — sans secret
Invoke-RestMethod http://localhost:8010/docs      # documentation OpenAPI
```

`/health` interroge **réellement** la base. Un worker arrêté y apparaît comme arrêté :
c'est le signal à surveiller.

### 2.4 Worker — avec supervision (recommandé)

```powershell
cd C:\Users\LENOVO\Desktop\workadapt-agent
.\backend\.venv\Scripts\python.exe scripts\supervise_worker.py
```

Le superviseur relance le worker s'il s'arrête (backoff borné), arrête proprement sur
`Ctrl+C`, et écrit son journal dans `logs\worker-superviseur.log`.

Options utiles :

```powershell
python scripts\supervise_worker.py --duree-max-s 3600        # arrêt au bout d'une heure
python scripts\supervise_worker.py --relances-max 5          # abandon après 5 relances
python scripts\supervise_worker.py --log-file logs\worker.log
```

Lancer le worker **sans** superviseur (dépannage) :

```powershell
cd C:\Users\LENOVO\Desktop\workadapt-agent\backend
.\.venv\Scripts\python.exe -m app.worker
```

### 2.5 Interface

Trois modes, trois commandes — **ils ne se ressemblent pas** :

| Commande | Mode produit | Usage |
|---|---|---|
| `npm run start` | serveur local (API `http://127.0.0.1:8010/api/v1`) | développement, configuration `server` par défaut |
| `npm run start:server` | serveur local (API `http://127.0.0.1:8010/api/v1`) | développement sur données réelles |
| `npm run start:demo` | démonstration | vitrine autonome, sans serveur |
| `npm run build` | serveur + cookie httpOnly (configuration `production` → `environment.deploiement.ts`) | build opérationnel conforme |
| `npm run build:deploiement` | serveur + cookie httpOnly | **build livré à un client** (construit + contrôlé) |
| `npm run build:demo` | démonstration | vitrine hors ligne, refusée par le contrôle si livrée |

```powershell
cd C:\Users\LENOVO\Desktop\workadapt-agent\frontend
npm install                       # une seule fois
npm run start:server              # http://localhost:4200
```

### 2.6 Build livré (et son contrôle)

```powershell
cd C:\Users\LENOVO\Desktop\workadapt-agent\frontend
npm run build:deploiement
```

Cette commande **construit puis contrôle** l'artefact : si le bundle produit ne porte
pas le marqueur `DEPLOIEMENT`, la commande échoue. Un build de démonstration
(`npm run build:demo`) porte `DEMONSTRATION` : le contrôle le refuse (code 1) et
il ne peut donc pas être livré par la commande documentée. `npm run build` utilise
la même configuration de déploiement (`production` → `environment.deploiement.ts`).

Contrôle manuel d'un artefact déjà construit :

```powershell
node ..\scripts\check-build.mjs --dist dist\frontend
```

---

## 3. Comptes de démonstration

Créés par `python -m app.db.seed` (mot de passe : `Demo2026!`).

| Rôle | Adresse | Ce qu'il peut faire |
|---|---|---|
| Collaborateur | `soufiane.mechta@workadapt.demo` | parcours personnel, évaluation, certificats, PDF, vérification |
| Encadrant | `ahmed.elfellah@workadapt.demo` | validations, équipe (consentement de partage exigé) |
| Administrateur | `yassine.berrada@workadapt.demo` | validation des rôles, agents, audit, **révocation de certificat** |

> Le compte administrateur seedé n'exige pas de double authentification en
> développement. En production (`MFA_REQUIRED_ROLES=ADMIN,RH`), l'activation du second
> facteur est obligatoire : sans elle, le compte n'accède à aucun espace métier.

Connexion en ligne de commande :

```powershell
$login = Invoke-RestMethod -Method Post http://localhost:8010/api/v1/auth/login `
  -ContentType 'application/json' `
  -Body '{"email":"yassine.berrada@workadapt.demo","password":"Demo2026!"}'
$entetes = @{ Authorization = "Bearer $($login.access_token)" }

# État réel des agents
Invoke-RestMethod http://localhost:8010/api/v1/admin/agents/etat -Headers $entetes
```

---

## 4. Parcours de démonstration recommandé (10 minutes)

1. **Connexion** collaborateur : `soufiane.mechta@workadapt.demo` / `Demo2026!`.
2. **Tableau de bord** : vérifier que les compétences affichent leur source
   (`DECLARED`, `OBSERVED`, `ASSESSED`, `CERTIFIED`) et qu'un niveau « non évalué »
   reste vide — jamais `0`.
3. **Une épreuve** : l'en-tête affiche le badge d'origine. Si l'agent est indisponible,
   un bandeau explique que **les règles du serveur restent appliquées** (barème et
   correction inchangés).
4. **Certificat** : après réussite, ouvrir « Mes certificats » → numéro de série
   `WA-AAAA-NNNNNN` → **Télécharger l'attestation PDF** → le document s'ouvre.
5. **Vérification** : dans « Mes certificats », saisir le numéro de série →
   `Certificat valide`.
6. **Révocation** : se connecter en administrateur, ouvrir la liste des
   certificats, révoquer avec un motif → la vérification passe alors à
   `Certificat révoqué`, et le journal d'audit porte la décision.
7. **Agents IA** (administrateur) : la page affiche la **file réelle** ; sans travail
   en attente, les agents sont « Au repos » avec un taux de succès vide — pas de
   chiffre inventé.
8. **Rapports RH** : « Générer l'export » puis « Télécharger le CSV » → le fichier
   s'ouvre, anonymisé.
9. **Mode démonstration** : `npm run build:demo` puis servir `dist/frontend` → le badge
   « Démonstration » est visible en haut de l'écran.

---

## 5. Collecteur local (optionnel)

Le collecteur n'est **pas modifié** par le backend : il suffit de l'activer.

```powershell
cd C:\Users\LENOVO\Desktop\workadapt-agent\backend
.\.venv\Scripts\python.exe -m app.db.device --email soufiane.mechta@workadapt.demo
```

La commande affiche le `sync_token` **une seule fois** (le serveur n'en conserve que
l'empreinte SHA-256). Le jeton ne s'écrit jamais dans un fichier : il passe par
l'environnement.

```powershell
# data\config.local.json (non versionné par Git)
{
  "sync": {
    "enabled": true,
    "endpoint": "http://127.0.0.1:8010/api/v1/collecte/evenements"
  }
}

$env:WORKADAPT_TOKEN = "<jeton affiché par la commande ci-dessus>"
cd C:\Users\LENOVO\Desktop\workadapt-agent
python .\workadapt_agent.py --config .\data\config.local.json
```

Installation comme tâche planifiée (utilisateur courant) :

```powershell
cd C:\Users\LENOVO\Desktop\workadapt-agent
.\scripts\build_windows.ps1        # produit dist\workadapt-agent.exe
.\scripts\install_windows.ps1
```

---

## 6. Exploitation : sauvegarde, restauration, mise à jour

```powershell
cd C:\Users\LENOVO\Desktop\workadapt-agent\backend

.\scripts\dump-db.ps1                                   # -> backend\backup\workadapt-AAAA-MM-JJ.sql
.\scripts\update-db.ps1 -Verifier                       # monte les migrations puis contrôle la dérive
.\scripts\restore-db.ps1 -File .\backup\workadapt-2026-12-13.sql -Database workadapt_test -Force
```

**La restauration est destructive** : le script refuse de restaurer dans une base
existante sans `-Force`, et s'arrête au premier ordre en erreur. Avant toute mise en
production, la preuve de restauration doit être jouée sur une base jetable :

```powershell
.\.venv\Scripts\python.exe -m tools.verif_restauration_t9
```

Cette commande crée deux bases temporaires, sauvegarde, restaure, compare, puis
supprime les bases temporaires. **Aucune base de travail n'est touchée.**

---

## 7. Tests et vérifications

```powershell
# Backend — suite complète (800 tests, ~18 min)
cd C:\Users\LENOVO\Desktop\workadapt-agent\backend
.\.venv\Scripts\python.exe -m pytest -q --tb=line -p no:cacheprovider

# Frontend — lint, tests, build livré
cd ..\frontend
npm run lint
npm run test:ci
npm run build:deploiement

# Secrets et dérive de schéma
cd ..\backend
.\.venv\Scripts\python.exe -m tools.scan_secrets_t9
.\.venv\Scripts\python.exe -m alembic check
```

> Les tests backend utilisent la base `workadapt_test`, **distincte** de la base de
> développement. Ne jamais lancer deux suites pytest en parallèle sur cette machine :
> elles se disputeraient la même base.

---

## 8. Dépannage

| Symptôme | Cause probable | Action |
|---|---|---|
| `Can't locate revision` / erreur de migration | base pointée vers une autre URL | vérifier `DATABASE_URL` dans `backend/.env`, puis `alembic current` |
| L'API démarre mais `/health` échoue | PostgreSQL arrêté | `.\scripts\start-db.ps1` |
| `401` sur `/api/v1/...` | session expirée ou rôle non validé | se reconnecter ; un compte non validé n'accède à aucun espace métier |
| Les travaux d'agents restent « en attente » | worker arrêté | `scripts\supervise_worker.py` ; vérifier `/health` |
| L'interface affiche « Mode démo » alors qu'on attend le serveur | mauvais build (vitrine `demo`) | `npm run build:deploiement` ou `npm run start:server` (et non `npm run build:demo`) |
| Le build livré est refusé | artefact de démonstration | `node ..\scripts\check-build.mjs --dist dist\frontend` pour comprendre |
| « IA indisponible » sur une épreuve | pas de clé, quota atteint, ou `LLM_ALLOW_REAL_DATA=false` avec données réelles | c'est le **comportement attendu** ; les règles du serveur restent appliquées |
| Erreur CORS | origine non déclarée | `CORS_ORIGINS` doit contenir l'origine exacte du frontend |

---

## 9. Arrêt

```powershell
# Interface et API : Ctrl+C dans chaque fenêtre
# Worker : Ctrl+C (le superviseur arrête l'enfant proprement)
# Base :
cd C:\Users\LENOVO\Desktop\workadapt-agent\backend
.\scripts\stop-db.ps1
```

---

## 10. Mise en production — les cinq points qui ne s'improvisent pas

1. **Secret de signature** : `JWT_SECRET` doit être aléatoire (≥ 32 caractères).
   `JWT_SECRET` de développement **fait refuser le démarrage** hors développement.
2. **Mode de session** : `AUTH_MODE=cookie` — le navigateur ne détient aucun jeton.
   `AUTH_MODE=bearer` **fait refuser le démarrage** en production.
3. **Double authentification** : `MFA_REQUIRED_ROLES=ADMIN,RH` et une clé Fernet
   dédiée (`MFA_ENCRYPTION_KEY`) ; la garde de démarrage refuse une configuration
   qui ne couvre ni l'administrateur ni les RH.
4. **Origine CORS explicite** : une origine locale est refusée en production.
5. **Service de base** : `.\scripts\install-db-service.ps1` en PowerShell élevé, puis
   `Get-Service WorkAdaptPostgreSQL` doit afficher `Running`.

La configuration complète, variable par variable, se trouve dans
**`WORKADAPT_ENVIRONMENT_CONFIGURATION.md`**.

---

*Guide conforme à l'état du dépôt au 2026-12-13. En cas d'écart avec
`backend/README.md`, ce guide fait foi pour les commandes de démarrage et de
supervision du worker.*

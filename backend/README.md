# WorkAdapt AI — backend

API du produit WorkAdapt AI et base PostgreSQL. Ce dossier est indépendant du
collecteur Python de la racine (`workadapt_agent.py`, `workadapt/`, `tests/`,
`data/`), qui n'est jamais modifié par le backend.

## Stack

| Élément | Choix |
| --- | --- |
| API | FastAPI (Python 3.12), documentation OpenAPI sur `/docs` |
| Base | PostgreSQL 16 (SQLAlchemy 2, migrations Alembic) |
| Auth | Argon2id + JWT (HS256) + jeton de rafraîchissement opaque |
| Qualité | ruff, mypy, pytest, `alembic check` |

## Base de données locale

PostgreSQL 16 est installé **en version portable**, sans droits administrateur
et sans Docker, dans `%LOCALAPPDATA%\workadapt\`. Le port **5433** est utilisé
car le port 5432 est déjà occupé par une autre installation PostgreSQL de la
machine.

```powershell
cd backend
.\scripts\start-db.ps1          # démarre l'instance (port 5433)
.\scripts\stop-db.ps1           # l'arrête
.\scripts\psql.ps1              # client SQL interactif
.\scripts\open-pgadmin.ps1      # démarre la base et ouvre pgAdmin 4
```

| Élément | Valeur |
| --- | --- |
| Base de développement | `workadapt` |
| Base de test | `workadapt_test` |
| Utilisateur | `workadapt` / `workadapt_dev` |
| Données | `%LOCALAPPDATA%\workadapt\pgdata` |
| Journal serveur | `%LOCALAPPDATA%\workadapt\pgdata\server.log` |

### Carte de connexion (pgAdmin, DBeaver, TablePlus…)

| Champ | Valeur |
| --- | --- |
| Host | `localhost` (ou `127.0.0.1`) |
| Port | **5433** |
| Database | `workadapt` (ou `workadapt_test`) |
| Username | `workadapt` |
| Password | `workadapt_dev` |

L'instance n'écoute que sur la boucle locale : `listen_addresses =
'127.0.0.1,::1'` est explicitement fixé dans `postgresql.conf`.

`DATABASE_URL` et `TEST_DATABASE_URL` sont lus depuis l'environnement (voir
`.env.example`). Les migrations sont versionnées dans `migrations/versions/` ;
`alembic check` doit rester silencieux après toute modification de modèle.

## API et environnement

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item .env.example .env

alembic upgrade head            # crée le schéma
python -m app.db.seed           # jeu de démonstration
uvicorn app.main:app --reload   # http://localhost:8000
```

- API : `http://localhost:8000`
- Documentation générée : `http://localhost:8000/docs`
- Santé : `http://localhost:8000/health` (interroge réellement la base)

## Authentification (B1)

Le serveur est l'autorité sur le rôle : le frontend ne peut plus l'usurper. Un
jeton d'accès JWT court (15 min) accompagne un jeton de rafraîchissement opaque
(30 jours) **dont seule l'empreinte SHA-256 est stockée**. Chaque
rafraîchissement fait pivoter le couple et révoque immédiatement le jeton
utilisé.

| Route | Accès | Effet |
| --- | --- | --- |
| `POST /api/v1/auth/register` | public | Crée le compte, attribue l'identifiant métier aux collaborateurs, journalise l'inscription et ouvre une session |
| `POST /api/v1/auth/login` | public | Vérifie le mot de passe (Argon2id) et ouvre une session |
| `POST /api/v1/auth/refresh` | public | Renvoie un couple de jetons et révoque le précédent |
| `POST /api/v1/auth/logout` | authentifié | Révoque le jeton de rafraîchissement du compte connecté |
| `GET /api/v1/auth/me` | authentifié | Renvoie le compte et le rôle **décidé par la base** |
| `GET /api/v1/admin/comptes` | `ADMIN` | Annuaire des comptes |
| `POST /api/v1/admin/comptes/{id}/valider-role` | `ADMIN` | Valide le rôle du compte et journalise la décision |

Règles appliquées côté serveur :

- le mot de passe n'est **jamais** stocké en clair (Argon2id, sel par compte) ;
- la politique exige au moins 10 caractères, une lettre et un chiffre ;
- l'adresse e-mail est normalisée en minuscules et unique ;
- un rôle refusé renvoie `403`, une session absente ou expirée renvoie `401` ;
- les inscriptions et validations de rôle alimentent le journal d'audit.

> En démonstration, l'inscription accorde le rôle demandé : il porte la mention
> `role_source = SELF` et attend une validation d'administrateur. Un compte
> provisionné par la plateforme porte `DEMO`, un rôle validé porte `ADMIN` avec
> sa date de validation.

Pour essayer :

```powershell
$login = Invoke-RestMethod -Method Post http://localhost:8000/api/v1/auth/login `
  -ContentType 'application/json' `
  -Body '{"email":"yassine.berrada@workadapt.demo","password":"Demo2026!"}'

Invoke-RestMethod http://localhost:8000/api/v1/auth/me `
  -Headers @{ Authorization = "Bearer $($login.access_token)" }
```

## Commandes

```powershell
ruff check .
ruff format --check .
mypy app
pytest
alembic check
```

## Schéma (26 tables)

| Domaine | Tables |
| --- | --- |
| Identité | `users`, `refresh_tokens`, `devices` |
| Profil | `employee_profiles`, `consents`, `consent_events` |
| Compétences | `skills`, `skill_estimates`, `skill_estimate_history`, `skill_gaps`, `evidence` |
| Collecte | `collection_runs`, `collection_events`, `data_sources` |
| Formation | `training_requests`, `programs`, `training_progress`, `step_evidence` |
| Évaluation | `evaluations`, `evaluation_records`, `certificates`, `remediations` |
| Pilotage | `notifications`, `audit_entries`, `kpi_snapshots`, `tech_signals` |

Invariants garantis par le schéma :

- toute table métier porte `employee_id` et son index : le filtrage par
  propriétaire se fait en SQL ;
- `skill_gaps.gap` est une **colonne calculée** par PostgreSQL
  (`GREATEST(0, target_level - current_level)`), jamais saisie ;
- `programs.pass_score` porte le **seuil par programme** (75/100 par défaut) ;
- `collection_events.event_id` est unique : l'ingestion déduplique ;
- scores et niveaux sont contraints entre 0 et 100.

## Comptes de démonstration (seed)

| Rôle | Adresse | Mot de passe |
| --- | --- | --- |
| Employé | `soufiane.mechta@workadapt.demo` | `Demo2026!` (ou `SEED_PASSWORD`) |
| Superviseur | `ahmed.elfellah@workadapt.demo` | idem |
| RH | `kawtar.souiyah@workadapt.demo` | idem |
| Administrateur | `yassine.berrada@workadapt.demo` | idem |

Le jeu de données reprend les six compétences, leurs écarts et les 13 KPI de
la démonstration frontend, afin que le passage en mode serveur affiche les
mêmes chiffres.

## Portée actuelle

Le schéma, la migration initiale, la sonde de santé et le seed sont en place.
L'authentification serveur (inscription, connexion, sessions, gardes par rôle)
est branchee depuis l'incrément B1. Les routers métier (profil, compétences,
ingestion du collecteur) et le raccordement du frontend (`apiMode: 'server'`)
arrivent dans les incréments B2 à B7.

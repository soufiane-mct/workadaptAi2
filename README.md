# WorkAdapt

Ce dépôt contient deux composants volontairement indépendants :

- `frontend/` : produit de démonstration Angular, autonome, persistant dans le
  navigateur et entièrement en français ;
- la racine et `server/` : agent de collecte Python et serveur d'ingestion,
  conservés dans leur périmètre propre.

## Frontend Angular — démonstration du produit

```powershell
cd frontend
npm ci
npm start
```

L'application est disponible sur `http://localhost:4200`.

Validation complète (lint, tests, build et recette navigateur) :

```powershell
cd frontend
npm run verify
```

L'application est aussi livrable en image statique nginx :

```powershell
docker build -t workadapt-frontend .\frontend
docker run --rm -p 8080:80 workadapt-frontend
```

La CI GitHub Actions (`.github/workflows/frontend-ci.yml`) rejoue lint, tests,
build et recette e2e sur chaque modification de `frontend/`.

Une seconde CI (`.github/workflows/integration-ci.yml`) vérifie le **mode
serveur** contre une API réelle, sur une base PostgreSQL neuve : migrations,
jeu de démonstration, API démarrée, recette d'API (63 contrôles), recette du
collecteur vers l'API (20 contrôles), build serveur et recette navigateur
(33 contrôles).

Elle couvre la collecte permanente, la détection d'écarts, sept formats de
formation, cinq méthodes d'évaluation après la formation, le score pondéré sur
100, la certification interne après réussite et la reprise non bloquante après
échec.

Les espaces collaborateurs sont persistés et isolés par `employeeId` ; les
comptes, la session et les données sont conservés localement. Les vues RH
sont agrégées, le journal d'audit et l'annuaire sont réservés à
l'administrateur, et l'approbation des parcours au superviseur.

Les actions destinées au futur backend passent par le port `WorkAdaptApi`
(`frontend/src/app/core/api/`) : l'adaptateur de démonstration est actif et
l'adaptateur HTTP est prêt, mais désactivé par `environment.apiMode`.

L'API PostgreSQL du produit vit dans `backend/` : c'est elle qui prend la main
au raccordement, pas le collecteur Python. Celui-ci reste un agent de
collecte, et n'est pas le backend de la démonstration frontend.

### Mode serveur (API réelle)

Le frontend se branche sur l'API dans une cible de build dédiée :

```powershell
cd frontend
npm run start:server     # développement sur http://localhost:4200
npm run build:server     # build livrable branchée sur l'API
```

L'API doit tourner sur `http://127.0.0.1:8010` et la build serveur doit être
servie sur `http://localhost:4200` (seule origine autorisée par le CORS du
backend). Dans ce mode, la session, les compétences, les écarts, les parcours,
les épreuves, les certificats, les notifications, le journal d'audit et les
indicateurs RH proviennent de l'API ; le serveur est l'autorité, l'interface
n'affiche que ce qu'elle reçoit.

Le mode serveur se vérifie par deux recettes versionnées :

```powershell
cd backend
python scripts/recette_api.py        # 63 contrôles d'API
python scripts/recette_collector.py  # 20 contrôles du collecteur vers l'API

cd ..\frontend
npm run build:server
npm run e2e:server                  # 33 contrôles navigateur
```

La recette du collecteur attend une base neuve : les relevés sont dédupliqués
par `event_id`, un rejeu sur une base déjà peuplée est donc compté comme
doublon. Pour repartir de zéro, relancez `python -m app.db.seed --force`.

Le mode démonstration reste la référence par défaut : il fonctionne sans
serveur et sans base de données.

### Ce qui est réellement branché, et ce qui reste simulé

Le backend **appelle un modèle de langue** : **Groq**, unique fournisseur du V1.
L'appel part **uniquement du worker** (`python -m app.worker`), jamais du service
HTTP : un pic d'interface ne déclenche aucune génération. La clé vit dans
`backend/.env` (`GROQ_API_KEY`) et n'est jamais exposée à l'interface. Par défaut,
`LLM_ALLOW_REAL_DATA=false` : **tant que la rétention zéro (ZDR) du compte Groq n'est
pas prouvée, seuls des contenus synthétiques sont envoyés**, et le flux de données RH
réelles reste bloqué. Chaque agent produit un contenu validé par un **schéma strict** ;
le serveur conserve, corrige, atteste et publie — un agent ne prend aucune décision.

**Branché sur des données réelles** (mode serveur) : la synchronisation du
collecteur et sa déduplication, l'exposition et la déclaration des compétences,
les écarts et leur déficit calculé par PostgreSQL, les faits observés rendus
avec chaque écart, la recommandation des formats de formation, les curriculum,
les documents d'épreuve, la correction (couverture réelle des notions
attendues, pondérée par les critères du programme), la preuve d'étape, la
certification, les KPI et les agrégats RH — et le retrait de consentement avec
révocation immédiate des jetons.

**Branché par un agent** (traces dans `agent_runs`, version de prompt et empreintes
conservées) : lecture sourcée d'un CV, relance d'entretien contextuelle, curriculum
personnalisé, composition d'épreuve, dossier de certification, inférence d'écart et
propositions de veille. Le mode dégradé (clé absente, quota atteint, panne
fournisseur) sert un **repli déterministe explicitement étiqueté**.

**Encadrant direct et cloisonnement** : un collaborateur a au plus un encadrant
direct (`users.manager_id`, nullable, `ON DELETE SET NULL`). Le rattachement est
une décision d'administration (`PUT /api/v1/admin/comptes/{user_id}/encadrant`),
jamais une déduction. Les espaces d'encadrement — file de validation, suivi
d'équipe, lecture d'une demande, certificats, notifications — sont filtrés par
équipe **par le serveur**. Le rôle canonique reste `MANAGER` : il n'existe aucun
rôle `SUPERVISOR`. Détail :
[README du backend, section C4](backend/README.md#encadrement-direct-et-cloisonnement-des-espaces-c4).

**Simulé, statique ou non branché** (démonstration hors ligne) : le tuteur
socratique (templates), le statut des agents et des workflows (jeux de
démonstration figés), et la veille technologique **de l'espace collaborateur**
(jeu de démonstration). En mode serveur, le profil et l'entretien consomment
l'API réelle : l'analyse du CV et la relance viennent du worker, et l'écran
« Origine des résultats » dit quel agent a produit quoi. La veille
**d'administration**, elle, est branchée sur le serveur (propositions `PENDING`,
revue humaine, catalogue versionné). L'adaptateur `HttpWorkAdaptApi`
(`/ai/profile`, `/collection/initial|run|retry`) est **conservé** : tous ses
appelants sont masqués en mode serveur, et il constitue le point d'entrée prévu
d'un futur service d'inférence.

Le détail, fichier par fichier, est dans
[le README du backend](backend/README.md#fonctions-danalyse--ce-qui-est-réel-ce-qui-est-simulé).

Documentation :

- [README du frontend](frontend/README.md)
- [Guide de démonstration](frontend/docs/guide-demo.md)
- [Matrice des rôles et de la propriété des données](frontend/docs/matrice-roles-ownership.md)
- [Traçabilité des exigences](frontend/docs/tracabilite.md)

## Backend API et base de données

Le dossier `backend/` contient l'API FastAPI et le schéma PostgreSQL du
produit. PostgreSQL 16 y est installé en version portable : aucun Docker et
aucun droit administrateur ne sont nécessaires.

```powershell
cd backend
.\scripts\start-db.ps1
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item .env.example .env
alembic upgrade head
python -m app.db.seed
uvicorn app.main:app --port 8010 --reload
```

- API : `http://localhost:8010` — documentation `/docs`, santé `/health` ;
- PostgreSQL 16 sur le port **5433** (le 5432 est déjà occupé sur cette
  machine) : bases `workadapt` (développement) et `workadapt_test` (tests).

> Le port 8010 est retenu pour l'API parce que le port 8000 est déjà occupé sur
> cette machine.

Le frontend est branché sur cette API dans une cible de build dédiée
(`npm run build:server`) : session, données du rôle, curriculum, épreuves,
certificats, notifications, journal d'audit et agrégats RH proviennent de
l'API. Il conserve son mode démonstration autonome, utilisable sans serveur.
Le serveur prend en charge l'authentification (B1), l'espace collaborateur et
la collecte permanente (B2/B3), la formation (B4), l'évaluation et la
certification (B5), les notifications, le journal d'audit, les agrégats RH et
les 13 KPI calculés (B6) ; le raccordement des écrans au serveur
(`apiMode: 'server'`) est l'incrément B7, la vérification continue de ce
raccordement — recettes versionnées et CI d'intégration — l'incrément B8, et
l'approbation administrative des inscriptions l'incrément B9.

Les incréments de la phase critique s'appuient sur cette base :

| Incrément | Contenu |
| --- | --- |
| C1 | Collecteur permanent raccordé à l'API réelle : CLI de provisionnement de poste, jeton de synchronisation opaque, déduplication des relevés |
| C2 | Événements du collecteur branchés sur l'analyse des compétences : exposition, déclaration et vérification distinguées ; purge volontaire auditée |
| C3 | Derniers maillons du parcours branchés, et état des fonctions « IA » documenté sans complaisance |
| C4 | Encadrant direct (`users.manager_id`) et cloisonnement des espaces d'encadrement par équipe |

### Approbation administrative des inscriptions (B9)

Une inscription ouvre une session, mais le rôle demandé reste **en attente** :
aucun espace métier n'est accessible tant qu'un administrateur ne l'a pas
validé. L'écran `/compte-en-attente` l'annonce, la zone d'administration
affiche une pastille « N en attente » et un bandeau de validation.

- Deux niveaux : la racine plateforme approuve tous les rôles, y compris un
  compte administrateur ; un administrateur validé approuve les rôles
  collaborateur, encadrant et RH, mais jamais un compte administrateur ;
- l'auto-approbation est impossible ;
- un refus exige un motif (5 à 400 caractères) : le compte est désactivé et le
  motif est présenté à la personne concernée à sa connexion.

Le premier administrateur d'une installation se provisionne en ligne de
commande :

```powershell
cd backend
python -m app.db.admin --email admin@exemple.fr --password "MotDePasse2026!"
```

La commande refuse de s'exécuter si un administrateur existe déjà, sauf
option `--force` qui réinitialise le compte concerné. Chaque décision est
journalisée dans l'audit.

- [README du backend](backend/README.md)

## Agent de collecte Python

Agent de collecte d'activité **autonome et multi-plateforme**. Aucune dépendance
à ActivityWatch : l'agent lit directement l'OS. Windows est pleinement
implémenté ; macOS est best-effort (PyObjC + permissions), Linux est un stub.

## Démarrage (Windows)

```powershell
python .\workadapt_agent.py
```

Aucune dépendance externe pour l'agent (stdlib Python uniquement).

Résumé et export hors ligne :

```powershell
python .\workadapt_agent.py --summary
python .\workadapt_agent.py --export-csv
python .\workadapt_agent.py --export-csv C:\exports\workadapt.csv
python .\workadapt_agent.py --doctor
```

`--doctor` vérifie l'OS, les permissions, la fenêtre courante, l'idle, les
hooks, les chemins et les catalogues.

## Configuration

Tout est dans `config.json` :

- `poll_interval_seconds` : fréquence d'échantillonnage (défaut 1 s)
- `idle_threshold_seconds` : seuil d'inactivité « afk » (défaut 180 s)
- `output_file` / `database_file` / `log_file` : sorties (`data/`)
- `catalogs` : dossier des catalogues métier (`catalogs/`)
- `role` : profil **déclaré** (`development`, `accounting`, `audit`, `hr`,
  `sales`, `support`, `design`, `marketing`, `management`, `operations`,
  `legal`, `general`)
- `collect` : `window`, `idle`, `session`, `tools`, `documents`, `tasks`,
  `domains` (opt-in), `files`, `programming_language`,
  `keyboard_metrics` / `mouse_metrics` (opt-in, agrégats seulement)
- `privacy` : voir ci-dessous
- `sync` : upload vers un serveur (voir plus bas)

### Confidentialité (`privacy`)

- `redact_titles` : remplace le titre par `[redacted]`
- `exclude_apps` : apps ignorées (voir `drop_excluded_apps`)
- `drop_excluded_apps` : `true` = aucun événement ; `false` = app anonymisée
  (`[excluded]`, sans titre ni enrichissement)
- `exclude_domains` : retire des domaines des événements
- `hash_paths` : hache le nom de fichier (SHA-256 tronqué) ; sinon nom brut
- `rotate_daily` : un fichier JSONL par jour (`workadapt_events_v3-YYYY-MM-DD`)
- `retention_days` : purge auto des lignes SQLite et des fichiers anciens

Aucune frappe, aucun texte, aucune capture d'écran, aucun presse-papiers.

## Catalogues (éditables sans code)

- `catalogs/apps.json` : app → outil, éditeur, **domaines métier multiples**
- `catalogs/documents.json` : extension → type de document
- `catalogs/domains.json` : domaine web → outil SaaS / domaine (opt-in)
- `catalogs/roles.json` : rôle → domaines attendus

## Données collectées

Chaque `window_activity` contient : app, outil, éditeur, domaines, catégorie,
durée, statut, `document` (type, extension, nom haché), `work_context`
(domaines, tâches, confiance), `programming_language`, `role` (déclaré, inféré,
confiance), `context` (OS, écrans, session) et, si activé, `input`
(clés/clics/mouvements agrégés).

`idle_status` enregistre les périodes actives/inactives. Le résumé quotidien
(`data/workadapt_summary_daily.json`) agrège temps par outil, domaine, tâche,
rôle et langage.

## Sync vers l'API WorkAdapt (port 8010)

Le point d'entrée du produit est l'API FastAPI du dossier `backend/` :

```
POST http://127.0.0.1:8010/api/v1/collecte/evenements
```

Ce n'est **pas** le petit serveur local décrit plus bas (port 8787), qui est un
utilitaire hors produit.

### 1. Enregistrer le poste et obtenir son jeton de synchronisation

Chaque poste émetteur possède son propre jeton opaque, stocké **haché** côté
serveur et délivré **une seule fois** :

```powershell
cd backend
python -m app.db.device --email soufiane.mechta@workadapt.demo
```

La commande affiche le `sync_token` et l'identifiant du poste. Options :
`--device-id` (par défaut : `sha256(nom de la machine)[:16]`, identique à celui
calculé par le collecteur), `--label`, `--platform` et `--force` (ré-émission
du jeton d'un poste déjà enregistré). Un refus est motivé : compte inconnu,
inactif, rôle non validé ou absence d'espace collaborateur.

### 2. Activer la synchronisation, sans modifier le fichier livré

`config.json` reste livré avec `"sync": {"enabled": false, "endpoint": ""}` :
**la synchronisation est désactivée par défaut**. Elle s'active avec un
fichier de configuration local, non versionné par Git :

```json
// data/config.local.json
{
  "sync": {
    "enabled": true,
    "endpoint": "http://127.0.0.1:8010/api/v1/collecte/evenements"
  }
}
```

Le jeton ne s'écrit **jamais** dans un fichier : il passe par l'environnement.

```powershell
$env:WORKADAPT_TOKEN = "<jeton affiché par la commande ci-dessus>"
python .\workadapt_agent.py --config .\data\config.local.json
```

### 3. Ce que garantit le raccordement

- **Consentement** : sans consentement de collecte actif côté serveur,
  l'ingestion est refusée (`403`). Le retrait du consentement est immédiat :
  les jetons de poste sont révoqués, le collecteur reçoit alors `401`, et les
  écarts d'exposition sont suspendus — rien n'est effacé.
- **Analyse honnête** : une activité observée **ne prouve jamais** une
  maîtrise. Elle crée au mieux une compétence « non évaluée » (affichée
  « Niveau non évalué », jamais `0`) et un écart sans déficit. Seules la
  formation et l'évaluation produisent un niveau vérifié.
- **Dédoublonnage** : les doublons sont éliminés côté serveur par `event_id`.
- **Reprise** : l'upload reprend après coupure via un curseur SQLite local.
- **Cloisonnement** : le collaborateur et son poste sont déterminés par le
  jeton, jamais par un paramètre de la requête.
- **Purge volontaire** : `DELETE /api/v1/profil/collecte` efface les données
  brutes de collecte du collaborateur et rend un compte rendu. Les
  consentements, l'audit, les niveaux vérifiés, l'historique de formation et
  les certificats sont conservés ; le poste reste listé mais son jeton est
  révoqué. L'opération est journalisée.

### Nettoyage local du poste

La copie brute de l'activité reste sur le poste (`data/agent_state.db`,
`data/workadapt_events_v3*.jsonl`) : le serveur ne peut pas l'effacer. Pour
supprimer cette copie locale après avoir révoqué le poste côté serveur :

```powershell
# 1) Arrêter le collecteur (Ctrl+C dans le terminal lancé)
# 2) Effacer l'état local et les journaux d'événements
Remove-Item .\data\agent_state.db, .\data\agent_state.db-wal, .\data\agent_state.db-shm -ErrorAction SilentlyContinue
Remove-Item .\data\workadapt_events_v3*.jsonl -ErrorAction SilentlyContinue
# 3) Le fichier de configuration local reste : il ne contient aucune donnée personnelle
```

La rétention locale par défaut reste de 30 jours (`config.json`, champ
`privacy.retention_days`), appliquée par le collecteur.

### Serveur local d'ingestion (utilitaire hors produit)

Serveur d'ingestion de secours (stdlib, zéro dépendance), conservé pour un
usage local autonome. **Il n'est pas utilisé par le produit WorkAdapt AI** :
ni par l'API, ni par l'interface, ni par l'intégration continue.

```powershell
python -m server.app --host 127.0.0.1 --port 8787
```

Endpoints :

- `GET /` ou `/dashboard` — tableau de bord HTML (`.?token=...` si auth)
- `POST /api/v1/events` — `{"schema_version": 3, "events": [...]}`
- `GET /api/v1/summary?day=YYYY-MM-DD`
- `GET /api/v1/export.csv?day=YYYY-MM-DD` — export CSV
- `GET /api/v1/events?day=YYYY-MM-DD`
- `GET /health`

Production : TLS + token.

```powershell
$env:WORKADAPT_TOKEN = "change-me"
python -m server.app --host 0.0.0.0 --port 8787 --cert server.crt --key server.key
```

## Exécution autonome (Windows)

```powershell
# 1) Construire l'exécutable (PyInstaller)
powershell -ExecutionPolicy Bypass -File .\scripts\build_windows.ps1

# 2) Installer au démarrage de session (Tâche planifiée)
powershell -ExecutionPolicy Bypass -File .\scripts\install_windows.ps1

# Variante : installer mais laisser désactivé (puis activer manuellement)
powershell -ExecutionPolicy Bypass -File .\scripts\install_windows.ps1 -Disabled

# Désinstaller
powershell -ExecutionPolicy Bypass -File .\scripts\uninstall_windows.ps1
```

Placez `config.json` et `catalogs/` à côté de l'exécutable pour personnaliser.
Les données et logs sont écrits dans `data/` à côté de l'exécutable.

## Tests

Le dépôt embarque trois suites indépendantes.

```powershell
# Backend (API, schéma, analyse, formation, évaluation, encadrement)
cd backend
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m mypy app
.\.venv\Scripts\python.exe -m alembic check

# Frontend (interface Angular)
cd frontend
npm run test:ci
npm run lint
npm run build
npm run build:server

# Collecteur (hors produit, racine du dépôt)
python -m pip install -r requirements-dev.txt
python -m pytest
```

Deux **recettes d'intégration** exercent l'API réelle, après
`python -m app.db.seed --force` et le démarrage de l'API sur le port 8010 :

```powershell
cd backend
python scripts/recette_api.py        # 63 contrôles d'API
python scripts/recette_collector.py  # 20 contrôles du collecteur vers l'API
```

Les deux scripts n'utilisent que la bibliothèque standard. Ils annotent
chaque échec par `::error::`, lisible par l'API publique du dépôt : un
échec d'intégration continue reste donc explicite sans droit
d'administration sur les journaux du job.

## Structure

```
workadapt_agent.py           point d'entrée
config.json                  configuration
catalogs/                    apps, documents, domains, roles (JSON)
scripts/                     build / install / uninstall Windows
server/app.py                serveur d'ingestion local (hors produit)
workadapt/
  config.py                  chargement config (relatif à l'exe si figé)
  core.py                    boucle de l'agent
  logging_setup.py           logs rotatifs (data/agent.log)
  summary.py                 agrégation / résumé quotidien
  export.py                  export CSV des agrégats
  platform/                  abstraction OS (base, win32, macos, linux)
  platform/input_win32.py    hooks clavier/souris (opt-in)
  collectors/activity.py     segments fenêtre + inactivité
  enrichers/                 outils, documents, domaines, tâches, rôles, langage
  storage/store.py           SQLite (dédup, curseur sync) + JSONL rotatif
  sync/uploader.py           upload par lots avec reprise
tests/                       suite pytest
data/                        sorties (ignorées par Git)
```

## Confidentialité, sécurité et conformité

Le produit est conçu pour ne pas capturer le contenu : aucune frappe, aucun
texte, aucune capture d'écran, aucun presse-papiers. Seuls le nom de
l'application, l'outil déduit, la durée et le contexte de travail sont
enregistrés. Le backend n'appelle **aucun service sortant** pour la collecte.
Deux exceptions sont **explicites, consenties et révocables** :

- **Groq** (agents LLM) : appel uniquement depuis le worker, sur des extraits
  minimisés et pseudonymisés, après le consentement `ai_transfer` qui nomme le
  fournisseur et le transfert hors Union européenne ; **bloqué par défaut** tant
  que la rétention zéro n'est pas prouvée (`LLM_ALLOW_REAL_DATA=false`) ;
- **Brave Search / Tavily** (recherche web de la veille) : aucune donnée de
  collaborateur, seulement des requêtes d'outils ; sans clé, la passe est
  simplement indisponible.

Hors ces deux chemins, les données des collaborateurs ne quittent pas le serveur
de la plateforme. Le détail des garanties est dans `WORKADAPT_AI_DPA.md` et
`REGISTRE_DES_TRAITEMENTS.md`.

### Consentement

Deux consentements sont distincts, tous deux explicites et révocables :

| Consentement | Effet du retrait |
| --- | --- |
| **Collecte permanente** | Arrêt immédiat : plus aucun événement accepté, jetons de poste révoqués, écarts d'exposition suspendus, parcours en cours suspendu. **Rien n'est effacé.** |
| **Partage avec l'encadrant** | Les projections nominatives (suivi, résultats, certificats, notifications de l'équipe) cessent d'être visibles. L'encadrant peut encore statuer sur une demande déjà transmise. |

### Suppression des données

- **Volontaire et auditée** : `DELETE /api/v1/profil/collecte` efface les
  données brutes de collecte du collaborateur et rend un compte rendu. Sont
  **conservés** : consentements et leur historique, journal d'audit, niveaux
  vérifiés, historique de formation et d'évaluation, certificats, remédiations,
  et les lignes de poste dont le jeton est révoqué. L'opération est journalisée.
- **Locale** : la copie brute d'activité reste sur le poste ; elle s'efface
  avec les commandes de « Nettoyage local du poste » ci-dessus, après révocation
  du poste côté serveur.
- **Rétention** : `privacy.retention_days` (30 jours par défaut) purge
  localement les lignes SQLite et les fichiers anciens.

### Sécurité

- Mots de passe **hachés** (Argon2), jamais stockés ni journalisés.
- Jetons d'accès et de rafraîchissement : le rafraîchissement est **révoqué**
  à la déconnexion et à chaque rotation ; le retrait du consentement révoque
  les jetons de poste.
- Le serveur est l'**autorité** : rôle, scores, seuils, certificats,
  consentements et périmètres sont calculés côté serveur. Le navigateur ne
  décide rien et ne reçoit aucun secret.
- **Cloisonnement** : un collaborateur ne voit que ses données ; un encadrant
  ne voit que son équipe (rattachement administratif explicite) ; les vues RH
  sont agrégées et non nominatives ; le journal d'audit nominatif est réservé
  à l'administrateur.
- Aucune donnée personnelle, aucun jeton et aucun mot de passe ne figure dans
  les journaux applicatifs.
- CORS : seule l'origine `http://localhost:4200` est acceptée.

### Limites assumées

- L'interface de démonstration reste la référence par défaut : elle est
  autonome, locale au navigateur, et ses données sont fictives.
- Le backend appelle **Groq** pour les agents, sous consentement distinct
  (`ai_transfer`), dans le worker uniquement, et **pas sur des données réelles**
  tant que la ZDR n'est pas prouvée (`LLM_ALLOW_REAL_DATA=false`). Le mode
  dégradé et le repli déterministe restent fonctionnels ; `backend/README.md`
  distingue explicitement ce qui est branché, simulé ou non branché.
- Les certificats sont des documents **internes**, sans valeur réglementaire.
- La mise en production suppose l'information des employés, le recueil des
  consentements et une configuration de rétention adaptée (RGPD).

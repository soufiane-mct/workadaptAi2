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
.\scripts\dump-db.ps1           # sauvegarde la base dans backend\backup\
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

## Exploitation : installation, mise à jour, sauvegarde et restauration

Quatre commandes d'exploitation couvrent le cycle de vie d'une
installation. Elles sont **scriptées** et **répétables** : aucune ne
suppose une manipulation manuelle de la base.

### Installer une entreprise

```powershell
cd backend
.\scripts\install-entreprise.ps1 -Nom "Entreprise SA" -EmailAdmin admin@exemple.fr -CreerBase
```

L'installation :

1. crée la base si elle n'existe pas ;
2. applique les migrations Alembic ;
3. crée l'organisation de l'installation (mono-entreprise V1) ;
4. écrit la **version initiale** du catalogue des outils ;
5. provisionne le compte administrateur, avec un mot de passe provisoire
   **unique**, affiché **une seule fois** ;
6. écrit le fichier `.env` de l'installation, avec un secret de signature
   **généré** — jamais une valeur par défaut.

Le mot de passe provisoire n'existe qu'en clair dans la sortie de la
commande : la base n'en conserve que le hachage, et le journal d'audit
n'en dit rien. Il doit être changé à la première connexion.

Un secret de signature déjà personnalisé dans le `.env` n'est **jamais**
écrasé silencieusement : l'installation est refusée, et `-ForceSecret`
est nécessaire pour le faire volontairement.

L'URL de la base est reprise de la configuration de l'installation
(`DATABASE_URL`) : seule le nom de la base est remplacé. La commande
équivalente, en Python, est :

```powershell
.\.venv\Scripts\python.exe -m tools.install_entreprise_t9 --nom "Entreprise SA" --email-admin admin@exemple.fr
```

### Mettre à jour le schéma

```powershell
.\scripts\update-db.ps1              # monte toutes les migrations
.\scripts\update-db.ps1 -Verifier    # monte, puis contrôle la dérive
.\scripts\update-db.ps1 -Rollback -Steps 1   # redescend d'une version
```

L'état courant du schéma est affiché **avant** l'opération : c'est le
point de retour, et il doit être connu. Après une montée, le contrôle de
dérive (`alembic check`) est systématique : une base que le code et le
schéma ne décrivent pas de la même façon ne pourra pas être mise à jour
au prochain déploiement.

### Sauvegarder et restaurer

```powershell
.\scripts\dump-db.ps1                       # -> backend\backup\workadapt-AAAA-MM-JJ.sql
.\scripts\restore-db.ps1 -File .\backup\workadapt-2026-12-13.sql
.\scripts\restore-db.ps1 -File ... -Database workadapt_test -Force
```

La restauration est destructive : la sauvegarde contient les ordres de
suppression et de recréation. Le script refuse donc de restaurer dans
une base existante sans `-Force`, et il s'arrête au premier ordre en
erreur (`ON_ERROR_STOP=1`) : une restauration à moitié faite ne passe
jamais pour une restauration réussie.

### La preuve que la restauration fonctionne

Une sauvegarde dont la restauration n'a jamais été essayée n'est pas une
sauvegarde : c'est un fichier que l'on découvre le jour du sinistre.
L'outil suivant **fait** la restauration, sur deux bases jetables, et
compare ce qui se trouve de l'autre côté :

```powershell
.\.venv\Scripts\python.exe -m tools.verif_restauration_t9
```

Il crée deux bases `workadapt_restaure_*`, y installe un marqueur
(empreinte, nombre de lignes, somme des mesures), produit une sauvegarde
avec `pg_dump`, la restaure avec `psql`, puis compare source et cible.
Les bases jetables sont supprimées à la fin ; aucune base de travail
n'est touchée. Le test `tests/test_restauration.py` rejoue cette preuve
dans la suite de tests.

### Installer la base comme service Windows

```powershell
.\scripts\install-db-service.ps1       # PowerShell administrateur
.\scripts\install-db-service.ps1 -Remove
```

Le service est enregistré avec `pg_ctl register`, démarré
automatiquement, et surveillé par le superviseur Windows : en cas
d'arrêt inattendu, il redémarre trois fois, avec une minute d'attente
entre chaque tentative.

> L'enregistrement d'un service exige un **PowerShell élevé**. Le service
> s'exécute avec le compte local système, qui doit avoir accès au
> répertoire de données.

## API et environnement

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item .env.example .env

alembic upgrade head            # crée le schéma
python -m app.db.seed           # jeu de démonstration
uvicorn app.main:app --port 8010 --reload   # http://localhost:8010
```

- API : `http://localhost:8010`
- Documentation générée : `http://localhost:8010/docs`
- Santé : `http://localhost:8010/health` (interroge réellement la base)

> Le port **8010** est retenu parce que le port 8000 est déjà occupé sur cette
> machine. Un autre port convient, à condition de le reporter dans les
> fichiers d'environnement du frontend et dans la configuration du collecteur.

## Authentification (B1)

Le serveur est l'autorité sur le rôle : le frontend ne peut plus l'usurper. Un
jeton d'accès JWT court (15 min) accompagne un jeton de rafraîchissement opaque
(30 jours) **dont seule l'empreinte SHA-256 est stockée**. Chaque
rafraîchissement fait pivoter le couple et révoque immédiatement le jeton
utilisé.

| Route | Accès | Effet |
| --- | --- | --- |
| `POST /api/v1/auth/register` | public | Crée le compte, attribue l'identifiant métier aux collaborateurs, journalise l'inscription et ouvre une session — le rôle demandé reste **en attente** |
| `POST /api/v1/auth/login` | public | Vérifie le mot de passe (Argon2id) et ouvre une session ; un compte dont le rôle a été refusé renvoie `403` avec son motif |
| `POST /api/v1/auth/refresh` | public | Renvoie un couple de jetons et révoque le précédent |
| `POST /api/v1/auth/logout` | authentifié | Révoque le jeton de rafraîchissement du compte connecté |
| `GET /api/v1/auth/me` | authentifié | Renvoie le compte et le rôle **décidé par la base**, avec l'état de validation du rôle |
| `GET /api/v1/admin/comptes` | `ADMIN` | Annuaire des comptes |
| `GET /api/v1/admin/comptes/en-attente` | `ADMIN` | File des comptes dont le rôle demandé attend une décision, et son effectif |
| `POST /api/v1/admin/comptes/{id}/valider-role` | `ADMIN` | Valide le rôle du compte et journalise la décision |
| `POST /api/v1/admin/comptes/{id}/refuser-role` | `ADMIN` | Refuse le rôle du compte, conserve le motif et journalise la décision |
| `PUT /api/v1/admin/comptes/{id}/encadrant` | `ADMIN` | Affecte ou retire l'encadrant direct d'un collaborateur (voir « Encadrement direct ») |

Règles appliquées côté serveur :

- le mot de passe n'est **jamais** stocké en clair (Argon2id, sel par compte) ;
- la politique exige au moins 10 caractères, une lettre et un chiffre ;
- l'adresse e-mail est normalisée en minuscules et unique ;
- un rôle refusé renvoie `403`, une session absente ou expirée renvoie `401` ;
- les inscriptions, validations et refus de rôle alimentent le journal d'audit ;
- un compte dont le rôle n'est pas validé **n'accède à aucun espace métier** :
  la garde `require_validated_account` le refuse sur les routes métier, alors
  que son profil et son rôle demandé restent lisibles.

> En démonstration, l'inscription accorde le rôle demandé : il porte la mention
> `role_source = SELF` et attend une validation d'administrateur. Un compte
> provisionné par la plateforme porte `DEMO`, un rôle validé porte `ADMIN` avec
> sa date de validation.

Pour essayer :

```powershell
$login = Invoke-RestMethod -Method Post http://localhost:8010/api/v1/auth/login `
  -ContentType 'application/json' `
  -Body '{"email":"yassine.berrada@workadapt.demo","password":"Demo2026!"}'

Invoke-RestMethod http://localhost:8010/api/v1/auth/me `
  -Headers @{ Authorization = "Bearer $($login.access_token)" }
```

## Approbation administrative des inscriptions (B9)

Une inscription ouvre une session, mais le **rôle demandé reste en attente** :
aucun espace métier n'est accessible tant qu'un administrateur ne l'a pas
validé. L'écran d'attente n'annonce rien d'autre : le serveur est l'autorité.

### Modèle de confiance

| Source du rôle | Signification | Peut décider |
| --- | --- | --- |
| `SELF` | Auto-inscrit, en attente de validation | Rien |
| `DEMO` | Provisionné par la plateforme — **racine plateforme** | Tout, y compris un compte administrateur |
| `ADMIN` | Validé par un administrateur | Collaborateur, encadrant et RH — **jamais** un compte administrateur |

L'auto-approbation est impossible : la comparaison se fait sur les identifiants
des comptes, jamais sur un rôle déclaré.

### Routes

| Route | Accès | Effet |
| --- | --- | --- |
| `GET /api/v1/admin/comptes/en-attente` | `ADMIN` | File des comptes en attente et son effectif |
| `POST /api/v1/admin/comptes/{id}/valider-role` | `ADMIN` | Valide le rôle demandé (source `ADMIN`, date de validation) |
| `POST /api/v1/admin/comptes/{id}/refuser-role` | `ADMIN` | Refuse le rôle demandé (motif de 5 à 400 caractères) |

### Refus motivé

- le motif est obligatoire : de 5 à 400 caractères ;
- le motif est **vérifié avant** la désactivation : un motif invalide ne laisse
  jamais un compte désactivé sans raison ;
- le compte est désactivé et ses jetons de rafraîchissement sont révoqués ;
- le motif est conservé et **présenté à la personne à sa connexion** (`403`
  avec le motif), après vérification du mot de passe ;
- une validation ultérieure efface le motif.

### Provisionner le premier administrateur

```powershell
cd backend
python -m app.db.admin --email admin@exemple.fr --password "MotDePasse2026!"
```

Options : `--full-name`, `--department`, `--job-title` et `--force`. Le refus
est la règle : si un administrateur existe déjà, la commande s'arrête ; `--force`
réinitialise le compte concerné (mot de passe, rôle, informations). Le compte
provisionné porte la source `DEMO` : c'est la racine plateforme, seule
habilitée à valider un compte administrateur. Chaque opération est journalisée
dans l'audit.

> Le produit est mono-entreprise : aucune entité entreprise n'existe, le
> provisionnement ne porte que sur le compte et ses informations
> professionnelles.

## Espace collaborateur et collecte (B2/B3)

Le collaborateur ne lit que ses propres ressources : l'identifiant métier
provient du jeton, aucun paramètre d'URL ne peut désigner un autre collaborateur.

| Route | Accès | Effet |
| --- | --- | --- |
| `GET /api/v1/profil` | `EMPLOYEE` | Profil du collaborateur connecté |
| `PATCH /api/v1/profil` | `EMPLOYEE` | Met à jour les informations qu'il gère lui-même |
| `GET /api/v1/profil/consentements` | `EMPLOYEE` | État des deux consentements |
| `PUT /api/v1/profil/consentements` | `EMPLOYEE` | Suspend ou rétablit la collecte et le partage superviseur |
| `GET /api/v1/profil/competences` | `EMPLOYEE` | Compétences et écarts, avec l'écart calculé par PostgreSQL |
| `GET /api/v1/profil/ecarts` | `EMPLOYEE` | Écarts actionnables |
| `DELETE /api/v1/profil/collecte` | `EMPLOYEE` | Purge volontaire et auditée des données de collecte du collaborateur connecté |
| `POST /api/v1/collecte/appareils` | `EMPLOYEE` | Rattache un poste et délivre son jeton de synchronisation |
| `GET /api/v1/collecte/appareils` | `EMPLOYEE` | Postes autorisés du collaborateur |
| `POST /api/v1/collecte/evenements` | jeton de poste | Ingestion d'un lot de relevés du collecteur |
| `GET /api/v1/collecte/evenements` | `EMPLOYEE` | Fil des observations, regroupé par outil et par jour, faits de formation compris |
| `GET /api/v1/collecte/sources` | `EMPLOYEE` | Sources de collecte et leur dernier état |
| `GET /api/v1/collecte/executions` | `EMPLOYEE` | Exécutions de collecte récentes, les échecs compris |

### Raccorder le collecteur local (sans le modifier)

Le collecteur produit déjà le format attendu : **aucune modification de
`workadapt/` n'est nécessaire**. Il suffit de lui indiquer l'adresse de l'API
et le jeton du poste.

**1. Enregistrer le poste et obtenir son jeton de synchronisation**

```powershell
cd backend
python -m app.db.device --email soufiane.mechta@workadapt.demo
```

La commande rattache le poste au collaborateur et affiche son `sync_token`,
délivré **une seule fois** : le serveur n'en conserve que l'empreinte SHA-256.
Options : `--device-id` (par défaut `sha256(nom de la machine)[:16]`, valeur
identique à celle calculée par le collecteur), `--label`, `--platform` et
`--force` (ré-émission du jeton d'un poste déjà enregistré). Un refus est
motivé : compte inconnu, inactif, rôle non validé ou absence d'espace
collaborateur. Chaque opération est journalisée dans l'audit.

**2. Activer la synchronisation, sans modifier le fichier livré**

Le fichier `config.json` du dépôt reste livré avec `"sync": {"enabled":
false, "endpoint": ""}` : la synchronisation est **désactivée par défaut**.
Elle s'active avec un fichier de configuration local, non versionné par Git
(`data/config.local.json`) :

```json
{
  "sync": {
    "enabled": true,
    "endpoint": "http://127.0.0.1:8010/api/v1/collecte/evenements"
  }
}
```

Le jeton ne s'écrit **jamais** dans un fichier : il passe par l'environnement,
et le collecteur l'envoie dans l'en-tête `Authorization`.

```powershell
$env:WORKADAPT_TOKEN = "<jeton affiché par la commande ci-dessus>"
python .\workadapt_agent.py --config .\data\config.local.json
```

**3. Règles appliquées côté serveur**

- chaque poste est rattaché à un collaborateur et ne peut l'être qu'une fois ;
- seul le jeton **du poste** autorise une ingestion : un jeton de session ne
  permet pas d'écrire des relevés ;
- les relevés sont **dédupliqués** par `event_id` : un rejeu du même lot ne
  crée rien de nouveau ;
- un relevé qui déclare un autre poste que celui du jeton est rejeté et
  l'exécution est conservée avec le statut « Partielle » ;
- **sans consentement de collecte, aucun relevé n'est enregistré** (403) ;
- le **retrait** du consentement est immédiat : les jetons des postes sont
  révoqués, l'émission cesse (`401` pour le jeton révoqué) et le garde-fou
  reste actif pour un poste ré-enregistré pendant la suspension (`403`) ;
- le relevé brut est conservé intégralement ; la lecture agrégée par outil et
  par jour est calculée à la demande, sur les trente derniers jours par
  défaut (`?jours=…` pour élargir) ;
- les faits de formation réinjectés dans la collecte (preuve d'étape, fin de
  parcours, résultat d'évaluation) apparaissent dans **le même fil**, avec
  leur propre source.

**4. Nettoyage local du poste**

La copie brute de l'activité reste sur le poste (`data/agent_state.db`,
`data/workadapt_events_v3*.jsonl`) : le serveur ne peut pas l'effacer. Pour
supprimer cette copie locale après avoir révoqué le poste côté serveur,
arrêter le collecteur puis effacer ces fichiers ; le fichier de configuration
local reste, il ne contient aucune donnée personnelle. La rétention locale par
défaut reste de 30 jours.

## Analyse des compétences : exposition, déclaration, vérification

Les faits collectés alimentent le référentiel des compétences, mais **une
activité observée ne prouve jamais une maîtrise**. L'analyse (`app/services/
analysis.py`) distingue strictement cinq origines, et une compétence porte
exactement l'une d'elles :

| Source | Ce qu'elle dit | Ce qu'elle ne dit pas |
| --- | --- | --- |
| `EXPOSITION` | Un outil a été observé sur le poste | Ni niveau, ni maîtrise : le niveau affiché est **absent** (`null`) et l'interface écrit « Niveau non évalué » |
| `DECLARED` | Le collaborateur a déclaré la compétence dans son profil (outils, CV) | Ce n'est pas une vérification : le niveau retenu est prudent (30/100) et la confiance faible (0,5) |
| `OBSERVED` | Une observation documentée existe | Elle ne vaut pas évaluation : `last_assessed_at` reste vide |
| `ASSESSED` | Une évaluation a été passée | — |
| `CERTIFIED` | Une évaluation a réussi et un certificat a été délivré | — |

Règles appliquées **sans exception** :

- une exposition **ne modifie jamais** une estimation existante : ni niveau, ni
  confiance, ni source, ni date d'évaluation ;
- une exposition **ne produit jamais** de déficit numérique : l'écart
  correspondant porte la base `EXPOSITION`, et PostgreSQL lui attribue un
  déficit nul ;
- une exposition **n'écrit aucune ligne d'historique** : l'historique décrit une
  évolution vérifiée, pas la présence d'un outil ;
- si un écart **vérifié** existe déjà pour la compétence, l'exposition n'en
  ajoute pas un second : le déficit réel reste le seul déficit ;
- une exposition **ne justifie aucun parcours** : la demande de formation est
  refusée sur un écart de base `EXPOSITION` ;
- la fin d'une formation **ne dégrade jamais** un niveau atteint : le niveau
  retenu est le maximum de l'existant et de celui du curriculum, et une
  estimation `ASSESSED`/`CERTIFIED` n'est jamais reclassée ;
- l'évaluation est **autoritaire** : elle fixe le niveau, même en l'absence
  d'estimation préalable ;
- les agrégats RH (`besoins_agreges`, pertinence et réduction des écarts)
  ne retiennent que les écarts de base `VERIFIED` : une exposition n'entre
  dans aucun indicateur de besoin.

L'état « non évalué » est défini strictement : **aucune date d'évaluation**
(`last_assessed_at IS NULL`) **et** une source qui n'est ni `ASSESSED` ni
`CERTIFIED`. L'API renvoie alors `level: null` et `evaluated: false` — jamais
`0`, jamais un déficit vérifié. Les moyennes (profil, équipe, tableau de bord)
portent sur les seules compétences **évaluées** ; sans aucune compétence
évaluée, la moyenne est absente et l'interface affiche « non évalué ».

La fenêtre d'analyse est configurable (`ANALYSIS_WINDOW_DAYS`, 30 jours par
défaut) : un fait plus ancien que la fenêtre reste **conservé** — le relevé
brut demeure la trace — mais n'est pas réinjecté dans l'analyse, et il est
périmé.

Les compétences suivies et leurs cibles viennent des packs de connaissance
(`app/data/knowledge.json`), source canonique du référentiel : le seed, l'analyse
et l'interface lisent le même fichier.

## Fonctions d'analyse : ce qui est réel, ce qui est simulé

Cette section est un **état des lieux vérifiable**, pas une promesse. Elle
dit ce que le produit fait aujourd'hui, et ce qu'il ne fait pas.

### Le fournisseur de langue : Groq, sous conditions

Le backend **appelle Groq**, unique fournisseur du V1, et **seulement depuis le
worker** (`python -m app.worker`). Le service HTTP ne contacte jamais le modèle :
il dépose un travail et lit son état. La clé vit dans `backend/.env`
(`GROQ_API_KEY`) et n'est jamais exposée à l'interface ni journalisée.

Chaque agent est **déclaré** dans `app/services/agent_registry.py` : nom, version
de prompt, empreinte SHA-256 et schéma de sortie **strict** (`extra="forbid"`).
Une sortie qui ne respecte pas le schéma est rejetée par le serveur, pas stockée.
Les prompts sont des fichiers `.md` versionnés dans `app/services/prompts/`.

Deux garde-fous encadrent l'envoi :

- **consentement** `ai_transfer`, distinct et révocable, qui nomme le fournisseur
  et le transfert hors Union européenne ; son retrait annule les travaux en
  attente (`CONSENTEMENT_IA_RETIRE`) ;
- **rétention zéro** : `LLM_ALLOW_REAL_DATA=false` par défaut. Tant que la ZDR
  du compte Groq n'est pas prouvée, **seuls des contenus synthétiques** sont
  envoyés ; le reste est refusé avant le réseau (`DONNEES_REELLES_BLOQUEES`).

Les quotas sont journaliers (organisation et collaborateur), à la minute (tokens)
et en coût ; un coupe-circuit protège des pannes répétées. Un `429` fournisseur
n'est pas confondu avec le quota quotidien : le worker reprend après le
`retry-after`, borné. En mode dégradé, le serveur sert un **repli déterministe
explicitement étiqueté** et le parcours continue.

Le palier gratuit de Groq a été mesuré le 13/12/2026 : 1 000 requêtes/jour,
200 000 tokens/jour, 8 000 tokens/minute. Un **resserrement est annoncé au
14/12/2026** (10 requêtes/minute, 100 requêtes/jour) : le dimensionnement retenu
est donc **100 requêtes/jour**, et l'installation doit régler
`LLM_DAILY_REQUEST_BUDGET=100`. Un appel réel consomme 2 000 à 5 200 tokens, ce
qui impose **au plus un appel par minute** : le worker est sérialisé
(`LLM_MAX_CONCURRENCY=1`) et ne doit pas être parallélisé sans mesure.

### Ce qui est réellement branché sur des données réelles

| Fonction | Où | Ce qu'elle fait vraiment |
| --- | --- | --- |
| Ingestion du collecteur | `app/services/collection.py` | Déduplique par `event_id`, attribue le poste, horodate, et **déduit la compétence observée** d'une table d'outils explicite (`OUTILS_VERSES`) |
| Exposition | `app/services/analysis.py` | Crée l'estimation placeholder, l'écart sans déficit, la **preuve horodatée** et la notification ; l'inférence affichée est **composée à partir des faits réellement enregistrés** (nombre et fenêtre) |
| Déclaration | `app/services/analysis.py` | Transforme les outils et le CV déclarés en estimation datée et en écart vérifié, sans jamais réécrire une estimation observée, évaluée ou certifiée |
| Écarts | `app/services/skills.py` | Le déficit est **calculé par PostgreSQL** (`skill_gaps.gap`), et chaque écart est rendu **avec les faits observés** qui le fondent (`observed_facts`) |
| Recommandation de formats | `app/services/analysis.py` | Table déterministe par compétence (`FORMATS_PAR_COMPETENCE`) : le serveur en est l'autorité, la démonstration locale en est le miroir |
| Curriculum de formation | `app/services/training_content.py` | Généré par le serveur à partir du pack de connaissance et du format choisi ; **écrit en base** (`programs`) et relu par l'API |
| Document d'épreuve | `app/services/evaluation_content.py` | Généré par le serveur selon la méthode et le curriculum ; **écrit en base** (`evaluations.document`) |
| Correction d'épreuve | `app/services/evaluation.py` | Mesure la **couverture réelle** des notions attendues, pondère par les critères du programme, compare au seuil, et n'ouvre un certificat qu'après réussite |
| Preuve d'étape | `app/services/verification.py` | Contrôle la présence des étapes, des critères, des commandes et des sorties ; verdict écrit en base (`step_evidence`) |
| Lecture sourcée d'un document | `app/agents/cv_reader.py`, `app/worker.py` | Agent `lecture_document` : expériences, certifications, projets et outils, chacun avec citation et ligne recalculée côté serveur ; le rattachement outil → compétence reste décidé par le serveur |
| Relance d'entretien | `app/agents/interviewer.py`, `app/worker.py` | Agent `interviewer` : une question ancrée sur la réponse ; repli déterministe étiqueté, réponses conservées |
| Curriculum personnalisé | `app/agents/trainer.py`, `app/services/curriculum.py` | Agent `trainer` : plan composé depuis un catalogue d'ancres, raison par unité, volume et invariants vérifiés par le serveur |
| Composition d'épreuve | `app/agents/examiner.py`, `app/services/evaluation.py` | Agent `examiner` : mises en situation et corrigés des questions ouvertes ; barème et score restent au serveur |
| Dossier de certification | `app/agents/certifier.py` | Agent `certifier` : périmètre, niveau (calculé par le serveur), preuves citées et limites ; le certificat est délivré par le serveur |
| Inférence d'écart | `app/agents/analyst.py`, `app/services/inference.py` | Agent `analyst` : inférence par lots, faits datés cités, cible imposée, contrôle d'unicité ; aucun niveau modifié |
| Veille et propositions de catalogue | `app/agents/watch.py`, `app/api/v1/admin.py` | Agent `watch` : propositions d'outils avec sources ; revue humaine `PENDING` / `APPROVED` / `REFUSED`, publication automatique interdite |
| Agrégats RH et KPI | `app/services/pilotage.py` | Calculés en SQL sur les écarts **vérifiés** ; jamais sur une exposition |
| Purge volontaire | `app/services/purge.py` | Efface les données de collecte, conserve ce qui porte une preuve, journalise le compte rendu |

### Ce qui reste déterministe (même quand un agent est branché)

- **Correction d'épreuve** : la couverture se mesure par la présence réelle
  des expressions attendues dans la réponse ; une réponse longue hors sujet ne
  démontre rien. Le score est une moyenne pondérée des critères du programme,
  comparée au seuil (75/100 par défaut). L'agent **compose** l'épreuve ; il ne
  la corrige pas.
- **Preuve d'étape** : verdict calculé à partir de ce que la personne a
  réellement fourni ; la confiance du verdict est une constante (0,88 / 0,72 /
  0,61 selon le verdict), elle n'est pas apprise.
- **Curriculum et document d'épreuve** : le serveur construit le catalogue
  d'unités, vérifie le volume et les invariants, et assemble le contenu. Quand
  l'agent est disponible, il **choisit et ordonne** les unités en justifiant
  chacune ; sinon, le serveur produit le curriculum déterministe et l'étiquette
  `DETERMINISTE`.
- **Inférences affichées** : l'agent `analyst` rédige l'inférence à partir des
  faits fournis par le serveur, qui vérifie citations, cible et unicité. En mode
  dégradé, le texte déterministe reprend la main et l'origine est affichée.
- **Pondérations** : les poids de correction (70 % / 45 % et consorts) sont
  des constantes du code, pas des valeurs apprises.

### Ce qui est simulé, statique, ou non branché

| Élément | État | Où |
| --- | --- | --- |
| « CV analysé » | **Branché en mode serveur, simulé en mode démonstration** : le worker extrait les éléments sourcés ; l'écran de démonstration hors ligne affiche encore un jeu figé | `app/agents/cv_reader.py`, `frontend/src/app/features/employee/profile.ts` |
| « Transmission à l'IA » (`submitToAi`) | **Simulé** : la fonction renvoie un texte fixe, elle ne contacte aucun service. Le dépôt réel du CV passe par l'API | `frontend/src/app/core/data/profile.service.ts` |
| Entretien IA | **Branché en mode serveur** pour la relance contextuelle (agent `interviewer`, réponses conservées) ; **simulé et local** dans la démonstration hors ligne | `app/agents/interviewer.py`, `frontend/src/app/features/employee/interview.ts` |
| Tuteur socratique | **Simulé** : sessions et relances sont des templates, sans moteur de dialogue | `frontend/src/app/core/data/training/builders.ts` |
| Statut des agents (`AGENTS`) et exécutions de workflows (`WORKFLOWS`) | **Statique** : ce sont des jeux de démonstration figés, jamais alimentés par le serveur. L'état réel d'un agent se lit par `GET /profil/agents/cv` et l'écran « Origine des résultats » | `frontend/src/app/core/data/mock-data.ts` |
| Veille technologique — espace collaborateur (`INITIAL_TECH_SIGNALS`) | **Statique** : jeu de démonstration. La veille **d'administration** est, elle, branchée (propositions `PENDING`, revue humaine) | `frontend/src/app/core/data/tech-watch.service.ts`, `frontend/src/app/features/admin/veille.ts` |
| `HttpWorkAdaptApi` (`/ai/profile`, `/collection/initial|run|retry`) | **Conservé mais non branché** : tous ses appelants sont masqués en mode serveur. Il est le point d'entrée prévu d'un futur service d'inférence ; il n'est pas cassant et n'est pas supprimé | `frontend/src/app/core/api/http.api.ts` |

> Ces éléments appartiennent à la **démonstration hors ligne** (mode `demo`).
> En mode serveur, l'interface consomme l'API réelle : le diagnostic, les
> écarts, les formats recommandés, les curriculum, les épreuves, les
> certificats, les KPI et les productions d'agents viennent du serveur. Les
> écrans de démonstration qui n'ont pas d'équivalent serveur (tuteur, agents,
> workflows, veille collaborateur) affichent des données statiques, et le disent.

### La chaîne complète, maillon par maillon

| Maillon | État | Où il est assuré |
| --- | --- | --- |
| Inscription → validation administrative | **Branché** | `app/api/v1/auth.py`, `app/api/v1/admin.py`, `app/services/accounts.py` |
| Consentement | **Branché** | `app/api/v1/profile.py`, `app/services/profile.py` |
| Synchronisation du collecteur | **Branché** | `app/api/v1/collection.py`, `app/services/collection.py` |
| Analyse des compétences | **Branché** | `app/services/analysis.py` |
| Écart et faits observés | **Branché** | `app/services/skills.py`, colonne calculée `skill_gaps.gap` |
| Recommandation de formats | **Branché** | `app/services/analysis.py` (`formats_recommandes`) |
| Validation encadrant | **Branché** | `app/api/v1/training.py`, `app/services/training.py` |
| Formation | **Branché** | `app/services/training.py`, `app/services/training_content.py` |
| Évaluation | **Branché** | `app/services/evaluation.py`, `app/services/evaluation_content.py` |
| Certificat | **Branché** | `app/services/evaluation.py` (`_delivrer_certificat`) |

Le parcours entier est vérifié de bout en bout par un test qui n'injecte
aucun fait à la main : `backend/tests/test_parcours_complet.py`.

## Consentement, suspension et purge volontaire

### Retrait du consentement : arrêt immédiat, pas de suppression

`PUT /api/v1/profil/consentements` avec `collect: false` :

- **arrête immédiatement** l'émission : les jetons des postes sont révoqués
  (`sync_token_hash` remis à `NULL`), le poste émet donc `401` ;
- **suspend** les écarts d'exposition (statut `SUSPENDU`) : l'analyse ne
  produit plus rien, et rien n'est effacé ;
- laisse le garde-fou actif : un poste ré-enregistré pendant la suspension est
  refusé (`403`) ;
- **trace** la décision dans le journal d'audit ;
- conserve tout : consentements, événements de consentement, audit, niveaux
  vérifiés, historique de formation et certificats.

Le rétablissement du consentement réactive les écarts suspendus. L'autorisation
d'émettre reste **explicite** : après un retrait puis un rétablissement, le
poste doit être ré-enregistré pour obtenir un nouveau jeton.

> Le retrait du consentement est traité comme une **suspension**, jamais comme
> une suppression. L'effacement est une **décision séparée et volontaire**,
> exposée ci-dessous.

### Purge volontaire des données de collecte

`DELETE /api/v1/profil/collecte` efface les données brutes de collecte du
collaborateur connecté, et rend un compte rendu détaillé.

**Effacé** : relevés bruts du collecteur (`collection_events` de source
`COLLECTOR`), exécutions de collecte (`collection_runs`), preuves du collecteur,
écarts d'exposition sans demande de formation, estimations d'exposition,
historique de niveau qui n'est ni formation ni évaluation, notifications
d'exposition.

**Conservé, sans exception** : consentements et leur historique, journal
d'audit, estimations `ASSESSED`/`CERTIFIED`, écarts vérifiés, historique de
formation et d'évaluation, demandes de formation, programmes, progressions,
preuves d'étape, évaluations, rapports d'évaluation, certificats et
remédiations.

Les lignes de poste **restent listées**, mais leur jeton de synchronisation est
révoqué : l'émission cesse immédiatement, sans perdre la trace du poste.

La purge est **irréversible** pour les données de collecte : elle est
volontaire, demandée par le collaborateur connecté, confirmée dans
l'interface, et **journalisée** dans l'audit (ce qui a été effacé, ce qui a
été conservé).

## Formation côté serveur (B4)

Le serveur devient l'autorité du domaine Formation : il génère le curriculum
complet **avant** la décision du superviseur, applique réellement les
modifications demandées, vérifie chaque preuve d'étape et ne crédite que la
durée du curriculum.

Le curriculum est construit par un port fidèle des sept constructeurs du
frontend (`app/services/training_content.py`) à partir d'une base de
connaissances versionnée (`app/data/knowledge.json`, 6 packs). Le JSON produit
conserve les clés `camelCase` du contrat frontend : le raccordement de
l'interface (incrément B7) n'a alors aucune conversion à faire.

| Route | Accès | Effet |
| --- | --- | --- |
| `POST /api/v1/formations/demandes` | `EMPLOYEE` | Génère le parcours complet d'un écart et le soumet au superviseur |
| `GET /api/v1/formations/demandes` | `EMPLOYEE` | Demandes du collaborateur connecté |
| `GET /api/v1/formations/demandes/{id}` | propriétaire, `MANAGER`, `ADMIN` | Détail d'une demande et sa progression |
| `GET /api/v1/formations/demandes/{id}/programme` | propriétaire, `MANAGER`, `ADMIN` | Curriculum complet du parcours, format compris |
| `GET /api/v1/formations/demandes/{id}/progression` | propriétaire, `MANAGER`, `ADMIN` | Progression réelle (unités, minutes créditées) |
| `GET /api/v1/formations/demandes/{id}/preuves` | propriétaire, `MANAGER`, `ADMIN` | Preuves transmises et verdicts du contrôle |
| `GET /api/v1/formations/validations` | `MANAGER` | Demandes en attente de décision |
| `POST /api/v1/formations/demandes/{id}/decision` | `MANAGER` | Approuve, rejette (motif obligatoire) ou modifie réellement le parcours |
| `POST /api/v1/formations/demandes/{id}/demarrer` | `EMPLOYEE` | Démarre le parcours approuvé et met l'écart en formation |
| `POST /api/v1/formations/demandes/{id}/preuves` | `EMPLOYEE` | Dépose une preuve d'étape : le serveur rend le verdict |
| `POST /api/v1/formations/demandes/{id}/unites/{unite}/terminer` | `EMPLOYEE` | Termine une unité dont la preuve a été validée |
| `POST /api/v1/formations/demandes/{id}/preuve-fin` | `EMPLOYEE` | Dépose la preuve de fin du parcours |
| `POST /api/v1/formations/demandes/{id}/cloturer` | `EMPLOYEE` | Clôture la formation et réinjecte la fin de parcours dans la collecte |

### Les sept formats de formation

Chaque format a son propre constructeur, son propre contenu et sa propre preuve
de fin. Le seuil de réussite est **75/100** pour tous.

| Format | Unités | Durée | Contenu propre |
| --- | --- | --- | --- |
| Multimédia | 12 | 11 h | Épisodes vidéo / article / podcast et dossier de synthèse |
| Interactif | 12 | 11 h | Decks de drills, répétition espacée, seuil de maîtrise à 80 % |
| Pratique | 12 | 15 h | Ateliers en environnement contrôlé, critères de validation |
| Projet | 6 | 15 h | Jalons, livrables intermédiaires, revue finale par rubrique |
| Simulation | 12 | 16 h | Incidents, décisions, conséquences immédiates, débrief |
| Tuteur IA | 12 | 11 h | Dialogue socratique, explications à trois niveaux, teach-back |
| Collaboratif | 5 | 17,5 h | Sprints d'équipe, rôles tournants, revues par les pairs |

### Contrôle des preuves d'étape

Le contrôle est un port fidèle de l'agent de preuves du frontend
(`app/services/verification.py`) : pondérations 30/25/20/15/10/10, verdicts
`VALIDE`, `INCOMPLET` ou `REJETE`, seuil de validation à 70/100.

- une case cochée seule **ne valide jamais** une étape : une observation
  vérifiable est exigée ;
- un parcours uniquement cliqué, sans aucune trace, est **refusé** ;
- le verdict et le score sont conservés en base et **réinjectés dans la
  collecte permanente** (`TRAINING_STEP`), comme le verdict de fin
  (`TRAINING_COMPLETION`) ;
- le **temps crédité** est la durée de l'unité dans le curriculum, jamais le
  temps passé à l'écran : le second est seulement tracé.

### Règles appliquées côté serveur

- une demande exige un écart **appartenant au collaborateur connecté** ;
- un écart porte au plus une demande **active** (`PENDING`, `APPROVED`,
  `CHANGES_REQUESTED`, `IN_PROGRESS`) : index unique partiel
  `uq_training_requests_gap_id_active`. Une nouvelle tentative reste possible
  après un rejet, une remédiation ou un parcours annulé ;
- la décision du superviseur est réservée au rôle `MANAGER`, vérifié côté
  serveur ; un rejet ou une modification exige un motif ;
- une modification est **réelle** : les unités retirées disparaissent du
  curriculum, la durée est redistribuée, les critères de fin sont recalculés et
  la version du programme est incrémentée ;
- une unité n'est terminée que si sa preuve a été validée par le contrôle ;
- la fin de formation fait progresser le niveau estimé
  (`niveau = round(levelFrom + 0,6 × écart)`) mais **ne clôture pas l'écart** :
  il passe à « Partiellement résolu ». Seule l'évaluation peut prouver la
  maîtrise.

## Évaluation et certification côté serveur (B5)

Le serveur devient l'autorité du domaine Évaluation : le collaborateur
choisit sa méthode **après** la formation, le serveur construit l'épreuve,
corrige, décide et certifie. Aucun score, aucun seuil et aucun certificat ne
sont calculés dans le navigateur.

Le contenu de l'épreuve est un port fidèle des cinq constructeurs du frontend
(`app/services/evaluation_content.py`) : le document est bâti à partir du
parcours réellement suivi, jamais d'un gabarit générique. La correction est
elle aussi un port fidèle de l'agent du frontend
(`app/services/evaluation.py`), avec les mêmes règles éliminatoires.

| Route | Accès | Effet |
| --- | --- | --- |
| `GET /api/v1/evaluations/methodes` | public | Les cinq méthodes d'évaluation disponibles |
| `GET /api/v1/evaluations/demandes/{id}/epreuves` | `EMPLOYEE` | Épreuves ouvertes sur sa demande |
| `POST /api/v1/evaluations/demandes/{id}/epreuves` | `EMPLOYEE` | Ouvre une épreuve : la méthode est choisie après la formation |
| `GET /api/v1/evaluations/epreuves/{id}` | propriétaire | Document d'épreuve et brouillon en cours |
| `POST /api/v1/evaluations/epreuves/{id}/demarrer` | propriétaire | Démarre la passation |
| `POST /api/v1/evaluations/epreuves/{id}/brouillon` | propriétaire | Conserve les réponses saisies sans clore l'épreuve |
| `POST /api/v1/evaluations/epreuves/{id}/remettre` | propriétaire | Remet l'épreuve : le serveur corrige et rend le rapport |
| `GET /api/v1/evaluations/epreuves/{id}/rapport` | propriétaire | Rapport de correction : score, seuil, exigences bloquantes |
| `POST /api/v1/evaluations/epreuves/{id}/finaliser` | propriétaire | Clôture le cycle : certificat ou remédiation |
| `GET /api/v1/evaluations/equipe` | `MANAGER`, `ADMIN` | Résultats d'évaluation de l'équipe : épreuve **et** correction jointes, nom du collaborateur, périmètre et consentement appliqués par le serveur |
| `GET /api/v1/evaluations/certificats` | `EMPLOYEE`, `MANAGER`, `ADMIN` | Certificats du collaborateur, ou ceux de l'équipe pour les rôles encadrants (consentement de partage compris) |
| `GET /api/v1/evaluations/remediations` | `EMPLOYEE` | Remédiations du collaborateur |

### Les cinq méthodes d'évaluation

Chaque méthode est un instrument réellement distinct : barème, consignes,
correction et documents propres. Aucune ne réutilise un contenu de formation.

| Méthode | Instrument | Durée indicative | Pondération |
| --- | --- | --- | --- |
| Test de connaissances | Examen écrit en 4 sections, 24 questions | 60 min | SectionsQuestion par question |
| Épreuve technique | 3 tâches exécutables avec critères vérifiables | 150 min | Tâche par tâche |
| Analyse de cas | Dossier réaliste, 6 questions de raisonnement | 90 min | Question par question |
| Dossier professionnel | Livrable autonome + entretien de vérification | 4 jours | Dossier 85 % · entretien 15 % |
| Soutenance professionnelle | Entretien adaptatif, 9 questions | 30 min | Grille normalisée |

### Score, seuil et certificate

- le score est une **moyenne pondérée sur 100**, jamais la somme brute des
  points, qui dépend du barème de chaque méthode ;
- le seuil vient du programme : `program.completion.passScore`
  (`programs.pass_score`, 75/100 par défaut) ;
- les **exigences éliminatoires sont déclarées** dans le document de l'épreuve
  (`critical`, `mandatory`, `blockingCriteria`, `blocking`) : elles ne sont
  jamais déduites d'une position supposée. Une exigence bloquante non
  satisfaite invalide l'épreuve, même avec un score élevé ;
- une réponse longue hors sujet **ne démontre pas** la maîtrise : la
  correction mesure la couverture réelle des notions attendues ;
- un **certificat n'existe qu'après une réussite**. `certificate_id` non nul
  sur la demande ferme la boucle : plus aucune évaluation n'est ouverte sur
  cette formation ;
- les brouillons sont conservés pendant toute la passation.

### Échec, remédiation et relecture

- un échec **ne délivre aucun certificat** et laisse l'écart « Toujours
  ouvert » ;
- une remédiation est **non bloquante** : un nouveau parcours est généré pour
  le même écart et soumis au superviseur, mais le collaborateur peut
  repasser **une autre méthode sur la demande d'origine**, immédiatement ;
- une réussite referme les remédiations devenues inutiles : la demande de
  remédiation est annulée, la demande d'origine est conservée ;
- le résultat de l'évaluation est **réinjecté dans la collecte permanente** et
  visible dans le fil de la collaboration.

## Notifications, audit et agrégats RH (B6)

Le serveur prend en charge la **restitution** : ce qui s'est passé, qui doit
l'apprendre, ce que l'encadrement peut voir et ce que l'administrateur peut
contrôler. Deux surfaces, deux périmètres, appliqués **côté serveur** :

- les **notifications** sont personnelles ou adressées à des rôles ; un
  collaborateur ne voit que les siennes ;
- le **journal d'audit** est nominatif par nature (qui, quoi, pourquoi) : sa
  lecture est **réservée à l'administrateur** ;
- les **vues RH** sont **agrégées** : ni nom, ni e-mail, ni identifiant de
  collaborateur, ni niveau individuel. Elles sont ouvertes au rôle `RH` et à
  l'administrateur.

Les périmètres calquent exactement ceux du frontend
(`frontend/src/app/app.routes.ts`) : `/rh/kpi`, `/rh/besoins`, `/rh/tendances`
et `/rh/exports` sont réservées à `RH` et `ADMIN` ; `/audit` à `ADMIN` seul.

| Route | Accès | Effet |
| --- | --- | --- |
| `GET /api/v1/notifications` | tout rôle connecté | Notifications visibles par le rôle |
| `GET /api/v1/notifications/non-lues` | tout rôle connecté | Nombre de notifications non lues et total |
| `POST /api/v1/notifications/{id}/lue` | tout rôle connecté | Marque **sa** notification comme lue |
| `POST /api/v1/notifications/tout-lire` | tout rôle connecté | Marque comme lues les notifications visibles |
| `GET /api/v1/audit` | `ADMIN` | Journal d'audit nominatif (filtres `action`, `cible`) |
| `GET /api/v1/rh/kpi` | `RH`, `ADMIN` | Les 13 KPI, calculés sur les données réelles |
| `GET /api/v1/rh/besoins` | `RH`, `ADMIN` | Besoins de formation agrégés |
| `GET /api/v1/rh/tendances` | `RH`, `ADMIN` | Niveaux atteints par compétence, mois par mois |
| `GET /api/v1/rh/exports` | `RH`, `ADMIN` | Catalogue des exports RH proposés |
| `POST /api/v1/rh/exports?type=…` | `RH`, `ADMIN` | Génère un export CSV agrégé |
| `GET /api/v1/rh/kpi/captures` | `RH`, `ADMIN` | Dernières photos horodatées des 13 KPI |
| `POST /api/v1/rh/kpi/captures` | `RH`, `ADMIN` | Fige l'état courant des 13 KPI |

### Notifications : qui voit quoi

- une notification portant un `employee_id` est **personnelle** : elle ne
  quitte jamais le périmètre de son destinataire ;
- une notification d'encadrement porte une **audience de rôles** :
  `MANAGER`, `RH` ou `ADMIN` la voit si son rôle y figure ;
- pour le rôle `MANAGER`, l'audience ne suffit pas : la notification doit
  porter un collaborateur de **son équipe** (ou aucun collaborateur, pour une
  information globale). Voir « Encadrement direct et cloisonnement des espaces » ;
- le collaborateur ne voit **que** ses notifications personnelles, jamais
  celles d'un autre collaborateur ni celles adressées aux rôles ;
- marquer comme lue une notification invisible renvoie `404` : le rôle est
  vérifié avant l'écriture.

### Journal d'audit

Toute décision sensible est journalisée : inscription, validation de rôle,
changement de consentement, génération de parcours, décision du superviseur,
ouverture et clôture d'épreuve, délivrance de certificat, remédiation. Le
journal est écrit par les services eux-mêmes (`app/services/audit.py`), il
n'est donc jamais forgetable par un appelant.

### Les 13 KPI : formules explicites

Les 13 KPI sont **calculés** à chaque lecture sur les données réellement
enregistrées. Aucune valeur de démonstration n'est recopiée : la photo de KPI
du jeu de démonstration est elle-même produite par le même calcul.

| Code | Libellé | Formule | Source |
| --- | --- | --- | --- |
| `COLLECT_COVERAGE` | Couverture de collecte | Exécutions de collecte **sans erreur** ÷ exécutions lancées × 100. Une exécution est sans erreur si son statut n'est pas `FAILED` **et** qu'aucune erreur n'y est consignée | `collection_runs` |
| `SKILL_PRECISION` | Précision d'identification des compétences | Compétences suivies adossées à une **preuve vérifiée** ÷ compétences suivies × 100. Une compétence est adossée si une preuve vérifiée lui est rattachée par un écart, ou si sa charge utile cite son code | `skill_estimates`, `evidence` |
| `GAP_RELEVANCE` | Pertinence des écarts | Écarts **repris** ÷ écarts détectés × 100. Un écart est repris dès que son statut n'est plus « nouveau » | `skill_gaps` |
| `RECO_RELEVANCE` | Pertinence des recommandations | Recommandations **suivies d'un parcours** ÷ recommandations émises × 100. Une recommandation est suivie si un parcours existe pour le couple collaborateur / compétence visé | `evaluation_records.report.recommendations`, `training_requests` |
| `GENERATION_TIME` | Temps de génération d'un parcours | Délai **moyen**, en minutes, entre la détection de l'écart et la mise à disposition du curriculum (moyenne sur tous les parcours) | `skill_gaps.detected_at`, `programs.created_at` |
| `APPROVAL_RATE` | Taux d'approbation | Parcours approuvés ÷ parcours soumis × 100. Approuvé = `APPROVED`, `IN_PROGRESS` ou `COMPLETED` | `training_requests` |
| `COMPLETION_RATE` | Taux de complétion | Formations terminées ÷ formations approuvées × 100. Terminée = `COMPLETED` | `training_requests` |
| `EVAL_SUCCESS` | Taux de réussite aux évaluations | Évaluations réussies ÷ évaluations réalisées × 100. Réussie = `evaluation_records.passed` vrai | `evaluation_records` |
| `SKILL_GAIN` | Amélioration des compétences | Gain **moyen**, en points : pour chaque couple collaborateur / compétence, somme des (niveau après − niveau avant) des évolutions causées par une formation ou une évaluation ; moyenne des groupes | `skill_estimate_history` |
| `GAP_REDUCTION` | Réduction des écarts | (écart initial cumulé − écart final cumulé) ÷ écart initial cumulé × 100. L'écart initial retient le niveau le plus ancien connu du couple, l'écart final le niveau courant | `skill_gaps`, `skill_estimate_history` |
| `LOOP_COMPLETION` | Taux de boucles terminées | Boucles terminées ÷ boucles commencées × 100. Boucles commencées = parcours approuvés ; boucles terminées = certificats délivrés | `certificates`, `training_requests` |
| `WORKFLOW_SUCCESS` | Taux de réussite des flux de travail | Demandes **sorties de l'attente** ÷ demandes soumises × 100. Sortie de l'attente = statut différent de `PENDING` | `training_requests` |
| `API_LATENCY` | Temps de réponse API | Latence **moyenne observée**, en secondes, sur les 200 derniers appels mesurés par le middleware. Plus petit est meilleur | observation du processus |

Les pourcentages sont bornés entre 0 et 100 et arrondis au dixième ; une
division par zéro donne `0` plutôt qu'une erreur. Le KPI de latence est
**observé** : chaque réponse porte l'en-tête `X-Temps-Reponse` avec sa durée
en secondes.

### Besoins et tendances : ce que l'encadrement voit

- **Besoins** : une ligne par couple compétence × département, avec le
  nombre de collaborateurs concernés, l'écart moyen, la priorité la plus
  forte, les formats recommandés et la tendance de la compétence. Un
  identifiant de collaborateur est dénombré, jamais affiché ;
- **tendances** : pour chaque mois, le **dernier niveau observé** de chaque
  collaborateur est retenu, puis la moyenne est prise par compétence. La
  série décrit le niveau atteint par l'équipe, jamais une personne.

### Exports RH anonymisés

Quatre exports sont proposés, tous au format CSV, tous **anonymisés** :

| Type | Contenu |
| --- | --- |
| `KPI` | Les 13 KPI calculés, avec leur définition, leur valeur et leur cible |
| `NEEDS` | Les besoins de formation agrégés |
| `CERTIFICATIONS` | Les certificats délivrés, regroupés par compétence |
| `AUDIT` | Le journal d'audit, **avec les comptes remplacés par leur rôle** |

> L'export `AUDIT` est la seule porte de sortie du journal vers l'encadrement :
> il est **anonymisé** (chaque compte devient « Compte MANAGER », « Compte RH »,
> etc.). Le journal **nominatif** reste accessible au seul administrateur.

## Encadrement direct et cloisonnement des espaces (C4)

Un collaborateur a **au plus un encadrant direct**. Ce rattachement n'est jamais
déduit : c'est une **décision administrative**, prise par l'administrateur, et
appliquée par le serveur.

Le rôle canonique de l'encadrement reste `MANAGER` : il n'existe **aucun** rôle
`SUPERVISOR`, et le libellé « Superviseur » du frontend est un simple libellé
d'affichage.

### Modèle de données

| Élément | Valeur |
| --- | --- |
| Colonne | `users.manager_id` (`UUID`, **nullable**) |
| Référence | `users.id` — auto-référence |
| Suppression | `ON DELETE SET NULL` : retirer un compte encadrant ne supprime aucun collaborateur, il le laisse sans encadrant |
| Index | `ix_users_manager_id` |
| Contrainte | `fk_users_manager_id_users` |
| Migration | `d9a4c6e8f012` (`down_revision = b7d3e1f9a204`) — additive, aucune donnée existante n'est modifiée |

La colonne est unique par construction : une nouvelle affectation **remplace**
l'ancienne. L'équipe d'un encadrant est l'ensemble des comptes `EMPLOYEE`
actifs dont `manager_id` vaut l'identifiant de cet encadrant
(`app/services/equipe.py`).

### Affectation

| Route | Accès | Effet |
| --- | --- | --- |
| `PUT /api/v1/admin/comptes/{user_id}/encadrant` | `ADMIN` | Affecte ou retire l'encadrant direct d'un collaborateur |

Charge utile : `{ "manager_id": "<uuid>" }`, ou `{ "manager_id": null }` pour
**retirer** l'affectation.

| Situation | Réponse |
| --- | --- |
| Affectation valide | `200` et le compte renvoyé (`manager_id` renseigné) |
| Compte ou encadrant introuvable | `404` |
| Encadrant dont le rôle n'est pas `MANAGER`, n'est pas validé, est désactivé, ou est le collaborateur lui-même | `409` |
| Cible qui n'est pas un compte collaborateur | `409` |
| Appelant non administrateur | `403` |

L'affectation est **journalisée** (« Affectation d'un encadrant »), comme
toute autre décision sensible.

### Surfaces cloisonnées par équipe

L'encadrant ne voit que **son équipe**. Le filtrage est appliqué par le
serveur, en SQL ou en garde de service : l'interface ne retranche rien.

| Surface | Règle appliquée |
| --- | --- |
| `GET /api/v1/formations/validations` | File de décision restreinte aux collaborateurs **directs** de l'encadrant |
| `GET /api/v1/formations/equipe` | Suivi d'équipe restreint à l'équipe, consentement de partage compris |
| `POST /api/v1/formations/demandes/{id}/decision` | Refus `403` si la demande ne relève pas de l'équipe (« ne relève pas de votre équipe ») |
| `GET /api/v1/formations/demandes/{id}` et `/programme`, `/progression`, `/preuves` | Refus `403` hors équipe |
| `GET /api/v1/evaluations/certificats` | Certificats de l'équipe uniquement (`ADMIN` conserve la vue globale), et seulement si le collaborateur a partagé |
| `GET /api/v1/evaluations/equipe` | Résultats d'évaluation de l'équipe : équipe **et** consentement de partage ; `403` pour le collaborateur et les ressources humaines |
| `GET /api/v1/notifications`, `/non-lues`, `POST /{id}/lue`, `POST /tout-lire` | Notification d'un collaborateur d'un autre encadrant : invisible et non marquable (`404`) |

Une notification **globale** (sans collaborateur) reste visible par tous les
encadrants : elle ne relève d'aucune équipe.

Cas limites, traités par le serveur :

- un collaborateur **sans encadrant affecté** n'apparaît dans aucune équipe et
  aucune décision ne peut être prise sur sa behalf ;
- **retirer** l'affectation referme immédiatement l'espace d'encadrement du
  collaborateur ;
- l'**administrateur** conserve l'autorité plateforme globale : il n'est pas
  cloisonné par équipe ;
- les rôles `RH` et `ADMIN` gardent leurs vues **agrégées** inchangées.

La non-fuite entre encadrants est vérifiée par `tests/test_encadrement.py`.

## Raccordement du frontend (B7)

Le frontend consomme maintenant l'API réelle dans une **cible de build
explicite**. La démonstration hors ligne reste la référence par défaut : les
deux modes partagent la même façade (`DataService`), mais la pile serveur
n'existe que dans la cible `server`.

```powershell
cd frontend
npm run start:server     # développement sur http://localhost:4200
npm run build:server     # build livrable branchée sur l'API
```

| Élément | Valeur |
| --- | --- |
| Environnement | `frontend/src/environments/environment.server.ts` (`apiMode: 'server'`) |
| Adresse de l'API | `http://127.0.0.1:8010/api/v1` |
| Origines autorisées (CORS) | `http://localhost:4200` |

> La build serveur doit être servie sur `http://localhost:4200` : c'est la
> seule origine autorisée par le CORS du backend. Un port différent donne un
> refus d'origine, pas une erreur de logique.

### Ce que le serveur expose en plus pour l'interface

| Route | Accès | Rôle dans l'interface |
| --- | --- | --- |
| `GET /api/v1/profil/competences/historique` | collaborateur | Historique des niveaux par compétence et par mois |
| `GET /api/v1/formations/equipe` | `MANAGER`, `ADMIN` | Suivi d'équipe, filtré par le consentement de partage |

Le contrat `TrainingRequestOut` a été étendu (`employee_name`, `subject`,
`objective`, `domain`, `level_from`, `level_to`) pour que l'interface affiche
le parcours réel sans recalculer ni deviner le contenu du curriculum.

### Règles appliquées côté serveur

- le serveur reste l'autorité : score, seuil, certification, consentement,
  propriété des ressources et agrégats sont décidés par l'API ; le frontend
  n'affiche que ce qu'il reçoit ;
- une évaluation ne s'ouvre qu'après la fin complète du parcours et tant qu'aucun
  certificat n'a été délivré (règle `can_evaluate`) ;
- la méthode d'évaluation se choisit **après** la formation ; aucune épreuve
  n'est générée avant ;
- les brouillons sont conservés pendant la passation ;
- un rapport de correction n'existe qu'une fois l'épreuve corrigée
  (`CORRIGEE` ou `ECHEC`) ;
- les vues RH restent agrégées et non nominatives, le journal d'audit reste
  réservé à l'administrateur.

### Sessions et erreurs

- la restauration d'une session tente d'abord le **jeton d'accès** : un
  rechargement simple ne consomme donc pas le jeton de rafraîchissement, dont
  l'échange (et la révocation de l'ancien) reste réservé au cas où le jeton
  d'accès a réellement expiré ;
- un appel public refusé (connexion, inscription) renvoie le message français du
  serveur (« Adresse e-mail ou mot de passe incorrect. ») ; sur une route
  authentifiée, un refus d'accès signifie « session close » ;
- la déconnexion révoque le jeton de rafraîchissement côté serveur, puis ferme
  la session locale.

## Recette d'intégration serveur (B8)

Deux recettes sont versionnées dans le dépôt et rejouées à chaque push par
`.github/workflows/integration-ci.yml`, sur une base PostgreSQL neuve.

```powershell
cd backend
python scripts/recette_api.py        # 63 contrôles d'API
python scripts/recette_collector.py  # 20 contrôles du collecteur vers l'API
```

Les scripts n'utilisent que la bibliothèque standard : aucune dépendance
supplémentaire n'est nécessaire. `recette_api.py` exerce l'API telle que
l'interface la consomme — **63 contrôles** :

| Famille | Contrôles |
| --- | --- |
| Session | inscription, connexion, rôle et identifiant métier renvoyés par le serveur, rotation du jeton de rafraîchissement et révocation de l'ancien |
| Espace collaborateur | profil, compétences, écarts, historique, consentements, fil de collecte |
| Cloisonnement | journal d'audit et agrégats RH refusés au collaborateur comme aux ressources humaines |
| Formation | demande, curriculum complet et seuil 75, approbation par le superviseur, dépôt des preuves, fin des unités, temps crédité, preuve de fin, clôture |
| Encadrement direct | affectation réservée à l'administrateur, refus d'un encadrant invalide, encadrant du jeu de démonstration restauré en fin de recette |
| Non-fuite entre encadrants | file de validation, décision et lecture d'une demande refusées à l'encadrant d'une équipe voisine, notifications de l'équipe voisine invisibles |
| Évaluation | aucune épreuve avant le choix de méthode, ouverture après la formation, passation, brouillon conservé |
| Pilotage | 13 KPI calculés avec définition et valeur, besoins agrégés sans identité |
| Approbation | compte inscrit en attente sans accès métier, profil et rôle demandés lisibles, file d'attente comptée par le serveur, validation par l'administrateur, refus motivé avec motif présenté à la connexion |

`recette_collector.py` exerce le **chemin réel du poste émetteur** — **20
contrôles** :

| Famille | Contrôles |
| --- | --- |
| Fixture | relevés réels du collecteur lisibles, même poste déclaré partout |
| Poste | enregistrement du poste, délivrance du jeton de synchronisation, poste listé parmi les appareils autorisés |
| Ingestion | lot de 8 relevés accepté, fil des observations alimenté, rejeu du même lot dédupliqué |
| Jetons | jeton de session refusé (`401`), jeton de poste inconnu refusé (`401`), relevé déclarant un autre poste rejeté, poste déjà rattaché à un autre collaborateur refusé (`409`) |
| Consentement | suspension possible, **retrait du consentement révoque le jeton du poste** (`401`), poste ré-enregistré pendant la suspension refusé (`403`), rétablissement puis ré-enregistrement du poste |

Un contrôle en échec produit une annotation `::error::` lisible par l'API
publique de GitHub : l'échec est donc visible dans la pull request, sans avoir
accès aux journaux du job.

> Les recettes écrivent dans la base qu'elles interrogent : elles créent des
> comptes, une demande de formation et des relevés. Pour retrouver le jeu de
> démonstration d'origine, relancez `python -m app.db.seed --force` — puis
> rejouez la recette du collecteur, qui attend une base neuve (les relevés sont
> dédupliqués par `event_id`).

Configuration par variables d'environnement :

| Variable | Défaut |
| --- | --- |
| `WORKADAPT_API_URL` | `http://127.0.0.1:8010/api/v1` |
| `WORKADAPT_DEMO_EMAIL` | `soufiane.mechta@workadapt.demo` |
| `WORKADAPT_MANAGER_EMAIL` | `ahmed.elfellah@workadapt.demo` |
| `WORKADAPT_RH_EMAIL` | `kawtar.souiyah@workadapt.demo` |
| `WORKADAPT_ADMIN_EMAIL` | `yassine.berrada@workadapt.demo` |
| `WORKADAPT_SEED_PASSWORD` | `Demo2026!` |

## Commandes

```powershell
ruff check .
ruff format --check .
mypy app
pytest
alembic check
python scripts/recette_api.py        # recette d'intégration contre une API démarrée
python scripts/recette_collector.py  # recette du collecteur contre une API démarrée
python -m app.db.admin --email admin@exemple.fr --password "MotDePasse2026!"
```

## Migrations

La chaîne est linéaire : une seule tête, aucun embranchement.

| Révision | `down_revision` | Effet |
| --- | --- | --- |
| `a7207b9b7b7e` | — | Schéma initial : 26 tables, contraintes et colonnes calculées |
| `5d656a672c43` | `a7207b9b7b7e` | Origine du rôle (`role_source`) et validation administrative |
| `b4c1d2e3f405` | `5d656a672c43` | Index unique partiel : une seule demande de formation active par écart |
| `b5a2c3d4e506` | `b4c1d2e3f405` | Suivi d'évaluation, certificats et remédiations |
| `c6d7e8f90112` | `b5a2c3d4e506` | Motif de refus de rôle (`users.role_rejection_reason`) |
| `b7d3e1f9a204` | `c6d7e8f90112` | Base d'écart (`VERIFIED` / `EXPOSITION`), source `EXPOSITION`, notification `SKILL_EXPOSED` — additive, données intactes |
| `d9a4c6e8f012` | `b7d3e1f9a204` | Encadrant direct (`users.manager_id`) — additive, données intactes |

```powershell
alembic upgrade head    # applique la chaîne
alembic current         # révision appliquée
alembic check           # doit rester « No new upgrade operations detected »
```

Les deux dernières révisions sont **additives** : elles étendent des
contraintes CHECK et ajoutent des colonnes ou des index, sans réécrire ni
supprimer aucune ligne existante.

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
- `skill_gaps.gap` est une **colonne calculée** par PostgreSQL, jamais saisie :
  `GREATEST(0, target_level - current_level)` pour un écart vérifié, et **0**
  pour un écart d'exposition (`CASE WHEN basis = 'EXPOSITION' THEN 0 ELSE …`) ;
- `skill_gaps.basis` distingue un écart **vérifié** (`VERIFIED`) d'une simple
  **exposition** (`EXPOSITION`) : une exposition ne chiffre jamais de déficit ;
- `skill_estimates.source` porte l'origine du niveau : `OBSERVED`, `DECLARED`,
  `ASSESSED`, `CERTIFIED` ou `EXPOSITION` — l'exposition est un placeholder,
  pas une valeur ;
- `programs.pass_score` porte le **seuil par programme** (75/100 par défaut) ;
- `training_requests.gap_id` porte un **index unique partiel** : un écart peut
  avoir plusieurs demandes successives, mais une seule demande active ;
- `training_requests.evaluation_id` et `training_requests.certificate_id`
  referment un cycle volontaire avec `evaluations` et `certificates` : les deux
  colonnes sont nullables, `ON DELETE SET NULL`, et `certificate_id` non nul
  ferme la boucle de certification ;
- `collection_events.event_id` est unique : l'ingestion déduplique ;
- `users.role_validated_at` est nul tant que le rôle demandé n'a pas été
  validé ; `users.role_source` dit d'où vient la confiance (`SELF`, `DEMO`,
  `ADMIN`) ;
- `users.role_rejection_reason` porte le motif d'un refus (400 caractères
  maximum) : il est vérifié avant la désactivation du compte ;
- `users.manager_id` est une auto-référence **nullable** (`ON DELETE SET
  NULL`) : un collaborateur a au plus un encadrant direct, et `NULL` signifie
  « pas d'encadrant affecté » ;
- scores et niveaux sont contraints entre 0 et 100.

## Comptes de démonstration (seed)

| Rôle | Adresse | Mot de passe |
| --- | --- | --- |
| Employé | `soufiane.mechta@workadapt.demo` | `Demo2026!` (ou `SEED_PASSWORD`) |
| Superviseur | `ahmed.elfellah@workadapt.demo` | idem |
| RH | `kawtar.souiyah@workadapt.demo` | idem |
| Administrateur | `yassine.berrada@workadapt.demo` | idem |

Le jeu de démonstration est **cohérent et mesurable** : il ne contient pas de
valeurs de KPI recopiées, mais des données réelles dont les KPI sont dérivés.

| Élément | Contenu |
| --- | --- |
| Comptes | Les quatre rôles (collaborateur, superviseur, RH, administrateur) |
| Encadrement | Le collaborateur de démonstration est rattaché à son encadrant (`users.manager_id`) |
| Compétences | Six compétences suivies, six écarts, preuves associées |
| Collecte | Trente exécutions quotidiennes (dont une échouée) et 29 relevés |
| Historique | Six mois de niveaux horodatés, gains attribués à des formations |
| Notifications | 6 collaborateur, 6 superviseur, 1 agrégée RH et administrateur |
| Boucle archivée | Parcours Git terminé, évaluation réussie, certificat `WA-2025-000241` |
| Demande en attente | Parcours CI/CD soumis au superviseur, en attente de décision |
| Photo KPI | Calculée par `calculer_kpis` sur ce jeu de données |

## Portée actuelle

Le schéma, la migration initiale, la sonde de santé et le seed sont en place.
L'authentification serveur (inscription, connexion, sessions, gardes par rôle)
est branchée depuis l'incrément B1. L'espace collaborateur (profil,
consentements, compétences) et l'ingestion du collecteur sont branchés depuis
l'incrément B2/B3. La formation côté serveur (génération du curriculum,
décision du superviseur, modification réelle, progression, preuves d'étape,
clôture et réinjection dans la collecte) est branchée depuis l'incrément B4.
L'évaluation et la certification côté serveur (cinq méthodes, correction,
score pondéré, seuil du programme, certificat, remédiation non bloquante et
relecture) sont branchées depuis l'incrément B5. Les notifications, le journal
d'audit, les agrégats RH, les 13 KPI calculés et les exports anonymisés sont
branchés depuis l'incrément B6.

L'interface consomme cette API dans une cible de build dédiée depuis
l'incrément B7 : session serveur, données du rôle, curriculum, épreuves,
certificats, notifications, journal d'audit et agrégats RH proviennent de
l'API. Le frontend conserve son mode démonstration pour rester utilisable sans
serveur : les deux modes partagent la même façade, et la pile serveur est
absente du mode démonstration — aucun chemin de code ne peut donc appeler le
serveur par accident.

Depuis l'incrément B8, ce raccordement n'est plus vérifié à la main : la
recette de l'API (`scripts/recette_api.py`) et la recette navigateur du mode
serveur (`frontend/e2e/server-smoke.mjs`) sont versionnées et rejouées à
chaque push par l'intégration continue, sur une base neuve.

Depuis l'incrément B9, l'approbation administrative des inscriptions est
branchée : le rôle demandé reste inutilisable tant qu'il n'est pas validé, la
file et son effectif sont comptés par le serveur, les deux niveaux
d'approbation (racine plateforme, administrateur validé), l'auto-approbation
refusée, le refus motivé et le provisionnement du premier administrateur sont
garantis par le serveur et par ses tests.

Depuis l'incrément C2, les événements du collecteur alimentent réellement
l'analyse des compétences : exposition, déclaration et vérification sont
distinguées, une exposition ne prouve jamais une maîtrise et ne produit
jamais de déficit, l'interface affiche « Niveau non évalué » quand la
compétence n'est pas évaluée, le retrait du consentement arrête et révoque
l'émission sans rien effacer, et une purge volontaire et auditée permet au
collaborateur d'effacer ses données brutes de collecte en conservant ses
niveaux vérifiés, son historique de formation et ses certificats.

Depuis l'incrément C3, les derniers maillons de la chaîne sont branchés et
l'état des fonctions « IA » est documenté sans complaisance : le serveur
recommande les formats de formation, expose les **faits observés** avec
chaque écart, compose l'inférence d'exposition à partir des faits
réellement enregistrés, applique une **fenêtre d'analyse bornée** (un fait
périmé est conservé mais n'est plus réinjecté), et le parcours complet —
inscription, validation, consentement, synchronisation, analyse, écart,
recommandation, validation encadrant, formation, évaluation, certificat — est
vérifié de bout en bout par `tests/test_parcours_complet.py`. La section
« Fonctions d'analyse : ce qui est réel, ce qui est simulé » distingue
explicitement ce qui est branché, ce qui est déterministe, ce qui est simulé
et ce qui reste non branché.

Depuis l'incrément C4, l'**encadrant direct** est branché : un collaborateur a
au plus un encadrant (`users.manager_id`, migration `d9a4c6e8f012`, nullable
et `ON DELETE SET NULL`), le rattachement est une décision administrative
(`PUT /api/v1/admin/comptes/{user_id}/encadrant`, administrateur seul, refus
`409` sur une affectation invalide), et les espaces d'encadrement — file de
validation, suivi d'équipe, lecture d'une demande, certificats, notifications —
sont **cloisonnés par équipe**, appliqués par le serveur. Le rôle canonique
reste `MANAGER` : aucun rôle `SUPERVISOR` n'a été introduit. La non-fuite
entre encadrants est couverte par `tests/test_encadrement.py`.

Le backend ne dépend plus du frontend : il est utilisable avec n'importe quel
client HTTP conforme au contrat documenté ci-dessus.

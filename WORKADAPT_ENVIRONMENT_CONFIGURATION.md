# WORKADAPT AI — CONFIGURATION D'ENVIRONNEMENT

Référence **exhaustive** des réglages de la plateforme. Chaque variable est
documentée avec sa valeur par défaut, son rôle, et la conséquence de sa modification.

> **Aucun secret n'est reproduit dans ce document.** Les valeurs par défaut
> ci-dessous sont des valeurs **de développement**, présentes dans
> `backend/.env.example`. Le fichier réel `backend/.env` n'est jamais versionné
> (le scan de secrets le vérifie à chaque exécution de la suite de tests).

---

## 1. Où se règle quoi

| Niveau | Emplacement | Suivi par Git | Portée |
|---|---|---|---|
| Backend (API + worker) | `backend/.env` ou variables d'environnement | **non** | les deux processus backend |
| Frontend (build) | `frontend/src/environments/environment*.ts` | oui | le bundle produit |
| Collecteur (poste) | `data/config.local.json` + variable `WORKADAPT_TOKEN` | non | le poste collecteur |
| Reverse proxy / serveur web | hors dépôt | non | la diffusion des fichiers statiques |

La configuration backend est lue par `app/core/config.py` (Pydantic Settings). Toute
variable non listée ici est ignorée (`extra="ignore"`).

---

## 2. Backend — variables d'environnement

### 2.1 Base de données

| Variable | Défaut | Rôle | Recommandation |
|---|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://workadapt:workadapt_dev@localhost:5433/workadapt` | base de travail | **jamais** la valeur par défaut en production ; le mot de passe est dans l'URL |
| `TEST_DATABASE_URL` | `…@localhost:5433/workadapt_test` | base des tests | **doit** être différente de `DATABASE_URL` |
| `APP_ENV` | `development` | environnement d'exécution | `production` active les gardes de démarrage |

> Le port **5433** est imposé par l'installation portable : le port 5432 est déjà
> occupé par une autre instance PostgreSQL sur la machine de référence.

### 2.2 Authentification et session

| Variable | Défaut | Rôle | Recommandation |
|---|---|---|---|
| `JWT_SECRET` | valeur de développement | signature des jetons | **obligatoire** en production : ≥ 32 caractères, aléatoire. La garde de démarrage **refuse** la valeur de développement |
| `JWT_ALGORITHM` | `HS256` | algorithme de signature | ne pas changer sans migration de la session |
| `ACCESS_TOKEN_MINUTES` | `15` | durée du jeton d'accès | 15 min est un bon compromis |
| `REFRESH_TOKEN_DAYS` | `30` | durée du jeton de rafraîchissement | réduire si la politique le demande |
| `AUTH_MODE` | `bearer` | `bearer` (en-têtes) ou `cookie` (cookies httpOnly) | **`cookie` en production** : `bearer` est refusé au démarrage hors développement |
| `JWT_SECRET_MIN_LENGTH` | `32` | longueur minimale du secret exigée | ne pas abaisser |
| `CORS_ORIGINS` | `http://localhost:4200` | origines autorisées, séparées par des virgules | **explicite** en production ; une origine locale est refusée |
| `SEED_PASSWORD` | `Demo2026!` | mot de passe des comptes de démonstration | valeur publique connue : ne jamais l'utiliser en production (ne pas lancer le seed) |
| `MFA_REQUIRED_ROLES` | *(vide)* | rôles exigeant un second facteur | `ADMIN,RH` en production : la garde **refuse** une liste qui ne les couvre pas |
| `MFA_ENCRYPTION_KEY` | *(vide, dérivée du secret JWT)* | clé Fernet de chiffrement des secrets TOTP | clé **dédiée** en production : elle survit à une rotation du secret JWT |
| `MFA_CHALLENGE_MINUTES` | `5` | durée de validité du défi MFA | 5 min suffit |

Génération d'une clé Fernet :

```powershell
cd C:\Users\LENOVO\Desktop\workadapt-agent\backend
.\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

### 2.3 Limitation de débit

| Variable | Défaut | Rôle |
|---|---|---|
| `RATE_LIMIT_IP_PER_MINUTE` | `60` | requêtes par minute et par adresse IP |
| `RATE_LIMIT_IP_AUTH_PER_MINUTE` | `10` | **tentatives de connexion** par minute et par IP |
| `RATE_LIMIT_USER_PER_MINUTE` | `240` | requêtes par minute et par utilisateur |
| `RATE_LIMIT_USER_PER_DAY` | `5000` | requêtes par jour et par utilisateur |
| `RATE_LIMIT_COUNTER_RETENTION_DAYS` | `7` | durée de conservation des compteurs |

Les compteurs vivent **en base** : ils survivent à un redémarrage et sont partagés par
toutes les instances du service. Une instance multiple ne les multiplie pas.

### 2.4 Fournisseur IA — Groq (unique fournisseur du V1)

| Variable | Défaut | Rôle | Recommandation |
|---|---|---|---|
| `GROQ_API_KEY` | *(vide)* | clé d'accès Groq | **jamais** dans Git, **jamais** journalisée, **jamais** exposée à l'interface. Vide = mode dégradé assumé |
| `LLM_BASE_URL` | `https://api.groq.com/openai/v1` | racine de l'API | ne pas changer sans vérifier la compatibilité |
| `LLM_MODELS` | table JSON (3 clés de rôle) | `principal`, `quotidien`, `repli` | JSON valide obligatoire : une table invalide **arrête** le démarrage |
| `LLM_PRICES` | table JSON | tarifs par modèle (USD / million de tokens) | sert au calcul du coût réel, pas à l'estimation |
| `LLM_TIMEOUT_S` | `30` | délai d'attente d'un appel | |
| `LLM_MAX_RETRIES` | `2` | tentatives **supplémentaires** après erreur réseau ou 5xx | un 429 n'est **jamais** rejoué en boucle |
| `LLM_MAX_CONCURRENCY` | `1` | appels simultanés du worker | **ne pas paralléliser** sans mesure |
| `LLM_BREAKER_FAILURES` | `5` | échecs consécutifs ouvrant le coupe-circuit | |
| `LLM_BREAKER_OPEN_S` | `60` | durée d'ouverture du coupe-circuit | |

#### Les deux variables qui décident de ce qui sort de l'entreprise

| Variable | Défaut | Rôle |
|---|---|---|
| `LLM_ALLOW_REAL_DATA` | **`false`** | autorise l'envoi de **données réelles** au fournisseur |
| `LLM_SYNTHETIC_ORGANIZATION_SLUGS` | *(vide)* | organisations dont les charges sont **explicitement synthétiques** |

Règle de sécurité, à ne jamais contourner :

- `LLM_ALLOW_REAL_DATA=false` → toute charge déclarée « données réelles » est
  **refusée avant le réseau** (fail-closed dans le fournisseur), même si le
  consentement `ai_transfer` est accordé ;
- `LLM_ALLOW_REAL_DATA=true` ne suffit pas : le consentement `ai_transfer` du
  collaborateur reste requis, et il est révocable à tout moment ;
- une organisation listée dans `LLM_SYNTHETIC_ORGANIZATION_SLUGS` est la seule porte
  d'entrée du chemin « charge synthétique » ; c'est ce qui permet de faire tourner
  une démonstration ou un pilote sur données fictives.

> **Tant que la rétention zéro (ZDR) du compte Groq n'est pas prouvée par écrit,
> `LLM_ALLOW_REAL_DATA` reste à `false`.** Le code est déjà fail-closed : ce drapeau
> est un verrou, pas un simple interrupteur.

### 2.5 Quotas LLM

| Variable | Défaut | Rôle |
|---|---|---|
| `LLM_DAILY_REQUEST_BUDGET` | `1000` | requêtes par jour, par organisation |
| `LLM_DAILY_TOKEN_BUDGET` | `200000` | tokens par jour, par organisation |
| `LLM_MINUTE_TOKEN_BUDGET` | `8000` | tokens par minute |
| `LLM_DAILY_COST_BUDGET_USD` | `1.0` | coût quotidien maximal, en dollars |
| `LLM_DAILY_REQUEST_BUDGET_PER_EMPLOYEE` | `40` | requêtes par jour, par collaborateur |
| `LLM_DAILY_TOKEN_BUDGET_PER_EMPLOYEE` | `40000` | tokens par jour, par collaborateur |

Le palier gratuit de Groq a été **mesuré** (13/12/2026) : 1 000 requêtes et
200 000 tokens par jour, 8 000 tokens par minute. Un resserrement du palier est
annoncé (10 requêtes/minute, 100 requêtes/jour) : le dimensionnement retenu dans
`.env.example` reste `LLM_DAILY_REQUEST_BUDGET=1000`, mais **une installation sur le
palier gratuit doit régler 100**.

Le quota par collaborateur existe pour qu'une seule personne ne consomme pas le budget
de l'organisation. Un travail qui ne vise personne (veille agrégée) n'y est pas soumis :
il ne porte pas de donnée personnelle.

### 2.6 Recherche web (veille)

| Variable | Défaut | Rôle |
|---|---|---|
| `BRAVE_API_KEY` | *(vide)* | fournisseur **principal** |
| `BRAVE_BASE_URL` | `https://api.search.brave.com/res/v1/web/search` | racine de l'API |
| `TAVILY_API_KEY` | *(vide)* | fournisseur de **repli** |
| `TAVILY_BASE_URL` | `https://api.tavily.com/search` | racine de l'API |
| `WEB_DAILY_REQUEST_BUDGET` | `20` | requêtes par jour, par organisation |
| `WEB_MONTHLY_REQUEST_BUDGET` | `100` | requêtes par mois, par organisation |
| `WEB_RESULTS_PER_QUERY` | `5` | résultats conservés par requête |
| `WEB_MAX_SOURCE_AGE_DAYS` | `365` | âge maximal d'une source retenue |
| `WEB_TIMEOUT_S` | `15` | délai d'attente d'une recherche |
| `WATCH_BATCH_SIZE` | `15` | candidats traités par lot d'agent |
| `WATCH_MAX_QUERIES_PER_RUN` | `5` | requêtes web par passe de veille |

Sans clé, le fournisseur n'est **pas disponible** : le code ne tente aucun appel et
l'interface annonce la situation. La veille repose alors sur le signal local observé
par le collecteur.

### 2.7 Conservation des données

| Variable | Défaut | Rôle |
|---|---|---|
| `RETENTION_COLLECTE_JOURS` | `30` | conservation des faits **bruts** de collecte |
| `RETENTION_AGENTS_JOURS` | `365` | conservation des **productions** d'agents |
| `RETENTION_JETONS_JOURS` | `30` | conservation des jetons révoqués |
| `ANALYSIS_WINDOW_DAYS` | `30` | fenêtre d'analyse des observations |

La purge est appliquée chaque jour **par le worker** : sans worker, aucune purge n'a
lieu. Ce qui porte une preuve — niveaux vérifiés, historique de formation et
d'évaluation, certificats, journal d'audit — n'est **jamais** effacé automatiquement.
Durées détaillées : `POLITIQUE_DE_CONSERVATION.md`.

---

## 3. Frontend — configurations de build

| Fichier | Configuration Angular | `apiMode` | `apiBaseUrl` | `persistSession` | Marqueur |
|---|---|---|---|---|---|
| `environment.ts` | socle non remplacé (`test`, développement direct) | `demo` | `''` | `true` | `DEVELOPPEMENT` |
| `environment.demo.ts` | `demo` (`npm run start:demo`, `npm run build:demo`) | `demo` | `/api` | `false` | `DEMONSTRATION` |
| `environment.server.ts` | `development` / `server` (`ng serve`, `npm run start`, `npm run start:server`, `npm run build:server`) | `server` | `http://127.0.0.1:8010/api/v1` | `true` | `SERVEUR_LOCAL` |
| `environment.deploiement.ts` | `production` / `deploiement` (**`npm run build`**, `npm run build:deploiement`) | `server` | `/api` | `false` | `DEPLOIEMENT` |

| Champ | Signification |
|---|---|
| `apiMode` | `demo` = adaptateur local sans serveur ; `server` = API réelle |
| `apiBaseUrl` | racine des routes ; `/api` suppose un reverse proxy qui sert l'API et les fichiers statiques |
| `persistSession` | `false` = la session vit dans un cookie `httpOnly` posé par le serveur ; le navigateur ne conserve **aucun** jeton |
| `buildMarker` | inscrit **dans le bundle** : il permet de contrôler l'artefact livré |

### 3.1 Le contrôle de build

```powershell
cd C:\Users\LENOVO\Desktop\workadapt-agent\frontend
npm run build:deploiement      # construit PUIS contrôle l'artefact
npm run check:build            # contrôle seul
```

Le contrôle échoue si :

- `environment.deploiement.ts` n'est plus en `apiMode: 'server'`, ou si
  `persistSession` redevient `true` ;
- l'artefact construit ne porte pas le marqueur `DEPLOIEMENT` ;
- l'artefact porte **aussi** le marqueur `DEMONSTRATION` (builds mélangés).

### 3.2 Rappel important

`npm run build` (configuration `production`) produit désormais le build **de
déploiement** (`environment.deploiement.ts`, marqueur `DEPLOIEMENT`) et passe le
contrôle. La vitrine hors ligne est isolée dans `npm run build:demo` : son
artefact porte `DEMONSTRATION` et le contrôle automatique le **refuse** (code 1)
s'il est présenté comme livrable. Le contrôle empêche l'erreur par la commande
documentée, pas par la seule vigilance.

---

## 4. Collecteur local (poste)

Fichier `data/config.local.json` (non versionné) :

```json
{
  "sync": {
    "enabled": true,
    "endpoint": "http://127.0.0.1:8010/api/v1/collecte/evenements"
  }
}
```

| Élément | Emplacement | Remarque |
|---|---|---|
| `sync.enabled` | `data/config.local.json` | `false` par défaut dans `config.json` |
| `sync.endpoint` | `data/config.local.json` | URL de l'API du poste |
| jeton de poste | **variable d'environnement** `WORKADAPT_TOKEN` | jamais écrit dans un fichier ; affiché une seule fois par `python -m app.db.device` |
| rétention locale | `data/config.local.json` | 30 jours par défaut |

```powershell
$env:WORKADAPT_TOKEN = "<jeton affiché par la commande>"
python .\workadapt_agent.py --config .\data\config.local.json
```

---

## 5. Configurations type

### 5.1 Développement (défaut)

```dotenv
APP_ENV=development
AUTH_MODE=bearer
CORS_ORIGINS=http://localhost:4200
LLM_ALLOW_REAL_DATA=false
LLM_SYNTHETIC_ORGANIZATION_SLUGS=
MFA_REQUIRED_ROLES=
```

### 5.2 Démonstration IA sur données synthétiques

```dotenv
APP_ENV=development
GROQ_API_KEY=<clé de démonstration>
LLM_ALLOW_REAL_DATA=false
LLM_SYNTHETIC_ORGANIZATION_SLUGS=demo-synthetique
```

Seules les charges **déclarées synthétiques** de cette organisation passent. Aucune
donnée réelle ne sort.

### 5.3 Pilote encadré — **uniquement après preuve ZDR écrite**

```dotenv
APP_ENV=production
AUTH_MODE=cookie
JWT_SECRET=<≥32 caractères aléatoires>
CORS_ORIGINS=https://pilote.exemple.fr
MFA_REQUIRED_ROLES=ADMIN,RH
MFA_ENCRYPTION_KEY=<clé Fernet dédiée>
LLM_ALLOW_REAL_DATA=true
```

### 5.4 Reverse proxy — ce qu'il doit faire

| Exigence | Pourquoi |
|---|---|
| servir `/api` vers l'API sur `127.0.0.1:8010` | le build livré utilise une URL relative |
| servir les fichiers statiques de `frontend/dist/frontend/browser` | `index.html`, chunks, assets |
| transmettre `X-Forwarded-Proto` et `X-Forwarded-For` | HTTPS obligatoire ; le rate-limit par IP s'appuie sur l'adresse client |
| TLS (HTTPS) | le cookie de session est `httpOnly` **et** `secure` en production |
| ne pas journaliser le corps des requêtes `/auth/login` | le mot de passe ne doit pas fuiter dans les journaux du proxy |

---

## 6. Erreurs de configuration fréquentes

| Message | Cause | Correction |
|---|---|---|
| « secret de signature de développement » | `JWT_SECRET` non changé en production | générer un secret aléatoire ≥ 32 caractères |
| « `bearer` est refusé hors développement » | `AUTH_MODE=bearer` en production | `AUTH_MODE=cookie` |
| « origine locale refusée » | `CORS_ORIGINS` contient `localhost` | mettre l'origine réelle du frontend |
| « la double authentification doit couvrir ADMIN et RH » | `MFA_REQUIRED_ROLES` incomplet | `MFA_REQUIRED_ROLES=ADMIN,RH` |
| « table de modèles invalide » | `LLM_MODELS` / `LLM_PRICES` : JSON malformé | vérifier les guillemets et les virgules |
| `DONNEES_REELLES_BLOQUEES` | `LLM_ALLOW_REAL_DATA=false` et charge réelle | **comportement attendu** : ne pas contourner, proves ZDR d'abord |
| `CLE_ABSENTE` (veille) | `BRAVE_API_KEY` / `TAVILY_API_KEY` absentes | approvisionnement ; en attendant, la veille locale reste active |
| `401` sur `/api/v1/auth/refresh` | cookie de session expiré | se reconnecter ; en déploiement, le cookie est renewé par le client HTTP |

---

## 7. Vérifier sa configuration sans rien divulguer

```powershell
# L'état public de la configuration, sans aucun secret :
Invoke-RestMethod http://localhost:8010/health

# L'état des agents, qui expose llm_configured et real_data_allowed :
$login = Invoke-RestMethod -Method Post http://localhost:8010/api/v1/auth/login `
  -ContentType 'application/json' `
  -Body '{"email":"yassine.berrada@workadapt.demo","password":"Demo2026!"}'
Invoke-RestMethod http://localhost:8010/api/v1/admin/agents/etat `
  -Headers @{ Authorization = "Bearer $($login.access_token)" } |
  Select-Object llm_configured, real_data_allowed
```

`/health` et cet endpoint ne renvoient **aucune clé**, **aucun secret de signature** et
**aucune charge utile** de travail : ce sont des vues d'infrastructure.

---

*Document conforme à `backend/app/core/config.py` et
`backend/.env.example` au 2026-12-13. En cas d'écart, le code fait foi.*

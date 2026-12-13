# WORKADAPT AI — Guide d'exploitation

**Public :** administrateur système et exploitant de l'installation
**Version :** Phase 3 (agents LLM réels, branche `feature/collecteur-api`)
**Date :** 13 décembre 2026

> Ce guide décrit l'exploitation **réelle** de l'installation : démarrer, configurer,
> surveiller, réagir à un incident, sauvegarder, restaurer et mettre à jour. Il ne
> promet rien que le code ne fasse. Les limites connues sont dans
> `FINAL_WORKADAPT_DELIVERY_REPORT.md` § 8.

---

## 1. Architecture d'exploitation

Une installation WorkAdapt comporte **quatre composants** :

| Composant | Rôle | Processus |
|---|---|---|
| **PostgreSQL 16** | Données, quotas, file de travail, journal d'audit | Service Windows `workadapt-postgres` (ou instance portable) |
| **API FastAPI** | Authentification, métier, lecture/écriture, aucune génération | `uvicorn app.main:app` |
| **Worker d'agents** | Seul composant qui appelle Groq ; traite la file | `python -m app.worker` |
| **Frontend Angular** | Interface française, build statique | Serveur de fichiers / nginx |

**Règles d'architecture à ne pas contourner :**

- Le service HTTP **n'appelle jamais** le fournisseur LLM. Un pic d'interface ne doit
  pas déclencher un appel payant.
- Le worker est **mono-appel** : un seul appel LLM à la fois, pour tenir le plafond de
  tokens par minute.
- Le worker est **partagé** par toutes les organisations : la sélection traverse les
  organisations, le traitement est cloisonné.
- Une installation = **une entreprise**. Le schéma porte `organization_id` partout,
  mais le V1 ne fait pas de SaaS multi-client.

---

## 2. Prérequis

- Windows Server ou Windows 11 (les scripts sont en PowerShell) ; Linux possible pour
  PostgreSQL/API, les scripts d'exploitation fournis sont Windows.
- **PostgreSQL 16** sur le port **5433** (le 5432 est souvent occupé).
- **Python 3.12** et l'environnement `backend/.venv`.
- **Node.js 22+** et npm 11+ pour construire le frontend.
- Un compte **Groq** (palier gratuit) et sa clé API — facultatif : sans clé, le produit
  fonctionne en mode dégradé.
- Facultatif : une clé **Brave Search** ou **Tavily** pour la recherche web de la veille.

---

## 3. Installation

### 3.1 Base de données

```powershell
cd backend
.\scripts\start-db.ps1          # démarre l'instance PostgreSQL portable (port 5433)
```

En production, enregistrer PostgreSQL comme service Windows, dans un PowerShell
**élevé** :

```powershell
.\scripts\install-db-service.ps1
```

Le script refuse de s'exécuter sans élévation (garde explicite). Il enregistre le
service en démarrage automatique et configure trois tentatives de redémarrage.
**Statut actuel de cette étape : NOT READY** — l'enregistrement n'a pas été exécuté
dans l'environnement de recette (voir rapport final § 8).

### 3.2 Entreprise, schéma, administrateur

```powershell
.\scripts\install-entreprise.ps1 -Nom "Entreprise SA" -EmailAdmin admin@exemple.fr -CreerBase
```

Le script, dans l'ordre :

1. crée la base si `-CreerBase` est demandé ;
2. applique les migrations Alembic ;
3. crée l'organisation de l'installation ;
4. écrit la **version initiale** du catalogue d'outils ;
5. provisionne le compte administrateur avec un mot de passe provisoire **affiché une
   seule fois** ;
6. écrit `backend/.env` avec un **secret JWT généré**.

> Le mot de passe provisoire n'est conservé nulle part en clair. Il doit être changé à
> la première connexion. Un `.env` déjà personnalisé n'est jamais écrasé sans
> `-ForceSecret`.

### 3.3 Dépendances

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

cd ..\frontend
npm ci
```

### 3.4 Démarrage

Deux processus **distincts**, dans deux fenêtres ou deux services :

```powershell
# API (ne contacte jamais Groq)
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010

# Worker d'agents (le seul à contacter Groq)
cd backend
.\.venv\Scripts\python.exe -m app.worker
```

Le worker applique la **même garde de démarrage** que l'API : une configuration de
production invalide l'empêche de démarrer.

### 3.5 Frontend

```powershell
cd frontend
npm run build:deploiement
```

Le build est statique ; il est servi par nginx ou le serveur de fichiers de
l'organisation. L'URL de l'API est paramétrée dans
`environment.deploiement.ts` (ou la configuration équivalente) et doit pointer vers
l'API réelle, pas vers `localhost` sur le poste du collaborateur.

### 3.6 Vérification

```powershell
Invoke-RestMethod http://127.0.0.1:8010/health
```

Réponse attendue (extrait) :

```json
{
  "status": "ok",
  "database": "up",
  "environment": "production",
  "worker": { "file": "up", "jobs_en_attente": 0 },
  "llm": {
    "fournisseur": "groq",
    "configure": true,
    "circuit_ouvert": false,
    "donnees_reelles_autorisees": false,
    "quota": { "requetes": 0, "tokens": 0 }
  }
}
```

`configure: false` n'est pas une panne : c'est le mode dégradé (aucune clé, ou clé
révoquée). `donnees_reelles_autorisees: false` est l'état **attendu** tant que la ZDR
n'est pas prouvée.

---

## 4. Configuration

Le fichier de configuration est `backend/.env`. Il n'est **jamais** versionné.

### 4.1 Base et session

| Variable | Rôle | Remarque |
|---|---|---|
| `APP_ENV` | `development` ou `production` | La garde de démarrage refuse les valeurs de développement en production |
| `DATABASE_URL` | Connexion PostgreSQL | `postgresql+psycopg://…` |
| `TEST_DATABASE_URL` | Base des tests pytest | Jamais la base de production |
| `JWT_SECRET` | Signature des jetons | **Généré** par l'installation ; ≥ 32 caractères en production |
| `AUTH_MODE` | `bearer` (dev) ou `cookie` (prod) | `bearer` est refusé en production |
| `CORS_ORIGINS` | Origines autorisées | Une origine locale est refusée en production |
| `MFA_REQUIRED_ROLES` | Rôles à second facteur obligatoire | `ADMIN,RH` recommandé |
| `MFA_ENCRYPTION_KEY` | Chiffrement des secrets TOTP | Clé Fernet ; sinon dérivée du secret JWT |

### 4.2 Fournisseur LLM

| Variable | Valeur par défaut | Rôle |
|---|---|---|
| `GROQ_API_KEY` | vide | Clé Groq ; **uniquement** dans l'environnement du backend |
| `LLM_ALLOW_REAL_DATA` | `false` | Autorise l'envoi de données réelles. **Ne pas lever avant la preuve ZDR** |
| `LLM_MODELS` | `gpt-oss-120b` / `gpt-oss-20b` / `qwen3.8-27b` | Table des modèles par clé |
| `LLM_PRICES` | tarifs par million de tokens | Sert au coût réel de chaque exécution |
| `LLM_TIMEOUT_S` | `30` | Délai d'un appel |
| `LLM_MAX_RETRIES` | `2` | Tentatives après erreur réseau ou 5xx |
| `LLM_DAILY_REQUEST_BUDGET` | `1000` | Plafond de requêtes/jour de l'organisation |
| `LLM_DAILY_TOKEN_BUDGET` | `200000` | Plafond de tokens/jour |
| `LLM_MINUTE_TOKEN_BUDGET` | `8000` | Plafond de tokens/minute |
| `LLM_DAILY_COST_BUDGET_USD` | `1.0` | Plafond de coût/jour |
| `LLM_DAILY_REQUEST_BUDGET_PER_EMPLOYEE` | `40` | Plafond par collaborateur |
| `LLM_DAILY_TOKEN_BUDGET_PER_EMPLOYEE` | `40000` | Plafond de tokens par collaborateur |
| `LLM_MAX_CONCURRENCY` | `1` | Appels simultanés (ne pas augmenter sans mesurer) |
| `LLM_BREAKER_FAILURES` | `5` | Échecs consécutifs avant ouverture du circuit |
| `LLM_BREAKER_OPEN_S` | `60` | Durée d'ouverture du circuit |
| `LLM_SYNTHETIC_ORGANIZATION_SLUGS` | vide | Organisations autorisées au chemin « contenu synthétique » |

### 4.3 Recherche web (veille)

| Variable | Défaut | Rôle |
|---|---|---|
| `BRAVE_API_KEY` | vide | Fournisseur principal |
| `TAVILY_API_KEY` | vide | Repli |
| `WEB_DAILY_REQUEST_BUDGET` | `20` | Requêtes web/jour |
| `WEB_MONTHLY_REQUEST_BUDGET` | `100` | Requêtes web/mois |
| `WEB_RESULTS_PER_QUERY` | `5` | Résultats conservés |
| `WEB_MAX_SOURCE_AGE_DAYS` | `365` | Âge maximal d'une source |
| `WATCH_BATCH_SIZE` | `15` | Candidats par lot |
| `WATCH_MAX_QUERIES_PER_RUN` | `5` | Requêtes web par passe |

Sans clé, la veille le dit (`CLE_ABSENTE`) et le chemin « signal local » reste
disponible.

### 4.4 Conservation et débit

| Variable | Défaut | Rôle |
|---|---|---|
| `RETENTION_COLLECTE_JOURS` | `30` | Données brutes de collecte |
| `RETENTION_AGENTS_JOURS` | `365` | Traces d'agents |
| `RETENTION_JETONS_JOURS` | `30` | Jetons de poste |
| `RATE_LIMIT_*` | voir `.env.example` | Limitation de débit en base |

---

## 5. Quotas et dimensionnement

### 5.1 Ce que Groq accorde (observé le 13/12/2026)

| Ressource | Valeur observée |
|---|---|
| Requêtes / jour | 1 000 |
| Tokens / jour | 200 000 |
| Tokens / minute | 8 000 |
| Requêtes / minute | selon le palier (le `retry-after` a été observé entre 13 et 23 s) |
| Région | `fra` |

**Resserrement annoncé au 14/12/2026 : 10 requêtes/minute et 100 requêtes/jour.**
Le dimensionnement de l'installation est donc fixé à **100 requêtes/jour** et non
1 000. Pour l'appliquer :

```dotenv
LLM_DAILY_REQUEST_BUDGET=100
LLM_DAILY_TOKEN_BUDGET=200000
LLM_MINUTE_TOKEN_BUDGET=8000
LLM_DAILY_REQUEST_BUDGET_PER_EMPLOYEE=4
```

### 5.2 Ce qu'un appel coûte réellement

Sur la recette, un appel réel a consommé entre **2 000 et 5 200 tokens**. À
8 000 tokens/minute, cela signifie **un appel par minute au maximum**, ce que le
worker sérialisé respecte naturellement. Ne pas augmenter
`LLM_MAX_CONCURRENCY` sans avoir mesuré.

### 5.3 Comportement en cas de 429

| Situation | Comportement |
|---|---|
| Plafond **par minute** du fournisseur | Le fournisseur renvoie `retry-after` ; le worker reprend après ce délai, borné entre 1 s et 15 min (60 s par défaut) |
| Plafond **quotidien** du produit | Le quota est vérifié **avant** l'appel ; le job est repoussé à la reconstitution du quota |
| Plafond **par collaborateur** | Le job concerné attend ; les autres collaborateurs ne sont pas bloqués |
| Échecs répétés | Le coupe-circuit s'ouvre après 5 échecs consécutifs, pendant 60 s |

Le quota ne « perd » plus une journée pour une fenêtre de 23 secondes : c'était le
défaut corrigé en T10.

---

## 6. Supervision

### 6.1 Sonde de santé

`GET /health` renvoie : base, file du worker, configuration LLM, circuit, quotas
consommés. Aucun secret, aucune donnée personnelle.

Seuils d'alerte suggérés :

| Indicateur | Seuil |
|---|---|
| `database` ≠ `up` | alerte immédiate |
| `worker.jobs_en_attente` > 50 pendant > 10 min | worker arrêté ou bloqué |
| `llm.configure` = false alors qu'une clé est attendue | clé absente ou refusée |
| `llm.circuit_ouvert` = true > 5 min | panne fournisseur ou clé invalide |
| `llm.quota.requetes` ≥ 90 % du plafond | préparer le lendemain, informer |

### 6.2 Journaux

- Les journaux du worker contiennent : identifiant de **travail**, agent, modèle,
  tokens, latence, statut. **Jamais** l'identité du collaborateur.
- Les journaux de l'API contiennent les requêtes HTTP et les erreurs applicatives.
- Le journal d'audit est en base (`audit_log`) : il est la référence pour une enquête,
  pas le fichier de log.

Recommandation : rotation quotidienne, rétention 30 jours, accès restreint.

### 6.3 Indicateurs métier

Les exécutions d'agents sont dans `agent_runs` : modèle, version de prompt, empreintes,
tokens d'entrée/sortie, coût, latence, statut. Les propositions de catalogue sont dans
`catalogue_proposals` (statut `PENDING` / `APPROVED` / `REFUSED`).

Requête utile — consommation du jour :

```sql
SELECT agent_name,
       count(*)                    AS executions,
       sum(tokens_in + tokens_out) AS tokens,
       sum(cost_usd)               AS cout,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50_ms
FROM agent_runs
WHERE created_at >= date_trunc('day', now())
  AND status <> 'REJECTED'
GROUP BY agent_name
ORDER BY tokens DESC;
```

---

## 7. Incidents — procédures

### 7.1 Clé Groq révoquée ou compromise

1. **Révoquer** la clé dans la console Groq (action immédiate, hors produit).
2. Remplacer `GROQ_API_KEY` dans `backend/.env`.
3. **Redémarrer le worker** (il lit la configuration au démarrage).
4. Vérifier `/health` : `llm.configure = true`, circuit fermé.
5. Les jobs en échec portent `FOURNISSEUR_NON_CONFIGURE` ; les rejouer après retour.
6. Consigner l'incident et la date de rotation.

**Aucune clé ne doit être copiée dans un ticket, un courriel ou un journal.** Le
scanner de secrets (`python -m tools.scan_secrets_t9`) doit rester vert.

### 7.2 Retrait du consentement IA par un collaborateur

Le retrait est **immédiat** : les travaux `PENDING` de ce collaborateur passent en
`CANCELLED` avec le code `CONSENTEMENT_IA_RETIRE`. Aucun appel ne part, même si le
worker tourne.

À vérifier :

```sql
SELECT status, count(*)
FROM agent_jobs
WHERE employee_id = '<employee_id>'
GROUP BY status;
```

Aucun job ne doit rester `PENDING` ou `RUNNING` pour ce collaborateur.

> **Réserve connue :** l'écran collaborateur qui devrait afficher « génération IA
> temporairement indisponible » n'est pas rendu (NOT READY). Le serveur est correct ;
> l'interface ne l'affiche pas encore.

### 7.3 Panne du fournisseur LLM

- Le coupe-circuit s'ouvre après 5 échecs consécutifs, pour 60 s.
- Les jobs échouent proprement ; le repli déterministe reste servi et **étiqueté**.
- L'interface et le parcours ne s'arrêtent pas : dépôt de CV, preuves, évaluation et
  certification continuent.
- Surveiller `llm.circuit_ouvert` ; ne pas redémarrer en boucle.

### 7.4 Base de données indisponible

1. `/health` échoue ou renvoie une erreur de base.
2. Démarrer/redémarrer PostgreSQL :
   ```powershell
   .\scripts\start-db.ps1
   # ou, si le service est installé :
   Restart-Service workadapt-postgres
   ```
3. Vérifier `SELECT 1` et `alembic current`.
4. Redémarrer l'API et le worker.
5. Si la base est corrompue : restaurer la dernière sauvegarde (§ 8), puis rejouer les
   migrations.

### 7.5 Worker bloqué ou arrêté

- Un job laissé `RUNNING` par un worker mort est **repris** au démarrage suivant
  (`reprendre()`), après expiration du bail.
- Redémarrer le worker est sûr : la sélection utilise `FOR UPDATE SKIP LOCKED`.
- Si les jobs s'accumulent sans être traités, vérifier que le worker tourne et que
  `/health` voit la file.

### 7.6 Fuite de donnée personnelle dans un journal

1. Isoler le fichier de log concerné.
2. Identifier la source (le worker ne journalise pas l'identité : une fuite vient
   probablement d'un message d'erreur ou d'un outil externe).
3. Corriger le code qui imprime la donnée, ajouter un test de non-régression.
4. Purger le journal, consigner l'incident dans le registre des traitements.

---

## 8. Sauvegarde et restauration

### 8.1 Sauvegarde

```powershell
cd backend
.\scripts\dump-db.ps1
# ou vers un emplacement dédié :
.\scripts\dump-db.ps1 -Destination D:\sauvegardes\workadapt-2026-12-13.sql
```

Planifier **une sauvegarde quotidienne** avant la passe de nuit du worker, et conserver
les 30 derniers jours hors du serveur.

### 8.2 Restauration

La restauration est **destructive**. Le script refuse d'écraser une base existante sans
`-Force` et s'arrête au premier ordre en erreur.

```powershell
.\scripts\restore-db.ps1 -File D:\sauvegardes\workadapt-2026-12-13.sql
```

À l'issue, le script contrôle le nombre de tables et la version Alembic enregistrée.

### 8.3 Preuve de restauration

Une sauvegarde non restaurée n'est pas une sauvegarde. La CI et l'outil de preuve
restaurent sur **deux bases jetables**, posent un marqueur et vérifient qu'il est
revenu. Rejouer cette preuve après chaque changement de schéma.

---

## 9. Mises à jour

### 9.1 Procédure

1. **Sauvegarder** (§ 8.1).
2. Récupérer la version.
3. Mettre à jour les dépendances (`pip install -e ".[dev]"`, `npm ci`).
4. Appliquer les migrations :
   ```powershell
   .\scripts\update-db.ps1 -Verifier
   ```
5. Reconstruire le frontend (`npm run build:deploiement`).
6. Redémarrer **le worker puis l'API** (dans cet ordre : le worker doit connaître le
   nouveau schéma avant de traiter).
7. Vérifier `/health` et une opération de bout en bout.

### 9.2 Rollback

```powershell
.\scripts\update-db.ps1 -Rollback -Steps 1
```

Un rollback de migration ne restaure pas les données : si la mise à jour a modifié des
données, restaurer la sauvegarde correspondante. Tester le rollback sur une copie avant
la production.

### 9.3 Rotation des secrets

| Secret | Effet d'une rotation |
|---|---|
| `JWT_SECRET` | Toutes les sessions sont invalidées (les utilisateurs se reconnectent) ; si `MFA_ENCRYPTION_KEY` est vide, les enrôlements TOTP existants deviennent illisibles — **définir une clé Fernet dédiée en production** |
| `MFA_ENCRYPTION_KEY` | Déchiffre les secrets TOTP ; une rotation sans migration rend les enrôlements invalides |
| `GROQ_API_KEY` | Redémarrer le worker |
| Mots de passe admin | À changer à la première connexion, puis selon la politique |

---

## 10. Conformité et gouvernance des données

- **Consentement IA** (`ai_transfer`) : distinct du consentement de collecte et du
  partage avec l'encadrant ; révocable ; nomme Groq et le transfert hors UE.
- **ZDR** : tant que `LLM_ALLOW_REAL_DATA=false`, seuls des contenus synthétiques sont
  envoyés. La levée exige une preuve écrite et datée de la rétention zéro du compte
  Groq.
- **Minimisation** : seuls les extraits nécessaires sont envoyés ; l'identité du
  collaborateur n'est pas transmise.
- **Revue humaine** : aucune proposition de veille n'est publiée automatiquement ;
  l'administrateur approuve, refuse ou demande une modification.
- **Traçabilité** : chaque exécution porte modèle, version de prompt, empreintes,
  tokens, coût, latence et statut.
- **Conservation** : appliquée par le worker, documentée dans
  `POLITIQUE_DE_CONSERVATION.md` ; le registre est dans
  `REGISTRE_DES_TRAITEMENTS.md` ; le DPA est dans `WORKADAPT_AI_DPA.md`.

---

## 11. Checklist de mise en service

- [ ] PostgreSQL démarré (et service enregistré — **NOT READY** aujourd'hui)
- [ ] Base migrée, `alembic check` silencieux
- [ ] `install-entreprise.ps1` exécuté, mot de passe admin changé
- [ ] `.env` complet, secret JWT généré, `AUTH_MODE=cookie`, `APP_ENV=production`
- [ ] `MFA_ENCRYPTION_KEY` définie, `MFA_REQUIRED_ROLES=ADMIN,RH`
- [ ] `GROQ_API_KEY` renseignée **si** le flux IA est autorisé
- [ ] `LLM_ALLOW_REAL_DATA=false` tant que la ZDR n'est pas prouvée
- [ ] Budgets réglés à 100 req/jour (resserrement du 14/12/2026)
- [ ] Worker démarré, `/health` vert, file vide
- [ ] Frontend construit avec l'URL d'API de production
- [ ] Sauvegarde planifiée et **restauration testée**
- [ ] Scanner de secrets vert
- [ ] Journaux sans donnée nominative
- [ ] Points NOT READY du rapport final relus et acceptés par écrit

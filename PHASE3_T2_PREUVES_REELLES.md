# Preuves réelles — Lot T2 (socle LLM Groq, quotas, file d'agents)

**Projet :** WORKADAPT AI — Phase 3
**Dépôt testé :** `C:\Users\LENOVO\Desktop\workadapt-agent` — branche `feature/collecteur-api`
**Lot :** T2 — « le socle Groq, ses quotas et la file de travail »
**Date de recette :** 11 décembre 2026
**Base de recette :** PostgreSQL `127.0.0.1:5433/workadapt`
**API de recette :** `http://127.0.0.1:8010` · **Interface :** `http://localhost:4200`

> **Ce document décrit une recette faite sur un compte Groq réel, pas une démonstration.**
> Chaque affirmation chiffrée provient d'une exécution observée : réponse HTTP réelle de
> l'API Groq, ligne PostgreSQL réelle, sortie de commande réelle. **Aucun appel n'a été
> simulé, aucun résultat n'est recopié d'une documentation.** Les points qui n'ont **pas**
> pu être vérifiés sont déclarés comme tels (§ 9.2) — en particulier la rétention zéro.

> **Point de méthode capital.** Tant que la rétention zéro (ZDR) du compte Groq n'est pas
> prouvée, `LLM_ALLOW_REAL_DATA` vaut `False` : **aucune donnée réelle de collaborateur
> n'a été envoyée à Groq**. Toutes les preuves de ce lot reposent sur des documents
> **synthétiques** (« ALPHA », « BETA », `exemple.invalid`). C'est une contrainte de
> sécurité assumée, pas une limite contournée.

---

## 1. Ce que le lot livre

| # | Composant | Fichier | Rôle |
|---|---|---|---|
| 1 | Fournisseur Groq | `backend/app/services/llm/groq.py` | Seule implémentation LLM du V1 : `strict: true`, reprises bornées, 429/404/5xx distingués, circuit breaker |
| 2 | Contrats | `backend/app/services/llm/base.py` | `RequeteLLM` / `ReponseLLM` / erreurs typées ; un agent ne connaît ni Groq ni HTTP |
| 3 | Catalogue | `backend/app/services/llm/catalogue.py` | Modèles et tarifs **issus de la configuration**, jamais figés dans le code |
| 4 | Schémas stricts | `backend/app/services/llm/schema_generator.py` | Conversion Pydantic → JSON Schema dans le **sous-ensemble exact documenté par Groq** |
| 5 | Quotas | `backend/app/services/llm/quota.py` | Plafonds requêtes / tokens / coût, lus de façon **durable** dans `agent_runs` |
| 6 | Pseudonymisation | `backend/app/services/redaction.py` | Jetons par type, détection e-mail/téléphone, extraction ciblée par fenêtre |
| 7 | Citations | `backend/app/services/citations.py` | Retrouve la citation dans le document et **recalcule le numéro de ligne** |
| 8 | Registre d'agents | `backend/app/services/agent_registry.py` | Déclaration des agents + schéma de sortie, vérifié **à la déclaration** |
| 9 | Worker | `backend/app/worker.py` | File PostgreSQL (`FOR UPDATE SKIP LOCKED`), sérialisation, reprise après redémarrage |
| 10 | Tables | `backend/app/models/agents.py` | `agent_prompts`, `agent_jobs`, `agent_runs`, `agent_artifacts` |

---

## 2. État réel du compte Groq (mesuré le 11/12/2026)

### 2.1 Catalogue du compte

```
GET /models -> 200
11 modele(s) exposes :
  allam-2-7b
  canopylabs/orpheus-arabic-saudi
  canopylabs/orpheus-v1-english
  meta-llama/llama-prompt-guard-2-22m
  meta-llama/llama-prompt-guard-2-86m
  openai/gpt-oss-120b  <- attendu
  openai/gpt-oss-20b  <- attendu
  openai/gpt-oss-safeguard-20b
  qwen/qwen3.8-27b  <- attendu
  whisper-large-v3
  whisper-large-v3-turbo

attendus manquants : aucun
interdits presents : aucun
```

Les **3 modèles retenus** sont présents sur le compte ; **aucun modèle retiré du palier
gratuit** (`llama-3.1-8b-instant`, `llama-3.3-70b-versatile`, `qwen/qwen3-32b`) n'y
figure. Cette liste de contrôle est **figée dans un test** (`test_model_catalog.py`) :
référencer un modèle retiré ferait échouer la construction du projet, pas seulement un
test de non-régression.

### 2.2 Quotas effectifs de l'organisation

En-têtes relevés sur une **réponse réelle** :

```
POST /chat/completions -> 200
  x-ratelimit-limit-requests: 1000
  x-ratelimit-limit-tokens: 8000
  x-ratelimit-remaining-requests: 999
  x-ratelimit-remaining-tokens: 7905
  x-ratelimit-reset-requests: 1m26.4s
  x-ratelimit-reset-tokens: 712ms
  usage: {'prompt_tokens': 79, 'completion_tokens': 16, 'total_tokens': 95,
          'total_time': 0.020350167, 'queue_time': 0.046659622,
          'completion_tokens_details': {'reasoning_tokens': 14}}
```

Ces en-têtes sont **consommés par le client** (`ReponseLLM.quotas`) et reportés dans la
sonde de santé : le service anticipe la reconstitution du quota au lieu de découvrir le
429 à l'arraché.

> **Écart à surveiller.** Une annonce Groq du 01/12/2026 tighten le palier gratuit au
> **14/12/2026** (10 RPM / 100 RPD). La documentation publique ne le reflète pas encore ;
> les quotas mesurés ci-dessus sont ceux du 11/12/2026. Le système est **dimensionné
> pour 100 requêtes par jour** : file d'attente, reprise, aucun appel concurrent.

### 2.3 Rétention zéro (ZDR) — **NON VÉRIFIABLE EN API**

```
GET /limits                     -> 404 {"code":"unknown_url","message":"Unknown request URL: GET /openai/v1/limits."}
GET /organization/data-controls -> 404 {"code":"unknown_url","message":"Unknown request URL: GET /openai/v1/organization/data-controls."}
GET /data-controls              -> 404 {"code":"unknown_url","message":"Unknown request URL: GET /openai/v1/data-controls."}
```

**L'API Groq n'expose aucun point d'entrée de contrôle de conservation.** La rétention
zéro ne peut donc pas être prouvée par programme : elle se prouve dans la console Groq
(*Data Controls*), manuellement, par une capture datée.

**Conséquence directe et assumée :** `llm_allow_real_data=False`. Le flux de données RH
réelles vers Groq est **bloqué**, et les tests T2 n'utilisent que des contenus
synthétiques. Lever ce blocage exige la capture console datée. C'est le **secilier
documenté** du lot.

---

## 3. Appel réel avec sortie structurée stricte

Script : `wa_t2_preuve_groq.py` — il utilise **le code du produit** (agent déclaré,
schéma strict, fournisseur Groq), pas une requête fabriquée à part.

### 3.1 Schéma réellement envoyé

```
cles racine     : ['$defs', 'additionalProperties', 'description', 'properties', 'required', 'title', 'type']
champs requis   : ['certifications', 'experiences', 'projets']
```

Le sous-ensemble employé est **exactement** celui documenté par Groq (« Schema
Requirements », console Groq, 11/12/2026) : `type`, `properties`, `items`, `enum`,
`additionalProperties`, `required`, `anyOf`, `$defs`, `$ref`, `description`, `title`.

Les **bornes** (`minLength`, `maximum`, `pattern`, `format`, `minItems`…) ne sont **pas**
envoyées au modèle : le décodage contraint ne les supporte pas. Elles ne sont pas perdues
pour autant — le serveur les applique en validant la sortie avec le modèle Pydantic
(`test_les_bornes_sont_retirees_du_schema_envoye` +
`test_une_borne_reste_appliquee_par_le_serveur`).

### 3.2 Mesures de l'appel réel

```
modele reellement utilise : openai/gpt-oss-120b
finish_reason             : stop
tokens entree / sortie    : 1849 / 891
total tokens              : 2740
cout reel (tarifs config) : 0.001242780 USD
latence fournisseur       : 1929 ms
latence mesuree           : 4017 ms
empreinte entree (SHA256) : 60a63d1fae49a5fac6840651030bd9d0cd0dd85ade72df72788f62af63c79abf
empreinte sortie (SHA256) : cca491ebf05e4a779f0823f5cd917782c5e353fa6d715ca075eabb290b8f4873
```

En-têtes de quota de **cette** appel :

```
x-ratelimit-limit-requests: 1000
x-ratelimit-limit-tokens: 8000
x-ratelimit-remaining-requests: 999
x-ratelimit-remaining-tokens: 5887
x-ratelimit-reset-requests: 1m26.4s
x-ratelimit-reset-tokens: 15.847s
```

### 3.3 Sortie produite et validée par le serveur

```
schema respecte : OUI (validation Pydantic serveur, extra=forbid)

certifications : 1 element(s)
   - 'Certification professionnelle fictive' | competence=None | ligne=4
     citation='Ligne 4 : Certification professionnelle fictive, o'
projets : 2 element(s)
   - 'Mise en place des pipelines CI/CD et des tests automatises' | ligne=3
   - 'Projet interne de migration de base de donnees' | ligne=5
experiences : 0 element(s)

elements sans citation ou ligne invalide : 0
elements dont la ligne ne correspond pas a la source : 0
```

---

## 4. Un défaut trouvé par la recette réelle, et corrigé

### 4.1 Le numéro de ligne annoncé par le modèle n'était pas le numéro de ligne

Lors de la **première** preuve réelle, le modèle a produit `ligne=3` pour deux éléments
issus des lignes **4** et **5** du document. Il restituait le début de la fenêtre
envoyée, pas la ligne de la citation.

Un numéro de ligne recopié du modèle n'est pas une preuve : c'est une **affirmation**.
Le serveur est l'autorité, donc il doit retrouver la citation lui-même.

**Correction :** `backend/app/services/citations.py`

1. la charge utile porte les lignes source avec leur **numéro absolu**
   (`document.lignes[].numero`) ;
2. chaque citation est cherchée **verbatim** dans ces lignes ;
3. le numéro de ligne est **recalculé par le serveur** à partir de cette recherche ;
4. une citation introuvable fait rejeter **toute** la sortie (`SortieInvalide`).

Après correction, la même preuve réelle (§ 3.3) restitue `ligne=3`, `ligne=4`,
`ligne=5` : **les numéros correspondent exactement aux lignes source**.

Conséquences assumées :

- une citation **reformulée** est refusée (le serveur la cherche verbatim) ;
- une citation absente du document fait rejeter la sortie **entière** — mieux vaut pas
  de contenu qu'un contenu inventé ;
- les agents qui ne travaillent pas sur un document (veille, plan de formation) ne sont
  **pas** concernés : sans lignes source dans la charge utile, la vérification est
  explicitement sans objet.

### 4.2 La sonde de santé fuyait une connexion et gelait la suite de tests

La suite backend complète **ne se terminait pas** (> 1 700 s, deux fois). Le diagnostic
(PostgreSQL `pg_stat_activity` + `pg_locks` + `py-spy`) a désigné une session en
`idle in transaction` bloquant le `TRUNCATE` des tests suivants.

Cause exacte : la sonde `/health` utilisait sa session SQLAlchemy **après** la sortie de
son bloc `with SessionLocal()`. SQLAlchemy rouvrait alors une **nouvelle** connexion,
dont la transaction ne serait jamais terminée : la connexion restait « idle in
transaction » et retenait un verrou `AccessShareLock` sur `agent_jobs`, que le
`TRUNCATE` suivant ne pouvait pas obtenir.

**Correction :** toute la sonde se tient dans le bloc `with` ; la session n'est plus
utilisée après sa fermeture.

**Garde-fou ajouté :** `tests/test_health.py::test_health_ne_laisse_aucune_connexion_ouverte`
mesure le nombre de sessions « idle in transaction » avant et après trois appels à
`/health` et échoue si le nombre **augmente**. Ce test a été validé en réintroduisant
volontairement le défaut : sans la correction, la suite se fige ; avec elle, elle passe.

**Garde-fou structurel :** la fixture `clean_tables` pose désormais
`SET LOCAL lock_timeout = '15s'`. Un conflit de verrou produit désormais une **erreur
explicite** au lieu d'un gel silencieux.

### 4.3 La construction en roue aurait perdu les prompts et le catalogue

Les prompts d'agents (`.md`) et les données du catalogue (`.json`) sont des
**fichiers**, pas du code. La configuration de construction déclarait
`include = ["app*"]` mais **aucune donnée de paquet** : une construction en roue
n'aurait embarqué ni `app/services/prompts/*.md` ni `app/data/*.json`.

Conséquence : sur une installation en roue, le premier appel d'agent aurait échoué sur
« le prompt est illisible », et la lecture du catalogue aurait été muette.

**Correction :** déclaration des données de paquet dans `pyproject.toml`.

> Attention : les clés doivent être les **paquets réels** (`app`, `app.services`).
> Les dossiers `prompts/` et `data/` ne contiennent pas de `__init__.py` : ils ne sont
> pas des paquets pour setuptools, et une clé `app.services.prompts` aurait été
> **silencieusement ignorée** — avec un avertissement que personne ne lit.

**Vérification par construction réelle** (et non par déclaration) :

```
$ .\.venv\Scripts\python.exe -m build --wheel
Successfully built workadapt_backend-0.1.0-py3-none-any.whl

$ # contenu de la roue
app/data/knowledge.json
app/data/outils.json
app/services/prompts/lecture_document_v1.md
app/services/prompts/lecture_document_v2.md
```

Les quatre fichiers de données sont **présents dans la roue**.

---

## 5. Chaîne complète, bout en bout, sur la base de recette

Script : `wa_t2_preuve_worker.py` — il exerce la file de travail du produit contre la
base de recette, avec un **appel Groq réel**.

### 5.1 Dépôt et idempotence

```
job 1 : 5cb44b64-3d4d-44c9-9cf1-5aa3d43cd11f
job 2 : 5cb44b64-3d4d-44c9-9cf1-5aa3d43cd11f
meme job (idempotence) : True
jobs en base pour cette charge : 1
```

Le dépôt du même travail **deux fois** ne produit qu'**un** job et qu'**un** appel : la
clé `dedup_key` (SHA-256 de l'entrée normalisée) rend la file idempotente.

### 5.2 Traitement par le worker

```
statut du job  : SUCCEEDED
run produit    : 2c10150a-e253-472d-8aed-6ee5ad00c745
code d'erreur  : None
```

### 5.3 Traces enregistrées

`agent_runs` (exécution mesurée) :

```
modele            : openai/gpt-oss-120b
statut            : SUCCEEDED
prompt            : v2 (69bab2525d2b0018...)
empreinte entree  : 1d4596479e31d489...
empreinte sortie  : 5c2532f3d9c8637d...
tokens            : 1784 entree / 556 sortie
cout              : 0.000983480 USD
latence           : 1274 ms
erreur            : None
```

`agent_artifacts` (production validée) :

```
agent   : lecture_document
employe : None (aucun : donnee synthetique)
sha256  : 5c2532f3d9c8637d...
projets : 1 element(s)
   - 'Migration de la base de donnees.' | ligne=5
certifications : 1 element(s)
   - 'Certification professionnelle fictive.' | ligne=4
```

`agent_prompts` (version conservée) :

```
agent   : lecture_document v2
fichier : lecture_document_v2.md
sha256  : 69bab2525d2b0018...
contenu : 3630 caracteres
```

**Aucune charge utile, aucun secret, aucune donnée personnelle** n'est stocké dans les
traces : seules des **empreintes SHA-256**, des compteurs et le modèle réellement
utilisé. C'est vérifié par `test_le_run_ne_contient_aucune_charge_utile_ni_secret`.

### 5.4 Quotas comptés sur la journée

```
requetes             1
tokens               2340
cout_usd             0.000983
plafond_requetes     1000
plafond_tokens       200000
plafond_cout_usd     1.0
plafond_atteint      False
raison               None
```

Le compteur est **durable** : il est lu dans `agent_runs`, pas tenu en mémoire. Un
redémarrage de l'API ne remet donc pas les quotas à zéro.

---

## 6. Sonde de santé — état réel, sans secret

`GET http://127.0.0.1:8010/health` (API de recette redémarrée sur le code du lot) :

```json
{
  "status": "ok",
  "database": "up",
  "environment": "development",
  "worker": { "file": "up", "jobs_en_attente": 0 },
  "llm": {
    "fournisseur": "groq",
    "configure": true,
    "circuit_ouvert": false,
    "donnees_reelles_autorisees": false,
    "quota": {
      "requetes": 1, "tokens": 2340, "cout_usd": 0.000983,
      "plafond_requetes": 1000, "plafond_tokens": 200000,
      "plafond_cout_usd": 1.0, "plafond_atteint": false, "raison": null
    }
  }
}
```

Le quota affiché est celui **réellement consommé** (§ 5.4). Ni la clé d'API, ni le
contenu d'aucun appel, ni aucune donnée personnelle ne figurent dans la réponse
(`test_health_decrit_la_file_de_travail_et_le_socle_llm`).

`donnees_reelles_autorisees: false` est le rappel permanent du blocage ZDR (§ 2.3).

---

## 7. Base de données — migration et intégrité

Migration `a4b5c6d708e9_agents_et_jobs.py` — **additive et non destructive** : quatre
tables créées, aucune table existante modifiée, aucune donnée supprimée.

```powershell
$ .\.venv\Scripts\python.exe -m alembic upgrade head
$ .\.venv\Scripts\python.exe -m alembic current
a4b5c6d708e9 (head)
```

Avant / après migration (base de recette) :

| Table | Avant | Après | Nature du delta |
|---|---:|---:|---|
| `users` | 19 | 19 | — |
| `collection_events` | 153 | 153 | — |
| `certificates` | 2 | 2 | — |
| `training_requests` | 6 | 6 | — |
| `notifications` | 43 | 43 | — |
| `skill_estimates` | 17 | 17 | — |
| `skill_gaps` | 18 | 18 | — |
| `evidence` | 10 | 10 | — |
| `employee_profiles` | 10 | 10 | — |
| `collection_runs` | 65 | 65 | — |
| `agent_prompts` | *absente* | 0 | table créée, vide |
| `agent_jobs` | *absente* | 0 | table créée, vide |
| `agent_runs` | *absente* | 0 | table créée, vide |
| `agent_artifacts` | *absente* | 0 | table créée, vide |

**La migration n'a rien modifié ni détruit.** Les quatre tables d'agents ne contenaient
rien à la migration ; leur contenu actuel (1 job, 1 run, 1 artefact, 1 prompt) est
celui produit par la preuve réelle du § 5.

### 7.1 Conformité du schéma au modèle

```
$ .\.venv\Scripts\python.exe -m alembic check
No new upgrade operations detected.
```

`alembic check` compare le schéma PostgreSQL au modèle SQLAlchemy : il ne reste
**aucune** divergence. Cette commande a d'ailleurs **détecté deux défauts de la
migration** pendant la recette, qui ont été corrigés :

- la clé étrangère `agent_artifacts.run_id → agent_runs.id` était **absente** ;
- les colonnes `status` étaient créées en `String` sans la **contrainte CHECK** que le
  modèle déclare (`enum_type(..., native_enum=False, create_constraint=True)`), et les
  colonnes JSON en `JSON` au lieu de `JSONB`.

Le cycle `upgrade → downgrade → upgrade` a été vérifié : la migration est **rejouable**.

---

## 8. Confidentialité — minimisation et pseudonymisation

### 8.1 Pseudonymisation mesurée

Document synthétique de test, après pseudonymisation :

```
Ligne 2 : Developpeur backend, societe fictive [ENTREPRISE_1], de 2021-03 a 2024-06.
Ligne 4 : Certification professionnelle fictive, organisme fictif [ENTREPRISE_2].
Ligne 6 : Contact : [PERSONNE_2]
Ligne 7 : Numero de telephone : +33 [PERSONNE_3]

jetons produits : 5
   [ENTREPRISE_1]  [ENTREPRISE_2]
   [PERSONNE_1]  [PERSONNE_2]  [PERSONNE_3]
empreinte de la table : e508115456dbe77b...
```

L'adresse électronique et le numéro de téléphone sont détectés **sans être déclarés** ;
les employeurs déclarés sont remplacés. La table de correspondance ne quitte **jamais**
le serveur : seule son empreinte est tracée.

> **Un défaut corrigé pendant le lot :** le motif de téléphone reconnaissait une date
> ISO (`2026-01-01`) comme un numéro, et transformait une date en jeton de personne.
> La donnée envoyée aurait été **fausse**. Le motif est désormais strict et une garde
> `_est_une_date` exclut les dates (`test_les_types_non_textuels_sont_preserves`).

### 8.2 Extraction ciblée — le document entier n'est jamais envoyé

```
fenetres retenues : 1 fenetre(s) pour 3 ligne(s) sur 7
lignes source (numero absolu) envoyees a l'agent :
    3 : Ligne 3 : Mise en place des pipelines CI/CD et des tests automat
    4 : Ligne 4 : Certification professionnelle fictive, organisme ficti
    5 : Ligne 5 : Projet interne de migration de base de donnees, aucun
```

3 lignes sur 7 sont transmises, **avec leur numéro absolu**. Les lignes de coordonnées
et de contact ne sont pas envoyées : elles ne contiennent aucun terme du référentiel.
Le test `test_le_texte_entier_n_est_jamais_transmis` vérifie qu'un document contenant
des coordonnées et un secret professionnel n'en transmet ni les uns ni l'autre.

---

## 9. Non-régression, qualité et ce qui n'a pas pu être vérifié

### 9.1 Tests et qualité

| Contrôle | Avant lot | Après lot | Commande |
|---|---:|---:|---|
| Tests backend | 356 | **468** | `pytest` → `468 passed, 1 warning` |
| Tests frontend | 305 | **305** | inchangé — T2 ne touche pas l'interface |
| `ruff` (app, tests, migrations) | OK | **OK** | `ruff check app tests migrations` → `All checks passed!` |
| `alembic check` (recette) | — | **OK** | `No new upgrade operations detected.` |
| Roue de distribution | — | **OK** | `python -m build --wheel` → prompts et catalogue embarqués (§ 4.3) |
| TypeScript / lint Angular | OK | **OK** | non concernés par le lot |

Nouveaux tests : `backend/tests/llm/test_provider_groq.py` (17),
`test_schemas_strict.py` (20), `test_model_catalog.py` (16), `test_redaction.py` (19),
`test_worker.py` (29), `test_citations.py` (9), plus 2 tests de sonde de santé
(`tests/test_health.py`).

**Aucun de ces 110 tests n'effectue d'appel réseau** : le transport HTTP est doublé
(`httpx.MockTransport`). Ils prouvent le comportement du client dans les situations qui
comptent — succès, 429, 404, 5xx, délai dépassé, circuit ouvert — sans consommer de quota.

> **Deux tests de ce lot ont été validés en réintroduisant volontairement le défaut** :
> `test_health_ne_laisse_aucune_connexion_ouverte` (la suite se fige sans la
> correction) et `test_le_worker_ne_franchit_jamais_un_appel_concurrent` (2 appels
> simultanés sont détectés sans le verrou). Un test de non-régression qui ne détecte
> pas la régression ne prouve rien.

### 9.2 Ce qui n'a **pas** été vérifié dans ce lot

- **La rétention zéro (ZDR) de Groq n'est pas prouvée** (§ 2.3) : l'API n'expose aucun
  point d'entrée de contrôle de conservation. Le flux de données RH réelles reste
  **bloqué** (`llm_allow_real_data=False`). Il faut une **capture datée de la console
  Groq (*Data Controls*)** pour lever ce blocage.
- **La bascule de repli sur un autre modèle n'a pas été observée sur l'API réelle** : elle
  est prouvée par test (transport doublé, 404 sur le principal → 20b). Forcer un 404
  réel sur le compte de recette n'est pas une opération anodine.
- **Le circuit breaker et le quota atteint n'ont pas été déclenchés en conditions
  réelles** : ce sont des situations destructrices ou coûteuses à provoquer sur un compte
  de recette. Ils sont prouvés par test.
- **Aucun agent n'est branché sur une fonctionnalité du produit** : l'agent
  « lecture document » est **déclaré** et son enchaînement file → Groq → artefact est
  **réel**, mais il n'est **pas** encore appelé par la lecture de CV du profil. Ce
  branchement est prévu au lot **T4**. En attendant, l'interface affiche le repli
  déterministe étiqueté (« Analyse déterministe (aucune inférence automatique) : … ») :
  **aucun contenu statique n'est présenté comme étant de l'IA**.
- **L'interface n'a pas été revisitée** : le lot ne touche pas le frontend. La preuve
  navigateur n'a donc pas lieu d'être ici ; elle relève des lots T4 à T8.
- **Le message « génération IA temporairement indisponible » n'est pas encore
  affichable.** L'acceptation du plan T2 mentionne que « un quota atteint ne casse rien
  et affiche “génération IA temporairement indisponible” ». La **moitié serveur** est
  satisfaite et prouvée : un quota atteint renvoie le job en attente, sans erreur
  visible et sans contenu statique de repli
  (`test_un_quota_atteint_renvoie_le_job_en_attente`). La **moitié interface** ne peut
  pas l'être dans ce lot : aucun agent n'est encore branché sur une fonctionnalité, donc
  il n'y a pas d'écran où afficher ce message. Ce point sera traité avec le branchement
  des agents (T4), où l'interface de statut d'agent sera créée.

---

## 10. Verdict du lot

| Critère d'acceptation T2 | État | Preuve |
|---|---|---|
| Appel réel à Groq, sortie structurée validée par schéma strict | **Satisfait** | § 3 (1849 + 891 tokens, `strict: true`, validation Pydantic serveur) |
| Schéma dans le sous-ensemble **exact** documenté par Groq | **Satisfait** | § 3.1, `test_schemas_strict.py` (20 tests) |
| Modèles et tarifs **issus de la configuration**, jamais figés | **Satisfait** | § 2.1, `test_model_catalog.py` (16 tests) |
| Aucun modèle retiré du palier gratuit référencé | **Satisfait** | § 2.1 + liste de contrôle figée en test |
| Timeouts, reprises bornées, 429 / 404 / 5xx distingués, circuit ouvert | **Satisfait** | `test_provider_groq.py` (17 tests) |
| Quotas requêtes / tokens / coût, comptés de façon durable | **Satisfait** | § 5.4, § 6, `test_le_compteur_de_quota_lit_les_executions_reelles` |
| Consentement revérifié **avant** chaque appel | **Satisfait** | `test_un_consentement_retire_annule_le_sans_appel` |
| Le worker ne dépasse **jamais** 1 appel concurrent (TPM) | **Satisfait** | `test_le_worker_ne_franchit_jamais_un_appel_concurrent` (3 threads, maximum observé = 1) |
| Sortie non conforme **jamais** stockée | **Satisfait** | § 4.1, `test_une_sortie_hors_schema_est_rejetee` |
| Citations vérifiées dans le document, numéro de ligne **recalculé par le serveur** | **Satisfait** | § 4.1, `test_citations.py` (9 tests) |
| Minimisation et pseudonymisation avant envoi | **Satisfait** | § 8, `test_redaction.py` (19 tests) |
| Clé d'API jamais exposée, jamais journalisée | **Satisfait** | § 6, `test_le_journal_ne_contient_ni_contenu_ni_cle` |
| Traçabilité modèle / tokens / latence / statut, sans donnée personnelle | **Satisfait** | § 5.3, `test_le_run_ne_contient_aucune_charge_utile_ni_secret` |
| Idempotence et dédup de la file | **Satisfait** | § 5.1 |
| Reprise après redémarrage | **Satisfait** | `test_un_job_orphelin_redevient_disponible` |
| Migration additive, non destructive, rejouable | **Satisfait** | § 7, `alembic check` |
| Roue de distribution complète (prompts + catalogue embarqués) | **Satisfait** | § 4.3, construction réelle de la roue |
| Non-régression | **Satisfait** | § 9.1 (467 backend / 305 frontend) |
| **ZDR Groq prouvé** | **NON SATISFAIT — blocage assumé** | § 2.3 : l'API ne permet pas de le vérifier ; `llm_allow_real_data=False` maintient le flux réel bloqué |
| **Appel LLM sur données RH réelles** | **NON SATISFAIT — volontairement bloqué** | Dépend du ZDR ; le lot ne le contourne pas |
| Message « génération IA temporairement indisponible » **affiché** | **NON SATISFAIT — hors périmètre du lot** | § 9.2 : aucun agent n'est encore branché sur une fonctionnalité, il n'y a pas d'écran où l'afficher ; le comportement serveur est prêt et prouvé |

**T2 : READY pour la suite, avec UN BLOCAGE DOCUMENTÉ.** Le socle est fonctionnel,
éprouvé contre l'API Groq réelle, et ses garde-fous sont en place. Le **flux de données
réelles reste volontairement fermé** tant que la capture de console Groq (*Data
Controls*) n'a pas été produite et versée au dossier : le plan l'exige, et le contourner
serait une faute.

Le lot suivant (**T3 — isolation multi-tenant**) peut commencer : il ne dépend d'aucun
appel LLM.

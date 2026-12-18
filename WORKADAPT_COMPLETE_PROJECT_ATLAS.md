# WORKADAPT AI — COMPLETE PROJECT ATLAS

**Investigation technique et fonctionnelle de l'application existante**
Document read-only produit le 2026-12-13. Aucun code, aucune base, aucune migration, aucune dépendance n'a été modifié. Aucun appel LLM n'a été émis pendant cette investigation : toutes les mesures LLM citées proviennent de la recette T10 déjà exécutée.

**Révision du 2026-12-14 — livraison « veille métier + formateur + tuteur ».** L'atlas a été remis à jour après l'intégration de deux capacités nouvelles :

1. l'analyse d'écarts comparée à des **exigences de marché récupérées en direct** (URL, date de consultation, provenance obligatoires) ;
2. un **contenu pédagogique rédigé par un modèle** pour les sept formats, et un **tuteur conversationnel** réel (dialogue serveur ↔ collaborateur).

Les agents passent de **7 à 10**, les tables de **35 à 37**, les révisions Alembic de **18 à 20**, les opérations HTTP de **92 à 103**. Les compteurs et les matrices ci-dessous ont été recomptés sur le dépôt ; les mesures LLM historiques (T10) sont conservées telles quelles, et signalées comme telles.

**Révision du 2026-12-18 — livraison « référentiel multi-domaines, veille sourcée, relecture qualitative ».** L'atlas est complété par un état final vérifié le 2026-12-18 :

- **12 agents** déclarés : les 10 précédents + `interviewer_questions` (question d'entretien contextualisée et ancrée sur sources) et `relecteur` (relecture qualitative des réponses libres).
- **109 opérations HTTP / 95 chemins** (+ `/health`), **22 migrations Alembic** (tête `b2c3d4e5f607`), **37 tables applicatives** (+ `alembic_version` = 38 tables en base), **14 fichiers de prompt** (12 actifs + `lecture_document_v1/v2` archivés).
- **Référentiel métier multi-domaines** : DEV (`commun`) + 9 domaines (`DATA_AI`, `ECOMMERCE`, `FINANCE`, `RH`, `AUDIT_QUALITY`, `MARKETING`, `DESIGN`, `CUSTOMER_SERVICE`, `ADMINISTRATION`), soit les 10 domaines demandés ; **71 compétences / 137 requêtes** de veille déclarées dans `sources_metier.json`, toutes testées en direct sur les registres publics (npm, PyPI, GitHub).
- **Preuves E2E rejouables** sur l'organisation synthétique `preuve-t7` : `scripts/preuve_veille_e2e.py` (4 signaux sourcés, projection idempotente, promotion en écart `VERIFIED`, rejet conservé), `scripts/preuve_relecture_e2e.py` (parcours complet, correction serveur 100/100, relecture `AGENT` avec 6 items couverts et 12 citations verbatim, rapport en base inchangé) et `scripts/preuve_tuteur_e2e.py` (échanges réels persistés, chaque réponse du tuteur rattachée à un `agent_run`, reprise de la conversation). Les scripts sont exécutables en exécution fraîche **et** en rejeu.
- **Relecture qualitative** : politique d'ancrage dédiée `ITEM` (`items`/`item`), schéma strict forçant `points_forts`, `points_a_ameliorer` et `citations` en tableaux non nullables ; le serveur valide couverture, citations verbatim et n'écrit jamais dans score/seuil/décision (`EvaluationRecord` conservé).
- **Correctif worker** : la purge de conservation valide (`flush`) dans le contexte de chaque entreprise ; le démarrage worker ne lève plus `TenantNonDefini` et la purge a retiré 40 lignes lors du dernier démarrage vérifié.
- **Tests au 2026-12-18** : backend **998 tests (984 verts, 14 ignor?s, 0 ?chec)** ; frontend **67 fichiers / 425 tests verts** ; `alembic check` propre ; scan de secrets **0 secret** (571 fichiers) ; scan d'encodage **0 suspect** (424 fichiers).

---

## 0. État exact du dépôt et conventions de preuve

| Élément | Valeur | Source |
|---|---|---|
| Dépôt | `C:\Users\LENOVO\Desktop\workadapt-agent` | — |
| Branche courante | `feature/collecteur-api` | `git rev-parse --abbrev-ref HEAD` |
| HEAD avant la livraison du 2026-12-18 | `5ee6f93` | `git rev-parse --short HEAD` |
| `main` | `575ee83` (intacte, non mergée) | `git rev-parse --short main` |
| Avance | **41 commits** d'avance sur `main` avant commit final du 2026-12-18 | `git rev-list --count main..HEAD` |
| Arbre de travail | La révision du 2026-12-18 porte les fichiers de la livraison finale (voir rapport de livraison) | `git status --porcelain` |
| Total commits branche | 78 avant le commit final du 2026-12-18 | `git rev-list --count HEAD` |

**Conventions de preuve utilisées dans tout le document**

| Code | Signification |
|---|---|
| **VF** | VERIFIED FACT — observé directement dans le code, la configuration ou un artefact d'exécution |
| **OBS** | CODE-BASED OBSERVATION — lecture de code, comportement déduit de la structure (non exécuté ici) |
| **INF** | INFERENCE — conclusion raisonnable, non prouvée par une exécution |
| **NV** | NOT VERIFIED — non établi dans le temps imparti, inspection suivante précisée |
| **NI** | NOT IMPLEMENTED — absent du dépôt |

---

## 1. TABLEAU DE BORD EXÉCUTIF

### 1.1 Les 14 questions, réponse directe

| # | Question | Réponse courte | Preuve |
|---|---|---|---|
| 1 | Qu'est-ce que WorkAdapt AI ? | Une plateforme RH/skills B2B : collecte d'activité du poste (opt-in), fiche de compétences probantes, calcul d'écarts, parcours de formation personnalisés, évaluation, certification interne, veille technologique, pilotage RH agrégé. | **VF** modèles + services + 9 routeurs |
| 2 | Quelles technologies ? | Angular 22.2 (standalone, signals, Vitest), FastAPI + SQLAlchemy 2 + Alembic + Pydantic v2 (Python 3.12.10), PostgreSQL 16 portable (port 5433), Groq (API compatible OpenAI), Node 26.13.1. | **VF** `package.json`, `pyproject.toml`, `backend/README.md` |
| 3 | Combien d'aires frontend / modules backend / tables ? | 12 aires fonctionnelles (57 composants `@Component` hors tests) ; 9 routeurs / **109 opérations HTTP** (95 chemins) + `/health`, 37 modules de service (+5 modules LLM), 14 modules d'agents ; **37 tables applicatives** (+ `alembic_version` = 38 en base), **22 révisions Alembic**. | **VF** comptages dépôt (2026-12-18) |
| 4 | Quels rôles ? | `EMPLOYEE`, `MANAGER`, `RH`, `ADMIN` (+ état « rôle en attente de validation »). | **VF** `app/models/enums.py:11-14` |
| 5 | Fonctionnalités principales | Onboarding + CV, entretien, collecte poste, compétences/écarts, **exigences de marché en direct**, formation 7 formats **avec contenu rédigé par un modèle**, **tuteur conversationnel**, évaluation 5 méthodes, certification, veille, notifications, audit, KPI/exports, administration des comptes. | **VF** |
| 6 | Combien d'agents opérationnels ? | **12** : `lecture_document` (v3), `interviewer`, `interviewer_questions`, `trainer`, `examiner`, `certifier`, `analyst`, `watch`, `veille_metier`, `formateur`, `tuteur`, `relecteur`. | **VF** `agent_registry.lister()` (2026-12-18) |
| 7 | Fournisseur et modèles ? | Groq. `principal` = `openai/gpt-oss-120b` ; `quotidien` = `openai/gpt-oss-20b` ; `repli` = `qwen/qwen3.8-27b`. | **VF** `app/core/config.py` (`llm_models`) |
| 8 | Quels workflow avec vrai LLM ? | Les **12 agents** ont un chemin d'appel réel, mais **conditionnel** : consentement `ai_transfer`, et `llm_allow_real_data` pour les données réelles. En configuration par défaut (`false`), seules les charges déclarées synthétiques passent (prouvé sur `preuve-t7` : veille, tuteur, relecture). | **VF** `llm/groq.py` garde fail-closed, `worker.py` |
| 9 | Ce qui marche de bout en bout ? | Inscription→validation de rôle→profil→CV→entretien→collecte→écarts→demande de formation→validation encadrant→apprentissage→évaluation→score→certificat→remédiation, **prouvé sur données synthétiques** (T10, `tests/test_parcours_complet.py`). | **VF** T10 + tests |
| 10 | Ce qui est incomplet ? | Restent ouverts : expiration automatique des certificats et notification de révocation, PDF d'export RH, fusion des deux clients HTTP, intégrations SI GitHub/Jira/M365. **Corrigés au 2026-12-18** : PDF de certificat et vérification/révocation par numéro, téléchargement réel des exports CSV, tableau de bord agents réel, message d'indisponibilité IA rendu sur l'épreuve, `tech_signals` branchée sur la veille sourcée, build serveur/déploiement contrôlé. | **VF** code |
| 11 | Bugs et risques majeurs ? | ZDR Groq non prouvée (blocage données réelles), service PostgreSQL Windows non enregistré, quota Groq gratuit (8 000 tokens/min + budget de veille quotidien), deux clients HTTP concurrents. **Corrigés** : build démo par défaut isolé (`environment.demo.ts` + `check-build.mjs`), message IA affiché, worker supervisé. | **VF** / **OBS** |
| 12 | Ce qui bloque un vrai pilote ? | ZDR Groq et DPA (données réelles), service PostgreSQL non enregistré (non prouvé), quota Groq gratuit pour les lots de veille/génération ; pour la recherche généraliste non-dev, clés Brave/Tavily absentes (le chemin keyless couvre 71 compétences / 137 requêtes ; `droit-social` et `relation-sociale` restent `CLE_ABSENTE`). Réversibilité octet-pour-octet impossible chez le fournisseur (à acter au contrat). | **VF** |
| 13 | Ce qui bloque le commercial ? | Pilote réel non fait + absence de DPA signé avec le fournisseur LLM, supervision/monitoring exploitable à mettre en place (pas d'APM/alerting), PDF d'export RH signé, intégrations SI client, multi-tenant non éprouvé en charge. | **OBS** / **INF** |
| 14 | Chemin le plus court pour finir | (1) ZDR + DPA puis `llm_allow_real_data`, (2) prouver le service PostgreSQL Windows, (3) activer la supervision worker sur le poste, (4) pilote réel mesuré, (5) alerting, expiration certificats, fusion clients HTTP. Détail : `WORKADAPT_FINAL_ACTION_PLAN.md`. | **INF** |

### 1.2 Tableau de statut compact

| Zone | Statut | Preuve | Travail restant |
|---|---|---|---|
| Frontend | **IMPLEMENTED AND VERIFIED** | Angular 22.2, 12 aires, 57 composants, **67 fichiers de test / 425 tests verts** (2026-12-18) ; `lint` propre ; build démo + build déploiement contrôlés | Rotation de secrets, tests de charge |
| Backend | **IMPLEMENTED AND VERIFIED** | FastAPI, 109 opérations HTTP, 37 services + 5 LLM, **998 tests (984 verts, 14 ignor?s, 0 ?chec)** (2026-12-18) | Fusion des deux clients HTTP côté frontend ; pagination |
| Base de données | **IMPLEMENTED AND VERIFIED** | **37 tables applicatives** (+ `alembic_version`), **22 migrations**, `alembic check` propre, tête `b2c3d4e5f607` | Intégrité multi-tenant à charge de tests |
| Authentification / RBAC | **IMPLEMENTED** | `require_role`, MFA TOTP ADMIN/RH, cookie httpOnly, rate-limit en base, garde de production | Rotation de secrets non automatisée (OBS) |
| Collector | **IMPLEMENTED** (intégré) | `workadapt/` (client Python + uploader), `POST /collecte/evenements`, jeton de poste, consentement | Packaging/signature du binaire non vérifié (NV) |
| Intégration LLM | **PARTIAL** | Groq réel prouvé en T10 + preuves E2E synthétiques 2026-12-18 (`preuve-t7`) : veille, relecture, tuteur | ZDR non prouvée → données réelles bloquées |
| Agents IA | **IMPLEMENTED AND VERIFIED** (chemin synthétique) | **12 agents**, schémas stricts, citations contrôlées, repli déterministe, tableau de bord réel, message d'indisponibilité affiché | ZDR pour les données réelles ; quota Groq gratuit |
| Formation | **IMPLEMENTED AND VERIFIED** | 7 formats, contenus déterministes + contenu rédigé par `formateur`, tuteur conversationnel multi-tours, preuves d'unité | PDF et export signé toujours absents |
| Exigences de marché | **IMPLEMENTED AND VERIFIED** | Veille quotidienne, registres keyless (npm/PyPI/GitHub) + 71 compétences / 137 requêtes déclarées ; URL, dates et provenance obligatoires ; preuve E2E rejouée | Recherche généraliste non-dev bloquée sans clés Brave/Tavily (`droit-social`, `relation-sociale`) |
| Évaluation | **IMPLEMENTED AND VERIFIED** | 5 méthodes, barème serveur, correction déterministe, rapport, **relecture qualitative `relecteur`** (origin `AGENT`, citations verbatim, sans effet sur score/seuil/décision) | — |
| Certification | **IMPLEMENTED** | Numérotation `WA-AAAA-NNNNNN`, conditions serveur, dossier agent, **PDF, vérification par numéro, révocation auditée** | Expiration automatique non implémentée |
| Veille technologique | **PARTIAL** | Chaîne Brave→Tavily + agent `watch` + publication humaine ; signaux de veille projetés via `GET /profil/signaux` (promouvoir / écarter) | Clés Brave/Tavily absentes pour la recherche généraliste |
| Automatisation / workers | **IMPLEMENTED** | File `agent_jobs`, boucle 30 s, reprise, quotas, purge compteurs + purge de conservation dans le contexte tenant | Alerting/APM d'exploitation à décider |
| Sécurité / vie privée | **PARTIAL** | 3 consentements, minimisation, pseudonymisation, purge, rétention, audit | ZDR externe non prouvée (blocage pilote) |
| Déploiement | **PARTIAL** | Scripts DB/service/tâche planifiée, `production_guard` fail-closed, build déploiement contrôlé | Service PostgreSQL non enregistré (non prouvé) |

---

## 2. ARCHITECTURE COMPLÈTE

### 2.1 Vue d'ensemble

```mermaid
flowchart TB
  subgraph Poste["Poste collaborateur (Windows)"]
    COL["Agent de collecte<br/>workadapt/ (Python, tâche planifiée)<br/>events JSONL → uploader"]
  end

  subgraph Front["Frontend Angular 22.2"]
    UI["12 aires / 53 composants<br/>signals + standalone"]
    GUARD["Guards: authGuard, roleGuard,<br/>pendingAccountGuard"]
    FACADE["DataService (façade)"]
    SRV["ServerDataService"]
    API1["HttpServerApi (26 Ko)"]
    API2["HttpWorkAdaptApi (2 Ko)"]
    DEMO["DemoWorkAdaptApi + mock-data + knowledge"]
  end

  subgraph Back["Backend FastAPI"]
    MW["Middleware tenant + garde de production"]
    R["9 routeurs / 109 opérations HTTP"]
    SVC["37 services métier"]
    AG["12 agents (dépôt de job uniquement)"]
    WK["worker python -m app.worker<br/>boucle 30 s"]
  end

  subgraph Data["PostgreSQL 16 (5433)"]
    DB[("37 tables<br/>identité, profil, compétences,<br/>formation, marché, tuteur,<br/>évaluation, agents, ops")]
  end

  subgraph Ext["Services externes"]
    GROQ["Groq API<br/>gpt-oss-120b / gpt-oss-20b / qwen3.8-27b"]
    WEB["Brave Search (principal)<br/>Tavily (repli)"]
    REG["Registres keyless<br/>npm / PyPI / GitHub"]
  end

  UI --> GUARD --> FACADE
  FACADE --> SRV --> API1 --> R
  UI --> API2 --> R
  FACADE --> DEMO
  COL -->|"POST /api/v1/collecte/evenements"| R
  R --> SVC --> DB
  R --> AG -->|"agent_jobs"| DB
  WK -->|"lit agent_jobs"| DB
  WK -->|"appel structuré"| GROQ
  WK -->|"recherche"| WEB
  WK -->|"registres"| REG
  GROQ -->|"JSON strict"| WK -->|"agent_runs + artefacts"| DB
```

### 2.2 Frontend

| Élément | Constat | Preuve |
|---|---|---|
| Framework | Angular **22.2**, composants standalone, `signal()`/`computed()`, templates inline majoritaires | **VF** `package.json`, `features/**/*.ts` |
| Structure | `core/` (api, auth, data, server), `shared/` (layout, ui), `features/` (12 aires), `environments/` (4 variantes) | **VF** arborescence |
| Aires | admin, auth, dashboard, employee, evaluation, hr, legal, notifications, origines, security, supervisor, training | **VF** |
| Routage | `app.routes.ts` : lazy `loadComponent`, `authGuard`, `publicOnlyGuard`, `pendingAccountGuard`, `roleHomeGuard`, `roleGuard([...])` | **VF** |
| Communication | Deux couches HTTP **coexistantes** : `ServerApi`→`HttpServerApi` (utilisée par `ServerDataService` et la session) et `WorkAdaptApi`→`HttpWorkAdaptApi` (injectée directement par `profile`, `onboarding`, `collecte`) | **VF** |
| Mode démo | `DemoWorkAdaptApi`, `mock-data.ts` (44 827 o), `knowledge.ts` (68 098 o), `demo-state.store.ts` | **VF** |
| Mode serveur | `ServerDataService` (42 Ko) mappe les DTO via `server.mappers.ts` (validation runtime `oneOf`) | **VF** |
| Tests | **67 fichiers `*.spec.ts`**, **425 tests** verts (révision 2026-12-18), harnais e2e CDP (`frontend/e2e/run.mjs`, `run-server.mjs`) | **VF** `npm run test:ci` |
| Boutons non branchés | Aucun bouton opérationnel factice identifié ; exports RH CSV téléchargés réellement (`Blob`), téléchargement simulé uniquement en mode démo explicitement étiqueté | **VF** |

**Point de déploiement (mis à jour le 2026-12-18).** `angular.json` a `defaultConfiguration: production`, et la configuration `production` remplace `environment.ts` par `environment.deploiement.ts` (`apiMode: 'server'`). La démonstration est isolée dans `environment.demo.ts` (`configuration demo`). Donc :

- `npm run build` → configuration `production` → **build de déploiement** (`apiMode: 'server'`, `DEPLOIEMENT`) ;
- `npm run build:demo` → **build de démonstration** isolé (`apiMode: 'demo'`, `DEMONSTRATION`), refusé par `check-build.mjs` s'il est livré ;
- `npm run build:server` → API locale (`environment.server.ts`) ;
- `npm run build:deploiement` → build déploiement **+ contrôle** (`apiMode: 'server'`, `apiBaseUrl: '/api'`, `persistSession: false`, cookie httpOnly).

> Constat historique du 2026-12-13 : avant cette correction, `npm run build` produisait la démo (`environment.production.ts`, supprimé). Le piège est désormais fermé par la configuration et par le contrôle de build.

### 2.3 Backend

| Élément | Constat | Preuve |
|---|---|---|
| Entrée | `app/main.py` : montage `/api/v1`, `/health`, middleware de contexte organisation | **VF** |
| Routeurs | auth, admin, profile, collection, training, evaluation, equipe, notifications, pilotage | **VF** `api/v1/__init__.py:41-49` |
| Services | **37 modules** (`services/`), dont le socle LLM isolé dans `services/llm/` (base, groq, catalogue, quota, schema_generator) | **VF** |
| Worker | `python -m app.worker` : boucle 30 s, jusqu'à 10 jobs, reprise des jobs orphelins, purge débit/rétention, déclenchement quotidien de l'analyse **et de la veille métier** | **VF** `worker.py` |
| Multi-tenant | `TenantMixin`, `contexte_organization`, `TenantNonDefini` → 500 explicite ; filtrage SQL systématique | **VF** `main.py`, `core/tenant.py` |
| Sécurité | `require_role`, `require_validated_account`, MFA TOTP (ADMIN/RH), rate-limit persistant en base, cookies httpOnly, `production_guard` (refuse de démarrer si secret de dev) | **VF** `api/deps.py`, `core/production_guard.py` |
| Audit | 35 points d'écriture `audit.journaliser(...)` | **VF** comptage |
| Notifications | In-app uniquement, en base, audience par rôle + périmètre équipe | **VF** `services/notifications.py` |

### 2.4 Base de données — les 37 tables applicatives (+ `alembic_version`)

| Groupe | Tables | Rôle | Observations |
|---|---|---|---|
| identity (3) | `users`, `refresh_tokens`, `devices` | Comptes, jetons de rafraîchissement, postes de collecte | `devices` porte l'empreinte du jeton et la dernière synchro |
| organization (1) | `organizations` | Tenant, slug, paramètres | `LLM_SYNTHETIC_ORGANIZATION_SLUGS` désigne les orgs synthétiques |
| profile (3) | `employee_profiles`, `consents`, `consent_events` | Fiche, 3 consentements (collecte / partage encadrant / transfert IA), historique | Contrainte unique `(organization_id, employee_id)` |
| skills (5) | `skills`, `skill_estimates`, `skill_estimate_history`, `skill_gaps`, `evidence` | Référentiel, niveaux estimés, historique, écarts, faits probants | `evidence.verified` distingue fait vérifié / simple trace |
| market (1) | `market_requirements` | Exigences de marché récupérées en direct, comparées aux écarts | Unicité `(organization_id, skill_code, exigence_hash)` ; porte URL, date de consultation et provenance |
| training (4) | `training_requests`, `programs`, `training_progress`, `step_evidence` | Demandes, curriculum (JSON), avancement, preuves d'unité | `programs` porte `origin` (`DETERMINISTE`/`AGENT`) et le run générateur |
| tutor (1) | `tutor_turns` | Fil de conversation du tuteur, **conservé côté serveur** | Rang `sequence` calculé par le serveur ; unicité `(request_id, unit_id, sequence)` |
| evaluation (4) | `evaluations`, `evaluation_records`, `certificates`, `remediations` | Épreuves, résultats scorés, certificats, remédiations | `evaluations.document` contient **barème et corrigés** (jamais exposés au client) |
| collection (3) | `collection_runs`, `collection_events`, `data_sources` | Lots de synchronisation, événements normalisés, sources | Source par collaborateur |
| catalogue (3) | `catalogue_versions`, `catalogue_proposals`, `web_search_runs` | Correspondance outil→compétence versionnée, propositions d'outils, budget de recherche web | Publication de proposition = décision humaine |
| agents (4) | `agent_prompts`, `agent_jobs`, `agent_runs`, `agent_artifacts` | Instantanés de prompts (sha256), file de travaux, traces d'exécution, artefacts | `agent_jobs.dedup_key` évite les doublons |
| operations (5) | `notifications`, `audit_entries`, `kpi_snapshots`, `tech_signals`, `rate_limit_counters` | Notifications, journal, KPI, signaux de veille sourcés, compteurs de débit | **`tech_signals` branchée** : projection idempotente des exigences de marché (`services/tech_signals.py`), lue via `GET /profil/signaux`, promue en écart ou écartée |

**Risques d'intégrité (OBS)**

- Purge/rétention touchent plusieurs tables : la cohérence référentielle dépend de l'ordre des suppressions (`services/retention.py`, `purge.py`) — couvert par tests, non re-vérifié ici.
- `tech_signals` n'est plus morte : elle projette les `market_requirements` (source, URL, `source_date`, `retrieved_at`, `market_requirement_id`) sur les compétences suivies. La projection est idempotente (`signal_hash`) et l'état du collaborateur (`NOUVEAU`/`ECARTE`/`PROMU`) lui survit. Migration additive `b2c3d4e5f607` (aucune ligne supprimée).
- `agent_artifacts` conserve des contenus produits : leur durée de conservation relève de la politique (`POLITIQUE_DE_CONSERVATION.md`) — vérifié par tests de rétention, non ré-audité ici.

### 2.5 Composants externes

| Composant | État réel | Preuve |
|---|---|---|
| `workadapt/` (collecteur intégré) | Client Python : `collectors/activity.py`, 6 enrichers, `storage/store.py`, `sync/uploader.py` (lot 500 / 60 s, reprise sur curseur, 3 tentatives), `export.py`, `summary.py` | **VF** |
| `workadapt-collector` (dépôt séparé) | Prototype ActivityWatch : `activitywatch_collector.py` lit `http://localhost:5600/api/0`, écrit du JSONL local, **aucun envoi serveur** | **VF** lecture + `grep upload` vide |
| Groq | Fournisseur LLM unique | **VF** |
| Brave / Tavily | Code complet, **aucune clé configurée** → la recherche par mot-clé général est refusée **avant tout appel réseau** (`CLE_ABSENTE`) | **VF** `websearch.py`, T10 |
| Registres keyless (npm, PyPI, GitHub) | **Implémentés et éprouvés** : le fournisseur `REGISTRES` interroge les API publiques des registres (préfixes `npm:`, `pypi:`, `github:`) ; GitHub retombe sur le flux Atom des versions quand l'API refuse (limite anonyme) | **VF** `websearch.py`, `tests/llm/test_registres_reels.py` (5 tests réels verts) |
| GitHub / GitLab / Jira / Microsoft 365 / LMS | **NOT IMPLEMENTED** — aucune occurrence dans le backend | **VF** `grep` |
| E-mail / push | **NOT IMPLEMENTED** — notifications in-app seulement | **VF** |

---

## 3. CARTE COMPLÈTE DE L'IA ET DES LLM

### 3.1 Le socle d'exécution (avant de parler d'agents)

| Étage | Fichier | Ce qu'il fait réellement |
|---|---|---|
| Registre | `app/services/agent_registry.py` | **12 déclarations** : nom, version, fichier de prompt, schéma de sortie strict, clé de modèle, `max_tokens`, politique de citations, `rejouable`, `charge_publique` (dont `relecteur` → politique `ITEM` et `interviewer_questions`) |
| File | `agent_jobs` | Un job = agent + payload (minimisé) + `dedup_key` + `available_at` |
| Worker | `app/worker.py` | Consentement → quota → appel → validation → artefact → applicateur, dans la même transaction |
| Fournisseur | `app/services/llm/groq.py` | Endpoint OpenAI-compatible, `response_format: json_schema` strict, **circuit breaker** (5 échecs → 60 s), backoff, `retry-after` respecté, **garde fail-closed ZDR** |
| Catalogue | `app/services/llm/catalogue.py` | Chaîne de repli : `principal` → `quotidien` → `repli` |
| Quotas | `app/services/llm/quota.py` | Quota organisation **et** quota par collaborateur, coût USD, reprise après refus |
| Validation | `worker._valider`, `_controler_citations`, `_controler_ancrages`, `_controler_faits`, `_controler_veille` | Schéma strict + citations réellement présentes dans la charge d'entrée + invariants métier |

**Fait décisif (VF).** Le worker ne décide pas du sort du contenu : il produit un artefact validé, puis un **applicateur** (`app/agents/applicateurs.py`) l'applique au domaine — ou rien n'est appliqué. Les agents sans applicateur (lecture de document, relance d'entretien) laissent leur artefact en file, lu à la demande.

### 3.2 Les 10 agents historiques, un par un (état 2026-12-14)

| Information | `lecture_document` | `interviewer` | `trainer` | `examiner` | `certifier` | `analyst` | `watch` | `veille_metier` | `formateur` | `tuteur` |
|---|---|---|---|---|---|---|---|---|---|---|
| **But** | Extraire des faits sourcés d'un CV | Formuler une question de relance | Composer un curriculum à partir d'ancres | Composer situations et corrigés d'épreuve | Rédiger le dossier de certification | Rédiger l'inférence d'un écart | Synthétiser une veille et proposer des outils | **Comparer un écart aux exigences de marché réelles** | **Rédiger le contenu pédagogique de chaque unité** | **Dialoguer avec le collaborateur sur une unité** |
| **Source** | `app/agents/cv_reader.py` | `interviewer.py` | `trainer.py` | `examiner.py` | `certifier.py` | `analyst.py` | `watch.py` | `veille_metier.py` | `formateur.py` | `tuteur.py` |
| **Déclencheur** | `POST /profil/cv` → `cv_reader.deposer_lecture` (uniquement si `transfert_ia_autorise`) | `POST /profil/entretien/relance` | `POST /formations/demandes/{id}/programme/regenerer` (**explicite**, jamais à l'approbation) | `POST /evaluations/demandes/{id}/epreuves` (si consentement + ZDR + items ouverts) | `finaliser` → `_demander_dossier` **après** délivrance | Worker quotidien + `POST /pilotage/rh/analyse-quotidienne` (RH/ADMIN) | `POST /admin/veille/lancer` (ADMIN) | Worker **quotidien** (86 400 s) + `GET /admin/veille-metier` | `POST /formations/demandes/{id}/contenu-ia` (collaborateur, consentement exigé) | `POST /formations/demandes/{id}/tuteur/{unit_id}` (collaborateur, consentement exigé) |
| **Entrée** | Lignes du CV filtrées par le référentiel, pseudonymisées | Réponse du collaborateur + thème + relance n° | Écarts, ancres du catalogue, format demandé | Contexte d'épreuve + catalogue d'items (sans clés ni points) | Faits et notes du parcours | Écarts ouverts regroupés en lots | Requêtes + résultats Brave/Tavily | Résultats **récupérés en direct** (URL, date, provenance) | Catalogue d'unités du parcours + exigences de marché pertinentes | Tour précédent + message du collaborateur + unité |
| **Source de données** | Upload utilisateur + catalogue | Saisie utilisateur | DB (gap, programme) | DB (épreuve déterministe) | DB (évaluation, preuves) | DB | Web + DB | **Registres / web + DB** | DB (programme, marché) | DB (conversation) |
| **Modèle** | `principal` (gpt-oss-120b) | `quotidien` | `quotidien` | `quotidien` | `quotidien` | `quotidien` | `quotidien` | `quotidien` | `quotidien` | `principal` |
| **Prompt** | `prompts/lecture_document_v3.md` (v1, v2 conservés) | `interviewer_v1.md` | `trainer_v1.md` | `examiner_v1.md` | `certifier_v1.md` | `analyst_v1.md` | `watch_v1.md` | `veille_metier_v1.md` | `formateur_v1.md` | `tuteur_v1.md` |
| **Sortie** | `LectureDocumentOut` (expériences, certifications, projets, outils + citation + ligne) | `RelanceInterviewOut` | `TrainerOutput` (unités, ordre, objectif, raison) | `ExaminerOutput` (situations + corrigés) | `CertifierOutput` | `AnalystOutput` | `WatchOutput` (outil, source datée, justification) | `VeilleMetierOut` (exigences + sources + date) | `FormateurOut` (contenu des unités d'un **lot**) | `TuteurOut` (réponse, indices, exercice, compréhension) |
| **Validation** | Schéma strict + **citation retrouvée dans le texte** + numéro de ligne recalculé serveur | Schéma strict + ancrage sur la réponse | Couverture exacte des ancres, une raison par unité, durées recalculées serveur | Couverture exacte du catalogue, pas de doublon, corrigé obligatoire ; **barème jamais modifié** | Preuve citée obligatoire | Fait cité, cible citée et non recalculée | URL + date obligatoires ; publication interdite à l'agent | **Source réelle obligatoire** (politique `MARCHE`) ; travail sans source clos `SOURCES_AUCUNE` **sans appel modèle** | Schéma strict + couverture exacte du lot ; **bornes de longueur appliquées par le serveur** | Schéma strict ; politique `CONVERSATION` (ancrage sur l'unité) |
| **Persistance** | `agent_runs`, `agent_artifacts` (lu à la demande par l'UI) | `agent_runs` + réponse conservée | `programs` (remplacement) | `evaluations.document` (assemblage) | `agent_artifacts` + dossier attaché au certificat | `skill_gaps.inference` + `inference_origin=AGENT` | `catalogue_proposals` (PENDING) + `agent_runs` | **`market_requirements`** + `skill_gaps.inference_market` | `programs` (bloc `ia` **ajouté**, structure intacte) + `agent_artifacts` | **`tutor_turns`** (fil conservé) |
| **Aval** | Fiche profil : éléments affichés avec citation | Affichage de la relance | Parcours affiché, puis formation | Épreuve servie une fois composée | Page certificat « dossier rédigé par un agent » | Fiche d'écart : texte + modèle + date | Revue humaine : approuver / refuser | Fiche d'écart : **exigences de marché + sources** | Les 7 espaces de formation affichent le contenu rédigé | Fil de conversation, **relu depuis le serveur** |
| **Repli** | `cv_reader.py` — « Lecture du document indisponible… » | `interviewer.py` — relance déterministe étiquetée | `trainer.py` — parcours déterministe conservé | `examiner.py` — règles du serveur | `certifier.py` — certificat valable sans dossier | `analysis.repli_inference` — « Règle serveur : … » | `websearch` : `CLE_ABSENTE`, pas d'appel | **Aucune source → `SOURCES_AUCUNE`**, le parcours reste déterministe | **Parcours déterministe conservé** ; aucun lot partiel n'est appliqué | **Aucune réponse simulée** : le fil reste serveur |
| **Validation humaine** | Aucune (fait sourcé, pas de conclusion) | Aucune | **Encadrant** approuve le parcours | Aucune sur le barème (serveur) | Aucune sur le certificat (déjà délivré) | Aucune (texte explicatif) | **Admin** publie la proposition | Aucune (exigences sourcées, l'agent ne décide pas) | Aucune (le texte est ajouté au parcours, pas décidé) | Aucune (dialogue, pas de décision) |
| **Preuve T10** | 0 appel réel (bloqué par consentement/ZDR en données réelles) — chemin testé | 2 échecs réseau, 0 token (repli exercé) | 1 succès, 5 184 tokens | 1 succès, 2 920 tokens | 1 succès, 2 994 tokens | 3 succès, 16 177 tokens | 2 succès, 3 860 tokens | **4 tests réels verts** (registres + Groq) le 2026-12-14 | **5/5 tests LLM réels verts** (lots échelonnés, plafond TPM respecté) | **inclus dans les 5 tests réels** (conversation servie par le serveur) |

Précisions **VF** complémentaires :

- `rejouable=False` pour `lecture_document` et `interviewer` (sortie liée à un document/une réponse unique) ; `True` pour les 8 autres.
- Politique de citations : `DOCUMENT`, `ANCRE`, `ELEMENT`, `PREUVE`, `FAIT`, `SOURCE`, **`MARCHE`**, **`UNITE`**, **`CONVERSATION`** — c'est le contrôle anti-hallucination principal.
- `max_tokens` : 2 048 (lecture document, entretien, certificat, **tuteur**) ; 2 560 (**formateur**) ; 4 096 (examinateur, analyste, veille, **veille métier**).
- `charge_publique=True` pour `veille_metier` seul : sa charge ne porte aucune donnée de collaborateur, elle n'est donc pas soumise à la garde de l'organisation synthétique.

### 3.2 bis Les trois agents ajoutés le 2026-12-14

| Agent | Ce qu'il produit | Ce qui garantit la sincérité |
|---|---|---|
| `veille_metier` | Des **exigences de marché** comparables aux écarts du collaborateur | Chaque exigence porte une **source réelle** (URL), une **date de consultation** et une **provenance**. Le travail est clos `SOURCES_AUCUNE` **sans appel modèle** quand aucune source n'a été récupérée. La charge est **publique** : aucune donnée personnelle n'y entre |
| `formateur` | Le **contenu pédagogique** de chaque unité du parcours, pour les **sept formats** | Le parcours **déterministe reste la authority** : durée, étapes, seuils, critères, mode de validation ne bougent pas. Le contenu est **ajouté** (bloc `ia`), jamais substitué. Les bornes de longueur sont **appliquées par le serveur**, pas par le modèle |
| `tuteur` | La **réponse du tuteur** à un message du collaborateur | Le fil est **conservé côté serveur** (`tutor_turns`, rang calculé par le serveur) ; l'interface relit le serveur, elle ne recompose rien. En mode démonstration, **aucune réponse n'est simulée** |

### 3.2 ter Les deux agents ajoutés le 2026-12-18

| Agent | Ce qu'il produit | Ce qui garantit la sincérité |
|---|---|---|
| `interviewer_questions` | La **question initiale** d'un thème d'entretien, contextualisée sur le CV, le domaine, les objectifs et les éléments autorisés du collaborateur | Politique d'ancrage sur les sources fournies ; schéma strict `QuestionEntretienOut` ; la question agent est refusée/remplacée par la question déterministe si un extrait n'est pas retrouvé verbatim dans la source ; le serveur garde la décision de progression |
| `relecteur` | L'**appréciation qualitative** de chaque réponse libre : verdict `SOLIDE`/`PARTIEL`/`INSUFFISANT`, résumé, points forts, points à améliorer, citations verbatim | Politique d'ancrage `ITEM` sur le catalogue `items`/`item` ; schéma strict `RelectureOutput` (listes non nullables) ; le serveur vérifie couverture exacte, aucun doublon, citations retrouvées **mot pour mot** ; aucun champ de note/seuil/décision ; écrit uniquement `report["relecture"]` avec `origin=AGENT`, `modele`, `genereLe` ; `EvaluationRecord` (score, seuil, décision) reste inchangé. Chemin synthétique `preuve-t7` prouvé de bout en bout (6 items, 12 citations, rejeu idempotent) |

### 3.3 Classification honnête des 18 fonctionnalités demandées

| # | Fonctionnalité | Classification | Où c'est décidé / produit |
|---|---|---|---|
| 1 | Extraction et analyse de CV | **HYBRID** — parseur regex déterministe **puis** agent de lecture | `services/cv.py` (`mentions`, `propositions`, `analyser`) ; agent `lecture_document` |
| 2 | Entretien initial et analyse des réponses | **BACKEND_RULES** (questions, seuils, statuts) + **REAL_LLM** pour la relance | `services/interview.py` ; agent `interviewer` |
| 3 | Identification et normalisation des compétences | **BACKEND_RULES** + **DATABASE_CONTENT** (catalogue versionné) | `services/analysis.py`, `catalogue_versions` |
| 4 | « Employee Intelligence » | **NOT IMPLEMENTED** comme module nommé — aucune occurrence dans le dépôt | `grep` vide (VF) ; l'équivalent réel est `analysis.py` + `skills.py` |
| 5 | Analyse des preuves professionnelles | **BACKEND_RULES** | `services/collection.py` (`competences_de`, `confiance_de`), `verification.py` |
| 6 | Matching compétences | **BACKEND_RULES** + **DATABASE_CONTENT** | `analysis.pack_de`, `cible_de`, `skill_suivie` |
| 7 | Calcul des écarts | **BACKEND_RULES** | `analysis` : `deficit = target - current`, `priorite_de`, `EXPOSITION` sans déficit |
| 8 | Recommandations de formation | **BACKEND_RULES** | `analysis.formats_recommandes(code)` |
| 9 | Génération de parcours personnalisé | **BACKEND_RULES** (structure) + **REAL_LLM** (ordre/raisons : `trainer`) + **REAL_LLM** (contenu pédagogique : `formateur`) | `training_content.py` ; `trainer` remplace **l'ordre/les raisons**, jamais le barème ; `formateur` **ajoute** le texte |
| 10 | Leçons et exercices | **DATABASE_CONTENT / STATIC_CONTENT** (gabarits `knowledge.json`) **+ REAL_LLM** (`formateur` : contenu personnalisé par unité, 7 formats) | `training_content.py` (7 builders) ; `app/agents/formateur.py` |
| 11 | Génération de quiz | **STATIC_CONTENT** (tables de questions du pack, corrigées côté serveur) + contenu `formateur` optionnel | `training_content.build_interactive_program`, `examination` |
| 12 | Génération d'épreuve | **BACKEND_RULES** (épreuve déterministe) + **REAL_LLM** optionnel pour les situations ouvertes | `examination.py` ; agent `examiner` |
| 13 | Correction / scoring | **BACKEND_RULES** — moyenne pondérée /100, échecs bloquants | `services/evaluation.py` (`correct_*`, `correct`) |
| 14 | Feedback IA | **BACKEND_RULES** — feedback par critère, pas d'appel LLM | `evaluation.py` (commentaires de correction) |
| 15 | Certification | **BACKEND_RULES** (éligibilité, numéro, délivrance) + **REAL_LLM** facultatif (dossier rédigé) | `_delivrer_certificat`, `_demander_dossier` |
| 16 | Veille technologique | **HYBRID** — recherche web réelle (si clés) + agent `watch` + publication humaine | `websearch.py`, agent `watch` |
| 17 | Découverte de nouvelle technologie | **REAL_LLM + HUMAN_GATE** — l'agent propose, l'admin publie | `catalogue_proposals.py` |
| 18 | Notifications et rapports | **BACKEND_RULES** ; exports CSV réels, PDF **NI**, notifications in-app seulement | `notifications.py`, `pilotage.generer_export` |

**Ce qui n'est pas de l'IA malgré le nom (révision 2026-12-14).** Le « tuteur IA » (`AI_TUTORED`) n'est **plus** un simple contenu structuré : il dispose désormais d'un **vrai dialogue** avec le modèle, dont le fil est conservé par le serveur (`tutor_turns`) et dont l'interface relit la source de vérité. Ce qui reste **simulé**, et le reste honnêtement : le format **collaboratif** (revue par les pairs sans second utilisateur réel), le **multimédia** (épisodes décrits, aucun média hébergé) et le **mode démonstration** du frontend (le tuteur y est explicitement absent, plutôt que simulé). « Agents » = travaux asynchrones à sortie schématisée, pas des boucles autonomes.

### 3.4 Sécurité des appels sortants (VF)

1. Consentement `collect` → conditionne la collecte ; `ai_transfer` → conditionne **tout** transfert externe ; `share_with_supervisor` → conditionne la visibilité encadrant (`equipe.py:69`, `training.py:296`).
2. `transfert_ia_autorise()` = `llm_allow_real_data AND consentement_ia` (deux verrous).
3. Troisième verrou **dans le fournisseur** : `groq.completer` lève `DONNEES_REELLES_BLOQUEES` si `donnees_reelles && !llm_allow_real_data` — avant tout réseau.
4. Retrait de consentement : job → `CANCELLED` / `CONSENTEMENT_IA_RETIRE`, **0 requête réseau** (prouvé T10 `reversibilite`).
5. Minimisation : le CV complet ne part jamais ; seules les lignes portant un terme du référentiel, pseudonymisées (`cv_reader`).

**Le chemin à deux voies (révision 2026-12-14).** `profile.chemin_transfert_ia(session, employee_id)` renvoie deux choses : l'**autorisation** et la **nature de la charge**. Le consentement `ai_transfer` du collaborateur est **toujours** exigé. Ce qui change, c'est la charge :

| Organisation | Condition | Charge transmise | Code de refus |
|---|---|---|---|
| **Synthétique déclarée** (`LLM_SYNTHETIC_ORGANIZATION_SLUGS`) | consentement `ai_transfer` | Charge **synthétique** (déclarée telle quelle) | — |
| **Autre organisation** | consentement `ai_transfer` **et** `llm_allow_real_data` | Charge **réelle** | `DONNEES_REELLES_BLOQUEES` |

Le worker re-vérifie ce chemin avant chaque appel (`_chemin_transfert_valide`) : une charge synthétique envoyée vers une organisation non synthétique est refusée (`CHARGE_SYNTHETIQUE_REFUSEE`), un travail personnel sans consentement est annulé (`CONSENTEMENT_IA_RETIRE`), et une **charge publique** (veille métier) passe toujours. Les endpoints `contenu-ia` et `tuteur` répondent **409** avec deux messages distincts — consentement manquant d'un côté, ZDR non prouvée de l'autre.

**Mesures T10 (VF, réutilisées sans nouvel appel)**

| Mesure | Valeur |
|---|---|
| Exécutions réelles tracées | 10 (31 135 tokens, **0,00802781 USD**) |
| Appels HTTP fournisseur réels | 6 (5 preuves + 1 sonde de quota) |
| Exécutions simulées (fixtures) | 6 |
| Latence p50 / p95 | 1 415 ms / 4 046 ms |
| Taux de rejet de sortie | **0 %** |
| Taux d'échec | 12,5 % (2 échecs `interviewer`, repli exercé) |
| Consommation du plafond tokens | 0,1557 % |

---

## 4. PARCOURS COLLABORATEUR — 20 ÉTAPES

| # | Étape | Ce qui se passe | Composant | API | DB | LLM ? | Ce que voit le collaborateur |
|---|---|---|---|---|---|---|---|
| 1 | Inscription | Création de compte, session ouverte, **rôle en attente** | `auth.register` | `POST /auth/register` | `users` | Non | Écran « compte en attente » |
| 2 | Validation du rôle | Un admin valide ou refuse le rôle demandé | `accounts.py`, `admin.py` | `POST /admin/comptes/{id}/valider-role` | `users.role_validated_at` | Non | Accès débloqué |
| 3 | Authentification | Login, MFA TOTP pour ADMIN/RH, cookie httpOnly en déploiement | `security.py`, `mfa.py` | `POST /auth/login`, `/auth/mfa` | `users`, `refresh_tokens` | Non | Session |
| 4 | Profil | Prénom/nom, domaine, poste | `profile.py` | `PATCH /profil` | `employee_profiles` | Non | Formulaire |
| 5 | CV | Parseur serveur puis job agent ; les compétences citées sont **déclarées** | `cv.py`, `cv_reader` | `POST /profil/cv` | profil + `agent_jobs` | **Oui, conditionnel** | Statut agent + extraits sourcés |
| 6 | Entretien initial | 6 thèmes, jusqu'à 2 relances ; relance par agent ou repli étiqueté | `interview.py`, `interviewer` | `POST /profil/entretien`, `/entretien/relance` | `employee_profiles` (JSON) + `agent_runs` | **Oui, conditionnel** | Questions, relance, statut |
| 7 | Profil de compétences initial | Estimations `DECLARED` + niveau affiché seulement si évalué | `analysis.py`, `skills.py` | `GET /profil/competences` | `skill_estimates`, `skill_estimate_history` | Non | Liste avec source |
| 8 | Installation du collecteur | Téléchargement/exécution, tâche planifiée | `workadapt/`, `scripts/install_windows.ps1` | — | `devices` (à l'enrôlement) | Non | Agent local |
| 9 | Autorisation et enrôlement | Jeton de poste émis une fois, consentement `collect` requis | `collection.py` | `POST /collecte/appareils`, `PUT /profil/consentements` | `devices`, `consents`, `consent_events` | Non | Poste « connecté » |
| 10 | Collecte et synchronisation | Lots de 500 / 60 s, reprise sur curseur, 3 tentatives | `workadapt/sync/uploader.py` | `POST /collecte/evenements` | `collection_runs`, `collection_events` | Non | Compteurs de collecte |
| 11 | Intégrations professionnelles | Documents déposés, résultats d'évaluation réinjectés | `collection.enregistrer_source_documentaire` | `GET /collecte/sources` | `data_sources` | Non | Liste des sources |
| 12 | Filtrage et normalisation | Outil → compétences via catalogue versionné ; confiance calculée | `collection.competences_de`, `confiance_de` | — | `collection_events`, `evidence` | Non | — |
| 13 | Identification des compétences | Trois origines distinctes : déclaré / observé / évalué | `analysis` | `GET /profil/competences` | `skill_estimates` | Non | Badge de source |
| 14 | Calcul des écarts | Déficit vs cible ; **EXPOSITION** = pas de déficit | `analysis` | `GET /profil/ecarts`, `/ecarts/{id}` | `skill_gaps` | Non | Écarts priorisés |
| 15 | Recommandation | Formats recommandés par compétence | `analysis.formats_recommandes` | dans `GET /profil/ecarts` | — | Non | Formats proposés |
| 16 | Demande et génération | Parcours déterministe immédiat, puis validation encadrant | `training.creer_demande` | `POST /formations/demandes` | `training_requests`, `programs` | Non (sauf régénération explicite) | Parcours complet |
| 17 | Validation encadrant | Approuver / refuser / demander des changements (unités retirables, heures ajustables) | `training.decider` | `POST /formations/demandes/{id}/decision` | `training_requests`, `programs` | Non | Statut |
| 18 | Apprentissage | 7 espaces dédiés ; preuves d'étape vérifiées par règles | `training_content`, `verification.py` | `POST .../demarrer`, `/preuves`, `/unites/{id}/terminer` | `training_progress`, `step_evidence` | Non | Leçon/exercice interactif |
| 19 | Évaluation | Épreuve serveur (barème final), composition agent optionnelle, 5 méthodes | `examination.py`, `evaluation.py`, `examiner` | `POST /evaluations/demandes/{id}/epreuves`, `/demarrer`, `/remettre` | `evaluations`, `evaluation_records` | **Oui, conditionnel** | Épreuve + chrono |
| 20 | Certification et suite | Score /100 vs seuil (75), échecs bloquants, certificat ou remédiation | `evaluation.finaliser_evaluation` | `POST /evaluations/epreuves/{id}/finaliser` | `certificates` ou `remediations`, `skill_gaps` | **Oui, facultatif** (dossier) | Certificat / remédiation |

### 4.1 Les quatre niveaux de preuve (VF, `analysis.py`)

| Niveau | Signification | Effet |
|---|---|---|
| `DECLARED` | Le collaborateur l'a déclaré (CV, entretien) | Affiché, jamais compté comme maîtrise |
| `OBSERVED` | Activité consolidée ou formation suivie | Affiché comme observation, pas comme niveau |
| `ASSESSED` | Évaluation passée | Seul mécanisme qui produit un niveau évalué |
| `CERTIFIED` | Évaluation réussie **et** certificat délivré | Niveau le plus fort |
| `EXPOSITION` | Écart d'exposition : l'outil a été vu, rien de plus | Déficit = 0, priorité basse, aucun parcours ouvert |

`est_evalue(estimation)` renvoie vrai uniquement pour `ASSESSED`/`CERTIFIED`. **L'usage d'une application ne devient jamais une preuve de maîtrise** : c'est une contrainte codée, pas une intention.

---

## 5. FORMATION, ÉVALUATION, CERTIFICATION — PLONGÉE

### 5.1 Chaîne complète

```mermaid
flowchart LR
  G["Écart vérifié<br/>skill_gaps"] --> R["Recommandation<br/>formats_recommandes"]
  R --> D["Demande<br/>training_requests PENDING"]
  D --> P["Parcours<br/>programs (JSON)<br/>DETERMINISTE"]
  P -.->|"régénération explicite"| A1["Agent trainer<br/>ordre + raisons"]
  A1 --> P
  D --> V{"Encadrant<br/>APPROVE / REJECT / CHANGES"}
  V -->|APPROVE| L["Apprentissage<br/>7 formats, preuves d'étape"]
  V -->|REJECT| X["Motif obligatoire"]
  L --> E["Épreuve<br/>5 méthodes"]
  E -.->|"consentement + ZDR<br/>+ items ouverts"| A2["Agent examiner<br/>situations + corrigés"]
  A2 --> E
  E --> S["Correction serveur<br/>moyenne pondérée /100"]
  S -->|"score ≥ seuil ET<br/>aucun échec bloquant"| C["Certificat<br/>WA-AAAA-NNNNNN"]
  S -->|sinon| RM["Remédiation<br/>nouveau parcours"]
  C -.->|"après délivrance"| A3["Agent certifier<br/>dossier (facultatif)"]
```

### 5.2 Formation

| Question | Réponse | Preuve |
|---|---|---|
| Comment un écart devient-il une recommandation ? | Écart `VERIFIE` uniquement (un `EXPOSITION` lève `UnknownGap`) → formats recommandés → demande | **VF** `training.creer_demande` |
| Contenu généré par Groq ? | **Oui, depuis le 2026-12-14 — mais le contenu ne remplace jamais le parcours.** La **structure** (durée, étapes, seuils, critères, mode de validation) reste écrite par les gabarits déterministes ; l'agent `trainer` ne fait que **choisir et ordonner** les unités, l'agent `formateur` **ajoute** le texte rédigé (résumé, notions, consignes, exemples, exercices…) **pour les sept formats**. Le bloc `ia` est versionné comme toute modification du parcours | **VF** `curriculum.py`, `app/agents/formateur.py`, `app/services/curriculum.py` |
| Modules, leçons, explications, exercices | Générés par `training_content.py` : plan d'étude, critères de fin, notions, labs, scénarios, quiz, décisions, livrables — puis **personnalisés** par `formateur` | **VF** |
| 7 formats réellement expériencés ? | Oui, 7 espaces dédiés : `multimedia`, `interactive`, `practical`, `project`, `simulation`, `ai-tutored`, `collaborative` — **tous** affichent le contenu rédigé par l'agent quand il existe | **VF** `features/training/*-workspace.ts`, `ia-content.ts` |
| Tuteur conversationnel | **Réel** : `POST /formations/demandes/{id}/tuteur/{unit_id}` dépose un travail, le modèle répond, le fil est **conservé par le serveur** (`tutor_turns`, rang calculé serveur) et l'interface le relit (sonde 2 s, 90 tentatives maximum). En mode démonstration, **aucune réponse n'est inventée** | **VF** `app/agents/tuteur.py`, `app/services/tutor.py`, `app/api/v1/training.py` |
| Limites honnêtes des formats | **Multimédia** : épisodes décrits (vidéo/article/podcast) avec restitution à cocher — pas de média réellement hébergé. **Collaboratif** : rôles, critères et revue par les pairs **simulés**, pas de second utilisateur réel. **Simulation/projet/pratique** : vraies étapes avec preuves et verdicts serveur. **Tuteur** : réel, mais **conditionnel** au consentement et au quota du fournisseur | **VF** code + `training_content.py` |
| Stockage et affichage | `programs.document` (JSON), `training_progress` (unités, notes), `step_evidence` | **VF** |

### 5.3 Évaluation

| Question | Réponse | Preuve |
|---|---|---|
| Comment les questions sont créées ? | Épreuve **déterministe** construite par le serveur depuis le pack et le format ; l'agent ne fait que reformuler/composer les items **ouverts** | **VF** `examination.py` |
| Clés de correction | Dans `evaluations.document`, jamais envoyées : le client reçoit situations et questions, le corrigé reste serveur | **VF** `examination.assembler_document` |
| 5 méthodes | `KNOWLEDGE_TEST`, `TECHNICAL_CHALLENGE`, `CASE_ANALYSIS`, `PROFESSIONAL_DOSSIER`, `DEFENSE_INTERVIEW` | **VF** `enums.EvaluationMethod` |
| Correction | Couverture de thèmes, critères vérifiables, indices qui réduisent le score, synthèses pondérées, seuil de 60 caractères pour les réponses | **VF** `evaluation.py` |
| Pondération | Moyenne pondérée sur 100, comparée à `program.completion.passScore` (défaut **75**), échecs bloquants | **VF** |
| Feedback | Par critère, texte produit par les règles ; **pas d'appel LLM** | **VF** |
| Brouillon / reprise | `POST /epreuves/{id}/brouillon` puis validation ; sémantique d'anti-triche **NV** | **VF** endpoint / **NV** politique |

### 5.4 Certification

| Critère | État | Preuve |
|---|---|---|
| Éligibilité | Parcours approuvé, unités terminées, preuves valides, épreuve remise | **VF** `MasteryNotReached`, `MissingUnits` |
| Score | `score >= passScore` et aucun échec bloquant | **VF** |
| Approbation humaine | Encadrant pour le **parcours** ; le certificat, lui, est délivré par le serveur | **VF** |
| Rôle du certifier | Rédige un **dossier** après délivrance ; ne délivre rien, ne modifie aucun statut | **VF** `_demander_dossier` docstring |
| Numérotation | `WA-<année>-<6 chiffres>` à partir du nombre de certificats | **VF** `_prochain_serial` |
| PDF | **NOT IMPLEMENTED** — impression navigateur (`window.print()`) uniquement | **VF** `certificate-detail.ts:458-461` |
| Vérification publique | **NOT IMPLEMENTED** (aucune route publique de vérification) | **VF** |
| Expiration | **NOT IMPLEMENTED** | **VF** modèle `certificates` |
| Remédiation | Après échec : nouveau parcours ouvert, écart conservé, historique tracé | **VF** `remediations` |

---

## 6. AGENTS, FILES ET AUTOMATISATION

### 6.1 Cycle de vie d'un job

```mermaid
sequenceDiagram
  participant U as Utilisateur
  participant API as FastAPI
  participant Q as agent_jobs
  participant W as worker
  participant L as Groq
  participant D as Domaine

  U->>API: action (CV, relance, régénération, épreuve, veille)
  API->>API: consentement + garde métier + dedup_key
  API->>Q: PENDING (available_at)
  API-->>U: 202 + statut (aucun appel réseau)
  W->>Q: sélection (available_at ≤ now, max 10)
  W->>W: re-vérifie consentement collecte **et** IA
  W->>W: quota org + quota collaborateur
  W->>L: requête JSON strict (minimisée)
  L-->>W: sortie
  W->>W: schéma strict + citations + invariants
  alt valide
    W->>D: applicateur (même transaction)
    W->>Q: SUCCEEDED + agent_runs
  else invalide
    W->>Q: FAILED/REJECTED + code
  else quota/429
    W->>Q: report à la prochaine reprise (retry-after ou minuit)
  else circuit ouvert
    W->>Q: report de llm_breaker_open_s
  end
```

### 6.2 Ce qui est planifié vs ce qui tourne

| Mécanisme | Implémenté | Tourne réellement ? |
|---|---|---|
| File de jobs | Oui (`agent_jobs`, index statut+disponibilité) | Oui, si `python -m app.worker` est lancé |
| Boucle worker | 30 s, 10 jobs, purge, reprise orphelins | **Oui seulement si le processus est supervisé** — aucun service Windows créé pour le worker (VF) |
| Analyse quotidienne | Déclenchée par la boucle (1×/jour, intervalle minimal) **et** `POST /pilotage/rh/analyse-quotidienne` | Oui avec worker ; sinon seulement sur clic RH |
| **Veille métier** | Déclenchée par la boucle (1×/jour, 86 400 s) ; résultat lu par `GET /admin/veille-metier` | Oui avec worker |
| **Contenu pédagogique (formateur)** | À la demande du collaborateur : `POST /formations/demandes/{id}/contenu-ia`, puis traitement par lots | Oui avec worker |
| **Tuteur conversationnel** | À la demande : `POST /formations/demandes/{id}/tuteur/{unit_id}`, puis traitement par le worker | Oui avec worker |
| Veille | Sur demande admin uniquement | Non automatique |
| Purge rétention | À chaque boucle | Oui avec worker |
| Enrichissement catalogue | À chaque boucle (`_rafraichir_catalogue`) | Oui avec worker |

**Distinction essentielle (VF).** Le service HTTP **ne fait jamais** d'appel LLM : il dépose. Toute latence LLM est donc asynchrone côté requête utilisateur.

### 6.3 Supervision

| Élément | État |
|---|---|
| `/health` | Oui : base (`SELECT 1`), état worker, socle LLM, compteurs de quota (sans secret) |
| Métriques Prometheus/OpenTelemetry | **NI** |
| Tableau de bord réel des jobs | **NI** — la page « Agents IA » affiche `AGENTS`/`WORKFLOWS` **statiques** (`data.service.ts:217-218`), y compris en mode serveur |
| Traces | `agent_runs` en base, consultables seulement indirectement par les écrans d'origine |

---

## 7. RÔLES ET PERMISSIONS

| Rôle | Pages (routes) | Actions principales | Gardes backend | Notifications |
|---|---|---|---|---|
| **EMPLOYEE** | tableau-de-bord, onboarding, collecte, écarts, formations, évaluations, certificats, veille, profil, entretien, origines | Consentir/retirer, déposer CV, répondre, apprendre, passer une épreuve, supprimer ses données de collecte | `get_employee` / `employee_id_de` sur les routes profil/formation/évaluation | Personnelles (`employee_id`) |
| **MANAGER** | validations (+détail), suivi-formations, résultats, équipe, notifications, origines | Approuver/refuser/demander des changements, retirer des unités, ajuster les heures | `require_role(MANAGER)` + `equipe.est_collaborateur` + consentement `share_with_supervisor` | Équipe directe seulement |
| **RH** | rh, rh/besoins, rh/tendances, rh/rapports, rh/certifications, agents (veille incluse en lecture) | Agréger besoins, consulter tendances, lancer l'analyse quotidienne, générer exports | `_rh_ou_admin = require_role(RH, ADMIN)` | Agrégées, sans nom |
| **ADMIN** | admin, admin/veille, rh/*, rh/audit, rh/utilisateurs, agents | Valider les rôles, gérer les sources, lancer/publication veille, journal nominatif, comptes | `_admin_only = require_role(ADMIN)` + MFA TOTP | Techniques |

**Vérifications clés (VF)**

- Le contrôle est **serveur** : `require_role` retourne une dépendance FastAPI, pas un filtre d'affichage.
- Un encadrant ne voit un collaborateur que si `share_with_supervisor` est vrai (`equipe.py:69`) — le retrait du consentement referme l'accès.
- Les vues RH sont agrégées : les exports remplacent les comptes par leur rôle (`_acteurs_anonymises`).
- Les routes `/rh/audit` et `/rh/utilisateurs` sont ADMIN-only, alors que les autres `/rh/*` acceptent RH.

---

## 8. AUDIT QUALITÉ ET RISQUES

### 8.1 Constats classés

| # | Constat | Fichier / fonction | Impact | Sévérité | Correction recommandée |
|---|---|---|---|---|---|
| 1 | ~~`npm run build` produit le **build démo** (`apiMode: 'demo'`)~~ — **Résolu le 2026-12-18** : `production` pointe sur `environment.deploiement.ts`, la démo est isolée (`environment.demo.ts`, `npm run build:demo`) et `check-build.mjs` refuse l'artefact démo | `environments/environment.demo.ts`, `angular.json`, `scripts/check-build.mjs` | Un client ne peut plus recevoir la vitrine par la commande de build par défaut | Résolu | — |
| 2 | Message « IA indisponible » non affiché sur l'épreuve | `evaluation-workspace.ts:545-550` (chargé, jamais rendu) ; `origines.html` | Le collaborateur ne sait pas que l'épreuve vient des règles et non de l'agent | **Majeure (transparence)** | Rendre `agentStatus`/`agentMessage` dans l'en-tête de l'épreuve |
| 3 | Deux clients HTTP concurrents (`HttpServerApi` + `HttpWorkAdaptApi`) | `core/server/http-server.api.ts`, `core/api/http.api.ts`, `api.provider.ts` | Double maintenance, contrats divergents possibles, surface d'erreurs incohérente | **Majeure (dette)** | Fusionner sur un seul client, garder `ServerDataService` comme unique façade |
| 4 | Page « Agents IA et orchestration » statique en mode serveur | `data.service.ts:217-218` (`AGENTS`, `WORKFLOWS`) | L'admin croit surveiller des agents réels ; aucun endpoint ne liste `agent_jobs` | **Majeure (fausse information)** | Exposer un `GET /admin/agents/etat` depuis `agent_jobs`/`agent_runs` |
| 5 | ~~Table `tech_signals` sans usage~~ — **corrigé le 2026-12-18** : branchée sur la veille sourcée | `services/tech_signals.py`, `api/v1/profile.py`, migration `b2c3d4e5f607` | Projection des `market_requirements` réels sur les compétences suivies (source, URL, dates), promotion en écart `VERIFIED` sourcé, rejet conservé | Résolu | — |
| 6 | Export PDF annoncé (`FORMATS_EXPORT`) jamais produit | `services/pilotage.py:882` | Promesse non tenue (constante non référencée) | Mineure | Retirer `PDF` ou implémenter |
| 7 | Téléchargement de fichier d'export non branché | `hr-reports.ts:406,437-448` | L'utilisateur voit le CSV à l'écran mais pas de fichier | Mineure | Générer un `Blob` côté client depuis `content` |
| 8 | Certificat sans PDF ni vérification publique | `certificate-detail.ts` | Valeur probante limitée hors entreprise | Mineure/Majeure selon usage | PDF signé + page de vérification par numéro |
| 9 | Worker non supervisé par défaut | `worker.py`, `scripts/install_windows.ps1` (concerne le **collecteur**) | Jobs en attente indéfiniment si le processus meurt | **Majeure (exploitation)** | Service Windows/mode supervisor pour le worker |
| 10 | Formats « collaboratif » surestiment l'interaction ; le « tuteur IA » l'a surestimé **jusqu'au 2026-12-14** | `training_content.py`, `collaborative-workspace.ts` | Le tuteur est désormais **réel** (dialogue serveur ↔ collaborateur, fil conservé) ; le collaboratif reste une revue **simulée** | Mineure | Nommer « simulation de revue » pour le format collaboratif |
| 11 | `DATABASE_CONTENT` massif (knowledge.json 83 Ko) non versionné sémantiquement | `app/data/knowledge.json` | Mise à jour de contenu = commit de code | Mineure | Passer le référentiel en table versionnée |
| 12 | Absence d'intégrations SI (GitHub, Jira, M365) | — | Argument commercial non couvert | Majeure (produit) | Décider : hors périmètre V1 ou connecteur prioritaire |

### 8.2 Re-vérification des 5 blocages T10 (constat 2026-12-14, complété le 2026-12-18)

> **Mise à jour 2026-12-18.** Le blocage 3 (message IA indisponible) est **résolu** : il est rendu sur l'épreuve et la page d'origine. Le blocage 2 reste ouvert pour la **recherche généraliste non-dev**, mais le chemin keyless des registres publics (npm, PyPI, GitHub) couvre **71 compétences / 137 requêtes** ; `droit-social` et `relation-sociale` restent `CLE_ABSENTE`. Un **blocage 6** s'ajoute : le plafond du palier Groq gratuit (8 000 tokens/min, budget de veille quotidien) fait clore certains lots `BUDGET_JOUR_ATTEINT` sans appel modèle. Le service Windows PostgreSQL reste **non prouvé**. Voir `WORKADAPT_REMAINING_EXTERNAL_BLOCKERS.md`.

| # | Blocage T10 | État re-vérifié | Preuve actuelle |
|---|---|---|---|
| 1 | **ZDR Groq non vérifiée** | **OUVERT** — `llm_allow_real_data = False` par défaut ; `groq.completer` refuse toute charge `donnees_reelles` ; les points de contrôle ZDR renvoyaient 404 en T10 | **VF** `core/config.py:122`, `llm/groq.py:190-196`, T10 `blocages[0]` |
| 2 | **Clés Brave/Tavily absentes** | **OUVERT** — `fournisseur_disponible()` renvoie `None`, chemin `CLE_ABSENTE` ; seul le « signal local » est prouvé | **VF** `websearch.py:81-91`, T10 `blocages[1]` |
| 3 | **Message IA indisponible non affiché** | **OUVERT, avec correction du constat T10** — le message est transporté par `GET /evaluations/epreuves/{id}/origine` (`EvaluationOriginOut.agent_message`), **pas** par `GET /profil/origines` (`OriginsOut` n'a pas de champ message). Il est chargé (`evaluation-workspace.ts:566`) puis **jamais rendu**. Atténuation partielle : le CV (`profile.ts:233-238`), la relance (`interview.ts:191-196`) et la veille (`veille.ts:83`) affichent bien leur message | **VF** `services/origines.py:100-130`, `schemas/profile.py:99-104`, templates |
| 4 | **Service PostgreSQL Windows non enregistré** | **NON PROUVÉ** — `backend/scripts/install-db-service.ps1` existe et utilise `pg_ctl register`, mais l'exécution exige un PowerShell élevé ; aucun journal d'installation réussi n'est présent | **VF** script / **NV** exécution |
| 5 | **Réversibilité octet-pour-octet** | **OUVERT par nature** — le fournisseur ne garantit pas l'identique malgré `seed` et température ; la réversibilité prouvée est **serveur** (mêmes faits, même version de prompt, même schéma, même validation) | **VF** T10 `blocages[4]`, `agent_prompts.sha256` |

---

## 9. DÉPLOIEMENT ET EXPLOITATION

### 9.1 Composants à faire tourner ensemble

```mermaid
flowchart LR
  PG["PostgreSQL 16<br/>port 5433"] --> API["uvicorn app.main:app<br/>port 8010"]
  API --> UI["Angular build:deploiement<br/>port 4200 (dev) ou servi par le proxy"]
  API --> WK["python -m app.worker<br/>(obligatoire pour l'IA)"]
  COL["Collecteur poste<br/>tâche planifiée"] -->|"HTTPS /api/v1/collecte"| API
  WK -->|"HTTPS"| GROQ["Groq"]
```

Sans **worker**, l'application fonctionne mais : aucun appel LLM, aucun enrichissement de catalogue, aucune analyse quotidienne, aucune purge de rétention.
Sans **collecteur**, la fiche se limite aux déclarations (CV, entretien) et aux évaluations.

### 9.2 Démarrage local (commandes vérifiées dans `backend/README.md`)

```powershell
# 1) Base
cd C:\Users\LENOVO\Desktop\workadapt-agent\backend
.\scripts\start-db.ps1                 # instance portable, port 5433
# (optionnel, PowerShell élevé) .\scripts\install-db-service.ps1

# 2) Schéma
.\.venv\Scripts\python.exe -m alembic upgrade head

# 3) API
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8010
#    santé : http://localhost:8010/health
#    docs  : http://localhost:8010/docs

# 4) Worker (indispensable pour l'IA)
.\.venv\Scripts\python.exe -m app.worker

# 5) Frontend
cd ..\frontend
npm run start:server        # dev, API locale, http://localhost:4200
npm run build:deploiement   # build client réel + contrôle (ou npm run build, configuration production)
```

### 9.3 Configuration (aucun secret n'est reproduit ici)

| Variable | Rôle | Défaut |
|---|---|---|
| `LLM_API_KEY` (équivalent Groq) | Clé fournisseur | vide → mode dégradé assumé |
| `LLM_MODELS` | Table des 3 modèles | `principal`, `quotidien`, `repli` |
| `LLM_REASONING_EFFORT` | Effort de raisonnement, **par modèle** (`openai/gpt-oss-120b`/`20b` → `low`) | `{"openai/gpt-oss-120b": "low", "openai/gpt-oss-20b": "low"}` |
| `LLM_MINUTE_TOKEN_BUDGET` | Plafond de tokens **par minute** du compte ; une requête trop large est refusée **avant** le réseau (`DEMANDE_TROP_LARGE`) | `8000` |
| `LLM_ALLOW_REAL_DATA` | Autorise les données réelles | **`false`** |
| `LLM_SYNTHETIC_ORGANIZATION_SLUGS` | Orgs dont les charges sont déclarées synthétiques | vide |
| `BRAVE_API_KEY`, `TAVILY_API_KEY` | Recherche web | vides |
| `WEB_DAILY_REQUEST_BUDGET` / `WEB_MONTHLY_REQUEST_BUDGET` | Budget veille | 20 / 100 |
| `JWT_SECRET` | Signature des jetons | valeur de dev → **démarrage refusé en production** |
| Clé Fernet MFA | Chiffrement des secrets TOTP | — |
| `APP_ENV` | Environnement | dev |

`production_guard.verifier()` refuse de démarrer si le secret est absent, égal à la valeur de développement, trop court, ou si la clé Fernet est invalide.

### 9.4 Exploitation

| Sujet | État |
|---|---|
| Santé | `/health` : base, worker, LLM, quotas |
| Logs | Journalisation applicative Python (pas de collecte centralisée) |
| Sauvegarde | `backend/scripts/dump-db.ps1` |
| Restauration | `backend/scripts/restore-db.ps1` |
| Mise à jour | `backend/scripts/update-db.ps1`, `install-entreprise.ps1` |
| Supervision worker | **NI** (tâche planifiée uniquement pour le **collecteur**, `scripts/install_windows.ps1`) |
| Alerting | **NI** |

### 9.5 Attentes de sécurité en production

- Cookie de session `httpOnly` (jamais de jeton en `localStorage` en build `deploiement`).
- MFA TOTP obligatoire pour ADMIN et RH.
- Rate-limit persistant en base (survit au redémarrage).
- Cloisonnement par organisation appliqué en SQL, jamais dans le navigateur.
- Purge sur retrait de consentement et rétention documentée (`POLITIQUE_DE_CONSERVATION.md`).

---

## 10. MATRICE MAÎTRESSE DES FONCTIONNALITÉS

Légende : ✅ oui · ◐ partiel · ✖ non · n/a sans objet.

| Fonctionnalité | Frontend | Backend | Base | LLM réel | Preuve test | Statut | Reste à faire |
|---|---|---|---|---|---|---|---|
| Inscription / validation de rôle | ✅ | ✅ | ✅ | n/a | Tests auth + approbation | **E2E vérifié** | — |
| Connexion + MFA + session cookie | ✅ | ✅ | ✅ | n/a | Tests session/MFA | **E2E vérifié** | Rotation de secrets |
| Profil collaborateur | ✅ | ✅ | ✅ | n/a | `test_profile` | **E2E vérifié** | — |
| Dépôt et analyse de CV | ✅ | ✅ | ✅ | ◐ (bloqué données réelles) | `profile-agent.spec.ts`, `test_profile` | **Intégré, LLM bloqué** | ZDR |
| Entretien + relance | ✅ | ✅ | ✅ | ◐ (repli prouvé) | `test_entretien`, T10 (2 échecs → repli) | **Intégré** | — |
| Collecte poste + synchronisation | ✅ | ✅ | ✅ | n/a | `test_collection`, recette collecteur | **E2E vérifié** | Signature binaire (NV) |
| Consentements (3) + retrait | ✅ | ✅ | ✅ | n/a | `consent.policy.spec.ts`, T10 réversibilité | **E2E vérifié** | — |
| Compétences et niveaux | ✅ | ✅ | ✅ | n/a | `test_est_evalue`, `test_analyse_competences` | **E2E vérifié** | — |
| Écarts + priorité + exposition | ✅ | ✅ | ✅ | ◐ (inférence agent optionnelle) | `test_priorite_ecart` | **E2E vérifié** | — |
| Recommandation de formation | ✅ | ✅ | ✅ | n/a | `test_training` | **E2E vérifié** | — |
| 7 formats de formation | ✅ | ✅ | ✅ | ◐ (contenu rédigé par `formateur`) | `test_training`, 7 workspaces, `ia-content.spec.ts` | **E2E vérifié** | Nommer la simulation collaborative |
| **Exigences de marché en direct** | ✅ (panneau fiche d'écart + panneau admin) | ✅ | ✅ (`market_requirements`) | ◐ (registres keyless ; Brave/Tavily sans clé) | `test_market.py`, `test_api_ia_marche.py`, `test_registres_reels.py` | **Implémenté** | Clés Brave/Tavily pour la recherche généraliste |
| **Contenu pédagogique rédigé par le modèle** | ✅ (7 espaces) | ✅ | ✅ (`programs.ia`) | ◐ (synthétique seulement : ZDR non prouvée) | `test_formateur.py` (23), `test_ia_reelle.py` (5 réels) | **Implémenté** | ZDR pour les données réelles |
| **Tuteur conversationnel** | ✅ (fil relu depuis le serveur) | ✅ | ✅ (`tutor_turns`) | ◐ (synthétique seulement : ZDR non prouvée) | `test_tuteur.py` (15), `tutor-serveur.spec.ts` | **Implémenté** | ZDR pour les données réelles |
| Validation encadrant | ✅ | ✅ | ✅ | n/a | `test_encadrement` | **E2E vérifié** | — |
| Régénération par agent formateur | ✅ | ✅ | ✅ | ◐ | `curriculum-agent.spec.ts`, T10 | **Intégré** | — |
| Épreuves 5 méthodes | ✅ | ✅ | ✅ | ◐ | `test_evaluation`, `test_drill_serveur` | **E2E vérifié** | — |
| Composition par agent examinateur | ✅ (badge + message) | ✅ | ✅ | ◐ | `evaluation-agent.spec.ts`, T10 | **Intégré** | ZDR pour données réelles |
| Relecture qualitative des réponses libres | ✅ | ✅ | ✅ (`report["relecture"]`) | ◐ (prouvé sur `preuve-t7`) | `test_relecteur.py`, `test_worker_politiques_citations.py`, `preuve_relecture_e2e.py` | **COMPLETED AND VERIFIED (synthétique)** | ZDR pour données réelles |
| Questions d'entretien contextualisées | ✅ | ✅ | ✅ | ◐ | `test_interviewer_questions.py`, `test_entretien_metier.py` | **Implémenté** | ZDR pour données réelles |
| Scoring et rapport | ✅ | ✅ | ✅ | ✖ | `test_evaluation` | **E2E vérifié** | — |
| Certificat + numéro | ✅ | ✅ | ✅ | ◐ (dossier) | `test_evaluation` | **Implémenté** | Expiration automatique |
| Remédiation | ✅ | ✅ | ✅ | n/a | `test_evaluation` | **E2E vérifié** | — |
| Veille + propositions | ✅ | ✅ | ✅ | ◐ (keyless réel ; clés absentes) | `test_api_veille`, `preuve_veille_e2e.py`, `test_signaux_veille.py` | **Implémenté** | Clés Brave/Tavily |
| Signaux de veille (`tech_signals`) | ✅ | ✅ | ✅ | n/a | `test_signaux_veille.py`, `preuve_veille_e2e.py`, `tech-watch.spec.ts` | **COMPLETED AND VERIFIED** | — |
| Analyse quotidienne agrégée | ◐ (bouton RH) | ✅ | ✅ | ◐ | `test_analyst`, T10 | **Intégré** | — |
| Notifications in-app | ✅ | ✅ | ✅ | n/a | `test_pilotage` | **E2E vérifié** | E-mail/push (hors périmètre) |
| KPI + exports CSV | ✅ | ✅ | ✅ | n/a | `test_pilotage` | **COMPLETED AND VERIFIED** | PDF d'export (non promis) |
| Audit | ✅ (ADMIN) | ✅ | ✅ | n/a | `test_pilotage` | **E2E vérifié** | — |
| Administration comptes/sources | ✅ | ✅ | ✅ | n/a | `test_admin_sources` | **E2E vérifié** | — |
| Tableau de bord agents | ✅ (réel) | ✅ | ✅ (`agent_jobs`/`agent_runs`) | n/a | `test_agents_status.py`, `agents.spec.ts` | **COMPLETED AND VERIFIED** | — |
| Intégrations GitHub/Jira/M365 | ✖ | ✖ | ✖ | n/a | — | **NI** | Décision produit |
| Collector autonome ActivityWatch | n/a | n/a | n/a | n/a | Prototype | **NI (prototype séparé)** | Décider de le reprendre ou l'abandonner |

### 10.1 Lecture de la matrice

| Question de maturité | Réponse |
|---|---|
| **Implémenté ?** | Oui pour l'essentiel du parcours (30 fonctionnalités sur 33 sans mention NI) |
| **Intégré ?** | Oui : frontend ↔ API ↔ base, sur données synthétiques |
| **Testé ?** | Oui : **998 tests (984 verts, 14 ignor?s, 0 ?chec)** backend, **425 tests frontend (67 fichiers)**, e2e CDP, scripts E2E rejouables (`preuve_veille_e2e.py`, `preuve_relecture_e2e.py`) |
| **Vérifié de bout en bout ?** | Oui, **sur données synthétiques** (T10 + `test_parcours_complet`), et **avec de vrais appels Groq** sur l'organisation synthétique `preuve-t7` (veille sourcée, tuteur, relecture qualitative, agents 2026-12-14/18) |
| **Bloqué pour données RH réelles ?** | Oui : ZDR non prouvée → `LLM_ALLOW_REAL_DATA=false` |
| **Prêt pour démonstration synthétique ?** | **Oui**, avec la réserve du build (`build:deploiement`) |
| **Prêt pour pilote contrôlé ?** | **Oui sur données synthétiques** (prouvé sur `preuve-t7`) ; **non pour des données réelles** tant que ZDR/DPA ne sont pas prouvés, le service PostgreSQL enregistré et le quota Groq adapté au volume |
| **Prêt commercialement ?** | **Non** : pilote non réalisé, pas de DPA fournisseur, pas de supervision, pas de PDF/export signés, pas d'intégrations SI |

---

## 11. SYNTHÈSE DES PROBLÈMES ET DU RESTE À FAIRE

### 11.1 Ce qui est solide (VF)

1. Séparation stricte entre **contenu généré** et **barème serveur** : l'agent ne peut pas modifier une note.
2. **Trois verrous** sur le transfert de données (consentement, drapeau serveur, refus dans le fournisseur).
3. **Repli déterministe systématique et étiqueté** : rien n'est présenté comme une inférence quand ce n'est pas le cas.
4. **Preuves à quatre niveaux** : une activité n'est jamais une maîtrise.
5. Journal d'audit, quotas, rate-limit, MFA, `production_guard` : le socle d'exploitation existe.
6. Couverture de tests élevée et recette T10 chiffrée.

### 11.2 Ce qui manque pour un pilote réel

| Manque | Nature | Bloquant ? |
|---|---|---|
| ZDR Groq prouvée + `LLM_ALLOW_REAL_DATA=true` | Contractuel/fournisseur | **Oui** |
| Clés Brave/Tavily | Configuration | Non (veille partielle) |
| Message IA indisponible affiché | Frontend | Non (transparence) |
| Service PostgreSQL enregistré | Exploitation | **Oui** pour une install « produit » |
| Worker supervisé | Exploitation | **Oui** en pratique |
| Réversibilité octet-pour-octet | Impossible chez le fournisseur | Non, si le contrat l'assume |

### 11.3 Ce qui manque pour le commercial

- DPA signé et preuve ZDR ; registre des traitements à jour (le document existe).
- Supervision/alerting exploitables, sauvegardes testées en restauration réelle.
- Documents de sortie à valeur probante (PDF signé, page de vérification).
- Un pilote client réel, même restreint, avec mesures avant/après.
- Décision sur les intégrations SI, seule promesse actuellement non couverte.

---

## 12. ANNEXE — INVENTAIRE VÉRIFIÉ

| Élément | Nombre | Commande / source |
|---|---|---|
| Tables | **37 applicatives** (+ `alembic_version`, soit 38 en base) | `grep __tablename__` ; `\dt` |
| Migrations Alembic | **22** (tête `b2c3d4e5f607`) | `migrations/versions/*.py` ; `alembic current` |
| Modules de modèles | 11 (+ `__init__.py` = 12 fichiers) | `app/models/*.py` |
| Modules de schémas | 11 | `app/schemas/*.py` |
| Routeurs | 9 | `app/api/v1/*.py` |
| Opérations HTTP | **109** (95 chemins) (+ `/health`) | `app.openapi()` |
| Modules de service | **37** (+5 modules LLM) | `app/services/` |
| Modules d'agents | **14** (12 agents + `base` + `applicateurs`) | `app/agents/*.py` |
| Fichiers de prompt | **14** (12 actifs + `lecture_document_v1/v2` archivés) | `app/services/prompts/` |
| Tests backend | **998 tests (984 verts, 14 ignor?s, 0 ?chec)** | `pytest` (2026-12-18) |
| Tests frontend | **67 fichiers / 425 tests** | `npm run test:ci` (2026-12-18) |
| Aires frontend | 12 | `src/app/features/` |
| Composants frontend (`@Component`, hors tests) | **57** | recherche `@Component(` |
| Contenus statiques | `mock-data.ts` 44 827 o, `knowledge.ts` 68 098 o, `knowledge.json` 83 463 o | tailles |

**Éléments explicitement NON VERIFIED dans ce document**

| Élément | Inspection suivante nécessaire |
|---|---|
| Enregistrement effectif du service PostgreSQL Windows | Exécuter `install-db-service.ps1` en PowerShell élevé et vérifier `Get-Service WorkAdaptPostgreSQL` |
| Politique anti-triche des épreuves (temps, changement d'onglet) | Lire `evaluation.py` (gestion `duration_minutes`, `opened_at`) et les workspaces d'épreuve |
| Signature/notarisation du binaire collecteur | `scripts/build_windows.ps1` + vérification Authenticode |
| Comportement multi-organisations à l'échelle | `tests/test_isolation_tenant.py` + test de charge |
| Contenu exact de la politique de conservation appliquée | `POLITIQUE_DE_CONSERVATION.md` + `services/retention.py` |

---

*Fin du rapport — révision du 2026-12-18 : le socle décrit aux sections 1 à 9 a été complété par la livraison « référentiel multi-domaines + veille sourcée + relecture qualitative » (12 agents, 37 tables applicatives / 38 en base, 22 migrations, 109 opérations HTTP, 998 tests (984 verts, 14 ignor?s, 0 ?chec) backend, 425 tests frontend). Plan d'action : `WORKADAPT_FINAL_ACTION_PLAN.md`.*

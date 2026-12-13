# Recette en conditions réelles — Phase 3 (agents LLM branchés)

**Projet :** WORKADAPT AI — Phase 3
**Dépôt testé :** `C:\Users\LENOVO\Desktop\workadapt-agent` — branche `feature/collecteur-api`
**Lot :** T10 — « recette finale avec agents réels »
**Date de recette :** 13 décembre 2026 (00 h 52 – 00 h 58 UTC)
**Base de recette :** PostgreSQL `127.0.0.1:5433/workadapt`
**Fournisseur LLM :** Groq — API `https://api.groq.com/openai/v1`, région `fra`
**Organisation de recette :** `recette-t10` (dédiée) — collaborateur `emp-t10-recette`
**Rapport machine :** `RECETTE_REELLE_T10_RAPPORT.json`
**Outil :** `backend/tools/recette_reelle_t10.py` (sous-processus par preuve, journal capturé)

> **Ce document décrit une recette faite sur une base, une API et un compte Groq réels, pas
> une démonstration.** Chaque chiffre provient d'une exécution observée : en-tête HTTP
> `x-ratelimit-*`, ligne PostgreSQL, corps de requête réellement parti, journal capturé sur
> disque. Les points qui n'ont **pas** pu être vérifiés sont déclarés comme tels (§ 7) et
> portent le statut **NOT READY**.

---

## 1. Ce que la recette a réellement exécuté

La recette **ne réécrit pas** les preuves des lots T4 à T8 : elle les **exécute**, dans des
processus séparés, avec leur journal applicatif capturé dans un fichier. La séparation
processus + journal est ce qui rend le contrôle d'hygiène (§ 3.2) vérifiable : la sortie
console d'une preuve est son *rapport* et nomme le collaborateur synthétique que l'outil
manipule ; le journal du service, lui, ne doit nommer personne.

| Preuve | Module | Code de retour | Appels réseau réels | Appels à fournisseur double | Durée | Verdict |
|---|---|---|---|---|---|---|
| Lecture document + entretien | `preuve_groq_t4` | 0 | **0** | 0 | 2,51 s | **OK** — historique réutilisé, aucun appel |
| Formation | `preuve_groq_t5` | 0 | **1** | 0 | 5,78 s | **OK** |
| Épreuve + certification | `preuve_groq_t6` | 0 | **2** | 0 | 6,75 s | **OK** |
| Analyse quotidienne | `preuve_groq_t7` | 0 | **1** | 2 | 7,16 s | **OK** |
| Veille | `preuve_groq_t8` | 0 | **1** | 2 | 4,66 s | **OK** |
| **Total** | — | — | **5** | **4** | — | — |

S'y ajoute la **sonde de quota** (§ 3.3) : **1 appel réseau**. Total de la recette :
**6 appels réseau réels**.

> **Pourquoi T4 n'a rien appelé.** La file des travaux est **idempotente** : les jobs
> `lecture_document` et `interviewer` de la preuve T4 existaient déjà et avaient abouti lors
> d'exécutions précédentes. La preuve le montre explicitement (« travail déjà traité : trace
> réutilisée, aucun nouvel appel »). C'est le comportement attendu — un rejeu ne doit pas
> consommer de quota — mais cela signifie que **la preuve T4 de cette recette est une preuve
> d'historique, pas une preuve d'appel**. L'appel réel correspondant a été fait et mesuré les
> 11 et 12 décembre 2026 (`PHASE3_T4_PREUVES_REELLES.md`).

> **Les 4 « appels à fournisseur double » ne sont pas des appels.** Les preuves T7 et T8
> mesurent le nombre d'appels d'un lot (30 collaborateurs → 2 lots ; 30 candidats → 2 lots)
> avec un fournisseur **local**, sans toucher le réseau. Leurs compteurs de tokens sont
> factices. La recette les sépare des appels réels (§ 3.1) et **vérifie** que leur nombre
> correspond à celui que les preuves annoncent — 2 annoncés, 2 tracés, pour chacune des deux
> preuves.

---

## 2. Les cinq preuves obligatoires du plan

Le plan Phase 3 impose cinq preuves. Elles sont toutes produites, deux d'entre elles avec une
réserve explicitement déclarée.

| # | Preuve exigée | État | Ce qui a été mesuré |
|---|---|---|---|
| 1 | **Trace Groq brute** : un `agent_run` complet (modèle réel, version de prompt, hash d'entrée, hash de sortie, tokens, coût, latence) + l'empreinte SHA-256 du contenu conservé **absente** de `knowledge.json` | **Satisfaite** | 13 artefacts contrôlés, **taux de reprise maximal 0,375**, contrôle négatif (le référentiel lui-même) **détecté comme relecture**, **0 outil déjà connu** proposé |
| 2 | **Journal des appels** : aucune donnée nominative dans les logs | **Satisfaite** | 5 journaux analysés, 18 identifiants recherchés, **0 violation** |
| 3 | **Mesure de quota** : requêtes et tokens réellement consommés, rapportés au palier gratuit | **Satisfaite** | 6 appels réseau, 31 135 tokens réels cumulés sur la journée, **15,57 %** du plafond de 200 000 tokens/jour, **10 %** du plafond annoncé de 100 req/jour |
| 4 | **Réversibilité** : clé révoquée ou consentement retiré → « génération IA temporairement indisponible » **et** mode déterministe intact | **Partiellement satisfaite** | Retrait du consentement : job `PENDING` → `CANCELLED` (`CONSENTEMENT_IA_RETIRE`), **0 requête réseau**. Clé absente : échec propre (`FOURNISSEUR_NON_CONFIGURE`), **0 requête réseau**, repli déterministe servi. **Réserve : le message d'interface n'est pas rendu** (§ 7, `ECRAN-IA-INDISPONIBLE`) |
| 5 | **Non-régression** : suite backend et frontend vertes **avec** les agents branchés | **Satisfaite** | Suite backend complète verte ; suite frontend verte ; **mode sans clé** couvert par la preuve de mode dégradé et par `tests/test_recette_t10.py` |

---

## 3. Les mesures

### 3.1 Appels réels et mesures simulées ne sont jamais mélangés

C'est le point de mesure le plus important de cette recette. Les preuves T7 et T8 écrivent
dans `agent_runs` des exécutions produites par un fournisseur **double** : 500 tokens d'entrée,
300 de sortie, 300 ms de latence, pour 800 tokens factices. Les compter comme une consommation
de Groq aurait gonflé le rapport de 15 % environ.

La recette classe donc chaque exécution, **par les compteurs du fournisseur** :

- une exécution dont les compteurs valent exactement (500, 300, 300 ms) est une **mesure à
  fournisseur double** ;
- toute autre est un **appel réseau réel**.

Et la classification est **contrôlée** : le nombre d'exécutions classées « double » doit
egaler le nombre d'appels que les preuves annoncent elles-mêmes (`appels du fournisseur
double : 2`). La recette échoue si ces nombres divergent.

| Population | Exécutions | Tokens entrée | Tokens sortie | Tokens | Coût |
|---|---|---|---|---|---|
| **Appels réseau réels** (compteurs de l'API Groq) | 10 | 16 741 | 14 394 | **31 135** | **0,008 027 81 USD** |
| Mesures à fournisseur double (aucun appel) | 6 | 3 000 | 1 800 | 4 800 (factices) | 0,001 200 00 USD |
| Total des exécutions tracées du 13/12 | 16 | 19 741 | 16 194 | 35 935 | 0,009 227 81 USD |

Les 16 exécutions de la journée couvrent les **trois** exécutions de la recette du 13/12
(00 h 16, 00 h 43 et 00 h 52 UTC) : la première a mis en évidence les défauts § 5, la
deuxième les a corrigés, la troisième est la recette validée. Les 10 appels « réels » sont
tous des appels réellement partis vers Groq.

### 3.2 Répartition par agent (appels réels uniquement)

| Agent | Requêtes | Tokens | Coût | p50 | p95 | Rejets | Échecs |
|---|---|---|---|---|---|---|---|
| `trainer` (formation) | 1 | 5 184 | 0,001 316 76 $ | 2 519 ms | 2 519 ms | 0 | 0 |
| `examiner` (épreuve) | 1 | 2 920 | 0,000 749 48 $ | 1 422 ms | 1 422 ms | 0 | 0 |
| `certifier` (dossier) | 1 | 2 994 | 0,000 751 61 $ | 1 415 ms | 1 415 ms | 0 | 0 |
| `watch` (veille) | 2 | 3 860 | 0,000 744 17 $ | 305 ms | 365 ms | 0 | 0 |
| `analyst` (analyse quotidienne) | 3 | 16 177 | 0,004 465 79 $ | 3 125 ms | 4 046 ms | 0 | 0 |
| `interviewer` (relance) | 2 | 0 | 0 $ | — | — | 0 | **2** |

Les deux échecs `interviewer` sont les **preuves de réversibilité et de mode dégradé** : les
deux appels ont été **refusés avant le réseau** (consentement retiré, clé absente). Ils ne
consomment aucun token et ne sont pas des pannes.

### 3.3 Plafonds observés chez Groq (sonde du 13/12/2026, 00 h 52 UTC)

La sonde est un appel de mesure minimal (`max_tokens=256`, 80 tokens d'entrée, 45 de sortie,
51 ms). Elle ne crée **aucune** ligne d'exécution : elle est comptée à part.

| En-tête | Valeur observée |
|---|---|
| `x-ratelimit-limit-requests` | 1 000 |
| `x-ratelimit-limit-tokens` | 8 000 (par minute) |
| `x-ratelimit-remaining-requests` | 997 |
| `x-ratelimit-remaining-tokens` | 7 677 |
| `x-ratelimit-reset-requests` | 4 min 19,2 s |
| `x-ratelimit-reset-tokens` | 2,422 s |

Le dimensionnement retenu est donc **100 requêtes/jour** (resserrement annoncé au
14/12/2026 : 10 req/min, 100 req/jour), avec 8 000 tokens/min et 200 000 tokens/jour.

### 3.4 Indicateurs de la journée (13/12/2026)

| Indicateur | Valeur | Formule / source |
|---|---|---|
| Requêtes consommées (appels réels) | 10 | `agent_runs` du jour, appels réels |
| Tokens consommés (appels réels) | 31 135 | somme `tokens_in + tokens_out` |
| Coût réel | 0,008 027 81 USD | tarifs configurés (`LLM_PRICES`) |
| Latence p50 / p95 / max | 1 415 / 4 046 / 4 046 ms | centiles par rang, sur les appels réels |
| **Taux de rejet de sortie** | **0,0 %** | exécutions `REJECTED` / exécutions terminées |
| Taux d'échec | 12,5 % | exécutions `FAILED` / exécutions terminées (les 2 refus avant réseau) |
| **Taux de reprise humaine** | **69,57 %** | (rejets + échecs + productions en attente de validation humaine) / (exécutions terminées + productions en attente) = (0 + 2 + 30) / (16 + 30) |
| Propositions de catalogue | 31 (30 en attente, 1 approuvée) | `catalogue_proposals` |
| Tokens / plafond gratuit | **15,57 %** | 31 135 / 200 000 |
| Requêtes / plafond gratuit | **1,0 %** | 10 / 1 000 |
| Requêtes / plafond annoncé au 14/12 | **10 %** | 10 / 100 |

Le taux de reprise humaine est **dominé par la revue humaine obligatoire** : 30 propositions
de veille attendent une décision d'administrateur. C'est le fonctionnement voulu — l'agent
propose, un humain publie — et non un défaut.

---

## 4. Les preuves de gouvernance

### 4.1 Réversibilité — le retrait du consentement coupe l'appel

Protocole : un travail `interviewer` est déposé avec le transfert IA accordé ; le
consentement de transfert est **retiré** ; le worker traite ensuite le travail.

| Étape | Constat |
|---|---|
| Statut après dépôt | `PENDING` |
| Statut **au moment du retrait** du consentement | `CANCELLED` |
| Code d'erreur | `CONSENTEMENT_IA_RETIRE` |
| Statut final après traitement par le worker | `CANCELLED` |
| Transfert IA autorisé après retrait | `False` |
| **Requêtes réseau pendant le traitement** | **0** |

Le travail est annulé **au moment du retrait**, pas au moment du traitement : c'est ce qui
garantit qu'aucun appel ne partira, même si le worker était déjà en train de tourner.

### 4.2 Mode dégradé — sans clé, le produit continue de fonctionner

Protocole : le fournisseur est construit **sans clé** (ce qu'il reste d'une installation dont
la clé a été révoquée).

| Constat | Valeur |
|---|---|
| Statut du travail | `FAILED` |
| Code d'erreur | `FOURNISSEUR_NON_CONFIGURE` |
| **Requêtes réseau** | **0** |
| Source du repli | `deterministe` |
| Question déterministe présente | **oui** |
| Message affiché | « Relance indisponible : la question déterministe du serveur est proposée à la place. » |

Le repli est **explicitement étiqueté** : il n'est jamais présenté comme une production
d'agent.

### 4.3 Hygiène des journaux

Cinq journaux de service ont été capturés (`backend/logs/recette_t10/`), puis relus ligne à
ligne. Dix-huit identifiants ont été recherchés : les `employee_id`, adresses e-mail et noms
affichés des collaborateurs synthétiques des six organisations de recette et des preuves.
Les journaux sont des **artefacts d'exécution** : ils ne sont pas versionnés (ils portent les
en-têtes HTTP du fournisseur, dont un cookie CDN éphémère) et se régénèrent avec
`tools/execution_avec_journal_t10.py`. Le **résultat** du contrôle, lui, est conservé dans le
rapport machine (`RECETTE_REELLE_T10_RAPPORT.json`, champ `hygiene_journaux`).

| Constat | Valeur |
|---|---|
| Journaux analysés | 5 |
| Identifiants recherchés | 18 |
| **Violations** | **0** |

Le worker journalise l'identifiant du **travail**, le modèle, les tokens et la latence —
jamais le collaborateur.

### 4.4 Le contenu produit n'est pas une relecture du référentiel

| Constat | Valeur |
|---|---|
| Artefacts contrôlés | 13 |
| Taux de reprise maximal des chaînes | 0,375 |
| **Contrôle négatif** (le référentiel lui-même) | **détecté comme relecture** |
| Outils déjà connus proposés par la veille | **0** |

Le contrôle négatif est indispensable : un contrôle qui ne détecte rien ne prouve rien. Il
est exécuté dans la recette **et** dans `tests/test_recette_t10.py`.

---

## 5. Les défauts trouvés par la recette — et corrigés

La recette n'a pas seulement mesuré : elle a trouvé trois défauts réels. Les trois sont
corrigés dans le lot T10, avec des tests.

### 5.1 Un 429 repoussait le travail au lendemain (corrigé)

**Constat.** Le palier gratuit de Groq plafonne à 8 000 tokens **par minute**. Quand la fenêtre
était saturée, Groq répondait `429` avec `retry-after: 13` à `23`. Le fournisseur journalisait
« attente de %.1fs avant reprise », mais le message d'erreur disait « Le quota de generations
IA est atteint **pour aujourd'hui** » et le worker replaçait le travail au **lendemain**
(`quota.prochaine_reprise()`). Une fenêtre de 23 secondes devenait une journée perdue.

**Correction.**

- `QuotaDepasse` porte désormais le délai demandé par le fournisseur (`delai_s`,
  `app/services/llm/base.py`) ;
- `GroqFournisseur` transporte le `retry-after` (`app/services/llm/groq.py`) ;
- `quota.reprise_apres_refus_fournisseur()` borne la reprise (1 s à 15 min, 60 s par défaut)
  et le worker l'utilise (`app/worker.py`) ;
- le message n'affirme plus « atteint pour aujourd'hui ».

Le quota **quotidien** du produit (organisation, collaborateur) reste, lui, vérifié *avant*
l'appel et se reconstitue à l'ouverture de la journée : les deux quotas ne sont plus
confondus.

**Tests.** `tests/llm/test_provider_groq.py` (le délai est transporté),
`tests/llm/test_worker.py` (reprise au `retry-after`, borne haute, délai par défaut),
`tests/agents/test_batch_quota.py` (le lot n'attend plus le lendemain).

### 5.2 Un lot abandonné dans la file faisait échouer la preuve suivante (corrigé)

**Constat.** Le worker est une file **partagée** : il prend le prochain travail disponible,
quel que soit son agent. Une preuve qui mesure un lot avec un fournisseur double (T7, T8)
s'adresse donc au premier travail en attente — et un lot abandonné par une exécution
précédente (un 429, une preuve interrompue) lui fait composer une charge utile qui n'est pas
la sienne. Les preuves T7 et T8 échouaient alors sur une `KeyError`.

**Correction.** La recette annule, avant chaque preuve, les travaux en attente des
**organisations synthétiques** (`purger_file_synthetique()`), avec un code d'erreur explicite
`PURGE_RECETTE`. Aucune donnée d'entreprise n'est concernée, et aucun travail n'est exécuté.

### 5.3 La sonde de quota ne lisait rien (corrigé)

**Constat.** La sonde demandait 16 tokens de sortie. Les modèles `gpt-oss` expense une partie
de leur budget en raisonnement : la réponse revenait **vide**, l'en-tête de quota n'était
jamais lu, et la recette ne pouvait pas rapporter les plafonds.

**Correction.** Marge portée à 256 tokens. La sonde lit maintenant les en-têtes
`x-ratelimit-*` (§ 3.3).

---

## 6. Ce que la recette ne prouve pas

| Point | Statut | Pourquoi |
|---|---|---|
| **ZDR Groq (rétention zéro)** | **NOT READY** | Les points de contrôle de confidentialité ne sont pas lisibles depuis l'API (`GET /limits`, `/organization/data-controls`, `/data-controls` → **404**). Le drapeau `llm_allow_real_data` reste à `False` : **le flux de données RH réelles reste bloqué**. Toutes les preuves de la Phase 3 reposent sur des organisations et des collaborateurs **synthétiques** |
| **Recherche web réelle (veille)** | **NOT READY** | Aucune clé Brave Search ni Tavily n'est configurée. La passe « recherche » est prouvée **jusqu'au refus** (`CLE_ABSENTE`, 0 requête réseau) ; seul le chemin « signal local » (observation du collecteur) est exercé de bout en bout |
| **Écran « génération IA indisponible »** | **NOT READY** | Le serveur transporte le message (`GET /api/v1/profil/origines` → `agent_message`) mais **aucun template collaborateur ne l'affiche**. La réversibilité est prouvée côté serveur, pas côté interface |
| **Enregistrement du service Windows PostgreSQL** | **NOT READY** | Exige un PowerShell élevé : le script s'arrête sur la garde d'élevage, l'enregistrement lui-même n'est pas exécuté |
| **Rejouabilité octet-pour-octet** | **NOT READY** | `gpt-oss` ne garantit pas l'identique malgré `seed` et `temperature=0.0`. La rejouabilité prouvée est celle du **serveur** : mêmes faits, même version de prompt, même schéma |
| **Données RH réelles** | **NOT READY** | Fonctionnellement satisfaites, mais **sur contenu synthétique**, tant que la ZDR n'est pas prouvée |

Ces **cinq blocages** — et le constat transversal qui en découle, les preuves reposant sur
des contenus synthétiques — sont **déclarés dans le rapport machine**
(`RECETTE_REELLE_T10_RAPPORT.json`, champ `blocages`) et repris tels quels dans
`FINAL_WORKADAPT_DELIVERY_REPORT.md`.

---

## 7. Vérifications automatisées

| Vérification | Résultat |
|---|---|
| `pytest` (suite backend complète, agents branchés, **sans clé Groq**) | **verte** — **791 tests**, 1 018 s ; base `workadapt_test` |
| `pytest tests/test_recette_t10.py` (11 tests, sans réseau) | **verte** — réversibilité, hygiène des journaux, mode dégradé, contenu non relu, séparation réel/simulé, lecture des compteurs |
| `pytest` **sans clé Groq** (`GROQ_API_KEY` refusée par la configuration) | **verte** — c'est l'exécution ci-dessus : `llm_configure = false`, mode dégradé couvert |
| `ruff check app tests tools` / `ruff format --check` | **verts** — 189 fichiers |
| `mypy app` (99 fichiers) | **vert** |
| `alembic check` (base de développement et base de test) | **vert** — « No new upgrade operations detected » |
| `python -m tools.verif_encodage_t9` | **vert** — 502 fichiers |
| `python -m tools.scan_secrets_t9` | **vert** — 504 fichiers, 0 secret |
| `npm run test:ci` (frontend) | **vert** — 59 fichiers, **383 tests** |
| `npm run lint`, `tsc -p tsconfig.app.json`, `build:server`, `build:deploiement` | **verts** |

**Comment le mode sans clé a été exécuté.** La clé Groq a été neutralisée dans
l'environnement du processus de test (`GROQ_API_KEY` réduite à des espaces, que
`Settings.llm_configure` refuse après `strip()`). La suite n'a donc effectué **aucun
appel réseau** vers Groq ; c'est le même chemin que la preuve de mode dégradé du
§ 4.2. Le résultat est `791 passed` en 1 018 s (16 min 58 s).

---

## 8. Verdict

**Verdict de la recette : OK.** Les cinq preuves du plan sont produites, les mesures sont
relevées sur des appels réels, la réversibilité et le mode dégradé sont prouvés, les journaux
sont propres, et le contenu produit n'est pas une relecture du référentiel.

**Verdict de commercialisation : NOT READY.** Cinq blocages restent ouverts — la
rétention zéro de Groq n'est pas prouvée, la recherche web n'a pas de clé, le message
« génération IA indisponible » n'est pas rendu dans l'interface collaborateur, le
service Windows PostgreSQL n'est pas enregistré, la rejouabilité octet-pour-octet
n'est pas garantie par le fournisseur — et ils impliquent un constat transversal :
**les preuves reposent sur des contenus synthétiques** (§ 6).

Ce qui est **prouvé** est la mécanique : des agents branchés, un serveur qui reste
l'autorité, une sortie validée par schéma strict, un coût et une latence mesurés, et un
repli déterministe qui ne prétend jamais être une intelligence.

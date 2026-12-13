# WORKADAPT AI — Rapport final de livraison

**Projet :** WORKADAPT AI (MVP commercialisable)
**Branche livrée :** `feature/collecteur-api`
**Date du rapport :** 13 décembre 2026
**Périmètre :** Phase 3 — agents LLM réels, lots T0 à T10
**Recette de référence :** `REAL_LIFE_TESTING_RESULTS_PHASE3.md` (13/12/2026, 00 h 52 – 00 h 58 UTC)
**Rapport machine :** `RECETTE_REELLE_T10_RAPPORT.json`

> **Verdict de commercialisation : NOT READY.**
>
> La mécanique est livrée et prouvée sur des appels réels : agents branchés, sorties
> validées par schéma strict, quotas mesurés, réversibilité et repli déterministe
> opérationnels. **Cinq blocages restent ouverts**, et ils impliquent un constat
> transversal : **les preuves reposent sur des organisations et des collaborateurs
> synthétiques**, parce que la rétention zéro (ZDR) de Groq n'a pas pu être vérifiée
> depuis l'API. Aucun critère n'est masqué (§ 8).

---

## 1. Ce qui est livré

Une plateforme **mono-entreprise** (un déploiement par entreprise, schéma préparé pour
le multi-tenant), avec :

- un **collecteur** de poste (fenêtres, outils, inactivité) et son ingestion dédupliquée ;
- un **profil de compétences** où une déclaration reste une déclaration ;
- des **écarts** calculés par PostgreSQL, avec leurs faits observés ;
- un **parcours** formation → preuve → épreuve → certificat, le serveur restant
  l'autorité à chaque étape ;
- des **agents LLM** branchés sur Groq pour la lecture de document, la relance
  d'entretien, le curriculum, la composition d'épreuve, le dossier de certification,
  l'inférence d'écart et la veille ;
- une **interface française**, qui dit ce qui est généré et ce qui est déterministe ;
  l'affichage de « génération IA temporairement indisponible » reste à faire
  (NOT READY, § 8).

---

## 2. État par lot

| Lot | Commit | Objet | État | Preuve |
|---|---|---|---|---|
| **T0** | `fb46c05` | Le barème des drills reste sur le serveur ; correction côté serveur | **Livré** | Tests de non-exposition du barème |
| **T1** | `b9e8745` | Une déclaration n'est pas une évaluation ; priorité recalculée | **Livré** | Tests `DECLARED` / `ASSESSED` / priorité |
| **T2** | `c3d9d95` | Socle Groq : client, schémas stricts, quotas, file de travail | **Livré** | `tests/llm/`, 76 tests verts |
| **T3** | `2a666ed` | Cloisonnement structurel par organisation | **Livré** | Tests d'isolation tenant |
| **T4** | `74bfc62` | Lecture de document et relance d'entretien par agent | **Livré** | `PHASE3_T4_PREUVES_REELLES.md` |
| **T5** | `94b69d0` | Curriculum composé par l'agent, vérifié par le serveur | **Livré** | `PHASE3_T5_PREUVES_REELLES.md` |
| **T6** | `40a2b7c` | Épreuve composée par l'agent, barème conservé au serveur | **Livré** | `PHASE3_T6_PREUVES_REELLES.md` |
| **T7** | `ba79855` | Inférence d'écart rédigée par l'analyste | **Livré** | `PHASE3_T7_PREUVES_REELLES.md` |
| **T8** | `5c44db5` | Veille : l'agent propose, un humain publie | **Livré** | `PHASE3_T8_PREUVES_REELLES.md` |
| **T9** | `88e7cac` → `8fa5cf6` | Sécurité, conformité, infrastructure, CI (9.1 → 9.8) | **Livré** | `mypy`, `ruff`, CI, tests de restauration |
| **T10** | *(ce lot)* | Recette finale, correctifs, livrables | **Livré** | Ce rapport, `REAL_LIFE_TESTING_RESULTS_PHASE3.md` |

Détail T9 : cookie de session httpOnly et garde de démarrage (`dcb3e58`), encodage
vérifié (`75be808`), débit en base et quota par collaborateur (`ded0cf8`), MFA TOTP
pour les rôles qui décident (`886ff76`), origine des résultats et conservation
(`0c2f0dd`), installation/mise à jour/sauvegarde/restauration (`a559df3`), chaîne CI
de bout en bout (`8fa5cf6`).

---

## 3. Architecture des agents

| Élément | Choix livré | Où |
|---|---|---|
| Fournisseur | **Groq**, unique fournisseur du V1 ; API compatible OpenAI | `app/services/llm/groq.py` |
| Modèles | `openai/gpt-oss-120b` (principal), `openai/gpt-oss-20b` (quotidien), `qwen/qwen3.8-27b` (repli) | `LLM_MODELS` |
| Sortie | Schéma JSON **strict** par agent, champs inconnus refusés | `app/services/agent_registry.py` |
| Prompts | Fichiers `.md` versionnés, empreinte SHA-256 conservée | `app/services/prompts/` |
| Exécution | **Worker dédié**, un seul appel à la fois ; le service HTTP n'appelle jamais Groq | `app/worker.py` |
| Traçabilité | Modèle, version de prompt, empreinte d'entrée/sortie, tokens, coût, latence, statut — jamais de donnée nominative | `agent_runs` |
| Consentement | `ai_transfer` distinct et révocable ; retrait → job `CANCELLED` | `app/models/profile.py`, `app/worker.py` |
| Données réelles | Bloquées tant que `LLM_ALLOW_REAL_DATA=false` ; seul le contenu synthétique passe | `app/services/llm/base.py` |
| Repli | Déterministe, étiqueté `deterministe`, jamais présenté comme une production d'agent | `app/services/origines.py` |
| Quotas | Journalier organisation, journalier collaborateur, tokens/minute, coût, coupe-circuit | `app/services/llm/quota.py` |

**Règle tenue :** un agent **produit un contenu** ; le serveur conserve, valide,
corrige, atteste et publie. Aucune sortie d'agent ne fixe un score, un seuil, un
niveau ou une décision.

---

## 4. Mesures de la recette finale

Recette exécutée sur la base `workadapt`, API réelle, compte Groq réel, organisation
synthétique dédiée `recette-t10` / `emp-t10-recette`.

### 4.1 Appels réels et mesures simulées

| Population | Exécutions | Tokens entrée | Tokens sortie | Tokens | Coût |
|---|---|---|---|---|---|
| **Appels réseau réels** | 10 | 16 741 | 14 394 | **31 135** | **0,008 027 81 USD** |
| Mesures à fournisseur double (aucun réseau) | 6 | 3 000 | 1 800 | 4 800 (factices) | 0,001 200 00 USD |

**6 appels réseau réels** au total : 5 appels de preuve + 1 sonde de quota. Les 4
« appels à fournisseur double » de T7/T8 ne touchent pas le réseau ; leur nombre est
vérifié contre celui annoncé par chaque preuve (2 et 2).

### 4.2 Indicateurs

| Indicateur | Valeur |
|---|---|
| Tokens réels consommés | 31 135 |
| Coût réel | 0,008 027 81 USD |
| Latence p50 / p95 / max | 1 415 / 4 046 / 4 046 ms |
| Taux de rejet de sortie | 0,0 % |
| Taux d'échec | 12,5 % (2 refus avant réseau : consentement retiré, clé absente) |
| Taux de reprise humaine | 69,57 % (30 productions en attente de revue) |
| Tokens / plafond gratuit (200 000/j) | 15,57 % |
| Requêtes / plafond 1 000/j | 1,0 % |
| Requêtes / plafond annoncé 100/j | 10 % |
| Propositions de catalogue | 31 (30 en attente, 1 approuvée) |

### 4.3 Par agent (appels réels)

| Agent | Requêtes | Tokens | Coût | p50 | Échecs |
|---|---|---|---|---|---|
| `trainer` | 1 | 5 184 | 0,001 316 76 $ | 2 519 ms | 0 |
| `examiner` | 1 | 2 920 | 0,000 749 48 $ | 1 422 ms | 0 |
| `certifier` | 1 | 2 994 | 0,000 751 61 $ | 1 415 ms | 0 |
| `watch` | 2 | 3 860 | 0,000 744 17 $ | 305 ms | 0 |
| `analyst` | 3 | 16 177 | 0,004 465 79 $ | 3 125 ms | 0 |
| `interviewer` | 2 | 0 | 0 $ | — | 2 (refus avant réseau) |

### 4.4 Plafonds observés chez Groq (sonde du 13/12/2026)

`limit-requests = 1 000` · `limit-tokens = 8 000/min` · `remaining-requests = 997` ·
`remaining-tokens = 7 677` · reset requêtes 4 min 19,2 s · reset tokens 2,422 s.

**Dimensionnement retenu : 100 requêtes/jour**, 200 000 tokens/jour, 8 000 tokens/min,
en prévision du resserrement annoncé au **14/12/2026** (10 req/min, 100 req/jour).

---

## 5. Les cinq preuves obligatoires du plan T10

| # | Preuve exigée | Verdict | Ce qui est mesuré |
|---|---|---|---|
| 1 | Trace Groq brute + contenu absent de `knowledge.json` | **Satisfaite** | 13 artefacts, taux de reprise max **0,375**, contrôle négatif détecté, 0 outil connu proposé |
| 2 | Aucune donnée nominative dans les journaux | **Satisfaite** | 5 journaux, 18 identifiants recherchés, **0 violation** |
| 3 | Quota réel rapporté au palier gratuit | **Satisfaite** | 6 appels, 31 135 tokens, 15,57 % du plafond tokens, 10 % du plafond annoncé 100 req/j |
| 4 | Réversibilité + mode déterministe intact | **Partiellement satisfaite** | Job `PENDING` → `CANCELLED` (`CONSENTEMENT_IA_RETIRE`), 0 requête ; clé absente → `FOURNISSEUR_NON_CONFIGURE`, repli déterministe. **Réserve : message d'interface non rendu** |
| 5 | Non-régression avec agents, et sans clé Groq | **Satisfaite** | Suite backend verte (dont le mode sans clé), frontend vert, `tsc`, builds, `ruff`, `mypy`, `alembic check` |

---

## 6. Défauts trouvés par la recette — et corrigés

1. **Un 429 repoussait le travail au lendemain.** Groq répondait `429` avec un
   `retry-after` de 13 à 23 s ; le worker replaçait le job au lendemain. Corrigé :
   `QuotaDepasse.delai_s`, transport du `retry-after`, reprise bornée (1 s à 15 min,
   60 s par défaut). Le quota **quotidien** du produit reste distinct.
2. **Un lot abandonné dans la file faisait échouer la preuve suivante.** Corrigé par
   une purge des travaux `PENDING` des organisations synthétiques avant chaque preuve
   (`PURGE_RECETTE`), sans toucher aux données d'entreprise.
3. **La sonde de quota ne lisait rien.** 16 tokens de sortie étaient entièrement
   consommés par le raisonnement de `gpt-oss`. Corrigé à 256 tokens.
4. **Le scanner de secrets échouait sur un chemin hors dépôt** et signalait ses propres
   valeurs factices. Corrigé : chemin lisible hors dépôt, fixtures assemblées à
   l'exécution, docstring reformulée. Le contrôle reste actif sur tout le dépôt.
5. **La recette a séparé, preuve par preuve, appels réels et mesures à fournisseur
   double** : sans cela, le rapport aurait gonflé la consommation Groq d'environ 15 %.

---

## 7. Vérifications automatisées

| Vérification | Résultat |
|---|---|
| `pytest` — suite backend complète (791 tests) | **verte** — 791 passed en 1 018 s |
| `pytest` — suite backend **sans clé Groq** (`GROQ_API_KEY` refusée par la configuration) | **verte** (même exécution : `llm_configure = false`, mode dégradé compris) |
| `pytest tests/test_recette_t10.py` (11 tests, sans réseau) | **verte** |
| `ruff check app tests tools` / `ruff format --check` | **verts** — 189 fichiers |
| `mypy app` (99 fichiers) | **vert** |
| `alembic check` (base de développement et base de test) | **vert** — aucune opération de montée détectée |
| `python -m tools.verif_encodage_t9` | **vert** — 502 fichiers |
| `python -m tools.scan_secrets_t9` | **vert** — 504 fichiers, 0 secret |
| `npm run test:ci` (frontend) | **vert** — 59 fichiers, 383 tests |
| `npm run lint`, `tsc -p tsconfig.app.json`, `build:server`, `build:deploiement` | **verts** |

Les nombres exacts et les sorties de la dernière exécution sont consignés dans
`REAL_LIFE_TESTING_RESULTS_PHASE3.md` § 7.

---

## 8. Points NOT READY — déclarés, non masqués

| # | Point | Statut | Impact | Condition de levée |
|---|---|---|---|---|
| 1 | **ZDR Groq non vérifiée** | **NOT READY** | `LLM_ALLOW_REAL_DATA=false` : **le flux de données RH réelles est bloqué**. Toutes les preuves portent sur du contenu synthétique | Capture datée de « Data Controls » / contrat ZDR du compte Groq, puis levée explicite du drapeau |
| 2 | **Aucune clé Brave/Tavily** | **NOT READY** | La passe « recherche web » de la veille n'est pas exerçable réellement ; seul le signal local est prouvé de bout en bout | Fournir une clé et rejouer une passe de veille réelle |
| 3 | **Écran « génération IA temporairement indisponible » non rendu** | **NOT READY** | Le serveur transporte `agent_message` ; aucun template collaborateur ne l'affiche. La réversibilité est prouvée côté serveur, pas côté interface | Ajouter l'affichage dans les écrans collaborateur et couvrir d'un test d'interface |
| 4 | **Service Windows PostgreSQL non enregistré** | **NOT READY** | Le script s'arrête sur la garde d'élevage ; l'enregistrement du service n'est pas exécuté | Exécuter `install-db-service.ps1` dans un PowerShell **élevé**, puis vérifier le redémarrage automatique |
| 5 | **Rejouabilité octet-pour-octet non garantie** | **NOT READY** | `gpt-oss` ne garantit pas l'identique malgré `seed` et `temperature=0.0`. La rejouabilité prouvée est celle du serveur (mêmes faits, même prompt, même schéma) | Documenter la limite, ou choisir un modèle qui garantit le déterminisme |
| 6 | **Données RH réelles** | **NOT READY** | Fonctionnellement satisfaites, mais **sur contenu synthétique**, tant que la ZDR n'est pas prouvée | Lever le point 1 |

**Ce que cela signifie pour la commercialisation.** Le produit ne doit pas être vendu
comme « IA sur vos données réelles » tant que le point 1 n'est pas levé. Il peut être
présenté comme un **pilote sur données synthétiques**, avec les limites ci-dessus
écrites noir sur blanc.

---

## 9. Sécurité et conformité

- **Consentement IA distinct** (`ai_transfer`), révocable, nommant le fournisseur et le
  transfert hors Union européenne ; le retrait annule le travail **au moment du
  retrait**.
- **Pseudonymisation et minimisation** avant envoi : le worker ne transmet que les
  extraits nécessaires, jamais l'identité du collaborateur.
- **Aucun secret dans Git** : scanner de secrets en CI, `.env` ignoré, clé uniquement
  dans l'environnement du backend.
- **Journalisation sans donnée nominative** : le worker journalise l'identifiant du
  travail, le modèle, les tokens et la latence.
- **Journaux de recette non versionnés** : ce sont des artefacts locaux (en-têtes
  HTTP du fournisseur) ; le résultat du contrôle d'hygiène — 5 journaux,
  18 identifiants, 0 violation — est conservé dans le rapport machine.
- **Revue humaine obligatoire** : les nouvelles compétences et outils passent par des
  propositions `PENDING` ; la publication automatique est interdite.
- **Catalogue versionné** : une entrée publiée porte sa version et sa source.
- **Isolation par organisation** : `organization_id` sur les tables métier, contexte de
  tenant appliqué par le serveur.
- **MFA TOTP** exigée pour les rôles qui décident (`ADMIN`, `RH` en production).
- **Conservation appliquée** par le worker, décrite dans `POLITIQUE_DE_CONSERVATION.md`
  et `REGISTRE_DES_TRAITEMENTS.md`.

Documents de conformité : `WORKADAPT_AI_DPA.md`, `REGISTRE_DES_TRAITEMENTS.md`,
`POLITIQUE_DE_CONSERVATION.md`.

---

## 10. Mise en service

La procédure complète — installation, configuration, quotas, supervision, incidents,
sauvegarde/restauration, mises à jour — est dans **`WORKADAPT_AI_OPERATIONS_GUIDE.md`**.

Résumé :

1. installer PostgreSQL et créer la base (ou `install-entreprise.ps1 -CreerBase`) ;
2. renseigner `backend/.env` (base, secret JWT généré, `GROQ_API_KEY`, budgets) ;
3. appliquer les migrations (`update-db.ps1 -Verifier`) ;
4. démarrer l'API (`uvicorn app.main:app`) et le **worker** (`python -m app.worker`) ;
5. construire le frontend (`npm run build:deploiement`) et le servir ;
6. vérifier `/health` : base `up`, worker `up`, LLM `configure` selon la clé ;
7. **ne pas** lever `LLM_ALLOW_REAL_DATA` avant la preuve ZDR.

---

## 11. Inventaire des livrables

| Livrable | Fichier |
|---|---|
| Rapport de livraison | `FINAL_WORKADAPT_DELIVERY_REPORT.md` |
| Guide d'exploitation | `WORKADAPT_AI_OPERATIONS_GUIDE.md` |
| Recette Phase 3 | `REAL_LIFE_TESTING_RESULTS_PHASE3.md` |
| Rapport machine de recette | `RECETTE_REELLE_T10_RAPPORT.json` |
| Exigences agents mises à jour | `AI_AGENTS_REQUIREMENTS_FROM_REAL_TESTING.md` |
| Preuves par lot | `PHASE3_T1_PREUVES_REELLES.md` … `PHASE3_T8_PREUVES_REELLES.md` |
| Conformité | `WORKADAPT_AI_DPA.md`, `REGISTRE_DES_TRAITEMENTS.md`, `POLITIQUE_DE_CONSERVATION.md` |
| Journaux de preuve T10 | `backend/logs/recette_t10/` — **locaux, non versionnés** (en-têtes HTTP du fournisseur) ; régénérés par `backend/tools/execution_avec_journal_t10.py` |

---

## 12. Verdict

**Livraison technique : OK.** Les lots T0 à T10 sont livrés, la suite est verte, les
cinq preuves du plan sont produites, et la recette a mesuré des appels réels.

**Commercialisation : NOT READY.** Cinq blocages du § 8 restent ouverts, et ils
impliquent un constat transversal : les preuves reposent sur des contenus synthétiques.
Le plus structurant est la **rétention zéro de Groq** : tant qu'elle n'est pas prouvée,
le produit ne traite pas de données RH réelles.

Ce rapport ne revendique rien au-delà de ce qui a été observé. Chaque chiffre renvoie à
`RECETTE_REELLE_T10_RAPPORT.json` ou à un journal conservé.

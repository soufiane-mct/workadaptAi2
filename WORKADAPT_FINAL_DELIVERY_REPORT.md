# WORKADAPT AI — RAPPORT DE LIVRAISON FINAL

**Date** : 2026-12-18 (révision ; livraison initiale du 2026-12-13 conservée pour l'historique)
**Dépôt** : `C:\Users\LENOVO\Desktop\workadapt-agent`
**Branche** : `feature/collecteur-api` (jamais `main`, jamais de push, aucun changement de branche)
**Base de comparaison** : `main` = `575ee83` (intacte)

Ce rapport décrit **exactement** ce qui a été livré, comment cela a été vérifié,
et ce qui reste ouvert. La révision du 2026-12-18 ajoute les compléments livrés
depuis le 2026-12-13 (référentiel multi-domaines, veille sourcée et signaux,
tuteur conversationnel, relecture qualitative, questions d'entretien
contextualisées, isolation du mode démo, correctif de purge de conservation).
Les documents d'audit `WORKADAPT_COMPLETE_PROJECT_ATLAS.md` et
`WORKADAPT_FINAL_ACTION_PLAN.md` sont eux aussi mis à jour au 2026-12-18.

---

## 1. Verdict en une page

| Niveau | État | Condition |
|---|---|---|
| **DEMO** (vitrine, données simulées) | ✅ **PRÊT** | `npm run build:demo` produit un produit autonome, sans serveur. Un badge permanent « Démonstration » signale que les données affichées ne sont pas celles de l'utilisateur. |
| **DEMO** (API réelle, jeu de démonstration seedé) | ✅ **PRÊT** | Base + API + worker + interface en mode serveur : parcours complet Inscription → Évaluation → Certificat → PDF → Vérification → Révocation, proofs à l'appui. |
| **CONTROLLED PILOT** (pilote encadré, données réelles) | ⚠️ **CONDITIONNEL** | Possible **uniquement** avec : ZDR Groq prouvée et `LLM_ALLOW_REAL_DATA=true`, DPA fournisseur signée, service PostgreSQL enregistré, worker supervisé, données de test explicitement synthétiques. Voir `WORKADAPT_REMAINING_EXTERNAL_BLOCKERS.md`. |
| **COMMERCIAL** | ❌ **NON PRÊT** | Pilote non réalisé, pas de supervision/alerting en exploitation, pas d'expiration de certificat, pas d'intégrations SI, réversibilité fournisseur non garantissable. Voir § 7. |

**Phrase honnête** : le produit est un **MVP fonctionnel et démontrable**. Il n'est pas
un produit commercialisable : ce qui manque n'est pas du code, mais du temps de
pilote, des engagements contractuels et une infrastructure d'exploitation.

---

## 2. Ce qui a été livré dans cette session

Sept chantiers, tous vérifiés par des tests automatiques.

### 2.1 Message d'indisponibilité IA affiché sur l'épreuve

| | |
|---|---|
| Constat initial | Le champ `agentMessage` était **transporté** par `GET /api/v1/evaluations/epreuves/{id}/origine` mais **jamais rendu**. |
| Livré | Un bandeau `eval-notice` s'affiche dans `frontend/src/app/features/evaluation/evaluation-workspace.ts` quand l'agent est en attente, en cours ou indisponible. |
| Ce qui n'est pas affiché | Ni pour `NON_DEMANDE` (aucune sollicitation : rien à signaler), ni pour `PRET` (l'épreuve est composée : le badge d'origine suffit). |
| Preuve | Test frontend `evaluation-workspace.spec.ts` (existant) + compilation stricte du template. |

### 2.2 Supervision **réelle** des agents (remplace les panneaux statiques)

| | |
|---|---|
| Constat initial | La page « Agents IA » affichait des tableaux **statiques** (`AGENTS`, `WORKFLOWS`) y compris en mode serveur : l'administrateur surveillait une fiction. |
| Livré (backend) | `GET /api/v1/admin/agents/etat` (`backend/app/api/v1/admin.py`), service `backend/app/services/agent_status.py`, schémas `backend/app/schemas/agents_status.py`. Accès `ADMIN` et `RH`. |
| Livré (frontend) | `frontend/src/app/features/admin/agents.ts` : en mode serveur, la page affiche les agents **déclarés** (registre), leurs compteurs réels, les jobs récents, la latence, les codes d'erreur. En mode démonstration, les panneaux statiques restent, mais sont **explicitement étiquetés** « Données de démonstration ». |
| Règles appliquées | Aucun faux taux de succès : sans exécution, `success_rate` vaut `null` et l'écran affiche « Jamais exécuté ». Aucune charge utile, aucun nom de collaborateur, aucun e-mail : c'est une vue d'infrastructure. |
| Preuve | `backend/tests/test_agents_status.py` (4 tests) + `frontend/src/app/features/admin/agents.spec.ts` (3 tests). |

### 2.3 Certificat : PDF, vérification, révocation

| Route | Accès | Effet |
|---|---|---|
| `GET /api/v1/evaluations/certificats/{id}/pdf` | titulaire, encadrant ayant le partage, `ADMIN` | Attestation PDF **réellement produite** (PDF 1.4, sans dépendance externe). Mention « RÉVOQUÉ » imprimée si le certificat l'est. |
| `POST /api/v1/evaluations/certificats/verifier` | tout compte validé | Vérification par numéro de série : `VALIDE` / `REVOQUE` / `INCONNU`. Réponse **minimale** : aucun nom de titulaire. Cloisonnement d'entreprise appliqué. |
| `POST /api/v1/evaluations/certificats/{id}/revoquer` | `ADMIN` | Révocation avec motif obligatoire (5–255 caractères), **journalisée** dans l'audit. Seconde révocation refusée en `409` : la date de la première fait foi. |

| | |
|---|---|
| Migration | `backend/migrations/versions/d1e2f3a4b567_revocation_certificat.py` — **additive** : deux colonnes `revoked_at` / `revoked_reason` sur `certificates`. Aucun `DROP`, aucun `ALTER TYPE`. |
| Rétroactivité | `down_revision = c0d1e2f3a456` ; `alembic current` = `d1e2f3a4b567 (head)` ; `alembic check` → « No new upgrade operations detected ». |
| PDF | `backend/app/services/certificate_pdf.py` : écriture PDF 1.4 brute, police Helvetica (base 14), sans dépendance ajoutée. Les accents sont encodés en **WinAnsi (cp1252)**, l'encodage déclaré par `/WinAnsiEncoding`. Contrôle structurel exécuté : en-tête `%PDF-1.4`, table `xref` valide pour les 6 objets, mention « RÉVOQUÉ » présente dans un certificat révoqué. |
| Frontend | Bouton « Télécharger l'attestation PDF » (`certificate-detail.ts`), numéro de série affiché, bandeau « révoqué » ; panneau de vérification par série (`certificates.ts`). |
| Preuve | 5 tests backend dans `backend/tests/test_evaluation.py` (PDF, cloisonnement, valide/révoqué/inconnu, droit de révocation, journalisation) + 5 tests frontend (`certificates.spec.ts`). |

**Non fait, volontairement** : la révocation **n'envoie pas de notification**. La
contrainte `CHECK` du type `notification_type` est en `native_enum=False` ; ajouter une
valeur aurait exigé de modifier la contrainte par une migration plus lourde, pour un
bénéfice faible. La révocation est **auditée** et **visible** dans l'interface : c'est
le niveau de traçabilité réellement atteint.

### 2.4 Export RH : le fichier existe enfin

| | |
|---|---|
| Constat initial | Le bouton « Télécharger » affichait le contenu du serveur mais ne produisait **aucun fichier**. |
| Livré | `frontend/src/app/features/hr/hr-reports.ts` : le contenu réellement renvoyé par `POST /api/v1/rh/exports` est transformé en `Blob` (`text/csv;charset=utf-8`, BOM UTF-8 pour les tableurs) et téléchargé via une ancre. |
| Correction associée | `FORMATS_EXPORT` ne contient plus que `("CSV",)` : le PDF d'export n'a jamais été produit, l'annoncer serait une promesse non tenue. En mode serveur, l'option PDF disparaît du sélecteur et le panneau d'aperçu s'intitule « Contenu produit par le serveur ». |
| Preuve | `frontend/src/app/features/hr/hr-reports.spec.ts` (3 tests, dont la preuve qu'un lien de téléchargement est déclenché). |

### 2.5 Démonstration visible, build de déploiement contrôlé

| | |
|---|---|
| Badge permanent | `frontend/src/app/shared/layout/shell.html` : badge « Démonstration » dans la barre supérieure, visible **même sur mobile** où la barre latérale est repliée. Il disparaît en mode serveur. |
| Contrôle de build | `scripts/check-build.mjs` + `npm run build:deploiement` désormais **refusent** de livrer autre chose qu'un artefact marqué `DEPLOIEMENT`. Chaque fichier d'environnement porte un `buildMarker` (`DEVELOPPEMENT`, `DEMONSTRATION`, `SERVEUR_LOCAL`, `DEPLOIEMENT`) inscrit dans le bundle produit. |
| Preuve | Contrôle exécuté sur le build de déploiement (conforme) **et** sur le build de démonstration (refusé, code de sortie 1). Tests `shell.spec.ts` (badge présent / absent). |

### 2.6 Supervision du worker

| | |
|---|---|
| Constat initial | Le worker était un processus à lancer « à la main » : s'il mourait, la file restait en attente, silencieusement. |
| Livré | `scripts/supervise_worker.py` : relance avec backoff exponentiel borné, arrêt propre sur `Ctrl+C` / `SIGTERM` / durée maximale, journal local `logs/worker-superviseur.log`, **aucun secret dans les journaux**. |
| Preuve | Vérification hors dépôt : relance puis abandon après quota (`code 2`), et arrêt propre en 1,03 s avec terminaison de l'enfant. |

### 2.7 Exactitude des formats annoncés

`FORMATS_EXPORT` réduit à `("CSV",)`, et le sélecteur de format du rapport RH n'affiche
plus « PDF » en mode serveur. Une constante qui annonce un format non produit est une
dette trompeuse : elle est supprimée.

### 2.8 Compléments livrés et vérifiés le 2026-12-18

| Chantier | Ce qui est livré | Preuve |
|---|---|---|
| **Référentiel métier multi-domaines** | 10 domaines couverts : DEV (`commun`) + `DATA_AI`, `ECOMMERCE`, `FINANCE`, `RH`, `AUDIT_QUALITY`, `MARKETING`, `DESIGN`, `CUSTOMER_SERVICE`, `ADMINISTRATION` (`competences_metier.json`). Catalogue outil→compétence 2.1.0 d'origine `REFERENTIEL_LIVRE`. **71 compétences / 137 requêtes** déclarées dans `sources_metier.json`. Aucune ressource, date ou exigence inventée. | Tests catalogue/marché + sources réelles interrogées en direct ; migration additive `a1b2c3d4e5f6` |
| **Veille métier sourcée + signaux** | Collecte réelle sur registres keyless (npm, PyPI, GitHub) et sources déclarées par compétence ; exigences persistées dans `market_requirements` avec URL, date de source et date de consultation. `tech_signals` branchée : projection idempotente, promotion en écart `VERIFIED` sourcé ou rejet `ECARTE` conservé, visible dans l'interface. | `scripts/preuve_veille_e2e.py` **vert en exécution fraîche et en rejeu** sur `preuve-t7` (4 signaux sourcés avec URL, date de source et date de consultation, projection idempotente, promotion `angular` vers l'écart `VERIFIED` 2→4 avec preuve `TECH_WATCH`, signaux rejetés conservés `ECARTE`, aucun doublon) ; `backend/tests/test_signaux_veille.py`, `frontend/.../tech-watch.spec.ts` |
| **Tuteur conversationnel + formateur** | Fil multi-tours persisté (`tutor_turns`) et reprenable après rechargement ; contenu pédagogique réellement généré par `formateur` pour les **7 formats** ; le parcours déterministe reste l'autorité (durées, seuils, critères). | `backend/tests/agents/test_tuteur.py`, `test_formateur.py` ; `scripts/preuve_tuteur_e2e.py` **vert en rejeu le 2026-12-18** sur `preuve-t7` : messages `202`/`EN_ATTENTE` → worker → Groq (`openai/gpt-oss-120b`), tours persistés en base avec `agent_run_id` pour chaque réponse du tuteur, reprise de la conversation vérifiée ; script rendu rejouable |
| **Relecture qualitative (`relecteur`)** | Nouvel agent `relecteur` : verdict qualitatif `SOLIDE`/`PARTIEL`/`INSUFFISANT`, résumé, points forts, points à améliorer, citations **verbatim**. Politique d'ancrage dédiée `ITEM` (`items`/`item`). Schéma strict avec listes non nullables. Le serveur valide la couverture exacte, refuse doublons/inconnus/citations non verbatim, et n'écrit jamais dans score, seuil ou décision. | `scripts/preuve_relecture_e2e.py` **vert en exécution fraîche et en rejeu** : score serveur 100/100, seuil 75, décision `REUSSI` avant relecture ; relecture `origin=AGENT`, modèle `openai/gpt-oss-20b`, 6 items couverts, 12 citations verbatim, `EvaluationRecord` inchangé en base, job `relecteur` `SUCCEEDED` avec `donnees_reelles=False` et charge sans identité. Tests `tests/agents/test_relecteur.py`, `tests/test_worker_politiques_citations.py` (3 tests ITEM) |
| **Questions d'entretien contextualisées** | Agent `interviewer_questions` : question initiale ancrée sur le CV, le domaine, les objectifs et les éléments autorisés ; sources citées verbatim, repli déterministe sinon. | `backend/tests/agents/test_interviewer_questions.py`, `backend/tests/test_entretien_metier.py`, `frontend/.../entretien-question.spec.ts` |
| **Frontend opérationnel / démo isolée** | Mode démo isolé dans `environment.demo.ts` ; builds serveur/déploiement contrôlés par `scripts/check-build.mjs` ; tableau de bord agents réel, message d'indisponibilité IA affiché, écran signaux de veille, relecture et questions d'entretien branchés sur l'API ; aucun compteur factice sur les écrans opérationnels. | `npm run lint` propre, **67 fichiers / 425 tests verts**, `build:demo`, `build`, `check:build` |
| **Correctif worker / conservation** | La purge de conservation valide (`flush`) dans le contexte de chaque entreprise : plus de `TenantNonDefini` au démarrage du worker. | Démarrage worker vérifié : `purge de conservation : 5 entreprise(s) concernee(s), 40 ligne(s) retiree(s)` ; `tests/test_retention.py` vert |

---

## 3. Vérification : ce qui a été exécuté, et son résultat

Toutes les commandes ci-dessous ont été **exécutées** sur la machine, dans cet ordre,
après l'intégralité des modifications.

| # | Commande | Résultat |
|---|---|---|
| 1 | `backend\.venv\Scripts\python.exe -m pytest` (suite complète, 2026-12-18) | **998 tests (984 verts, 14 ignor?s, 0 ?chec)** |
| 2 | `backend\.venv\Scripts\python.exe -m alembic current` | `b2c3d4e5f607 (head)` |
| 3 | `backend\.venv\Scripts\python.exe -m alembic check` | `No new upgrade operations detected.` |
| 4 | `backend\.venv\Scripts\python.exe -m tools.scan_secrets_t9` | 571 fichiers analysés, 11 valeurs publiques reconnues, **0 secret détecté** (code 0) |
| 5 | `frontend: npm run lint` | **All files pass linting.** |
| 6 | `frontend: npm run test:ci` | **67 fichiers, 425 tests, 100 % verts** |
| 7 | `frontend: npm run build` (configuration `production` → `environment.deploiement.ts`) et `npm run build:deploiement` | Build OK **+ contrôle de build conforme** (marqueur `DEPLOIEMENT`) |
| 8 | `frontend: npm run build:demo` puis `check-build.mjs --dist dist/frontend` | **Refusé** — le build de démonstration ne peut pas être livré (code 1) ; build de déploiement reconstruit ensuite (conforme) |
| 9 | `scripts/preuve_veille_e2e.py` | **PREUVE VEILLE E2E : OK** (exécution fraîche + rejeu) |
| 10 | `scripts/preuve_relecture_e2e.py` | **PREUVE RELECTURE E2E : OK** (exécution fraîche + rejeu) |
| 11 | `scripts/preuve_tuteur_e2e.py` | **9. conversation reprenable et complete : OK** — 2 échanges réels persistés le 2026-12-18, chaque réponse du tuteur rattachée à un `agent_run` (script rendu rejouable) |
| 12 | Scan d'encodage (U+FFFD / plages CJK) | 424 fichiers scannés, **0 suspect** |

### 3.1 Compteurs au 2026-12-18

| Indicateur | Valeur vérifiée |
|---|---|
| Tests backend | **998 tests (984 verts, 14 ignor?s, 0 ?chec)** |
| Tests frontend | **67 fichiers / 425 tests verts** |
| Opérations d'API | **109 opérations / 95 chemins** (+ `/health`) |
| Agents déclarés | **12** |
| Révisions Alembic | **22** (tête `b2c3d4e5f607`) |
| Tables | **37 tables applicatives** (+ `alembic_version`, soit 38 en base) |
| Domaines métier couverts | **10** (DEV + 9 domaines) / **71 compétences** déclarées sur sources réelles |
| Scan de secrets | **0 secret** (571 fichiers) |

---

## 4. Classification honnête des fonctionnalités

La classification est celle du dossier d'audit : elle distingue ce qui est **réellement
exécuté** de ce qui est une illusion d'interface.

| Fonctionnalité | Classification | Où c'est décidé / produit |
|---|---|---|
| Correction d'épreuve, score, seuil | **BACKEND_RULES** | `app/services/evaluation.py` — moyenne pondérée /100, exigences éliminatoires déclarées |
| Barème et corrigés | **DATABASE_CONTENT** | `evaluations.document` — jamais envoyé au client |
| Contenu des parcours de formation | **REAL_LLM** (`formateur`, 7 formats) + **BACKEND_RULES** | `training_content.py` : structure/barème serveur ; `formateur` ajoute le contenu personnalisé par unité |
| Composition d'épreuve ouverte | **REAL_LLM** (conditionnel) + repli déterministe étiqueté | agent `examiner`, `POST /evaluations/.../epreuves` |
| Dossier de certification rédigé | **REAL_LLM** (facultatif) + **BACKEND_RULES** | agent `certifier` ; le certificat lui-même est délivré par le serveur |
| Relecture qualitative des réponses libres | **REAL_LLM** (`relecteur`) + **BACKEND_RULES** (autorité et invariants) | `app/agents/relecteur.py`, `evaluation.valider_relecture` / `porter_relecture` ; n'écrit que `report["relecture"]` |
| Questions d'entretien contextualisées | **REAL_LLM** (conditionnel, ancré sur sources) + repli déterministe | agent `interviewer_questions`, `app/services/interview.py` |
| Veille métier sourcée + signaux | **REAL_EXTERNAL_SOURCES** (registres npm/PyPI/GitHub + `sources_metier.json`) + **REAL_LLM** (`veille_metier`) | `app/services/market.py`, `tech_signals.py`, `veille_metier.py` |
| Attestation PDF | **BACKEND_RULES** | `app/services/certificate_pdf.py` — production réelle, sans IA |
| Vérification / révocation | **BACKEND_RULES** | `app/api/v1/evaluation.py` + audit |
| Tableau de bord des agents | **DATABASE_CONTENT** | `GET /admin/agents/etat` — lecture de `agent_jobs` / `agent_runs` |
| Page agents en mode démonstration | **STATIC_CONTENT** | panneaux explicitement étiquetés « Données de démonstration » |
| Export RH CSV | **BACKEND_RULES** + fichier réel | `pilotage.generer_export` (anonymisation des comptes) + `Blob` côté navigateur |
| Export RH PDF | **NOT_IMPLEMENTED** | annoncé nulle part ; `FORMATS_EXPORT = ("CSV",)` |
| Veille technologique | **HYBRID** — keyless réel, Brave/Tavily si clés | `websearch.py` : registres publics sans clé ; `CLE_ABSENTE` pour la recherche généraliste sans clé |
| Tuteur conversationnel | **REAL_LLM** + **DATABASE_CONTENT** (`tutor_turns`) | fil multi-tours persisté et reprenable ; aucune réponse simulée en mode démo |
| Format collaboratif (revue par les pairs) | **STATIC_CONTENT / simulé, explicitement signalé** | pas de second utilisateur réel ; jamais présenté comme un dialogue LLM |
| Badge de démonstration, contrôle de build | **BACKEND_RULES** (build) | `shell.html`, `scripts/check-build.mjs` |

**Règle tenue sans exception pendant cette livraison** : aucun contenu statique n'a été
présenté comme une production de modèle, aucun job simulé n'a été présenté comme un job
réel, aucun « taux de succès » n'a été inventé pour un agent qui n'a jamais tourné.

---

## 5. Les cinq garde-fous de confidentialité, contrôlés

| Verrou | État | Preuve |
|---|---|---|
| Consentement `ai_transfer` | intact | aucune modification du service de consentement ; tests existants verts |
| `LLM_ALLOW_REAL_DATA=false` | **inchangé** | `app/core/config.py:122` ; l'endpoint agents expose `real_data_allowed: false` |
| Refus **fail-closed** dans le fournisseur | intact | `app/services/llm/groq.py` — refus avant tout appel réseau |
| Cloisonnement d'entreprise | intact | filtre global SQL ; le PDF et la vérification en dépendent |
| Journal d'audit | **élargi** | la révocation de certificat y est écrite (qui, quand, pourquoi) |

Aucune charge utile réelle n'a été envoyée à un fournisseur pendant cette session :
`LLM_ALLOW_REAL_DATA` est resté à `false`, `backend/.env` n'a pas été modifié, et
les seuls appels Groq réels ont été émis sur l'organisation **déclarée synthétique**
`preuve-t7` (`LLM_SYNTHETIC_ORGANIZATION_SLUGS=preuve-t7` fixé au lancement), avec
`donnees_reelles=False` inscrit dans la charge et vérifié en base. Aucun nom,
e-mail ou matricule ne figure dans les charges relecteur. Les autres traitements
exécutés sont la suite de tests locale (base `workadapt_test`), les constructions
de bundle et le scan de secrets.

---

## 6. Fichiers touchés

### 6.1 Nouveaux fichiers

| Fichier | Rôle |
|---|---|
| `backend/app/schemas/agents_status.py` | Contrats de l'état réel des agents + résultat de vérification |
| `backend/app/services/agent_status.py` | Agrégation de la file (`agent_jobs` + `agent_runs`) |
| `backend/app/services/certificate_pdf.py` | Producteur PDF 1.4 sans dépendance |
| `backend/migrations/versions/d1e2f3a4b567_revocation_certificat.py` | Migration additive (2 colonnes) |
| `backend/tests/test_agents_status.py` | 4 tests |
| `frontend/src/app/features/admin/agents.spec.ts` | 3 tests |
| `frontend/src/app/features/employee/certificates.spec.ts` | 5 tests |
| `frontend/src/app/features/hr/hr-reports.spec.ts` | 3 tests |
| `scripts/supervise_worker.py` | Superviseur du worker |
| `scripts/check-build.mjs` | Contrôle du build livré |

### 6.1 bis Documents produits

| Fichier | Rôle |
|---|---|
| `WORKADAPT_FINAL_DELIVERY_REPORT.md` | Ce rapport : ce qui est livré, comment c'est vérifié, ce qui reste ouvert |
| `WORKADAPT_STARTUP_GUIDE.md` | Guide exécutable : base, API, worker supervisé, interface, tests, dépannage |
| `WORKADAPT_ENVIRONMENT_CONFIGURATION.md` | Référence exhaustive des variables d'environnement (backend, frontend, collecteur) |
| `WORKADAPT_REMAINING_EXTERNAL_BLOCKERS.md` | Les blocages externes restants (6 au 2026-12-18), leur preuve, leur condition de levée, le backlog interne |
| `WORKADAPT_COMPLETE_PROJECT_ATLAS.md` | Atlas technique de l'application, remis à jour au 2026-12-18 (référentiel multi-domaines, veille, relecture) |
| `WORKADAPT_FINAL_ACTION_PLAN.md` | Plan d'action ordonné, remis à jour au 2026-12-18 (état réel des chantiers et des blocages) |

Les documents d'audit ont été remis à jour le 2026-12-18 pour refléter l'état
final vérifié (12 agents, 37 tables applicatives / 38 en base, 22 migrations,
109 opérations HTTP, 998 tests (984 verts, 14 ignor?s, 0 ?chec) backend, 67 fichiers / 425 tests frontend).

### 6.2 Fichiers modifiés lors de la livraison du 2026-12-13

`backend/app/api/v1/admin.py`, `backend/app/api/v1/evaluation.py`,
`backend/app/models/evaluation.py`, `backend/app/schemas/evaluation.py`,
`backend/app/services/pilotage.py`, `backend/tests/test_evaluation.py`,
`frontend/src/app/core/models.ts`, `frontend/src/app/core/data/data.service.ts`,
`frontend/src/app/core/server/{server.contract,http-server.api,server-data.service,server.mappers}.ts`,
`frontend/src/app/core/server/server-data.service.spec.ts`,
`frontend/src/app/features/admin/agents.ts`,
`frontend/src/app/features/employee/{certificates,certificate-detail}.ts`,
`frontend/src/app/features/evaluation/evaluation-workspace.ts`,
`frontend/src/app/features/hr/hr-reports.ts`,
`frontend/src/app/shared/layout/{shell.html,shell.scss,shell.spec.ts}`,
`frontend/src/environments/*.ts`, `frontend/package.json`.

Plusieurs de ces fichiers ont de nouveau été modifiés le 2026-12-18 ; la liste
ci-dessus conserve la trace de la livraison initiale.

### 6.3 Fichiers ajoutés ou modifiés le 2026-12-18

- Backend : `app/services/agent_registry.py`, `app/worker.py`, `app/services/evaluation.py`,
  `app/services/retention.py`, `app/services/market.py`, `app/services/knowledge.py`,
  `app/services/catalogue.py`, `app/services/interview.py`, `app/services/tech_signals.py`,
  `app/agents/relecteur.py`, `app/agents/interviewer_questions.py`, `app/agents/tuteur.py`,
  `app/agents/veille_metier.py`, `app/api/v1/evaluation.py`, `app/api/v1/profile.py`,
  `app/schemas/{evaluation,profile,signals}.py`, `app/data/{competences_metier,outils,sources_metier}.json`,
  migrations additives `a1b2c3d4e5f6` et `b2c3d4e5f607`, prompts `relecteur_v1.md` et
  `interviewer_questions_v1.md`, tests agents/évaluation/veille/signaux/worker.
- Frontend : `environment.demo.ts`, `angular.json`, `package.json`, `scripts/check-build.mjs`,
  services et contrats serveur (`server-data.service.ts`, `server.contract.ts`, `server.mappers.ts`,
  `http-server.api.ts`, `data.service.ts`, `tech-watch.service.ts`), écrans `evaluation-workspace.ts`,
  `tech-watch.ts`, `interview.ts`, tests associés.
- Scripts de preuve : `prep_veille_e2e.py`, `preuve_veille_e2e.py`, `prep_relecture_e2e.py`,
  `preuve_relecture_e2e.py`, `prep_tuteur_e2e.py`, `preuve_tuteur_e2e.py`.

### 6.4 Non touché, volontairement

`main`, la branche, l'historique distant, `backend/.env` (jamais écrasé), la table
`tech_signals` (conservée puis **étendue** par migration additive `b2c3d4e5f607` :
elle est désormais branchée sur la veille sourcée, aucune ligne supprimée), les
données des collaborateurs, `services/catalogue.py` et
`services/catalogue_proposals.py` (qui ne sont **pas** des doublons).

---

## 7. Ce qui reste ouvert, et qui peut le lever

| # | Blocage | Nature | Qui peut le lever |
|---|---|---|---|
| 1 | ZDR (rétention zéro) Groq non prouvée | **Externe** — contractuel | Fournisseur Groq +DPO |
| 2 | DPA fournisseur non signée | **Externe** — contractuel | Direction + fournisseur |
| 3 | Clés Brave / Tavily absentes | **Externe** — achat | Achat / budget |
| 4 | Service PostgreSQL Windows non enregistré | **Externe** — droits administrateur | Opérateur du poste (PowerShell élevé) |
| 5 | Réversibilité octet-pour-octet impossible chez le fournisseur | **Externe par nature** | À acter au contrat, pas à corriger |
| 6 | Expiration automatique des certificats | Interne | 1 jour de développement |
| 7 | Alimentation et supervision en exploitation (alertes, APM) | Interne | 2–3 jours + infrastructure |
| 8 | ~~`tech_signals` (table morte)~~ — **branchée le 2026-12-18** | Résolu | Projection sourcée, promue en écart ou écartée via `GET /profil/signaux` |
| 9 | Double client HTTP (`HttpServerApi` / `HttpWorkAdaptApi`) | Interne | 1–2 jours |
| 10 | Intégrations SI (GitHub, Jira, M365) | Interne / produit | Décision commerciale |
| 11 | Plafond du palier Groq gratuit (8 000 tokens/min, budget de veille quotidien) | **Externe** — plan fournisseur | Augmentation de quota ; en attendant, les lots sont clos `BUDGET_JOUR_ATTEINT` sans appel modèle |
| 12 | Recherche généraliste non-dev sans clé (`droit-social`, `relation-sociale` notamment) | **Externe** — clés Brave/Tavily | Achat de clés ; le chemin keyless couvre 71 compétences / 137 requêtes, le reste est refusé sans invention |

Le détail opérationnel de chaque point figure dans
**`WORKADAPT_REMAINING_EXTERNAL_BLOCKERS.md`**.

---

## 8. Classification finale de préparation

### 8.1 DEMO — ✅ prêt

- Le build de démonstration fonctionne sans serveur, sans base, sans clé.
- Le badge « Démonstration » est visible en permanence : personne ne peut croire que
  les données affichées sont les siennes.
- Le build de déploiement est **contrôlé** : impossible de livrer le build vitrine par
  la commande documentée.

### 8.2 CONTROLLED PILOT — ⚠️ conditionnel

Accessible dès que les blocages 1, 2 et 4 sont levés, **et** à condition que :

- les données du pilote soient déclarées synthétiques (`LLM_SYNTHETIC_ORGANIZATION_SLUGS`)
  tant que la ZDR n'est pas prouvée ;
- le worker soit supervisé (`scripts/supervise_worker.py`) ;
- la restauration de sauvegarde soit **réessayée** sur une base jetable avant toute
  donnée réelle (`python -m tools.verif_restauration_t9`).

### 8.3 COMMERCIAL — ❌ non prêt

Trois raisons, dans l'ordre d'importance :

1. **Aucun pilote n'a été réalisé.** Les indicateurs produit (adoption, gain de
   compétence, taux de complétion) n'ont jamais été mesurés sur une population réelle.
2. **Aucune exploitation n'a été prouvée** : ni supervision, ni alerte, ni rotation
   automatisée des secrets, ni restauration testée en conditions réelles.
3. **Aucune valeur probante externe** : le certificat PDF n'est pas signé, il n'a pas
   d'expiration, et sa vérification suppose un compte authentifié — c'est un document
   interne, pas un document opposable.

---

## 9. Comment revérifier ce rapport en 20 minutes

```powershell
# Backend
cd C:\Users\LENOVO\Desktop\workadapt-agent\backend
.\.venv\Scripts\python.exe -m pytest -q --tb=line -p no:cacheprovider   # 998 tests (984 verts, 14 ignor?s, 0 ?chec)
.\.venv\Scripts\python.exe -m alembic check                               # aucune dérive
.\.venv\Scripts\python.exe -m tools.scan_secrets_t9                       # 0 secret (571 fichiers)

# Preuves E2E (API + worker actifs, org synthétique preuve-t7)
cd ..
.\backend\.venv\Scripts\python.exe scripts\preuve_veille_e2e.py           # PREUVE VEILLE E2E : OK
.\backend\.venv\Scripts\python.exe scripts\preuve_relecture_e2e.py        # PREUVE RELECTURE E2E : OK
.\backend\.venv\Scripts\python.exe scripts\preuve_tuteur_e2e.py           # conversation reprenable et complete : OK

# Frontend
cd frontend
npm run lint                                                               # 0 erreur
npm run test:ci                                                            # 67 fichiers / 425 tests
npm run build                                                              # production → déploiement, conforme
npm run build:deploiement                                                 # build + contrôle

# Contrôle du build inverse : le build vitrine doit être refusé
npm run build:demo
node ../scripts/check-build.mjs --dist dist/frontend                       # code 1 attendu
npm run build:deploiement                                                 # reconstruit l'artefact livrable
```

---

*Rapport produit à la fin d'une exécution continue, sur la branche
`feature/collecteur-api`. Aucun push, aucune fusion, aucune modification de `main`.*

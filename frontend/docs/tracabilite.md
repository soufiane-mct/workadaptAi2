# Traçabilité des exigences — frontend WorkAdapt AI

Ce document relie chaque exigence du produit de démonstration à son
implémentation, ses tests automatisés et sa preuve de recette.

Les chemins sont relatifs à `frontend/`.

## Sources de vérité

| Couche | Rôle |
| --- | --- |
| `src/app/core/models.ts` | Contrats, unions discriminées et libellés visibles du domaine |
| `src/app/core/data/*.service.ts` | Règles métier, projections limitées au propriétaire et effets de bord |
| `src/app/core/api/*` | Port `WorkAdaptApi`, adaptateurs démo et HTTP, erreurs normalisées |
| `src/app/core/server/*` | Pile serveur : contrat, client HTTP, session, état, mappage vers les types de l'interface |
| `src/environments/*` | Mode d'API et adresse du serveur par environnement |
| `src/app/core/data/demo-state.store.ts` | Persistance locale versionnée |
| `src/app/app.routes.ts` | Matrice d'accès aux espaces |
| `src/app/features/**` | Interfaces, copy française et retours utilisateur |
| `src/app/**/*.spec.ts` | Non-régressions automatisées |
| `e2e/*` | Recettes navigateur versionnées : démonstration (`run.mjs`, `smoke.mjs`) et mode serveur (`run-server.mjs`, `server-smoke.mjs`), sur le socle commun `cdp.mjs` et `harness.mjs` |

La documentation décrit le comportement ; elle ne remplace pas ces sources de
vérité.

## Matrice des exigences

| ID | Exigence | Implémentation principale | Non-régression automatisée | Recette observable |
| --- | --- | --- | --- | --- |
| F-01 | Sept formats de formation distincts | `core/models.ts`, `core/data/training/builders.ts`, `features/training/*-workspace.ts` | `core/data/training/builders.spec.ts` — « génère un parcours complet pour chacun des 7 formats » ; `features/training/workspace-ux.spec.ts` — sept cas de restauration des notes | Les sept noms et les sept espaces de travail sont visibles |
| F-02 | Cinq méthodes d'évaluation distinctes | `core/models.ts`, `core/data/evaluation/builders.ts`, `features/evaluation/*` | `core/data/evaluation.service.spec.ts` — « produit un document propre à chacune des cinq méthodes » | Les cinq cartes de méthode sont proposées |
| F-03 | Méthode choisie après la fin de la formation | `EvaluationService.canEvaluate`, `EvaluationWorkspace` | `evaluation.service.spec.ts` — « refuse d’ouvrir une évaluation tant que la formation n’est pas terminée » | Le sélecteur apparaît après « Parcours terminé » |
| F-04 | Score pondéré normalisé sur 100 | `EvaluationService.submit`, `correct*` | `evaluation.service.spec.ts` — « normalise le score sur 100 » et « pondère le dossier professionnel 85/15 » | Le rapport affiche une note `/100` |
| F-05 | Seuil propre au programme, 75/100 en démonstration | `program.completion.passScore`, `EvaluationService.submit` | `evaluation.service.spec.ts` — cas de seuil et d'exigences | Le seuil du programme est affiché avant l'épreuve |
| F-06 | Exigences éliminatoires déclarées, sans déduction positionnelle | `ChallengeTask.blockingCriteria`, `InterviewQuestion.blocking`, builders d'évaluation | `evaluation.service.spec.ts` — « suit le critère éliminatoire déclaré, quelle que soit sa position » | Les critères éliminatoires sont explicitement signalés |
| F-07 | Une réponse longue hors sujet ne démontre pas la maîtrise | `EvaluationService.coverage`, `blockingFailures` | `evaluation.service.spec.ts` — « refuse une réponse de soutenance longue mais hors sujet » | L'exigence de fond peut invalider une longue réponse hors sujet |
| E-01 | Échec sans certificat et remédiation non bloquante | `CertificationService.finalize`, `TrainingService.createRemediation` | `certification.service.spec.ts` — « n'émet aucun certificat et ouvre une remédiation après un échec » | Remédiation créée, statut en attente de décision |
| E-02 | Relecture et nouvelle méthode autorisées après échec | `EvaluationWorkspace.retry`, `EvaluationService.open` | `certification.service.spec.ts` — « permet de repasser une autre épreuve après un échec » | Le sélecteur revient après le bouton de reprise |
| E-03 | Certificat uniquement après réussite | `CertificationService.finalize`, `issue` | `certification.service.spec.ts` — « délivre le certificat et ferme la remédiation devenue inutile » | Un certificat n'apparaît pas après un échec |
| E-04 | La réussite arrête la boucle | `EvaluationService.open` contrôle `request.certificateId` | `certification.service.spec.ts` — « refuse toute nouvelle évaluation après un certificat délivré » | Toute nouvelle ouverture est refusée |
| E-05 | Messages spécifiques dans l'interface | `EvaluationWorkspace.failureTitle`, `failureSummary` | `features/evaluation/evaluation-workspace.spec.ts` — seuil et exigence bloquante | « Seuil de réussite non atteint » et « Exigence bloquante non satisfaite » |
| E-06 | Brouillons conservés pendant la passation | `EvaluationService.saveDraft`, composants d'épreuve | `features/evaluation/evaluation-draft.spec.ts` — cinq cas de conservation et réhydratation | Les réponses réapparaissent après navigation |
| C-01 | Collecte permanente | `CollectionService.startAutoCollection`, cadence de trois minutes | `core/data/collection.service.spec.ts` et `shared/layout/shell.spec.ts` | La collecte démarre avec le shell et persiste ses événements |
| C-02 | Fins de formation réinjectées | `TrainingService.complete` → `CollectionService.recordTrainingCompletion` | `core/data/collection.service.spec.ts` — « réinjecte la fin de formation » | Un événement « Formation terminée » apparaît et l'écart est recalculé |
| C-03 | Résultats d'évaluation réinjectés | `CertificationService.finalize` → `CollectionService.recordEvaluationResult` | `core/data/collection.service.spec.ts` — « réinjecte le résultat d’évaluation » | Un événement d'évaluation et une mise à jour de l'écart sont visibles |
| D-01 | Ressources personnelles limitées à l'`employeeId` connecté | `DataService.my*`, méthodes de lecture limitées au propriétaire | `core/data/ownership.persistence.spec.ts` — « n'expose ni les données ni les actions d'un autre collaborateur » | Deux comptes restent isolés dans le même navigateur |
| D-02 | Persistance après rechargement | `DemoStateStore`, `AuthService` | `ownership.persistence.spec.ts` — « restaure le compte, son profil et son parcours après un rechargement » | Profil et parcours restaurés |
| D-03 | Réinitialisations ciblées et confirmées | `DataService.resetDemo`, `resetEmployeeWorkspace`, écrans Admin et Profil | `features/reset-controls.spec.ts` — quatre cas d'annulation et de confirmation | Les comptes et la session survivent aux deux resets |
| P-01 | Consentement de collecte effectif | `ProfileService`, `TrainingService`, `CollectionService` | `core/data/consent.policy.spec.ts` — suspension du parcours et absence d'événement | Aucun nouvel événement après retrait |
| P-02 | Partage superviseur effectif et révocable | `DataService.supervisorBlocked`, `supervisorTeam` | `ownership.persistence.spec.ts` et `consent.policy.spec.ts` — masquage puis rétablissement | Le collaborateur disparaît de l'équipe sans consentement |
| R-01 | Approbation réservée au superviseur | `app.routes.ts`, `TrainingService.approve` | `app.routes.spec.ts` — « réserve l'approbation des parcours au gestionnaire » | Administrateur et RH ne peuvent pas approuver |
| R-02 | Vues RH agrégées et non nominatives | `features/hr/*`, agrégats de `DataService` | `app.routes.spec.ts`, smoke browser des quatre rôles | Aucun nom, e-mail ou niveau individuel dans les vues RH |
| R-03 | Journal d'audit et annuaire réservés à l'administrateur | `app.routes.ts`, navigation, page de confidentialité | `app.routes.spec.ts` — « réserve le journal d'audit et l'annuaire à l'administrateur » | RH et autres rôles sont redirigés vers « Accès refusé » |
| R-04 | Équipe superviseur dérivée du flux de travail réel | `DataService.supervisorTeam` | `ownership.persistence.spec.ts` — consentement par collaborateur | Seuls les collaborateurs concernés par un flux de travail et consentis apparaissent |
| T-01 | Temps crédité égal au temps du parcours | `TrainingService.completeUnit`, `WorkspaceBase` | `training.service.spec.ts` — « permet de terminer un parcours PROJECT (le crédit couvre la durée du parcours) » | Le temps crédité vient des minutes du parcours |
| U-01 | Interface française sans statut technique brut | Templates, tables de libellés de `core/models.ts` | Smoke navigateur sur les espaces des quatre rôles | Aucun enum `IN_PROGRESS`, `CORRIGEE`, etc. visible |
| U-02 | Navigation mobile accessible | `shared/layout/shell.ts`, `shell.html` | `shared/layout/shell.spec.ts` — état, inertie, piège de focus et Échap | Tiroir utilisable au clavier à 390 px |
| M-01 | Treize KPI conservés | `core/data/mock-data.ts` | `core/data/product-contracts.spec.ts` — inventaire et unicité des KPI | Treize cartes et indicateurs présents |
| M-02 | Exports RH simulés et étiquetés | `features/hr/hr-reports.ts` | Smoke de recette RH | Aucun fichier réel produit ; action annoncée comme simulée |
| M-03 | Certificat interne honestement libellé | `features/employee/certificate-detail.ts` | Smoke d'impression navigateur | Mention « aucune valeur réglementaire » et impression native |
| M-04 | Backend explicite et unique : `backend/` (API FastAPI), distinct du collecteur de la racine | `backend/app/main.py`, `frontend/src/environments/environment.server.ts`, `frontend/src/app/core/server/*` | `frontend/docs/tracabilite.md` lignes B-07 à B-09, `backend/README.md`, recette d'API et recette navigateur du mode serveur | Aucune pile métier dans le collecteur de la racine ; le mode démonstration reste autonome, la cible `server` branche la seule API du produit |
| A-01 | Page d'inscription dédiée et distincte de l'onboarding | `features/auth/register.*`, `app.routes.ts` | `features/auth/register.spec.ts`, `app.routes.spec.ts` | Le formulaire d'inscription est proposé sur `/inscription` |
| A-02 | Inscription connectée aux quatre rôles | `AuthService.register`, `RegistrationInput.role`, `ROLE_DESCRIPTIONS` | `features/auth/register.spec.ts` — quatre rôles, tous en attente de validation ; `auth.service.spec.ts` — rôle conservé, origine `SELF` | Le rôle demandé est enregistré et attend une validation ; l'espace correspondant s'ouvre après validation |
| A-03 | Aucun mot de passe en mode démonstration | `features/auth/register.html`, `AuthService` | `features/auth/register.spec.ts` — aucun champ mot de passe | La notice de démonstration est affichée |
| A-04 | Rôle local non validé serveur, sans usurpation triviale | `workadapt.account-roles`, `AuthService.restoreGrants`, `AuthService.validateAccount` | `auth.service.spec.ts` — registre modifié, compte altéré, compte historique, validation conservée après rechargement | Un rôle modifié dans le stockage ne suffit pas ; seule la validation administrative rend le rôle demandé utilisable |
| A-05 | URLs françaises et pages publiques réservées aux visiteurs | `app.routes.ts`, `public-only.guard.ts` | `app.routes.spec.ts` — `/connexion`, `/inscription`, redirections | `/login` et `/register` redirigent vers les adresses françaises |
| A-06 | Seam API unique avec états de chargement et d'erreur | `core/api/api.contract.ts`, `demo.api.ts`, `http.api.ts`, `api.provider.ts`, `src/environments/*` | `core/api/api.spec.ts` — mode démo, refus sans consentement, reprise et erreur HTTP 500 | Basculer `apiMode` ne change aucun écran ; un échec affiche un message français et une action de reprise |
| A-07 | Qualité outillée : lint, e2e versionné, CI et packaging | `eslint.config.js`, `e2e/run.mjs`, `e2e/smoke.mjs`, `.github/workflows/frontend-ci.yml`, `Dockerfile`, `nginx.conf` | `npm run lint`, 20 contrôles `e2e/smoke.mjs`, job CI lint → tests → build → e2e | `npm run verify` passe ; l'image nginx sert l'application avec repli SPA |
| B-01 | Base de données et schéma serveur | `backend/app/models/*`, `backend/migrations/versions/*` | `backend/tests/test_schema.py`, `backend/tests/test_seed.py` | 26 tables créées, écarts calculés par PostgreSQL, seuil stocké par programme |
| B-02 | Authentification serveur et rôle décidé par le serveur | `backend/app/api/v1/auth.py`, `backend/app/api/v1/admin.py`, `backend/app/api/deps.py`, `backend/app/services/accounts.py`, `backend/app/core/security.py` | `backend/tests/test_auth.py` — 29 cas : mot de passe haché, doublon d'e-mail, politique de mot de passe, rotation du rafraîchissement, déconnexion, garde par rôle, rôle non usurpable | `POST /api/v1/auth/register`, `login`, `refresh`, `logout`, `GET /api/v1/auth/me` et l'espace administrateur répondent en français ; un rôle refusé donne bien « Accès refusé pour votre rôle » |
| B-03 | Espace collaborateur et collecte permanente côté serveur | `backend/app/api/v1/profile.py`, `backend/app/api/v1/collection.py`, `backend/app/services/profile.py`, `backend/app/services/skills.py`, `backend/app/services/collection.py` | `backend/tests/test_profile.py` — 11 cas : profil, consentements, compétences, propriété ; `backend/tests/test_collection.py` — 20 cas : rattachement de poste, déduplication, retrait de consentement, agrégation par outil et par jour | Le profil et les écarts du collaborateur connecté sont restitués ; le collecteur local envoie ses relevés à `POST /api/v1/collecte/evenements` sans être modifié, et le fil des observations est regroupé par outil et par jour en français |
| B-04 | Formation côté serveur : curriculum, décision, preuves et clôture | `backend/app/api/v1/training.py`, `backend/app/services/training.py`, `backend/app/services/training_content.py`, `backend/app/services/verification.py`, `backend/app/services/knowledge.py`, `backend/app/data/knowledge.json` | `backend/tests/test_training.py` — 28 cas : sept formats distincts, seuil 75, curriculum avant validation, modification réelle du superviseur, rejet avec motif, nouvelle tentative après rejet, preuve superficielle refusée, temps crédité égal au curriculum, fin de parcours réinjectée et visible dans le fil, écart non clôturé, preuves invisibles pour un autre collaborateur | Le parcours complet est lisible avant la décision ; une unité n'est terminée qu'après validation de sa preuve ; la fin de formation réinjecte un événement « Formation terminée » dans le fil et laisse l'écart « Partiellement résolu » |
| B-05 | Évaluation et certification côté serveur : cinq méthodes, score pondéré, seuil, certificat, remédiation | `backend/app/api/v1/evaluation.py`, `backend/app/services/evaluation.py`, `backend/app/services/evaluation_content.py`, `backend/app/schemas/evaluation.py`, `backend/app/models/evaluation.py`, `backend/migrations/versions/b5a2c3d4e506_suivi_evaluation_certificat.py` | `backend/tests/test_evaluation.py` — 23 cas : cinq épreuves distinctes, épreuve refusée avant la fin de la formation, brouillon conservé, seuil issu du programme, score pondéré sur 100, exigence éliminatoire déclarée, réponse longue hors sujet refusée, aucun certificat après un échec, remédiation non bloquante, relecture possible avec une autre méthode, remédiation fermée après réussite, résultat réinjecté dans la collecte, écart laissé ouvert après un échec, réponses invisibles pour un autre collaborateur | La méthode d'évaluation se choisit **après** la formation ; le serveur corrige et décide seul ; un certificat n'existe qu'après une réussite (seuil 75) ; un échec ouvre une remédiation sans bloquer la relecture, et une réussite referme les remédiations |
| B-06 | Notifications, journal d'audit, agrégats RH et 13 KPI calculés | `backend/app/api/v1/notifications.py`, `backend/app/api/v1/pilotage.py`, `backend/app/services/notifications.py`, `backend/app/services/audit.py`, `backend/app/services/pilotage.py`, `backend/app/core/metrics.py`, `backend/app/schemas/pilotage.py` | `backend/tests/test_pilotage.py` — 25 cas : notifications personnelles du collaborateur, notification d'autrui invisible, marquage lu refusé hors périmètre, journal d'audit refusé aux rôles non administrateurs, treize KPI exposés et calculés sur les données réelles, agrégats RH et tendances sans identité, quatre exports anonymisés, capture horodatée des KPI | Un collaborateur ne voit que ses notifications ; le journal d'audit renvoie « Accès refusé » hors administrateur ; les 13 KPI sont calculés sur les données enregistrées et leur formule est écrite dans `backend/README.md` ; les besoins, les tendances et les exports RH ne contiennent aucun nom, e-mail ni identifiant ; l'export d'audit remplace les comptes par leur rôle |
| B-07 | Frontend raccordé au serveur : session, données et règles décidées par l'API | `frontend/src/app/core/server/*` (`server.contract.ts`, `http-server.api.ts`, `server-session.service.ts`, `server-data.service.ts`, `server-token.store.ts`, `server.mappers.ts`), `frontend/src/app/core/api/api.provider.ts`, `frontend/src/app/core/auth/auth.service.ts`, `frontend/src/app/core/data/data.service.ts`, `frontend/src/environments/environment.server.ts`, `frontend/angular.json` | `core/server/server.mappers.spec.ts`, `server-token.store.spec.ts`, `http-server.api.spec.ts` (rotation, message français contextualisé, arrêt sans session), `server-session.service.spec.ts` (restauration par le jeton d'accès, renouvellement, abandon), `server-data.service.spec.ts` (surfaces par rôle), `core/data/data.service.spec.ts` (garde d'évaluation serveur), `features/evaluation/evaluation-workspace.spec.ts` | La build `npm run build:server` sert une application qui n'interroge que l'API : connexion par adresse et mot de passe, message d'erreur français du serveur, curriculum et méthodes d'évaluation servis par le serveur, indicateurs RH calculés sans nom de collaborateur, journal d'audit réservé à l'administrateur, session restaurée après rechargement, déconnexion avec révocation du jeton de rafraîchissement |
| B-08 | Mode serveur vérifié en continu contre une API réelle | `backend/scripts/recette_api.py`, `frontend/e2e/server-smoke.mjs`, `frontend/e2e/run-server.mjs`, `frontend/e2e/cdp.mjs`, `frontend/e2e/harness.mjs`, `.github/workflows/integration-ci.yml` | Recette API : **63 contrôles** (session, espace collaborateur, cloisonnement des rôles, curriculum et preuves, évaluation après formation, 13 KPI calculés, approbation et refus d'un rôle, encadrant direct et non-fuite entre encadrants). Recette navigateur : **33 contrôles** (connexion serveur, refus français d'un mot de passe erroné, identité et écarts du serveur, bandeau serveur, curriculum et méthodes servis par le serveur, session restaurée, garde d'audit, déconnexion avec révocation, agrégats RH sans nom, approbation et refus motivé d'une inscription) | Le mode serveur n'est plus validé à la main : sur chaque push, une base PostgreSQL neuve est migrée, l'API est démarrée, la recette d'API puis la recette navigateur sont rejouées ; la recette refuse de démarrer si l'API ne répond pas ou si la build servie n'est pas la cible serveur. **Cause racine de l'échec CI corrigée en B9** : le harnais lançait Chrome sans les drapeaux exigés par l'environnement contraint du runner (`--no-sandbox`, `--disable-dev-shm-usage`), ignorait sa sortie (`stdio: 'ignore'`) et ne tarda pas de cible de type page ; le workflow passait en outre une entrée inexistante (`install-chrome`) à l'action d'installation de Chrome. Les deux recettes sont désormais vertes sous Linux (`Frontend CI` et `Intégration serveur CI`) |
| B-09 | Approbation administrative des inscriptions, à deux niveaux | côté serveur `backend/app/services/accounts.py` (`validate_role`, `refuse_role`, `pending_accounts`), `backend/app/api/deps.py` (`require_validated_account`), `backend/app/api/v1/admin.py`, `backend/app/api/v1/auth.py`, `backend/app/db/admin.py`, `backend/app/schemas/auth.py`, `backend/migrations/versions/c6d7e8f90112_motif_refus_role.py` ; côté interface `core/models.ts` (`RoleSource`), `core/server/*`, `core/auth/*` (`pending-account.guard.ts`), `features/auth/pending-account.ts`, `features/admin/admin.ts` | côté serveur `backend/tests/test_account_approval.py` — 22 cas : session ouverte sans accès métier, profil lisible, file comptée par le serveur, validation, journal, auto-approbation refusée, racine plateforme et administrateur validé, refus motivé, motif présenté à la connexion, provisionnement du premier administrateur ; côté interface `auth.service.spec.ts`, `role.guard.spec.ts`, `server.mappers.spec.ts`, `features/auth/pending-account.spec.ts`, `features/admin/admin.spec.ts` | L'inscription ouvre une session mais le rôle demandé reste « en attente » : l'écran `/compte-en-attente` s'affiche et aucun espace métier n'est accessible. L'administrateur voit une pastille « N en attente » et un bandeau, valide ou refuse un rôle. Un refus exige un motif (5 à 400 caractères), désactive le compte et restitue le motif à la connexion. Deux niveaux : la racine plateforme approuve tout, y compris un compte administrateur ; un administrateur validé n'approuve ni lui-même ni un compte administrateur. Le premier administrateur est provisionné par `python -m app.db.admin --email --password [--full-name --department --job-title] [--force]` |
| B-10 | Collecteur permanent raccordé à l'API réelle (incrément C1) | côté serveur `backend/app/api/v1/collection.py`, `backend/app/services/collection.py`, `backend/app/models/identity.py` (`Device.sync_token_hash`), `backend/app/db/device.py`, `backend/app/schemas/collection.py` ; côté collecteur `workadapt/sync/uploader.py`, `workadapt_agent.py` | côté serveur `backend/tests/test_device_cli.py`, `backend/tests/test_collection.py` ; côté collecteur `tests/` (10 modules, 44 cas) ; recette `backend/scripts/recette_collector.py` (20 contrôles) | Le collecteur envoi ses relevés à `POST /api/v1/collecte/evenements` avec un jeton de poste : le jeton n'est affiché qu'une fois, seule son empreinte SHA-256 est conservée, un rejeu est dédupliqué par `event_id`, un jeton de session ne permet pas d'ingérer |
| B-11 | Exposition, déclaration et vérification distinguées ; purge volontaire (incrément C2) | côté serveur `backend/app/services/analysis.py`, `backend/app/services/skills.py`, `backend/app/services/purge.py`, `backend/app/api/v1/profile.py` (`DELETE /profil/collecte`), `backend/app/models/enums.py`, `backend/migrations/versions/b7d3e1f9a204_bases_ecarts_et_exposition.py` ; côté interface `core/models.ts` (`SkillEstimate.level`, `SkillGap.basis`), `core/data/data.service.ts`, `features/employee/*` | côté serveur `backend/tests/test_analyse_competences.py`, `backend/tests/test_profile.py` ; côté interface `features/niveau-non-evalue.spec.ts`, `core/data/consent.policy.spec.ts` | Une exposition produit un placeholder de niveau 0 (`source = EXPOSITION`, `last_assessed_at` nul) et un écart `EXPOSITION` de déficit nul : elle n'augmente jamais un niveau, une confiance, une source ni une date d'évaluation. Un écart `VERIFIED` reste le seul écart qui justifie une formation. La purge volontaire efface les données brutes de collecte et conserve consentements, audit, compétences vérifiées, historique de formation et certificats |
| B-12 | Parcours complet branché et état des fonctions « IA » documenté (incrément C3) | côté serveur `backend/app/services/knowledge.py`, `backend/app/services/training.py`, `backend/app/api/v1/training.py`, `backend/app/schemas/training.py` (`observed_facts`) ; côté interface `core/server/server.mappers.ts`, `features/facts-observerves.spec.ts` | côté serveur `backend/tests/test_parcours_complet.py` (parcours E2E en 15 étapes) ; côté interface `features/faits-observerves.spec.ts` | Inscription → consentement → synchronisation → analyse → écart → recommandation → validation encadrant → formation → évaluation → certificat est vérifié de bout en bout contre l'API. Les formats recommandés, les faits observés et l'inférence d'exposition restent déterministes ; les agents LLM (Groq, worker dédié, schéma strict, consentement `ai_transfer`, ZDR bloquée par défaut) sont décrits dans `backend/README.md`, qui distingue explicitement ce qui est branché, simulé ou non branché |
| B-13 | Encadrant direct et cloisonnement par équipe (incrément C4) | côté serveur `backend/app/services/equipe.py`, `backend/app/api/v1/admin.py` (`PUT /admin/comptes/{user_id}/encadrant`), `backend/app/api/v1/training.py`, `backend/app/api/v1/notifications.py`, `backend/app/api/v1/evaluation.py`, `backend/app/models/identity.py` (`manager_id`), `backend/migrations/versions/d9a4c6e8f012_encadrant_direct.py` ; côté interface `core/models.ts` (`managerId`), `core/server/server.contract.ts`, `core/data/notification.service.ts`, `features/admin/admin.ts` | côté serveur `backend/tests/test_encadrement.py` (19 cas de non-fuite entre encadrants) ; côté interface `core/data/equipe.spec.ts`, `features/admin/admin.spec.ts` | Un collaborateur a au plus un encadrant direct, affecté par l'administrateur ; le rôle canonique reste `MANAGER` (aucun rôle `SUPERVISOR`). La file de validation, le suivi d'équipe, la lecture d'une demande, les certificats et les notifications sont filtrés par équipe **par le serveur** : un encadrant ne voit rien du collaborateur d'un autre encadrant |

## Règles de correction

Toute évolution qui touche l'un des domaines suivants doit mettre à jour la
ligne correspondante :

1. **score ou seuil** : `evaluation.service.ts` et ses tests ;
2. **boucle échec / réussite** : `certification.service.ts`, `training.service.ts`
   et leurs tests ;
3. **ownership ou consentement** : `data.service.ts`, les services concernés,
   `consent.policy.spec.ts` et `ownership.persistence.spec.ts` ;
4. **droits d'un rôle** : `app.routes.ts`, la navigation, la confidentialité et
   `app.routes.spec.ts` ;
5. **format ou méthode** : les builders, l'espace interactif et le test de
   contrat correspondant ;
6. **persistance ou réinitialisation** : `demo-state.store.ts`, `data.service.ts` et
   `reset-controls.spec.ts` ;
7. **rôle, session ou garde d'accès** : côté serveur `backend/app/api/deps.py`,
   `backend/app/services/accounts.py` et `backend/tests/test_auth.py` ; côté
   frontend `app.routes.ts` et `app.routes.spec.ts` ;
8. **consentement ou propriété d'une ressource personnelle** : côté serveur
   `backend/app/services/profile.py`, `backend/app/services/collection.py` et
   `backend/tests/test_profile.py` ; côté frontend `data.service.ts` et
   `ownership.persistence.spec.ts` ;
9. **curriculum, preuve d'étape ou temps crédité** : côté serveur
   `backend/app/services/training_content.py`,
   `backend/app/services/verification.py`, `backend/app/services/training.py`
   et `backend/tests/test_training.py` ; côté frontend
   `core/data/training/builders.ts`, `core/data/training/helpers.ts`,
   `core/data/step-verification.service.ts` et leurs tests. Les deux
   implémentations doivent rester des ports fidèles : toute divergence de
   format, de durée, de seuil ou de pondération est un défaut ;
10. **correction d'épreuve, score, seuil ou cycle de certification** : côté
    serveur `backend/app/services/evaluation.py`,
    `backend/app/services/evaluation_content.py` et
    `backend/tests/test_evaluation.py` ; côté frontend
    `core/data/evaluation.service.ts`, `core/data/evaluation/builders.ts` et
    `core/data/certification.service.ts`. La correction, la pondération, le
    score sur 100, le seuil et la boucle échec → remédiation / réussite →
    certificat doivent rester identiques des deux côtés : le serveur est
    l'autorité, le frontend conserve son adaptateur de démonstration hors
    ligne. La règle de non-régression d'un écart déjà repris est appliquée des
    deux côtés : côté serveur dans `backend/app/services/training.py`, côté
    frontend dans `core/data/gap.service.ts` (`STATUTS_DEJA_REPRIS`) et
    `core/data/gap.service.spec.ts` — un écart « En formation », « Partiellement
    résolu » ou « Toujours ouvert » ne redescend jamais au statut « Reconnu » ;
11. **notification, journal d'audit, agrégat RH ou KPI** : côté serveur
    `backend/app/services/notifications.py`, `backend/app/services/audit.py`,
    `backend/app/services/pilotage.py`, `backend/app/core/metrics.py` et
    `backend/tests/test_pilotage.py` ; côté frontend `app.routes.ts`,
    `features/hr/*` et `core/data/mock-data.ts` (codes, libellés, cibles et
    unités des 13 KPI). Les périmètres doivent rester identiques des deux
    côtés : le journal d'audit est nominatif et réservé à l'administrateur,
    les vues RH et les exports sont agrégés et non nominatifs, l'export
    d'audit est anonymisé (comptes remplacés par leur rôle). Les 13 KPI sont
    **calculés** côté serveur : aucune valeur de démonstration ne doit être
    recopiée, et la formule de chaque KPI est documentée dans
    `backend/README.md` ;
12. **raccordement du frontend au serveur** : côté serveur
    `backend/app/api/v1/*` et `backend/app/schemas/*` (contrats exposés) ;
    côté frontend `core/server/*`, `core/api/api.provider.ts`,
    `core/auth/auth.service.ts`, `core/data/data.service.ts` et
    `src/environments/environment.server.ts`. Le mode serveur est une cible de
    build explicite : la pile serveur n'existe que dans cette cible, la
    démonstration hors ligne reste la référence par défaut. Le serveur reste
    l'autorité (score, seuil, certification, consentement, propriété,
    agrégats) : l'interface ne recalcule rien, elle n'affiche que ce que le
    serveur lui renvoie ;
13. **contrat entre l'interface et l'API, vérifié en continu** : côté serveur
    `backend/scripts/recette_api.py` (63 contrôles) ; côté frontend
    `frontend/e2e/server-smoke.mjs` et `frontend/e2e/run-server.mjs`
    (33 contrôles), pilotés par `frontend/e2e/cdp.mjs` et
    `frontend/e2e/harness.mjs` ; rejoués par
    `.github/workflows/integration-ci.yml`. Toute modification du contrat
    exposed, du CORS ou de la cible de build serveur doit garder ces deux
    recettes vertes : une recette qui passe en local mais échoue en
    intégration continue indique un environnement ou une addresse codée en
    dur, pas un défaut de l'interface. Une recette qui échoue doit **publier
    sa cause** : le journal d'un job GitHub Actions exige des droits
    d'administration, la cause est donc portée par une annotation de job
    (`signalerEchec` dans `frontend/e2e/harness.mjs`), lisible dans l'API
    publique du dépôt. Une recette muette est considérée comme non
    conforme ;
14. **approbation administrative d'une inscription** : côté serveur
    `backend/app/services/accounts.py`, `backend/app/api/deps.py`
    (`require_validated_account`), `backend/app/api/v1/admin.py`,
    `backend/app/api/v1/auth.py`, `backend/app/db/admin.py` et
    `backend/tests/test_account_approval.py` ; côté interface
    `core/models.ts` (`RoleSource`), `core/server/*`, `core/auth/*`
    (`pending-account.guard.ts`), `features/auth/pending-account.ts` et
    `features/admin/admin.ts`. Le rôle demandé reste **inutilisable** tant
    qu'un administrateur ne l'a pas validé : le serveur refuse l'accès
    métier, l'interface ne fait que l'annoncer. Les deux niveaux
    d'approbation (racine plateforme, administrateur validé), l'auto-approbation
    refusée, le refus motivé (5 à 400 caractères) et le provisionnement du
    premier administrateur doivent rester identiques des deux côtés : le
    serveur est l'autorité, la file et son effectif sont comptés par lui ;
15. **exposition, déclaration, vérification ou purge** : côté serveur
    `backend/app/services/analysis.py`, `backend/app/services/skills.py`,
    `backend/app/services/purge.py`, `backend/app/api/v1/profile.py`,
    `backend/app/models/enums.py` et `backend/tests/test_analyse_competences.py` ;
    côté interface `core/models.ts` (`SkillEstimate`, `SkillGap`),
    `core/data/data.service.ts` et `features/niveau-non-evalue.spec.ts`. Une
    exposition ne prouve jamais une maîtrise : elle ne modifie ni niveau, ni
    confiance, ni source, ni date d'évaluation d'une estimation existante, et
    ne produit aucun déficit ni historique de niveau. La purge volontaire est
    auditée et conserve consentements, audit, compétences vérifiées,
    historique de formation et certificats ;
16. **périmètre d'encadrement** : côté serveur
    `backend/app/services/equipe.py`, `backend/app/api/v1/admin.py`,
    `backend/app/api/v1/training.py`, `backend/app/api/v1/notifications.py`,
    `backend/app/api/v1/evaluation.py`, `backend/app/models/identity.py` et
    `backend/tests/test_encadrement.py` ; côté interface `core/models.ts`
    (`managerId`), `core/server/server.contract.ts`,
    `core/data/notification.service.ts`, `core/data/equipe.spec.ts` et
    `features/admin/admin.ts`. Le rattachement à un encadrant direct reste
    une décision administrative, appliquée par le serveur, et les espaces
    d'encadrement sont filtrés par équipe des deux côtés : un encadrant ne
    voit jamais le collaborateur d'un autre encadrant.

Une exigence sans source de vérité ou sans test doit être traitée comme non
tracée, même si l'interface semble la respecter.

## Recette de release

La recette de référence comprend :

```powershell
npm run verify
```

Cette commande enchaîne le lint, la suite Vitest, le build de production et la
recette e2e versionnée. Elle peut être lancée à l'identique en local et en CI.

Le backend se valide de son côté :

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m mypy app
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m alembic check
```

Puis le smoke navigateur décrit dans
[`guide-demo.md`](guide-demo.md), avec les contrôles suivants :

- l'inscription et l'attente de validation de son rôle ;
- l'approbation du rôle demandé par l'administrateur ;
- les quatre comptes et leurs espaces ;
- les sept formats ;
- les cinq méthodes ;
- l'échec avec exigence bloquante et son message ;
- l'impression native du certificat ;
- les gardes RH et administrateur ;
- le tiroir mobile à 390 px ;
- l'absence d'exception JavaScript pendant le parcours.

La cible serveur se valide de la même façon, contre l'API réelle :

```powershell
cd frontend
npm run build:server
npm run e2e:server
```

La build serveur est servie sur `http://localhost:4200` (origine autorisée par le
CORS du backend) et contrôlée par une recette navigateur : connexion par
adresse et mot de passe, curriculum et méthodes d'évaluation servis par le
serveur, indicateurs RH calculés et non nominatifs, garde du journal d'audit,
session restaurée après rechargement, déconnexion avec révocation du jeton,
approbation d'une inscription et refus motivé présenté à la connexion.

La recette d'API qui accompagne cette recette navigateur est versionnée
elle aussi :

```powershell
cd backend
python scripts/recette_api.py
```

Ces deux recettes sont rejouées à chaque push par
`.github/workflows/integration-ci.yml`, sur une base PostgreSQL neuve :
PostgreSQL 16, migrations, jeu de démonstration, API démarrée, recette d'API
(63 contrôles), build serveur, recette navigateur (33 contrôles).

Les budgets de production restent 14 kB d'avertissement et 20 kB d'erreur par
style de composant. La construction de la version livrable doit donc être
exécutée sans dépasser ces seuils.

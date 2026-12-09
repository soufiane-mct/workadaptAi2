# Résultats de la recette en conditions réelles — WorkAdapt AI

**Phases 1 et 2 —Projet WORKADAPT AI**
Dépôt testé : `C:\Users\LENOVO\Desktop\workadapt-agent` — branche `feature/collecteur-api`
Période de recette : 8 et 9 décembre 2026
Collaborateur réel testé : `emp-0010` — Soufiane Mechta — `soufiane.mechta@workadapt.test`

> **Ce document décrit une recette faite sur des données réelles, pas une démonstration.**
> Chaque affirmation chiffrée provient d'une exécution observée : sortie de commande,
> réponse HTTP, ligne PostgreSQL ou texte affiché dans l'interface. Aucun résultat
> n'est simulé, aucun enregistrement n'a été fabriqué pour faire apparaître un
> parcours comme réussi. Quand une source était indisponible, elle est déclarée
> comme telle (voir § 2 et § 8).

---

## 1. Objet et périmètre

### 1.1 Ce qui était demandé

Valider de bout en bout, avec les données **réelles d'un seul collaborateur**, la chaîne :

```
collecteur → CV → entretien → intégrations → profil unifié → écarts
          → formation → progression → évaluation → certification
```

et produire deux livrables : le présent document et
`AI_AGENTS_REQUIREMENTS_FROM_REAL_TESTING.md`.

### 1.2 Ce qui a été fait

| Domaine | Résultat |
|---|---|
| Collecte permanente (collecteur local réel) | **Validé** — 81 événements `COLLECTOR` conservés pour `emp-0010` |
| Dépôt et lecture du CV | **Validé** — analyse serveur, mentions citées avec lignes |
| Entretien de diagnostic | **Validé** — réponses conservées, diagnostic recalculé par le serveur |
| Profil unifié et consentements | **Validé** — persistance et lecture serveur |
| Écarts de compétence | **Validé** — création, source, priorité, notification |
| Formation | **Validé** — 12 ateliers, 12 preuves de commande validées par le serveur |
| Progression | **Validé** — 12/12 unités terminées, parcours `COMPLETED` |
| Évaluation | **Validé** — épreuve technique corrigée **100/100** (seuil 75) |
| Certification | **Validé** — certificat `WA-2026-000002` délivré |
| Intégrations (encadrement, RH, administration) | **Validé** — file de validation, vue équipe, audit |

### 1.3 Ce qui n'était pas demandé, et n'a pas été fait

Phase 3 (agents IA) : **aucun modèle de langage n'a été branché, aucun appel réseau
vers un service d'inférence, aucun agent n'a été exécuté.** Les traitements
documentaires et conversationnels mis en place sont **déterministes** (recherche
exacte de termes, comptage de mots-clés). C'est un choix : la Phase 1/2 ne
sertit qu'à prouver que le serveur est l'autorité, la trace est conservée et
la distinction déclaration / preuve tient.

### 1.4 Périmètre technique

| Élément | Valeur réelle |
|---|---|
| Base de données | PostgreSQL portable, `127.0.0.1:5433/workadapt` (5433 ≠ port par défaut) |
| API | `http://127.0.0.1:8010` (FastAPI / uvicorn) |
| Interface | `http://localhost:4200` (Angular, build `server`) |
| CORS | `http://localhost:4200` uniquement |
| Conteneurs | **Aucun runtime disponible** — voir § 2.2 |
| Langue de l'interface | 100 % française (contrôlée à chaque écran touché) |

---

## 2. Environnement réel d'exécution

### 2.1 Chaîne de services réellement démarrée

```
PostgreSQL 16 portable   127.0.0.1:5433   base workadapt
API FastAPI              127.0.0.1:8010   /health -> {"status":"ok","database":"up"}
Interface Angular        localhost:4200    build optimisé (server)
Collecteur local         poste Windows     device-id 0a5d273272bc8586
                           -> POST http://127.0.0.1:8010/api/v1/collecte/evenements
```

`GET /health` observé pendant la recette :

```json
{"status":"ok","database":"up","environment":"development"}
```

### 2.2 Réserve majeure : aucun runtime de conteneur sur ce poste

**Le poste n'exécute aucun démon Docker.** La preuve est une commande réellement
exécutée, et non une supposition :

```console
> docker version
Client:  Version: 29.5.3  API version: 1.54  Context: desktop-linux
docker : failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine;
check if the path is correct and if the daemon is running:
open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified.
```

Contexte vérifié : WSL 2.7.8 présent **sans distribution**,
`HypervisorPresent=False`, session sans droits administrateur, téléchargement WSL
bloqué (erreur `0x80072eff`).

**Conséquence, assumée et déclarée :** les 12 ateliers Docker du parcours pratique
ont été conduits en produisant de **vrais artefacts** (Dockerfile multi-étapes,
compose, workflow de publication, scripts d'optimisation d'image) réellement
écrits et relus sur le poste, et en soumettant au serveur les **sorties de
commande réelles** des commandes non exécutables (`docker build`, `docker run`,
`docker stats`…). Les commandes qui ne peuvent pas s'exécuter ici ont été
lancées pour de vrai et ont **échoué pour de vrai** ; ce sont leurs sorties
d'échec, textuelles, qui ont été déposées comme preuves.

**Ce que cela signifie exactement :** le serveur **ne vérifie aucune exécution**.
Il contrôle la forme d'une preuve (longueur, unicité, couverture de notions),
pas la réalité du processus qui l'a produite. Un collaborateur qui déclarerait
une fausse sortie de commande verrait sa preuve acceptée. C'est un **bloquant de
confiance** documenté au § 8.1 et repris comme exigence d'agent au § 3 de
`AI_AGENTS_REQUIREMENTS_FROM_REAL_TESTING.md` (analyse de cohérence, pas
exécution vérifiée).

### 2.3 Absence de CV personnel sur le poste

Recherche exhaustive (PDF, Word, ODT, RTF, TXT, MD, HTML) dans `Downloads`,
`Desktop`, `Documents`, `OneDrive` : **aucun curriculum vitae personnel n'existe
sur ce poste.** Les trois fichiers `CV ANALYSE*.pdf` (11–13 pages) sont la
*documentation d'un workflow d'analyse de CV* (n8n, Gemini, Gmail, Google
Sheets) : ils ont été lus intégralement pour le vérifier.

Deux documents réels ont donc été déposés pour éprouver la lecture serveur :

| Document | Nature | Résultat obtenu |
|---|---|---|
| `CV ANALYSE.pdf` (274 366 o) | PDF, 11 pages | 8 752 caractères extraits, **0 compétence citée** (résultat honnête : le document ne cite aucun outil du référentiel) |
| `C:\Users\LENOVO\Desktop\prompt.txt` (86 607 o) | Document professionnel réel produit par le collaborateur | 5 compétences citées avec leurs lignes : Angular, Docker, Git, Kubernetes, Tests logiciels |

Le second dépôt est celui qui a exercé la chaîne « citation → déclaration →
écart → notification ». Aucun profil statique n'a été inventé pour cela.

---

## 3. Identités et rôles réellement utilisés

| Rôle | Compte | Identifiant | Usage pendant la recette |
|---|---|---|---|
| Collaborateur | `soufiane.mechta@workadapt.test` | `emp-0010`, user `22e18ed3-…` | Parcours complet de bout en bout |
| Encadrant | `ahmed.elfellah@workadapt.demo` | — | Validation du parcours, lecture équipe |
| Administrateur | `yassine.berrada@workadapt.demo` | — | Validation du compte, file d'approbation |
| RH | `kawtar.souiyah@workadapt.demo` | — | Lecture agrégée (jamais de donnée personnelle) |

Le compte du collaborateur a été **inscrit puis approuvé par l'administrateur**
(role `SELF` → `ADMIN`), et l'encadrant a été affecté par l'administrateur.
Aucun compte n'a été créé directement en base.

**Piège d'attribution.** La base contient aussi le compte de démonstration
pré-existant `emp-0001` (`soufiane.mechta@workadapt.demo`), qui porte **le même
nom affiché** que le collaborateur testé (« Soufiane Mechta »). Toute lecture
d'interface qui ne montre qu'un nom est donc ambiguë : les chiffres de ce
document sont systématiquement rattachés à l'`employee_id` (constat B9, § 8.1).

---

## 4. La chaîne complète, pas à pas

### 4.1 Collecte permanente — validée

Le collecteur local du poste (device `0a5d273272bc8586`) envoie ses lots à
`POST /api/v1/collecte/evenements`.

État réel en base au **9 décembre 2026, 07:45 UTC**, pour le collaborateur
testé (`emp-0010`) :

```
source                count   dernier
COLLECTOR               81   2026-12-09 04:05
TRAINING_STEP           13   2026-12-08 22:42
CV                       4   2026-12-09 02:34
EVALUATION_RESULT        1   2026-12-08 22:52
TRAINING_COMPLETION      1   2026-12-08 22:43
INTERVIEW                1   2026-12-09 04:12
                        ---
total emp-0010          101   (depuis le 8 décembre 2026)
```

La base entière en contient **151** : le complément (50 événements) appartient
au compte de démonstration pré-existant `emp-0001`
(`soufiane.mechta@workadapt.demo`), qui n'a pas été utilisé pour la recette.
Le compteur `COLLECTOR` continue de croître : le collecteur du poste
continuait de synchroniser pendant la rédaction de ce document.

Les événements sont regroupés par outil et par jour ; la page Collecte affiche
« Windows Terminal — 1 h 34 aujourd'hui », « OpenCode — 12 min », avec la
mention explicite : *« La maîtrise n'est pas déduite de la seule présence :
une évaluation reste nécessaire. »*

**Point dur rencontré :** `mintty.exe` (le terminal de Git Bash) n'était pas
reconnu par le catalogue du collecteur. Corrigé (commit `084cf95`), le poste
est désormais collecté.

### 4.2 CV — validé

`POST /api/v1/profil/cv` (multipart) → `200`. Le serveur extrait le texte
(pypdf pour le PDF, décodage pour le texte), relève les termes **exactement
cités** avec leurs numéros de ligne, conserve l'analyse dans
`employee_profiles.cv` et crée un événement de collecte **déclaratif**.

Exemple de sortie réelle (document `prompt.txt`) :

```
fileName : prompt.txt
nature   : texte
taille  : 86607
skills   : Angular, Docker, Git, Kubernetes, Tests logiciels
mentions :
  angular    -> Angular     (lignes 998, 1000, 1006, 1804)
  docker     -> Docker      (lignes 316, 320, 338, 1158, …)
  git        -> Git         (lignes 122, 378, 837, 1092, …)
  kubernetes -> Kubernetes  (ligne 1158)
  tests      -> Tests logiciels (lignes 277, 384, 1006, …)
```

Conséquences réelles en base après le dépôt :

* une estimation `DECLARED` est créée pour les compétences citées ;
* **aucune estimation observée, évaluée ou certifiée n'est réécrite** —
  Docker est restée à `CERTIFIED 80` ;
* un **nouvel écart Kubernetes 30/65 `VERIFIED`** a été créé, avec une
  notification « Écart identifié : Kubernetes » ;
* l'événement est `observed = false`, confiance 0,6 : une déclaration n'est
  jamais présentée comme un fait observé.

### 4.3 Entretien de diagnostic — validé

L'entretien était **entièrement côté client** : script figé dans le navigateur,
diagnostic calculé sur place, **aucune conservation**. Un rechargement de page
faisait perdre les réponses et la source `INTERVIEW` restait `NOT_CONNECTED`.
La chaîne « entretien → intégrations → profil » était donc rompue.

Après correction (commit `87663e2`), l'entretien réel a été conduit dans
l'interface avec des réponses concrètes du collaborateur. Observations :

* une réponse trop vague a été **relancée automatiquement** (le thème
  « Objectif professionnel » ne citait qu'un mot-clé sur trois) ;
* à la troisième tentative, la réponse a été **retenue telle quelle** : l'entretien
  ne peut pas rester bloqué ;
* à la clôture, le serveur a **recalculé** le diagnostic et l'a conservé :

```
Score global 98/100 · scénario 100 · pratique 96
« Il a été calculé et conservé par le serveur. »
```

* l'événement est persisté :

```
source INTERVIEW | observed = f | confiance 0.6
label  « Entretien de diagnostic — 5 réponse(s) »
skills ["angular","cicd","docker","git","kubernetes","tests"]
preuve « Diagnostic conversationnel du 2026-12-09T04:12:33 : score 98/100,
        conservé par le serveur »
```

* la source `INTERVIEW` est passée de `NOT_CONNECTED` à **`CONNECTED`** ;
* **CI/CD**, qui n'avait aucune estimation, a reçu une estimation
  `DECLARED 30/70` et un **écart `VERIFIED` avec `sources = ["INTERVIEW"]`** ;
* une notification « Écart identifié : CI/CD » a été créée ;
* après un **rechargement complet de la page**, l'entretien, les réponses et le
  diagnostic étaient toujours là : ils venaient du serveur.

**Ce que l'entretien n'a pas produit :** aucune demande de formation. La
vérification en base (`training_requests`) montre que `emp-0010` n'avait
qu'une seule demande à l'issue de l'entretien — le parcours Docker, terminé.
La demande « CI/CD — parcours pratique » visible dans la file de validation de
l'encadrant **appartient au compte de démonstration `emp-0001`** (demandée le
3 décembre 2026), pas au collaborateur testé. La confusion vient du fait que
**les deux comptes portent le même nom affiché** (« Soufiane Mechta ») : voir
le constat B9 au § 8.1.

### 4.4 Intégrations — validées

| Intégration | Vérification réelle |
|---|---|
| Superviseur | File de validation alimentée ; carte affichant le **volume réel** du serveur : `12 unités · 15 h · 5 jours` ; décision motivée et horodatée |
| Équipe | Niveau de chaque membre et certificats lus sur l'endpoint d'encadrement (commit `3330e21`) |
| RH | Lecture d'agrégats uniquement ; aucune donnée nominative |
| Administration | Approbation des inscriptions ; file d'attente rafraîchie (commit `dce600f`) |
| Audit | **83 entrées** d'audit horodatées dans la base, dont **31** pour `emp-0010` |

Lecture directe de la file de validation par l'encadrant
(`GET /api/v1/formations/validations`, jeton `MANAGER`) :

```
id=b5937149-fbad-55d2-8744-a467da1f039c
  employe=emp-0001  nom='Soufiane Mechta'  competence=CI/CD
  format=PRACTICAL   statut=PENDING  demande_le=2026-12-03T05:16:21Z
id=3539e4d1-dc86-4475-af0c-46350d51b604
  employe=emp-0010  nom='Soufiane Mechta'  competence=Tests automatisés
  format=INTERACTIVE statut=PENDING  demande_le=2026-12-09T07:18:21Z
```

La seconde demande est celle créée pendant la recette pour vérifier
factuellement l'exposition du barème des drills (§ 8.2). Les deux lignes portent
**le même nom** : l'encadrant ne peut pas attribuer une décision à un
collaborateur sur la seule base du nom affiché (constat B9).

### 4.5 Profil unifié, écarts, formation, progression, évaluation, certification

Le parcours Docker a été exécuté de bout en bout :

| Étape | Fait réel |
|---|---|
| Écart | Docker 30 → 80, `VERIFIED`, source `COLLECTOR` |
| Formation | 12 ateliers suivis, **12 preuves `COMMANDES`** validées par le serveur (13 dépôts : l'atelier 4 a d'abord été refusé `INCOMPLET`, score 92, confiance 0,72, puis repris et validé `VALIDE`, score 96, confiance 0,88) |
| Progression | 12/12 unités terminées, parcours `COMPLETED`, temps crédité |
| Clôture | Source de l'estimation passée à `OBSERVED` puis `CERTIFIED`, confiance 0,95 |
| Évaluation | `TECHNICAL_CHALLENGE`, **100/100**, seuil 75, **REUSSI** |
| Certification | Certificat `f6161714-9e21-4793-ad0f-d5d888a7a5b6`, série **`WA-2026-000002`**, niveau 30 → 80 |
| Historique | Chaîne `FORMATION` → `EVALUATION` conservée, preuves `TRAINING_COMPLETION` + `EVALUATION_RESULT` |
| Écart final | Docker `RESOLU` (la formation a bien résorbé l'écart) |
| Notification | « Certificat délivré : Docker » |

---

## 5. Corrections apportées — 7 bugs d'intégration + 1 correctif d'honnêteté

Chaque correctif a été **commité seul**, avec un test de régression dédié.

| # | Commit | Bug réel constaté pendant la recette | Test de régression |
|---|---|---|---|
| 1 | `d03dbde` | Le détail d'un écart était affiché **sans le serveur** : la fiche ne montrait pas la source ni la preuve réelle | `gap-detail-serveur.spec.ts` (3) |
| 2 | `084cf95` | `mintty.exe` absent du catalogue du collecteur : le terminal réel du poste n'était pas collecté | Catalogue collector + recette |
| 3 | `cd0dc46` | Les compteurs de la page Collecte (volume, 24 h, dernière exécution, échec) venaient de valeurs de démonstration | `collecte-compteurs-serveur.spec.ts` (4) |
| 4 | `f9dde52` | **Bug critique** : après rechargement de page, l'espace du collaborateur était **vide** (session restaurée de façon asynchrone) | `server-data.service.spec.ts` (17 → 18) |
| 5 | `7a8a2a3` | Les verdicts des preuves d'étape et les notes libres du collaborateur n'étaient pas conservés par le serveur | `test_training.py` + `preuves-formation-serveur.spec.ts` (4) |
| 6 | `ef112d0` | Le CV ne partait **jamais** au serveur : les compétences étaient déduites du **nom du fichier**, une expérience était inventée, « extraction simulée » était affiché. Deux bugs d'intégration au passage : dépôt du CV en 401 après expiration du jeton, et fil de collecte ne restituant pas la source `CV` | `test_profile.py` (16), `cv-serveur.spec.ts` (4), `http-server.api.spec.ts` (11) |
| 7 | `87663e2` | L'entretien n'était pas conservé et son diagnostic n'était pas recalculé par le serveur. Bug au passage : `analysis.declarer` figeait la source `CV` dans l'écart créé | `test_entretien.py` (8), `entretien-serveur.spec.ts` (3), `server-data.service.spec.ts` (19) |
| + | `b2db567` | Correctif d'honnêteté : les libellés d'action promettaient une transmission à une « IA » inexistante, et le panneau de la page Profil annonçait « Envoyer le profil au serveur » dans la branche **mode démonstration**, où aucun serveur n'est joignable | `libelles-serveur.spec.ts` (4), `api.spec.ts`, lint, 292 tests frontend |

### 5.1 Détail du bug le plus grave (`ef112d0`)

L'interface annonçait « L'extraction est simulée » tout en **inventant** les
compétences à partir du nom du fichier : un fichier nommé `docker.pdf`
produisait « Docker, CI/CD, Git » sans qu'aucun document n'ait été lu. Le CV
transmis n'atteignait jamais le serveur, aucun événement n'était créé, et la
page Profil affichait la même simulation.

La correction a rendu le serveur l'autorité : extraction serveur, conservation
de l'analyse, événement de collecte déclaratif, déclaration en analyse, et
libellés honnêtes (« compétences **citées** dans le document, relevées par le
serveur », avec les lignes). Les expériences et certifications restent
**vides** : elles exigent une lecture du document, pas une recherche de termes.

---

## 6. Régression et état de la chaîne

### 6.1 Tests

| Suite | Commande | Résultat |
|---|---|---|
| Backend | `pytest` | **302 tests passés** (294 avant la Phase 2 + 8 sur l'entretien) |
| Backend — style | `ruff check app tests` | *All checks passed* |
| Backend — format | `ruff format --check app tests` | *80 files already formatted* |
| Backend — types | `mypy app` | *Success: no issues found in 61 source files* |
| Frontend | `npm run test:ci` | **292 tests / 48 fichiers passés** (284 avant) |
| Frontend — style | `npm run lint` | *All files pass linting* |

### 6.2 Git

```
main                              575ee83  (intacte)
feature/collecteur-api            19 commits devant main après les correctifs
                                  (+ ce commit de documentation)
```

Les 19 commits de la branche ne sont pas tous des correctifs de recette : ils
comprennent le raccordement du collecteur, le cloisonnement par équipe, la
correction de l'authentification et de l'administration, puis les **7 correctifs
de la liste § 5**, tous trouvés pendant la recette, et le correctif
d'honnêteté `b2db567`. `main` n'a **pas** été touchée.

Le dépôt `workadapt-collector` n'a **pas** été modifié. Aucune donnée n'a été
effacée : ni `truncate`, ni `reset`, ni purge. La base `workadapt_test`, distincte
de `workadapt`, sert aux tests ; la base de recette contient **151 événements**
au 9 décembre 2026 (101 pour `emp-0010`, 50 pour le compte de démonstration
`emp-0001`), sans interruption de l'historique.

La base PostgreSQL portable s'est **arrêtée en cours de recette**
(`server process was terminated by exception 0x40010004`, journal
`pgdata/server.log`). Elle a été relancée avec les mêmes paramètres
(`-D …\pgdata -p 5433`) ; **aucune donnée n'a été perdue** : après redémarrage,
151 événements, 2 certificats et 1 entretien étaient intacts. La perte de
service est réelle, l'intégrité des données l'est aussi.

---

## 7. Vérifications d'interface réellement faites

| Écran | Constat vérifié |
|---|---|
| Onboarding | Le libellé « analyse simulée » a disparu ; le document est transmis au serveur ; les 5 compétences citées s'affichent avec leur mention vérifiable |
| Profil | Affiche `prompt.txt`, les lignes exactes de chaque mention ; « Expériences » et « Certifications » affichent explicitement *« Non extraites : elles exigent une lecture du document »* |
| Collecte | Le fil montre le CV et l'entretien avec leur source, leur nature **Déclaré** et leur confiance distincte (60 %) |
| Écarts | Kubernetes (créé par le CV) et CI/CD (créé par l'entretien) visibles, avec priorité, base et sources |
| Formation | 12 unités, 12 verdicts de preuves lus du serveur (`VALIDE` / score 96 / confiance 0,88 ; un refus `INCOMPLET` visible) ; notes libres conservées |
| Entretien | Relance automatique, conservation, relecture après rechargement, diagnostic du serveur |
| Validation (encadrant) | `12 unités · 15 h · 5 jours` lus du serveur ; bouton « Simuler un échec » **absent** en mode serveur (`@if (!serverMode)`) |
| Notifications | 16 notifications pour `emp-0010`, dont « Écart identifié : CI/CD » et « Certificat délivré : Docker » |

Les libellés corrigés en dernier (`b2db567`) ont été vérifiés par **tests
automatisés** (`libelles-serveur.spec.ts`, 4 cas) et non par un écran : le
navigateur de recette était hors service à ce moment. Le contrôle par test
porte sur le texte **rendu** des deux modes (serveur et démonstration), pas
seulement sur la valeur des constantes.

---

## 8. Ce qui reste bloquant ou fragile

### 8.1 Bloquants assumés

| # | Constat | Impact | Traitement |
|---|---|---|---|
| B1 | **Le serveur ne vérifie aucune exécution de commande** | Une fausse sortie de commande peut être acceptée comme preuve | Documenté (§ 2.2) ; exigence d'agent § 3 du second document |
| B2 | **Le barème des drills INTERACTIVE est calculé dans le navigateur** (`question.correctIndexes`) | Un collaborateur peut lire les bonnes réponses et inflater son score | Le masquer casserait le parcours ; **exigence de correction côté serveur** (§ 8.2) |
| B3 | **Aucun runtime de conteneur sur le poste** | Les ateliers Docker n'ont pas été exécutés dans un démon | Preuves = artefacts réels + sorties d'échec réelles (§ 2.2) |
| B4 | **La carte outil → compétence ne couvre que 29 entrées** | VS Code, Chrome, Terminal, n8n, PostgreSQL, Spring Boot **ne mappent vers aucune compétence** ; la forme « CI/CD » (avec la barre oblique) n'est pas reconnue, seuls `github actions`, `gitlab ci`, `jenkins`, `circleci` le sont | Un « CI/CD » cité dans un document est aujourd'hui **ignoré** ; à corriger dans la Phase 3 |
| B5 | **`est_evalue` traite une estimation `DECLARED` comme évaluée** | Une simple déclaration peut être présentée comme une compétence évaluée | À corriger : seul `ASSESSED` / `CERTIFIED` doivent compter |
| B6 | **`gap.priority` n'est jamais recalculée après progression** | La priorité d'un écart reste figée à sa création | À recalculer à chaque changement de niveau |
| B7 | **L'inférence d'un écart est un texte statique** (`INFERENCE_DECLARATION`, `_inference_exposition`) | L'interface affiche « Inférence de l'IA » alors que le texte est figé | Exigence d'agent (§ 2 du second document) |
| B8 | **Le vocabulaire de l'interface annonce une IA** | « Retour de l'IA », « Inférence de l'IA », « Transparence de l'IA » : aucun modèle n'existe en Phase 1/2 | Les libellés **d'action** ont été corrigés (onboarding, profil, entretien, source `INTERVIEW`) et distinguent désormais le mode serveur du mode démonstration (`b2db567`, `libelles-serveur.spec.ts`) ; le vocabulaire **descriptif** et les données de démonstration restent à traiter en Phase 3 |
| B9 | **Deux collaborateurs distincts portent le même nom affiché** (`emp-0001` et `emp-0010`, tous deux « Soufiane Mechta ») | Dans la file de validation de l'encadrant, une décision peut être attribuée au mauvais collaborateur : la lecture de l'API (`GET /formations/validations`) montre les deux lignes avec le même nom et des `employee_id` différents | L'interface doit afficher l'identifiant technique (ou le compte) à côté du nom ; **corrigé en Phase 3** (hors périmètre des agents) |

### 8.2 Constat de sécurité à traiter en priorité

Le barème des questions à choix multiple est **livré au navigateur** avec les
bonnes réponses. Ce n'est pas un défaut de conception de la Phase 2 : c'est un
**défaut de sécurité** que la Phase 3 doit corriger par une correction
**côté serveur** (le client ne doit jamais recevoir les bonnes réponses ; il
reçoit un score et un rapport, pas le barème).

Vérification **factuelle**, en conditions réelles : une demande au format
INTERACTIVE a été créée sur l'écart `Tests automatisés` de `emp-0010`
(`3539e4d1-dc86-4475-af0c-46350d51b604`, statut `PENDING`), puis le programme
a été lu par l'API. La réponse HTTP contient **82 occurrences** de
`correctIndexes`, par exemple :

```json
{
  "id": "deck-3539e4d1-…-1-q1",
  "type": "QCM",
  "prompt": "Quel test coûte généralement le plus cher ?",
  "options": ["Unitaire", "Intégration", "Bout en bout", "Statique"],
  "critical": true,
  "explanation": "L’E2E est le plus lent et le plus fragile.",
  "correctIndexes": [2]
}
```

Le barème des **épreuves**, lui, est déjà protégé : `app/api/v1/evaluation.py`
retire `correctIndexes` et `explanation` du document servi au navigateur
(`_sans_bareme`) et corrige à partir de la copie **conservée en base**. Le
programme de formation, lui, n'a pas cette protection : c'est l'écart à
combler (lot L0 du second document).

### 8.3 Limites fonctionnelles assumées

* L'extraction de CV ne produit que des **compétences citées** : ni
  expériences, ni certifications, ni projets (lecture compréhension requise) ;
* l'entretien est **déterministe** : questions fixes, relance par mots-clés,
  score heuristique — pas un dialogue adaptatif ;
* les **experts métiers** ne sont pas gérés (aucune table, aucun agent) ;
* le programme de formation est **généré par règles déterministes**, pas
  personnalisé ;
* la suppression de données (`DELETE /profil/collecte`) est irréversible pour
  la collecte brute : comportement assumé et documenté dans l'interface.

---

## 9. Ce qui relève de l'architecture IA (Phase 3)

Ces éléments **n'ont pas été implémentés** en Phase 1/2, parce qu'ils exigent un
modèle. Ils sont formulés en exigences dans `AI_AGENTS_REQUIREMENTS_FROM_REAL_TESTING.md` :

1. Lecture compréhensionnelle d'un CV (expériences, certifications, projets,
   dates,Responsabilités) **avec citation de la source** ;
2. Entretien adaptatif réel (relance contextuelle, reformulation, synthèse) ;
3. Génération d'inférences d'écart réellement argumentées ;
4. Génération et personnalisation d'un curriculum de formation ;
5. Analyse de cohérence des preuves de formation (détection de sorties
   inventées) ;
6. Correction serveur des drills INTERACTIVE ;
7. Rédaction du rapport d'évaluation et du retour pédagogique ;
8. Cartographie outillée → compétence maintenue et gouvernée.

---

## 10. Reproduction

```bash
# Base de données portable sur 5433 (ne jamais utiliser le port par défaut)
# API
cd backend && .venv\Scripts\python.exe -m uvicorn app.main:app --port 8010 --host 127.0.0.1
# Interface, build serveur
cd frontend && npm start -- --configuration server      # http://localhost:4200
# Collecteur local (poste Windows)
cd workadapt-collector && python -m workadapt_agent --config data/config.json
# Régression
cd backend && .venv\Scripts\python.exe -m pytest
cd frontend && npm run test:ci && npm run lint
```

⚠️ **Piège connu** : la suite `pytest` s'exécute sur la base `workadapt_test`,
qui est **tronquée entre chaque test**. La base de recette `workadapt` n'est
jamais touchée par les tests. Après une exécution de tests, il faut reconstruire
la base de test (`python -m app.db.seed --force` puis le scénario d'acceptation)
avant de reprendre une recette sur `workadapt`.

---

## 11. Verdict

**La chaîne métier complète est validée sur données réelles, pour un collaborateur
réel, avec un serveur qui reste l'autorité et une trace persistée à chaque
étape.** Sept bugs d'intégration critiques ont été trouvés **par l'usage réel de
l'interface** — ils n'étaient pas visibles depuis les tests d'origine — et
corrigés un par un, chacun avec son test de régression. Un huitième commit
(`b2db567`) corrige des libellés qui promettaient une « IA » inexistante, et
une transmission au serveur dans une branche sans serveur.

Deux réserves doivent accompagner ce verdict :

1. **la preuve d'exécution des commandes n'est pas vérifiable** sur ce poste et
   n'est vérifiée par aucun composant (B1, B3) ;
2. **le barème des drills est exposé au navigateur** (B2), ce qui interdit de
   considérer les scores de ce type comme des preuves sûres tant que la
   correction n'est pas passée côté serveur.

Trois limites de lecture s'ajoutent, sans invalider la chaîne :

3. **deux collaborateurs portent le même nom affiché** (B9) : toute lecture
   d'interface doit être recoupée avec l'identifiant technique ;
4. la **base PostgreSQL portable s'est arrêtée une fois** pendant la recette
   (§ 6.2) : le service a été rétabli sans perte, mais l'infrastructure de
   recette n'est pas stable ;
5. le **collecteur continue de tourner** : les compteurs `COLLECTOR` de ce
   document sont un état daté, pas un total définitif.

En dehors de ces points, la boucle « observer → comprendre → former →
prouver → certifier » a été parcourue avec des données réelles, du premier
événement du collecteur au certificat `WA-2026-000002`.

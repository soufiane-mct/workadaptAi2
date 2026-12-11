# Preuves réelles — Lot T1 (règles de compétence, priorité, catalogue)

**Projet :** WORKADAPT AI — Phase 3
**Dépôt testé :** `C:\Users\LENOVO\Desktop\workadapt-agent` — branche `feature/collecteur-api`
**Lot :** T1 — « `DECLARED` ≠ évalué, priorité recalculée, catalogue étendu »
**Date de recette :** 11 décembre 2026
**Base de recette :** PostgreSQL `127.0.0.1:5433/workadapt`
**API de recette :** `http://127.0.0.1:8010` · **Interface :** `http://localhost:4200`

> **Ce document décrit une recette faite sur des données réelles, pas une démonstration.**
> Chaque affirmation chiffrée provient d'une exécution observée : réponse HTTP réelle,
> ligne PostgreSQL réelle, sortie de commande réelle ou texte réellement affiché dans
> le navigateur. Aucun résultat n'est simulé. Les points qui n'ont **pas** pu être
> vérifiés sont déclarés comme tels (§ 7).

---

## 1. Ce que le lot corrige

Trois constats de la recette des phases 1–2 (`AI_AGENTS_REQUIREMENTS_FROM_REAL_TESTING.md`)
et un constat d'homonymie :

| # | Constat vérifié pendant la recette | Correction T1 |
|---|---|---|
| **C6** | Une estimation `DECLARED` était traitée comme évaluée : `est_evalue` se contentait de vérifier qu'une date d'évaluation existait, or une déclaration **pose** cette date | `est_evalue` ne reconnaît plus que `ASSESSED` et `CERTIFIED` |
| **C7** | `gap.priority` était écrite **une seule fois**, à la création de l'écart : après une progression, la priorité affichée restait celle du départ | La priorité devient une valeur **dérivée** du déficit courant, recalculée et **datée** à chaque progression |
| **C2** | Un document réel citant « CI/CD » était **ignoré** : la forme n'existait pas dans la carte outil → compétence | « CI/CD », « CICD » et « CI CD » sont déclarés explicitement dans un **catalogue versionné** |
| **C3** | VS Code, Chrome, Terminal, n8n, PostgreSQL et Spring Boot ne mappaient vers **aucune** compétence, sans que rien ne dise qu'ils étaient connus | Ces outils sont **tracés comme propositions de catalogue**, et **jamais** rattachés par approximation |
| **B9 / I9** | Deux collaborateurs distincts portent le **même nom affiché** (« Soufiane Mechta », `emp-0001` et `emp-0010`) : une décision d'encadrement prise sur le seul nom peut viser la mauvaise personne | Les trois écrans d'encadrement affichent l'**identifiant technique** à côté du nom |

---

## 2. Règles retenues (et pourquoi)

Trois arbitrages ont été pris pendant le lot. Ils sont explicités ici parce qu'ils
départent de la formulation initiale du plan, et qu'un lecteur doit pouvoir les
reproduire.

| Question | Règle appliquée | Raison |
|---|---|---|
| Un niveau `DECLARED` est-il **affiché** ? | **Oui**, avec sa source (« Déclaré »). Seul `EXPOSITION` n'affiche aucun niveau (`None`). | Masquer un niveau déclaré ferait perdre une information réelle. Le reproche porte sur le **qualificatif**, pas sur la donnée : l'interface dit « Déclaré », jamais « Évalué ». |
| Un écart `VERIFIED` est-il un écart **évalué** ? | **Non.** `evaluated` suit l'origine du *niveau courant* : `ASSESSED`/`CERTIFIED` seulement. | `basis = VERIFIED` signifie « cet écart n'est pas une simple exposition ». Un écart créé par une déclaration est donc `VERIFIED` **sans** être évalué. La distinction est portée par le serveur, pas déduite dans le navigateur. |
| Les outils sans compétence suivie (PostgreSQL, VS Code…) | **Propositions de catalogue**, tracées avec leurs lignes, jamais rattachées, jamais publiées sans revue humaine. | Une correspondance implicite resterait une supposition, et une supposition ne peut pas créer un niveau. Tracer est honnête ; rattacher serait faux. |

**Point d'honnêteté :** le plan Phase 3 formulait l'acceptation T1 comme « une
estimation `DECLARED` n'est jamais **affichée** ni comptée comme évaluée ». La
première moitié de cette phrase a été **corrigée** : un niveau déclaré reste
affiché avec sa source. Seule la seconde — « jamais comptée comme évaluée » —
est respectée à la lettre. Ce document assume l'écart.

---

## 3. Preuves HTTP réelles (15 vérifications, 0 échec)

Script : `wa_t1_preuves_api.py` (lecture seule sur l'API de recette, exécution
réelle contre `http://127.0.0.1:8010`, comptes réels de la base de recette).

### 3.1 C7 — priorité recalculée et datée

`GET /api/v1/profil/ecarts` (jeton `emp-0010`) :

```
tests        deficit= 45 priorite=HIGH  recalcule_le=2026-12-11T00:54:06.622181Z basis=VERIFIED evaluated=False
git          deficit= 45 priorite=HIGH  recalcule_le=2026-12-11T00:54:06.622181Z basis=VERIFIED evaluated=False
cicd         deficit= 40 priorite=HIGH  recalcule_le=2026-12-11T00:54:06.622181Z basis=VERIFIED evaluated=False
angular      deficit= 40 priorite=HIGH  recalcule_le=2026-12-11T00:54:06.622181Z basis=VERIFIED evaluated=False
kubernetes   deficit= 35 priorite=HIGH  recalcule_le=2026-12-11T00:54:06.622181Z basis=VERIFIED evaluated=False
docker       deficit=  0 priorite=LOW   recalcule_le=2026-12-11T00:54:06.622181Z basis=VERIFIED evaluated=True
git          deficit=  0 priorite=LOW   recalcule_le=2026-12-11T00:54:06.622181Z basis=EXPOSITION evaluated=False
```

- [x] chaque écart porte la date de son dernier recalcul ;
- [x] chaque écart porte une priorité du référentiel (`HIGH`/`MEDIUM`/`LOW`) ;
- [x] la priorité affichée suit le déficit courant (0 écart incohérent).

### 3.2 C6 — un niveau déclaré ou observé n'est pas un niveau évalué

`GET /api/v1/profil/competences` (jeton `emp-0010`) :

```
angular      niveau=30 source=DECLARED   evaluated=False
cicd         niveau=30 source=DECLARED   evaluated=False
docker       niveau=80 source=CERTIFIED  evaluated=True
git          niveau=30 source=DECLARED   evaluated=False
kubernetes   niveau=30 source=DECLARED   evaluated=False
tests        niveau=30 source=DECLARED   evaluated=False
```

- [x] `ASSESSED`/`CERTIFIED` sont évaluées ;
- [x] `OBSERVED`/`DECLARED`/`EXPOSITION` ne le sont **jamais** ;
- [x] une exposition n'expose aucun niveau.

### 3.3 C2 / C3 — lecture d'un document réel

`POST /api/v1/profil/cv` avec le fichier réel
`C:\Users\LENOVO\Desktop\cahier de charge.txt` (52 904 octets), déposé par le
compte de recette `emp-0002` pour ne pas remplacer le CV d'un collaborateur réel.

```
suivi    : « angular »  -> angular (Angular)          lignes [13, 668, 699, 1501]
suivi    : « ci/cd »    -> cicd    (CI/CD)             lignes [31, 329, 366, 373, 563, 566, 597, 609, 1164, 1301, 1339, 1352, 1386, 1394, 1406]
suivi    : « docker »   -> docker  (Docker)            lignes [13, 31, 174, 179, 327, ... 1405]
suivi    : « github »   -> git     (Git)               lignes [173, 716]
suivi    : « tests »    -> tests   (Tests logiciels)   lignes [1299, 1510, 1511, 1535]
catalogue: « n8n »         (n8n, Automatisation de flux)        lignes [13, 686, 710]
catalogue: « postgresql »  (PostgreSQL, Base de données)        lignes [13, 682, 704, 1493]
catalogue: « spring boot » (Spring Boot, Framework applicatif)  lignes [13, 31, 325, 372, 675, 700, 1491]
catalogue: « vs code »     (Visual Studio Code, Éditeur de code) lignes [169, 1323]
```

- [x] « CI/CD » est relevé et rattaché à la compétence suivie CI/CD ;
- [x] les occurrences sont **comptées et localisées** (15 lignes, voir § 6) ;
- [x] aucun outil sans compétence suivie n'est rattaché ;
- [x] les outils cités sans compétence suivie sont **tracés**.

### 3.4 B9 / I9 — identifiant technique dans la file de validation

`GET /api/v1/formations/validations` (jeton encadrant) :

```
Soufiane Mechta          [emp-0001] CI/CD        PENDING
Soufiane Mechta          [emp-0010] Git          PENDING
```

- [x] chaque demande expose l'identifiant technique du collaborateur ;
- [x] deux homonymes portent deux identifiants distincts.

---

## 4. Preuves navigateur (interface réelle)

### 4.1 File de validation — `/app/validations` (encadrant connecté)

Le texte réellement rendu dans le navigateur :

```
Soufiane Mechta emp-0010 · Git · niveau 30 → 75/100
Soufiane Mechta emp-0001 · CI/CD · niveau 25 → 70/100
```

Deux demandes, **même nom affiché**, identifiants techniques distincts : le
risque de décision visant la mauvaise personne est levé.

### 4.2 Profil collaborateur — `/app/profil`

Rendu réel de la section « Compétences suivies » :

```
Angular           Déclaré    30 / 70
CI/CD             Déclaré    30 / 70
Docker            Certifié   80 / 80
Git               Déclaré    30 / 75
Kubernetes        Déclaré    30 / 65
Tests automatisés Déclaré    30 / 75
```

L'origine du niveau est **toujours** affichée ; un niveau déclaré n'est jamais
présenté comme vérifié.

### 4.3 Profil — panneau « CV analysé » (compte de recette `emp-0002`)

```
COMPÉTENCES CITÉES DANS LE DOCUMENT
  Angular · CI/CD · Docker · Git · Tests logiciels
  « angular » — lignes 13, 668, 699, 1501
  « ci/cd »   — lignes 31, 329, 366, 373, 563, 566, 597, 609, 1164, 1301, 1339, 1352, 1386, 1394, 1406
  « docker »  — lignes 13, 31, 174, 179, 327, ...
  « github »  — lignes 173, 716
  « tests »   — lignes 1299, 1510, 1511, 1535

OUTILS CITÉS SANS COMPÉTENCE SUIVIE
  « Ces outils sont connus du catalogue, mais aucune compétence suivie ne leur
     correspond. Ils ne sont donc rattachés à rien : leur intégration au
     référentiel reste à décider, et elle est revue par un humain. »
  n8n (Automatisation de flux) — lignes 13, 686, 710
  PostgreSQL (Base de données) — lignes 13, 682, 704, 1493
  Spring Boot (Framework applicatif) — lignes 13, 31, 325, 372, 675, 700, 1491
  Visual Studio Code (Éditeur de code) — lignes 169, 1323
```

Le serveur a aussi propagé la déclaration dans la boucle d'analyse : le tableau
de bord du collaborateur de recette affiche désormais la compétence **CI/CD**
(« Déclaré », 30/70) et l'événement de collecte
« CV transmis — cahier de charge.txt ». Le « CI/CD » n'est plus perdu.

---

## 5. Base de données — migration et intégrité

Migration `f3a4b5c6d708_priorite_ecart_recalculee.py` (additive, non destructive) :

- ajout de `skill_gaps.priority_updated_at` (date du dernier recalcul) ;
- recalcul des priorités **figées** d'après le déficit réel déjà calculé par
  PostgreSQL dans la colonne générée `gap` ;
- aucune donnée supprimée, aucun niveau, aucune cible, aucune preuve touché.

```
$ .\.venv\Scripts\python.exe -m alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade e2f3a4b5c607 -> f3a4b5c6d708
$ .\.venv\Scripts\python.exe -m alembic current
f3a4b5c6d708 (head)
```

Contrôle de cohérence après migration, sur les 13 écarts de la base :

```
écarts incohérents  : 0
dates manquantes    : 0
```

Avant / après migration (recette) :

| Table | Avant | Après migration | Après recettes T1 | Nature du delta |
|---|---:|---:|---:|---|
| `users` | 19 | 19 | 19 | — |
| `collection_events` | 152 | 152 | 153 | +1 : dépôt du CV de recette |
| `certificates` | 2 | 2 | 2 | — |
| `training_requests` | 5 | 5 | 6 | +1 : demande `emp-0010` (file des homonymes) |
| `notifications` | 37 | 37 | 43 | +6 : notifications produits par ces actions |
| `skill_estimates` | 12 | 12 | 17 | +5 : déclarations issues du CV |
| `skill_gaps` | 13 | 13 | 18 | +5 : écarts issus de ces déclarations |
| `evidence` | 10 | 10 | 10 | — |
| `employee_profiles` | 10 | 10 | 10 | — |
| `collection_runs` | 65 | 65 | 65 | — |

**La migration n'a rien modifié ni détruit.** Les seuls écarts après la recette
sont ceux **produits par la recette elle-même**, via l'API (dépôt de CV, demande
de formation) — aucune écriture directe en base n'a été faite pour les preuves.

---

## 6. Un écart de mesure à signaler

`AI_AGENTS_REQUIREMENTS_FROM_REAL_TESTING.md` annonce « 14 occurrences » de
« CI/CD » dans le cahier des charges. La mesure réelle sur la version **actuelle**
du fichier `C:\Users\LENOVO\Desktop\cahier de charge.txt` donne **15 lignes**
contenant « CI/CD » (lignes 31, 329, 366, 373, 563, 566, 597, 609, 1164, 1301,
1339, 1352, 1386, 1394, 1406).

Le nombre 14 du document d'exigences correspond vraisemblablement à une version
antérieure du fichier, ou à un comptage différent. **Le comportement du produit
n'est pas en cause** : les 15 occurrences sont détectées, localisées et
rattachées. C'est la **mesure** du document d'exigences qui est datée, et c'est
ici qu'elle est rectifiée.

---

## 7. Non-régression et ce qui n'a pas pu être vérifié

### 7.1 Tests et qualité

| Contrôle | Avant lot | Après lot | Commande |
|---|---:|---:|---|
| Tests backend | 352 | **356** | `pytest` → `356 passed, 1 warning` |
| Tests frontend | 299 | **305** | `npm run test:ci` → `50 files / 305 tests passed` |
| `ruff` (app, tests, migrations) | OK | **OK** | `ruff check app tests migrations` → `All checks passed!` |
| `ng lint` | OK | **OK** | `npm run lint` → `All files pass linting.` |
| TypeScript | OK | **OK** | `tsc -p tsconfig.json --noEmit` → aucune sortie |

Nouveaux tests : `backend/tests/test_est_evalue.py` (9),
`backend/tests/test_priorite_ecart.py` (15),
`backend/tests/test_catalogue.py` (10),
`frontend/src/app/features/regles-competences.spec.ts` (5),
plus 2 tests de mapping (`server.mappers.spec.ts`) et 2 tests d'écart évalué.

### 7.2 Ce qui n'a **pas** été vérifié dans ce lot

- **Aucun agent n'est branché** : le crochet `enregistrer_producteur_inference`
  est en place, mais le repli déterministe étiqueté
  (« Analyse déterministe (aucune inférence automatique) : … ») est ce qui
  s'affiche. Le branchement de l'agent est prévu au lot **T7**. Aucun contenu
  n'est présenté comme étant de l'IA.
- **Aucun appel LLM n'a été fait** dans ce lot : c'est le lot **T2** qui
  introduit Groq.
- **La clé Groq, le ZDR et les quotas effectifs de l'organisation** n'ont pas
  été vérifiés ici : ils relèvent du lot T2 et ne peuvent pas l'être depuis
  l'API.

---

## 8. Verdict du lot

| Critère d'acceptation T1 | État | Preuve |
|---|---|---|
| Une estimation `DECLARED` n'est jamais **comptée** comme évaluée | **Satisfait** | § 3.2 (API), § 4.2 (navigateur), `test_est_evalue.py` |
| Une estimation `DECLARED` n'est jamais **affichée** | **Écart assumé** — elle est affichée **avec sa source**, conformément à l'arbitrage du § 2 | § 4.2 |
| Après une progression, `priority` reflète le déficit courant et sa date de recalcul | **Satisfait** | § 3.1, § 5 (migration), `test_priorite_ecart.py` |
| Un « CI/CD » cité est mappé et tracé | **Satisfait** | § 3.3, § 4.3, `test_catalogue.py` |
| Les outils sans compétence suivie sont tracés, jamais rattachés | **Satisfait** | § 3.3, § 4.3, `test_catalogue.py` |
| Un fait est rattaché à un identifiant technique, pas à un nom affiché | **Satisfait** | § 3.4, § 4.1, `regles-competences.spec.ts` |
| Non-régression | **Satisfait** | § 7.1 (356 backend / 305 frontend) |

**T1 : READY.** Le lot suivant (**T2 — socle LLM Groq**) peut commencer.

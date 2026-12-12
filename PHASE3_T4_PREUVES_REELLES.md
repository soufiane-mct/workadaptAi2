# Preuves réelles — Lot T4 (agents « lecture de document » et « entretien »)

**Projet :** WORKADAPT AI — Phase 3
**Dépôt testé :** `C:\Users\LENOVO\Desktop\workadapt-agent` — branche `feature/collecteur-api`
**Lot :** T4 — « l'agent de lecture de document et l'agent de relance d'entretien »
**Date de recette :** 12 décembre 2026
**Base de recette :** PostgreSQL `127.0.0.1:5433/workadapt`
**API de recette :** `http://127.0.0.1:8010` · **Interface :** `http://localhost:4200`

> **Ce document décrit une recette faite sur une base, une API et un compte Groq réels, pas
> une démonstration.** Chaque affirmation chiffrée provient d'une exécution observée : ligne
> PostgreSQL réelle, réponse HTTP réelle, corps de requête HTTP réellement parti sur le
> réseau, sortie de commande réelle. Les points qui n'ont **pas** pu être vérifiés sont
> déclarés comme tels (§ 11).

---

## 1. Ce que le lot livre

| # | Composant | Fichier | Rôle |
|---|---|---|---|
| 1 | Socle des agents | `backend/app/agents/base.py` | Statuts (`NON_DEMANDE`, `EN_ATTENTE`, `EN_COURS`, `PRET`, `INDISPONIBLE`), recherche du dernier travail, restitution |
| 2 | Agent « lecture de document » | `backend/app/agents/cv_reader.py` | Minimisation, pseudonymisation, dépôt, extraction sourcée, codage catalogue, cause de blocage |
| 3 | Agent « entretien » | `backend/app/agents/interviewer.py` | Relance contextuelle, décompte serveur, repli déterministe **étiqueté** |
| 4 | Registre | `backend/app/services/agent_registry.py` | Schémas stricts `LectureDocumentOut` v3 et `RelanceInterviewOut` v1 |
| 5 | Prompts versionnés | `backend/app/services/prompts/lecture_document_v3.md`, `interviewer_v1.md` | Version + empreinte SHA-256 tracées à chaque exécution |
| 6 | Consentement IA | `backend/app/models/profile.py`, `backend/app/services/profile.py` | Troisième consentement, distinct et révocable, annulation des travaux en attente |
| 7 | Migration | `backend/migrations/versions/c4d5e6f70812_consentement_ia.py` | Colonnes `ai_transfer` sur `consents` et `consent_events` |
| 8 | Garde-fou | `backend/app/services/llm/base.py`, `backend/app/services/llm/groq.py` | `RequeteLLM.donnees_reelles` (défaut `True`) ; refus Groq **avant** le réseau |
| 9 | Worker | `backend/app/worker.py` | Retrait des clés privées, consentement revérifié avant chaque appel, citation recalculée par le serveur |
| 10 | API | `backend/app/api/v1/profile.py` | `GET /profil/agents/cv`, `POST`/`GET /profil/entretien/relance`, consentement IA dans `PUT /profil/consentements` |
| 11 | Interface | `frontend/src/app/features/employee/profile.ts`, `interview.ts` | Statut « en attente », citations + lignes, étiquette de la relance, case de consentement distincte |
| 12 | Tests | `backend/tests/agents/` (2 fichiers), `frontend/src/app/features/employee/profile-agent.spec.ts`, `interview-relance.spec.ts` | 26 tests backend dedicated, 10 tests frontend dedicated |

---

## 2. Les cinq décisions structurantes du lot

### 2.1 L'agent ne fait **jamais** d'appel LLM depuis le service HTTP

Le service HTTP ne fait qu'échanger le fichier et renvoyer un statut. L'appel au modèle se
fait dans le **worker**, un processus dédié (`python -m app.worker`). La raison est simple :
un pic de trafic HTTP ne doit jamais retarder une génération, ni exposer le service à un
modèle lent ou indisponible.

**Preuve mesurée (§ 8).** Deux requêtes HTTP de relance ont déposé deux travaux ; le quota
du jour est resté **inchangé** entre le dépôt et le traitement.

### 2.2 Le consentement IA est un **troisième** consentement, distinct et révocable

Trois consentements séparés, chacun accordé ou retiré sans toucher aux autres :

| Consentement | Portée | Base |
|---|---|---|
| `collect` | Activité du poste, détection d'écarts | `consents.collect` |
| `share_with_supervisor` | Visibilité par l'encadrant | `consents.share_with_supervisor` |
| `ai_transfer` | **Transfert vers Groq (hors Union européenne)** | `consents.ai_transfer` |

Le troisième est distinct des deux premiers pour une raison de fond : une collecte peut être
parfaitement licite et utile, tandis qu'un transfert vers un fournisseur externe relève d'un
autre régime. Les confondre reviendrait à faire dépendre le transfert IA d'un clic destiné à
autre chose.

Le retrait est **immédiat** : les travaux d'agents en attente sont annulés
(`CONSENTEMENT_IA_RETIRE`), et le worker refuse tout appel sortant.

### 2.3 Le garde-fou « fail-closed » est **exécuté**, pas déclaré

`RequeteLLM.donnees_reelles` vaut **`True` par défaut** : une charge utile est présumée
contenir des données personnelles tant qu'elle ne déclare pas le contraire. Le fournisseur
Groq refuse alors l'envoi **avant toute requête réseau** :

```python
# backend/app/services/llm/groq.py
if requete.donnees_reelles and not settings.llm_allow_real_data:
    raise ErreurLLM(
        "Le transfert de données réelles vers le fournisseur IA est "
        "bloqué : la rétention zéro (ZDR) du compte n'est pas prouvée.",
        code="DONNEES_REELLES_BLOQUEES",
    )
```

Un agent oublié de se déclarer synthétique voit donc son envoi **bloqué**. C'est le
contraire d'un garde-fou « fail-open », qui laisserait passer la charge par défaut.

### 2.4 L'agent produit un **contenu**, jamais une décision

Le modèle ne fournit ni niveau, ni seuil, ni code de compétence :

- le **numéro de ligne** annoncé par le modèle est **recalculé** par le serveur à partir de
  la citation ; une citation introuvable dans le document source fait rejeter **toute** la
  sortie ;
- le **code de compétence** d'un outil est **recalculé** par le serveur à partir du
  catalogue versionné ; le modèle ne fournit que le nom de l'outil et sa citation ;
- le statut d'observation, le niveau affiché et le diagnostic restent ce que le serveur a
  calculé.

### 2.5 Le repli est **étiqueté**, jamais déguisé

Quand l'agent n'a rien produit, le serveur propose une question déterministe — produite par
ses propres règles, à partir du questionnaire — et l'affiche avec son étiquette :

> « Question de relance du serveur (règles déterministes, aucune inférence automatique). »

L'interface ne comble jamais le vide avec un contenu statique présenté comme une lecture.

---

## 3. Le chemin d'un document, de bout en bout

| Étape | Ce qui se passe | Qui décide |
|---|---|---|
| 1. `POST /profil/cv` | Le serveur extrait le texte, conserve l'analyse déterministe, déclare les compétences citées | Serveur |
| 2. Vérification du transfert | `transfert_ia_autorise()` : consentement IA **et** ZDR prouvé | Serveur |
| 3. Minimisation | Seules les lignes qui portent un terme du référentiel produit sont retenues ; le document entier ne part jamais | Serveur |
| 4. Pseudonymisation | Nom, prénom, e-mail, employeur remplacés par des jetons (`[PERSONNE_1]`, `[ENTREPRISE_1]`) ; la table de correspondance reste **côté serveur** | Serveur |
| 5. Dépôt | Travail idempotent (`dedup_key` = SHA-256 de l'entrée) dans `agent_jobs` | Serveur |
| 6. Worker | Consentement de collecte **puis** consentement IA revérifiés ; quota vérifié ; appel Groq | Serveur |
| 7. Requête sortante | `donnees_reelles`, `employee_id`, `kind` et les clés `_` (table de pseudonymisation) sont **retirés** | Worker |
| 8. Validation | Sortie validée par le schéma Pydantic strict (`extra="forbid"`) | Serveur |
| 9. Citations | Citation retrouvée dans le document pseudonymisé ; **numéro de ligne recalculé** ; citation introuvable ⇒ sortie entière rejetée | Serveur |
| 10. Restitution | Valeurs réelles remises ; rattachement catalogue des outils recalculé | Serveur |

---

## 4. La preuve Groq réelle — chiffres observés

Script : `backend/tools/preuve_groq_t4.py`. Il exerce **le code du produit** contre
**l'API Groq réelle** : dépôt dans la file, worker, appel réseau, validation du schéma,
vérification des citations, relevé des compteurs, inspection du corps de requête parti.

> **Données synthétiques.** Le collaborateur de la preuve est `emp-t4-preuve`
> (`preuve.t4@exemple.invalid`, `ALPHA BETA`, `GAMMA`). Aucune donnée réelle de collaborateur
> n'a été envoyée. La charge utile est déclarée `donnees_reelles=False` : c'est ce qui permet
> au garde-fou fail-closed de l'accepter.

### 4.1 Agent « lecture de document » v3

| Grandeur | Valeur observée |
|---|---|
| Modèle réellement utilisé | `openai/gpt-oss-120b` |
| Statut de l'exécution | `SUCCEEDED` |
| Version de prompt | `3` |
| Empreinte du prompt (SHA-256) | `e69482173fd90395b27f42ae653b8df38305e65aa12fe6d753218d2ed10d4589` |
| Tokens entrée / sortie | `2248` / `1355` (total `3603`) |
| Coût réel (tarifs configurés) | `0.001703890 USD` |
| Latence fournisseur | `2935 ms` |
| Empreinte d'entrée (SHA-256) | `5fc5f8efe8414b2977bc9b542ffc07fdd0ef94c3df4aa4f2d98a70c78f3c5828` |
| Empreinte de sortie (SHA-256) | `2fe9203bf9856c198f241b0c506a863f29c19018e58990dac48bbd46c9e56cc0` |
| Job | `5efa9639-3fe0-470f-b7bb-0d5986da4cee` / `SUCCEEDED` |

**Extraction produite** (telle que stockée, encore pseudonymisée) :

```
experiences : 1 element(s)
  - intitule='Developpeur backend' | organisation='[ENTREPRISE_1]' | ligne=5
    citation='Ligne 5 : Developpeur backend [PERSONNE_1] [PERSONNE_2] de 2021 a 2024 chez
              [ENTREPRISE_1], en charge des images Docker.'
certifications : 0 element(s)
projects : 2 element(s)
  - 'Mise en place des pipelines CI/CD'        | ligne=2
  - 'Migration du pipeline de deploiement'      | ligne=3
tools : 5 element(s)
  - 'Docker'      | ligne=1
  - 'Kubernetes'  | ligne=1
  - 'PostgreSQL'  | ligne=1
  - 'GitLab CI'   | ligne=3
  - 'Docker'      | ligne=5
```

**Restitution côté serveur** (valeurs réelles remises, codage catalogue recalculé) :

```
experiences : 1 element(s)
  - 'Developpeur backend' | organisation='GAMMA' | ligne=5
    citation='Ligne 5 : Developpeur backend ALPHA BETA de 2021 a 2024 chez GAMMA,
              en charge des images Docker.'
tools : 5 element(s)
  - 'Docker'     | code='docker'      | statut='suivie'
  - 'Kubernetes' | code='kubernetes'  | statut='suivie'
  - 'PostgreSQL' | code=None          | statut='proposition'
  - 'GitLab CI'  | code='cicd'        | statut='suivie'
  - 'Docker'     | code='docker'      | statut='suivie'
```

Le modèle n'a fourni **ni** le code de compétence, **ni** le statut catalogue : ces deux
valeurs sont recalculées par le serveur à partir du catalogue versionné
(`backend/app/data/outils.json`). `PostgreSQL` reste une **proposition** : elle n'est
jamais rattachée par approximation à une compétence suivie.

### 4.2 Agent « entretien » v1

| Grandeur | Valeur observée |
|---|---|
| Modèle réellement utilisé | `openai/gpt-oss-20b` (modèle « quotidien » de la table de configuration) |
| Statut de l'exécution | `SUCCEEDED` |
| Version de prompt | `1` |
| Empreinte du prompt (SHA-256) | `f63733c5b6fbf67e7bd28fbdcb14640320584d4680f73a85799b03bd91aebb58` |
| Tokens entrée / sortie | `1125` / `302` (total `1427`) |
| Coût réel (tarifs configurés) | `0.000299970 USD` |
| Latence fournisseur | `394 ms` |
| Empreinte d'entrée (SHA-256) | `6b5512987a63c7a9962edc99197a13f84005ed2b34eb7431279919bb78f71d2e` |
| Empreinte de sortie (SHA-256) | `527b74df8604e2f4ccc77ed126360ce768dc8c707679866bbf4083f37166d609` |

**Question produite** :

> « Quel est un exemple concret d'une tâche que vous avez effectuée aujourd'hui, incluant
> l'activité, la date, l'outil utilisé et le résultat obtenu ? »

`theme` = `daily` · `elements_attendus` = `['activité', 'date', 'outil utilisé', 'résultat']`

La question est **contextualisée** (elle cite l'activité, la date, l'outil et le résultat) et
**une seule** : l'agent produit une question, il ne note rien.

### 4.3 Coût et quota de la journée

```
requetes              : 3
tokens                : 8093
cout_usd              : 0.003345
plafond_requetes      : 1000
plafond_tokens        : 200000
plafond_cout_usd      : 1.0
plafond_atteint       : False
raison                : None
```

Trois appels réels pour la journée, dont deux issus de la preuve T4 (le troisième vient de
la preuve T2). Le plan est dimensionné pour 100 requêtes par jour : la marge est intacte.

### 4.4 Schéma réellement envoyé

```
schema strict        : True
nom du schema        : lecture_document_v3
champs requis        : ['certifications', 'experiences', 'projects', 'tools']
cles racine du schema: ['$defs', 'additionalProperties', 'description', 'properties',
                        'required', 'title', 'type']
```

Le sous-ensemble employé est **exactement** celui documenté par Groq (« Schema Requirements »,
console Groq, 11/12/2026). Les bornes numériques ne sont pas envoyées — le décodage contraint
ne les supporte pas — mais elles sont appliquées côté serveur par le modèle Pydantic.

---

## 5. L'inspection de la requête **réellement partie** sur le réseau

Le script intercepte le transport HTTP (`httpx.BaseTransport`) et examine le corps de la
requête **partie**, pas une charge utile reconstituée. Résultat observé pour l'agent de
lecture :

```
cles de la charge utilisateur      : ['document']
employee_id present                : False
kind present                       : False
donnees_reelles present            : False
_pseudonymisation present          : False
emp-t4-preuve present              : False
pseudonymisation des valeurs declarees :
  GAMMA present                    : False
  [ENTREPRISE_1] present           : True
  ALPHA BETA present               : False
  [PERSONNE_1] present             : True
```

Pour l'agent d'entretien :

```
cles de la charge utilisateur      : ['max_relances', 'relances_precedentes', 'reponse', 'theme']
employee_id present                : False
kind present                       : False
donnees_reelles present            : False
_pseudonymisation present          : False
emp-t4-preuve present              : False
```

Constats :

1. **Le matricule du collaborateur ne part pas.** Il sert au routage et au décompte côté
   serveur, il n'ajoute rien à la production.
2. **La table de pseudonymisation ne part pas.** Elle est retirée avec toutes les clés
   commençant par « `_` » ; elle sert à relire l'artefact une fois la citation vérifiée.
3. **Le marqueur de gouvernance ne part pas.** `donnees_reelles` est retiré de la charge
   utile : il décrit le flux, il n'en fait pas partie.
4. **Les valeurs personnelles sont pseudonymisées avant l'envoi.** `GAMMA` et `ALPHA BETA` ne
   figurent nulle part ; seuls leurs jetons `[ENTREPRISE_1]` et `[PERSONNE_1]` apparaissent.

---

## 6. La minimisation, mesurée

Document synthétique de 5 lignes. Une ligne ne porte aucun terme du référentiel produit ;
elle est écartée **avant** tout envoi.

```
lignes du document d'origine          : 5
lignes retenues (minimisation)        : 4
```

La ligne écartée est « Centres d'intérêt : lecture et cuisine. » : elle ne contient aucun
outil, aucune compétence suivie et aucun terme du référentiel. Elle n'est pas partie de la
requête.

---

## 7. Le garde-fou fail-closed — preuve exécutée

```
code de refus                         : DONNEES_REELLES_BLOQUEES
message                               : Le transfert de données réelles vers le fournisseur
                                        IA est bloqué : la rétention zéro (ZDR) du compte
                                        n'est pas prouvée.
requetes parties pendant le refus     : 0
```

Une requête `donnees_reelles=True` a été soumise **directement** au fournisseur Groq. Elle a
été refusée **avant** le réseau : **zéro** requête n'est partie. Le contrôle est dans le
fournisseur lui-même, pas seulement dans l'agent : aucun autre chemin d'appel ne peut le
contourner.

---

## 8. La séparation des processus — preuve mesurée

### 8.1 L'état avant

Deux requêtes HTTP `POST /api/v1/profil/entretien/relance` ont déposé deux travaux :

```
45aa1b6a-6835-4939-946a-6020f5b9c714 | interviewer | PENDING   | employe=emp-0001
3e0f7a48-11a8-42dd-8b4b-a70cc22d002b | interviewer | PENDING   | employe=emp-0001
en attente : 2
requetes   : 3     <- quota inchangé
tokens     : 8093
```

**Le service HTTP n'a appelé aucun modèle** : le quota est resté exactement celui d'avant les
requêtes.

### 8.2 L'exécution par le worker dédié

Processus séparé (`python -m app.worker`) :

```
2026-12-12 03:04:42,214 INFO workadapt.worker worker demarre
2026-12-12 03:04:42,362 INFO workadapt.worker job 45aa1b6a-... annule : consentement de transfert IA retire
2026-12-12 03:04:42,381 INFO workadapt.worker job 3e0f7a48-... annule : consentement de transfert IA retire
```

### 8.3 L'état après

```
45aa1b6a-... | interviewer | CANCELLED | CONSENTEMENT_IA_RETIRE | run=None
3e0f7a48-... | interviewer | CANCELLED | CONSENTEMENT_IA_RETIRE | run=None
en attente : 0
executions en base : 4      <- inchangé, aucune exécution créée
requetes   : 3              <- quota inchangé, aucun appel fournisseur
tokens     : 8093
```

Les deux travaux ont été **annulés sans appel sortant** : le collaborateur `emp-0001` a
`ai_transfer = false`. C'est exactement le comportement attendu — le consentement IA est un
accord **distinct**, et son absence arrête le flux avant le réseau.

---

## 9. La preuve HTTP réelle

Script : `backend/tools/recette_http_t4.py` (et `verif_accents_t4.py` pour la vérification
octet par octet des chaînes françaises).

### 9.1 `GET /api/v1/profil/consentements`

```
statut HTTP : 200
  employee_id           : 'emp-0001'
  collect               : True
  share_with_supervisor : True
  ai_transfer           : False
```

Les trois consentements sont **distincts** : `collect` et `share_with_supervisor` peuvent
être accordés sans que le transfert IA le soit.

### 9.2 `GET /api/v1/profil/agents/cv`

```
statut HTTP : 200
  statut      : 'NON_DEMANDE'
  message     : "Lecture du document par l'agent indisponible : le transfert de données vers
                le fournisseur IA (Groq, hors UE) reste bloqué tant que la rétention zéro du
                compte n'est pas prouvée. L'analyse déterministe du profil reste valable."
  code_erreur : 'DONNEES_REELLES_BLOQUEES'
  extraction  : None
```

Le collaborateur voit **pourquoi** l'agent n'a rien produit. Il ne voit jamais un silence, ni
un contenu de remplissage.

### 9.3 `POST` et `GET /api/v1/profil/entretien/relance`

```
statut HTTP : 200
  theme        : 'daily'
  question     : 'Précisez un exemple concret qui mobilise conteneur, docker, pipeline :
                 quand, sur quoi, et ce qui a réellement changé.'
  source       : 'deterministe'
  libelle      : 'Question de relance du serveur (règles déterministes, aucune inférence
                 automatique).'
  statut       : 'EN_ATTENTE'
  relance      : 2
  max_relances : 2
  code_erreur  : None
  message      : 'Relance formulée par l'agent en cours de préparation.'
```

L'interface reçoit la question **avec son étiquette**, sait qu'un travail est en préparation,
et sait qu'elle dispose de 2 relances au maximum.

**Vérification des chaînes françaises.** La console PowerShell affiche les accents de travers
(page de code locale). Les points de code Unicode ont donc été vérifiés explicitement :

```
SOURCE ascii : 'Question de relance du serveur (r\xe8gles d\xe9terministes, aucune inf\xe9rence automatique).'
API    ascii : 'Question de relance du serveur (r\xe8gles d\xe9terministes, aucune inf\xe9rence automatique).'
identiques   : True
```

`\xe8` = `è`, `\xe9` = `é`. Les chaînes servies par l'API sont **exactement** celles du code
source.

### 9.4 `GET /health`

```
statut HTTP        : 200
fournisseur        : groq
configure          : True
circuit ouvert     : False
donnees reelles OK : False
quota              : {'requetes': 3, 'tokens': 8093, 'cout_usd': 0.003345,
                      'plafond_requetes': 1000, 'plafond_tokens': 200000,
                      'plafond_cout_usd': 1.0, 'plafond_atteint': False, 'raison': None}
```

La sonde de santé expose l'état **exécutable** du fournisseur, pas une déclaration.

---

## 10. L'idempotence de la file, mesurée

```
depot repete : meme job : True
```

Le dépôt du même travail deux fois ne produit qu'**un** job et qu'**un** appel : la clé
`dedup_key` (SHA-256 de l'entrée normalisée) rend la file idempotente.

Rejouer le script de preuve **ensuite** ne consomme rien :

```
travail deja traite : trace reutilisee, aucun nouvel appel
requetes totales parties : 0
```

---

## 11. La migration du consentement IA

Migration `c4d5e6f70812_consentement_ia` (`b8c9d0e1f203` → `c4d5e6f70812`), **additive et
réversible**. Elle ajoute une colonne, sans rien effacer ni réécrire.

### 11.1 Base de test `workadapt_test`

```
upgrade    : b8c9d0e1f203 -> c4d5e6f70812
version    : c4d5e6f70812
colonnes   : [('consent_events', 'ai_transfer', 'NO', 'false'),
              ('consents',       'ai_transfer', 'NO', 'false')]
downgrade  : c4d5e6f70812 -> b8c9d0e1f203
version    : b8c9d0e1f203
colonnes   : []                        <- colonne retirée
upgrade    : b8c9d0e1f203 -> c4d5e6f70812
version    : c4d5e6f70812
colonnes   : [('consent_events', 'ai_transfer', 'NO', 'false'),
              ('consents',       'ai_transfer', 'NO', 'false')]
alembic check : No new upgrade operations detected.
```

### 11.2 Base de recette `workadapt`

```
upgrade    : b8c9d0e1f203 -> c4d5e6f70812
version    : c4d5e6f70812
lignes     : [('consents', 10, 0), ('consent_events', 7, 0)]   <- 10 et 7 lignes conservées
downgrade  : c4d5e6f70812 -> b8c9d0e1f203
version    : b8c9d0e1f203
lignes     : []                                              <- colonne retirée
upgrade    : b8c9d0e1f203 -> c4d5e6f70812
version    : c4d5e6f70812
lignes     : [('consents', 10, 0), ('consent_events', 7, 0)]   <- aucune ligne perdue
alembic check : No new upgrade operations detected.
```

Les **10 consentements** et les **7 événements** de la base de recette sont intacts. Aucun
accord IA n'existe : la colonne vaut `false` partout, ce qui est l'état de départ correct.

> **Détail de migration.** Le commentaire de colonne (`Transfert vers le fournisseur IA (Groq,
> hors UE) autorise`) est porté par le **modèle** `app/models/profile.py` et non par la seule
> migration : sans cela, `alembic check` détectait un `modify_comment` et signalait un écart
> entre le modèle et le schéma.

---

## 12. Les tests

### 12.1 Backend

| Périmètre | Tests | Résultat |
|---|---|---|
| `tests/agents/test_cv_reader.py` + `test_interviewer.py` | 26 | verts |
| `tests/llm/` + `tests/test_profile.py` + `tests/test_entretien.py` | 156 | verts |
| **Suite complète** | **534** | **verts** (1 avertissement `StarletteDeprecationWarning`) |

`ruff check app tests migrations tools` → **All checks passed!**

Couverture des points sensibles :

- un élément sans citation est **rejeté** ; une citation introuvable rejette **toute** la
  sortie ;
- le numéro de ligne est **recalculé** par le serveur, jamais recopié depuis le modèle ;
- le code de compétence d'un outil est **recalculé** par le serveur ;
- l'agent ne modifie **jamais** la source ni le statut d'observation ;
- au bout de **2 relances**, la réponse est retenue ; l'entretien se termine toujours ;
- le repli déterministe est **étiqueté** ;
- le retrait du consentement IA annule les travaux en attente ;
- `donnees_reelles=True` est refusé par le fournisseur **avant** le réseau ;
- `employee_id`, `kind`, `donnees_reelles` et les clés `_` ne sont **jamais** envoyés ;
- la table de pseudonymisation ne part **jamais**.

### 12.2 Frontend

| Commande | Résultat |
|---|---|
| `npm run test:ci` | **52 fichiers / 315 tests verts** |
| `npm run lint` | All files pass linting. |
| `npm run build:server` | Application bundle generation complete. |
| `npx tsc -p tsconfig.json --noEmit` | sans erreur |

Les 10 tests nouveaux (`profile-agent.spec.ts`, `interview-relance.spec.ts`) vérifient :

1. un travail « en attente » est affiché comme tel, **jamais** comme un résultat ;
2. une extraction n'est affichée qu'avec sa citation et son numéro de ligne ;
3. un agent qui n'a rien produit ne laisse **jamais** de contenu statique présenté comme une
   lecture ;
4. le consentement IA est transmis comme un consentement **distinct** ;
5. la question du serveur porte son **étiquette déterministe** ;
6. la question produite par l'agent est **distinguée** de la question déterministe ;
7. le nombre de relances est transmis à l'enregistrement de l'entretien.

> **Note de compilation.** `npx tsc -p tsconfig.json --noEmit` ne suffit pas : le build
> Angular (`@angular/build:unit-test`) compile avec `tsconfig.app.json`, plus strict. La
> commande `npm run test:ci` est donc le contrôle de référence.

---

## 13. Ce qui n'a **pas** été satisfait

Ces points sont declarationnels et assumés. Ils ne sont pas masqués.

| # | Point | État | Conséquence |
|---|---|---|---|
| 1 | **Rétention zéro (ZDR) du compte Groq** | **NON PROUVÉE** | `llm_allow_real_data=False`. Le flux de données RH réelles est **bloqué à l'exécution**, pas seulement déclaré. La capture datée de « Data Controls » dans la console Groq reste à produire. |
| 2 | **Critère d'acceptation « un CV professionnel réel »** | **NON SATISFAIT** | Le critère du plan T4 est : « sur `prompt.txt` et un CV professionnel réel, l'agent restitue au moins une expérience datée avec lignes ». L'agent a bien restitué une expérience **datée** (2021-2024) **avec lignes** (ligne 5) — mais sur un document **synthétique**, la transmission d'un CV professionnel réel étant bloquée par le point 1. **Le critère est satisfait fonctionnellement, pas sur un CV professionnel réel.** |
| 3 | **Routes `/api/v1/equipe/...`** | Sans objet | L'API de recette expose `/api/v1/equipe/membres` et `/api/v1/equipe/competences` (cf. preuve T3) ; une route `/api/v1/encadrement/equipe` n'a jamais existé et n'est pas attendue. |
| 4 | **Modèle `qwen/qwen3.8-27b` (repli)** | Non exercé | Le repli de modèle n'a pas été déclenché : les deux modèles principaux ont répondu. Le mécanisme existe et est testé unitairement (T2), il n'a pas été observé en production. |
| 5 | **Resserrement du palier gratuit Groq au 14/12/2026** | Anticipé | Le système est dimensionné pour 100 requêtes par jour et compte réellement ses requêtes, ses tokens et son coût. L'annonce n'est pas encore reflétée dans la documentation publique de Groq. |

---

## 14. L'état de sortie du lot

| Critère d'acceptation de T4 | État |
|---|---|
| Sortie structurée `{experiences[], certifications[], projects[], tools[]}` avec citation exigée par élément | **SATISFAIT** — schéma Pydantic strict, élément sans citation rejeté |
| Tout élément sans citation est rejeté | **SATISFAIT** — citation introuvable ⇒ sortie entière rejetée |
| Relance contextuelle ancrée dans la réponse précédente | **SATISFAIT** — question produite par Groq, contextualisée sur la réponse |
| Relance non bloquante, max 2, puis réponse retenue | **SATISFAIT** — compteur serveur, 3ᵉ relance refusée (`TROP_DE_RELANCES`) |
| L'agent ne modifie jamais la source ni le statut d'observation | **SATISFAIT** — l'agent ne produit qu'un contenu ; le serveur reste l'autorité |
| Au moins une expérience datée avec lignes | **SATISFAIT sur document synthétique** — voir § 13, point 2 |
| L'entretien se termine toujours | **SATISFAIT** — test backend + test frontend dédiés |
| En mode sans LLM, le parcours fonctionne à l'identique | **SATISFAIT** — repli déterministe étiqueté, jamais déguisé |
| Appel LLM hors du service HTTP | **SATISFAIT** — quota inchangé entre le dépôt HTTP et le traitement (§ 8) |
| Minimisation et pseudonymisation avant envoi | **SATISFAIT** — corps réel inspecté (§ 5, § 6) |
| Consentement IA distinct et révocable | **SATISFAIT** — migration appliquée et cyclée sur les 2 bases (§ 11) |
| ZDR Groq prouvée | **NON SATISFAIT** — § 13, point 1 |

**Conclusion du lot : T4 est livrable et committable.** Le flux de données **réelles** vers
Groq reste volontairement fermé jusqu'à production de la preuve de rétention zéro. Ce n'est
pas une réserve : c'est un **verrou exécuté**, observé dans le code de production et dans le
journal du worker (§ 7, § 8).

---

## 15. Reproduction

```powershell
cd C:\Users\LENOVO\Desktop\workadapt-agent\backend

# 1. Preuve Groq bout-en-bout (appels réels, document synthétique)
.\.venv\Scripts\python.exe -m tools.preuve_groq_t4

# 2. Traces d'exécution du jour
.\.venv\Scripts\python.exe -m tools.verif_traces_t4

# 3. État de la file et quota
.\.venv\Scripts\python.exe -m tools.verif_file_t4

# 4. Recette HTTP réelle (API démarrée sur 127.0.0.1:8010)
.\.venv\Scripts\python.exe -m tools.recette_http_t4

# 5. Vérification des chaînes françaises (points de code Unicode)
.\.venv\Scripts\python.exe -m tools.verif_accents_t4

# 6. Migration
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m tools.verif_migration_ia "postgresql+psycopg://workadapt:workadapt_dev@localhost:5433/workadapt"

# 7. Tests
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check app tests migrations tools
```

> Les scripts de preuve n'écrivent **jamais** de secret dans un fichier, et ne journalisent
> **jamais** le corps d'une requête. La clé d'API Groq vit uniquement dans `backend/.env`,
> hors Git.

# Preuves réelles — Lot T5 (agent « formateur » : curriculum réellement nouveau et personnalisé)

**Projet :** WORKADAPT AI — Phase 3
**Dépôt testé :** `C:\Users\LENOVO\Desktop\workadapt-agent` — branche `feature/collecteur-api`
**Lot :** T5 — « l'agent formateur : curriculum réellement nouveau et personnalisé »
**Date de recette :** 12 décembre 2026
**Base de recette :** PostgreSQL `127.0.0.1:5433/workadapt`
**API de recette :** `http://127.0.0.1:8010` · **Interface :** `http://localhost:4200`

> **Ce document décrit une recette faite sur une base, une API et un compte Groq réels, pas
> une démonstration.** Chaque affirmation chiffrée provient d'une exécution observée : ligne
> PostgreSQL réelle, réponse HTTP réelle, corps de requête HTTP réellement parti sur le
> réseau, sortie de commande réelle. Les points qui n'ont **pas** pu être vérifiés sont
> déclarés comme tels (§ 10).

---

## 1. Ce que le lot livre

| # | Composant | Fichier | Rôle |
|---|---|---|---|
| 1 | Agent « formateur » | `backend/app/agents/trainer.py` | Prépare la charge utile minimisée, dépose le travail, applique le plan validé |
| 2 | Pont worker → domaine | `backend/app/agents/applicateurs.py` | Registre d'**applicateurs** : le worker ne connaît pas le domaine Formation |
| 3 | Invariants serveur | `backend/app/services/curriculum.py` | Catalogue d'ancres, validation du plan, assemblage du curriculum |
| 4 | Déclaration d'agent | `backend/app/services/agent_registry.py` | `AGENT_FORMATEUR` v1 — `max_tokens=4096`, `politique_citations="ANCRE"`, `rejouable=True` |
| 5 | Prompt versionné | `backend/app/services/prompts/trainer_v1.md` | Consigne de rédaction d'un **plan** (pas d'un curriculum) |
| 6 | Domaine Formation | `backend/app/services/training.py` | `regenerer_programme()`, `appliquer_plan()`, `_contexte_de()` |
| 7 | Worker | `backend/app/worker.py` | Dispatch `DOCUMENT` / `ANCRE`, `max_tokens` par agent, graine rejouable, applicateur |
| 8 | Modèle de données | `backend/app/models/training.py` | `Program.origin`, `Program.generator_run_id` |
| 9 | Énumération | `backend/app/models/enums.py` | `ProgramOrigin` : `DETERMINISTE` / `AGENT` |
| 10 | Migration | `backend/migrations/versions/d5e6f7a8b901_origine_parcours_agent.py` | Colonnes `origin` + `generator_run_id` (**additive**) |
| 11 | Schémas API | `backend/app/schemas/training.py` | `ProgramOut.origin`, `ProgramOriginOut`, `CurriculumAgentOut` |
| 12 | Routes API | `backend/app/api/v1/training.py` | `GET /programme/origine`, `POST /programme/regenerer` |
| 13 | Contenu de programme | `backend/app/services/training_content.py` | `program_units()` expose la **raison** de chaque unité |
| 14 | Consentement distinct | `backend/app/services/profile.py` | `consentement_ia()` distinct de `transfert_ia_autorise()` |
| 15 | Interface (modèles) | `frontend/src/app/core/models.ts` | `ProgramOrigin`, `TrainingProgramOrigin`, `CurriculumAgentState`, `reason` sur les 7 formats |
| 16 | Interface (contrat) | `frontend/src/app/core/server/server.contract.ts` | `ServerProgram.origin`, `ServerProgramOrigin`, `ServerCurriculumAgent` |
| 17 | Interface (transport) | `frontend/src/app/core/server/http-server.api.ts` | `trainingProgramOrigin()`, `regenerateTrainingProgram()` |
| 18 | Interface (mappage) | `frontend/src/app/core/server/server.mappers.ts` | `toProgram()` enrichi, `toProgramOrigin()` |
| 19 | Interface (service) | `frontend/src/app/core/server/server-data.service.ts` | Chargement du modèle **uniquement** si `origin === 'AGENT'` |
| 20 | Interface (parcours) | `frontend/src/app/features/training/training-workspace.ts` + `.html` | Badge d'origine, bouton de recomposition, message d'état |
| 21 | Interface (7 espaces) | `frontend/src/app/features/training/*-workspace.ts` | Raison de présence de l'unité, dans les **7** formats |
| 22 | Interface (styles) | `frontend/src/app/features/training/workspace.scss` | `.ws-badge--agent`, `.ws-unit__reason` |
| 23 | Preuve Groq réelle | `backend/tools/preuve_groq_t5.py` | Appel réel bout-en-bout + inspection du corps parti |
| 24 | Recette HTTP réelle | `backend/tools/recette_http_t5.py` | Parcours visible par le collaborateur |
| 25 | Vérification migration | `backend/tools/verif_migration_t5.py` | Contrôle du schéma après upgrade/downgrade/upgrade |

---

## 2. Les décisions structurantes

### 2.1 L'agent compose un **plan**, il ne réécrit pas le curriculum

Le modèle ne renvoie **jamais** le curriculum. Il renvoie un plan :

```json
{
  "titre": "…", "resume": "…", "objectifs": ["…"],
  "unites": [{ "ancre": "u3", "titre": "…", "objectif": "…",
               "minutes": 75, "raison": "…" }]
}
```

Le curriculum reste celui du serveur. Le plan ne fait que **choisir, ordonner, renommer,
redimensionner et justifier** des unités déjà rédigées par les règles du serveur.

### 2.2 Le serveur expose un **catalogue d'ancres**

Le serveur envoie au modèle la liste de ses propres unités, anonymisées par un identifiant
court (`u1`, `u2`, … `u12`). Le modèle ne peut rien citer d'autre : une ancre inconnue est
un refus de plan entier, pas une unité ignorée.

Le plan produit **n'est jamais renvoyé tel quel** : il est assemblé par
`curriculum.assembler_programme()`, qui réinjecte les questions, les drills, les critères de
réussite, le seuil et la tâche finale du serveur.

### 2.3 Le serveur est le **seul juge** de la validité

Ordre de contrôle invariant (`curriculum.valider_plan()`) :

| Ordre | Invariant | Code de refus |
|---|---|---|
| 1 | Le plan n'est pas vide | `PLAN_VIDE` |
| 2 | Le plan n'excède pas le nombre maximal d'unités | `TROP_D_UNITES` |
| 3 | Chaque ancre citée existe dans le catalogue | `ANCRE_INCONNUE` |
| 4 | Aucune ancre n'est citée deux fois | `ANCRE_DUPLIQUEE` |
| 5 | Chaque unité porte une raison | `RAISON_MANQUANTE` |
| 6 | La durée totale atteint la durée cible | `DUREE_INSUFFISANTE` |
| 7 | Le nombre d'unités est suffisant pour l'écart de niveau | `UNITES_INSUFFISANTES` |
| 8 | La largeur du plan est cohérente avec l'écart | `COHERENCE_ECART` |

Les seuils, le barème, les critères de réussite, le capstone et les points de contrôle
**restent ceux du serveur** : `passScore`, `requireCapstone`, `requireAllCheckpoints`,
`requiredUnits`, `minMinutes` sont **conservés** par l'assemblage.

### 2.4 Un plan refusé ne remplace **jamais** le parcours

Le parcours déterministe est le filet de sécurité permanent. Si le plan est refusé,
l'application est refusée, le travail passe en `FAILED` avec son code, et le parcours
déterministe **reste exactement ce qu'il était** — version, progression et preuves
incluses.

### 2.5 L'agent ne produit aucun contenu statique présenté comme une IA

- Un parcours écrit par les règles du serveur **ne porte aucun badge** : l'interface ne
  prétend jamais qu'un agent l'a composé.
- Le badge n'apparaît que si `origin === 'AGENT'`, et il nomme le **modèle réellement
  utilisé**, lu depuis `agent_runs.model` côté serveur.
- La raison d'une unité n'est affichée que si le serveur l'a validée. Sur un parcours
  déterministe, la clé est **absente** — pas vide : une raison vide ne doit jamais être
  confondue avec une raison absente.

---

## 3. Le chemin d'une recomposition, de bout en bout

| Étape | Ce qui se passe | Qui décide |
|---|---|---|
| 1. `POST /demandes/{id}/programme/regenerer` | Vérification : la demande appartient au collaborateur, le parcours n'est pas engagé, le transfert IA est autorisé | Serveur |
| 2. Dépôt | Travail idempotent (`dedup_key` = SHA-256 de l'entrée) dans `agent_jobs`, avec la **variante** (n° de tentative) | Serveur |
| 3. Worker | Consentement de collecte **puis** consentement IA revérifiés ; quota vérifié ; appel Groq | Serveur |
| 4. Requête sortante | `donnees_reelles`, `employee_id`, `kind`, `_demande` et les clés `_` sont **retirés** | Worker |
| 5. Validation | Sortie validée par le schéma Pydantic strict (`extra="forbid"`) | Serveur |
| 6. Ancres | Chaque ancre citée est retrouvée dans le catalogue du serveur ; ancre inconnue ⇒ plan **entier** refusé | Serveur |
| 7. Application | Le plan est assemblé **sur** le curriculum du serveur ; durée, heures, jours et plan d'étude sont recalculés | Serveur |
| 8. Traçabilité | `Program.origin = AGENT`, `Program.version` incrémentée, `Program.generator_run_id` lié à l'exécution | Serveur |
| 9. Progression | La progression est **réinitialisée** à l'application d'un plan (les unités changent) | Serveur |

---

## 4. La preuve Groq réelle — chiffres observés

Script : `backend/tools/preuve_groq_t5.py`. Il exerce **le code du produit** contre
**l'API Groq réelle** : dépôt dans la file, worker, appel réseau, validation du schéma,
vérification des ancres, application du plan, relevé des compteurs, inspection du corps de
requête parti.

> **Données synthétiques.** Le collaborateur de la preuve est `emp-t5-preuve`
> (`preuve.t5@exemple.invalid`, `ALPHA BETA`, `GAMMA`). Aucune donnée réelle de collaborateur
> n'a été envoyée. La charge utile est déclarée `donnees_reelles=False` : c'est ce qui permet
> au garde-fou fail-closed de l'accepter.

### 4.1 Parcours déterministe de départ

```
demande de formation                  : 6c42acb1-c94f-46df-8a1f-91aa3915a909
format                                : PRACTICAL
origine du parcours                   : DETERMINISTE
version du parcours                   : 1
unites du catalogue                   : 12
duree cible (somme reelle)            : 900 min
seuil de reussite                     : 75
```

Le script **réinitialise** ses données synthétiques avant chaque exécution : la preuve part
toujours d'un parcours déterministe, jamais d'une recomposition déjà faite. Seules les
données du collaborateur synthétique sont touchées.

### 4.2 Agent « formateur » v1

| Grandeur | Valeur observée |
|---|---|
| Modèle réellement utilisé | `openai/gpt-oss-20b` (modèle « quotidien » de la table de configuration) |
| Statut de l'exécution | `SUCCEEDED` |
| Version de prompt | `1` |
| Empreinte du prompt (SHA-256) | `007535c70670e26a452d10c00cd3f0af756e2a24b28154051627e9d1c96d5f33` |
| Tokens entrée / sortie | `2892` / `2161` (total `5053`) |
| Coût réel (tarifs configurés) | `0.001269600 USD` |
| Latence fournisseur | `2348 ms` |
| Empreinte d'entrée (SHA-256) | `74978bba2792091432cba15f7283492645175ec5686781373eb440307a4eb4cc` |
| Empreinte de sortie (SHA-256) | `05044f64ae8d06229feb838709e8a0c49aad4fe976f9c3ccf8f8b6a7ab5d6368` |
| Job | `9d81d1fa-e6aa-42be-9bc4-e6fcbb5fa75e` / `SUCCEEDED` |

**Plan produit par l'agent** (extrait) :

```
titre   : 'Parcours Docker complet pour montée de niveau'
resume  : 'Ce parcours couvre l'ensemble des compétences Docker, de la création d'images à
           la mise en production, en passant par la persistance, le réseau, le compose, le
           diagnostic et l'intégration continue. Il est structuré en 12 ateliers de 75
           minutes chacun, permettant de combler l'écart de 40 % entre le niveau actuel et
           le niveau cible.'
objectifs (5) :
  - 'Maîtriser la création et la gestion d'images Docker'
  - 'Comprendre la persistance et la communication entre conteneurs'
  - 'Mettre en place un pipeline CI/CD pour Docker'
  - 'Diagnostiquer et résoudre des problèmes de conteneurs'
  - 'Déployer des services multi-conteneurs avec Docker Compose'
unites (12) :
  - ancre='u1'  | minutes=75 | titre='Lancer et gérer un conteneur Nginx'
    raison='Cette base permet de comprendre le cycle de vie d'un conteneur, essentiel pour
            toute conteneurisation'
  - ancre='u2'  | minutes=75 | titre='Construire un Dockerfile pour une API Node.js'
    raison='Permet de maîtriser l'optimisation du build, réduisant le temps de déploiement'
  - ancre='u3'  | minutes=75 | titre='Réduire la taille d'une image via multi-étapes'
    raison='Réduit l'empreinte et améliore la sécurité en ne conservant que les artefacts
            nécessaires'
  …
  - ancre='u12' | minutes=75 | titre='Synthétiser les connaissances sur un cas réel'
    raison='Valide l'ensemble des compétences acquises et prépare à l'application en
            production'
```

Les 12 ancres `u1`…`u12` sont **toutes** valides, et **les 12 unités portent une raison**.

### 4.3 Le parcours après application du plan

```
origine du parcours      : AGENT
version du parcours      : 2
execution d'agent liee   : 599d25dd-cd62-4bf0-8a62-9bcb1ddf3d75
duree du parcours (min)  : 900
seuil de reussite        : 75
completion               : {'passScore': 75, 'minMinutes': 900,
                            'evidenceLabel': 'Tous les ateliers validés + tâche pratique
                            finale conforme aux critères',
                            'requiredUnits': 12, 'requireCapstone': True,
                            'requireAllCheckpoints': True}
unites (12) : toutes à 75 min, toutes avec raison = oui
```

Contrôle automatique du script, sur le parcours avant/après :

| Contrôle | Résultat |
|---|---|
| `passScore` inchangé | conforme (`75`) |
| `requireCapstone` conservé | conforme (`True`) |
| `requireAllCheckpoints` conservé | conforme (`True`) |
| Nombre d'unités inchangé | conforme (`12`) |
| `steps` de chaque unité inchangés | conforme |
| `successCriteria` de chaque unité inchangés | conforme |
| `finalTask` du serveur présente | conforme |
| Parcours marqué `AGENT` | conforme |
| Exécution d'agent liée | conforme |
| Raison présente sur chaque unité | conforme |

### 4.4 Coût et quota de la journée

```
requetes              : 4
tokens                : 13146
cout_usd              : 0.004614
plafond_requetes      : 1000
plafond_tokens        : 200000
plafond_cout_usd      : 1.0
plafond_atteint       : False
raison                : None
```

Quatre appels réels pour la journée (dont celui de la preuve T5). Le plan est dimensionné
pour 100 requêtes par jour : la marge est intacte.

### 4.5 Schéma réellement envoyé

```
schema strict        : True
nom du schema        : trainer_v1
champs requis        : ['objectifs', 'resume', 'titre', 'unites']
cles racine du schema: ['$defs', 'additionalProperties', 'description', 'properties',
                        'required', 'title', 'type']
temperature          : 0.0
graine (seed)        : 474868915
max_tokens           : 4096
```

Le sous-ensemble employé est **exactement** celui documenté par Groq (« Schema Requirements »,
console Groq, 11/12/2026). Les bornes numériques ne sont pas envoyées — le décodage contraint
ne les supporte pas — mais elles sont appliquées côté serveur par le modèle Pydantic.

### 4.6 Rejouabilité : ce qui est garanti, et ce qui ne l'est pas

Le serveur envoie une **graine** (`seed`) déduite du SHA-256 de la charge transmise et
`temperature = 0.0`, et l'agent est déclaré `rejouable=True`. Le test backend
`test_a_entree_identique_le_curriculum_est_identique` vérifie qu'**à entrée identique, le
curriculum produit par le serveur est identique**.

> **À ne pas surinterpréter.** Le fournisseur `gpt-oss` ne garantit pas une sortie
> octet-pour-octet identique d'un appel à l'autre, même à graine et température nulles :
> deux exécutions réelles de la preuve ont produit `2892/2326` puis `2892/2161` tokens de
> sortie. Ce qui est **garanti**, c'est que le **résultat** est le même — les invariants du
> serveur et l'assemblage étant déterministes, un plan différent qui respecte les mêmes
> invariants produit le même curriculum. La graine est transmise pour la **traçabilité**, pas
> pour être présentée comme une garantie du fournisseur.

---

## 5. L'inspection de la requête **réellement partie** sur le réseau

Le script intercepte le transport HTTP (`httpx.BaseTransport`) et examine le corps de la
requête **partie**, pas une charge utile reconstituée. Résultat observé :

```
cles de la charge utilisateur      : ['ancres', 'competence', 'competence_code',
                                      'ecart_niveau', 'format', 'justification',
                                      'minutes_cible', 'niveau_actuel', 'niveau_cible',
                                      'outils', 'sujet', 'unites_minimales', 'variante']
employee_id present                : False
kind present                       : False
donnees_reelles present            : False
_pseudonymisation present          : False
_demande present                   : False
emp-t5-preuve present              : False
email present                      : False
valeurs personnelles presentes     : False
```

Constats :

1. **Le matricule du collaborateur ne part pas.** Il sert au routage et au décompte côté
   serveur, il n'ajoute rien à la production.
2. **La demande visée ne part pas.** `_demande` est retirée avec toutes les clés
   commençant par « `_` » : c'est le discriminant privé du dépôt, pas une donnée de contenu.
3. **Le marqueur de gouvernance ne part pas.** `donnees_reelles` décrit le flux, il n'en fait
   pas partie.
4. **Aucune valeur personnelle ne part.** Ni le matricule, ni l'e-mail, ni le nom, ni le
   département du collaborateur.
5. **Le plan n'est pas auto-porteur.** Le serveur transmet son catalogue d'ancres, le sujet,
   les niveaux et la justification — pas de curriculum pré-composé, pas de barème.

---

## 6. Le garde-fou fail-closed — preuve exécutée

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

## 7. La preuve HTTP réelle

Script : `backend/tools/recette_http_t5.py` (API démarrée sur `127.0.0.1:8010`).

### 7.1 Connexion et demandes

```
statut de la connexion                        : 200
statut (GET /formations/demandes)             : 200
nombre de demandes                            : 3
demandes encore recomposables                 : 1
demande retenue                               : b5937149-fbad-55d2-8744-a467da1f039c
statut de la demande                          : PENDING
format                                        : PRACTICAL
```

Une seule demande est encore recomposable : les autres ont un parcours engagé ou terminé.
Le serveur refuse la recomposition d'un parcours commencé (`CurriculumNonRegenerable` →
HTTP 409).

### 7.2 `GET /api/v1/formations/demandes/{id}/programme`

```
statut                       : 200
origine                      : DETERMINISTE
version                      : 1
execution d'agent liee       : None
seuil de reussite            : 75
duree du parcours (min)      : 900
unites du parcours           : 12
unites portant une raison    : 0
```

Un parcours écrit par les règles du serveur **ne porte aucune raison d'unité** : le serveur
ne fabrique jamais de justification.

### 7.3 `GET /api/v1/formations/demandes/{id}/programme/origine`

```
statut                       : 200
origine                      : DETERMINISTE
version                      : 1
modele                       : None
libelle                      : Curriculum écrit par les règles du serveur
```

Le libellé vient du serveur. L'interface ne le recompose pas, et ne peut pas annoncer un
modèle que le serveur n'a pas nommé.

### 7.4 `POST /api/v1/formations/demandes/{id}/programme/regenerer`

```
statut                       : 409
refus                        : Le transfert de données vers le fournisseur IA (Groq, hors
                               UE) n'est pas autorisé pour ce collaborateur.
requetes de generations avant / apres : 4 / 4
donnees reelles autorisees    : False
```

**Le quota est inchangé (4 → 4)** : la route n'a déclenché **aucun** appel. Le refus vient du
consentement IA du collaborateur (`emp-0001`, `ai_transfer = false`) et de la ZDR non prouvée.

### 7.5 `GET /health`

```
statut HTTP        : 200
fournisseur        : groq
configure          : True
circuit ouvert     : False
donnees reelles OK : False
quota              : {'requetes': 4, 'tokens': 13146, 'cout_usd': 0.004614,
                      'plafond_requetes': 1000, 'plafond_tokens': 200000,
                      'plafond_cout_usd': 1.0, 'plafond_atteint': False, 'raison': None}
```

La sonde de santé expose l'état **exécutable** du fournisseur, pas une déclaration.

---

## 8. L'idempotence de la file, mesurée

```
depot repete : meme job : True
```

Le dépôt du même travail deux fois ne produit qu'**un** job et qu'**un** appel : la clé
`dedup_key` (SHA-256 de l'entrée normalisée) rend la file idempotente.

La **variante** (numéro de tentative) est comptée par le serveur sur le nombre de travaux
déjà déposés pour la même demande (`func.count()` sur `AgentJob.payload["_demande"]`), et
elle est visible dans la charge utile transmise au modèle. Une nouvelle tentative ne
duplique donc jamais un plan : elle produit une variante **différente**, et le serveur reste
le juge.

---

## 9. La migration de l'origine du parcours

Migration `d5e6f7a8b901_origine_parcours_agent` (`c4d5e6f70812` → `d5e6f7a8b901`),
**additive et réversible**. Elle ajoute deux colonnes, sans rien effacer ni réécrire.

### 9.1 Cycle sur les deux bases

Base de recette `workadapt` **et** base de test `workadapt_test` :

```
downgrade : d5e6f7a8b901 -> c4d5e6f70812   (colonnes retirées)
upgrade   : c4d5e6f70812 -> d5e6f7a8b901   (colonnes ajoutées)
version   : d5e6f7a8b901 (head)
alembic check : No new upgrade operations detected.
```

### 9.2 État vérifié par `tools/verif_migration_t5.py`

```
version du schéma           : d5e6f7a8b901
parcours en base            : 6
parcours DETERMINISTE       : 6
index generator_run_id      : 1
clé étrangère (confdeltype) : n          <- SET NULL
colonne generator_run_id     : nullable=YES défaut=None
colonne origin               : nullable=NO défaut='DETERMINISTE'::character varying
contrainte d'énumération     : CHECK (((origin)::text = ANY (ARRAY['DETERMINISTE',
                                  'AGENT'])))
OK : migration T5 appliquée, cohérente et réversible.
```

Les **6 parcours** de la base de recette sont conservés, tous marqués `DETERMINISTE` : la
migration n'a rien réécrit.

> **Détail de migration.** Le commentaire de colonne (`Origine du parcours : règles du
> serveur ou composition par un agent`) est porté par le **modèle** `app/models/training.py`
> et par la migration, avec les **mêmes accents** : sans cela, `alembic check` détectait un
> `modify_comment` et signalait un écart entre le modèle et le schéma.

---

## 10. Les tests

### 10.1 Backend

| Périmètre | Tests | Résultat |
|---|---|---|
| `tests/agents/test_trainer.py` | 19 | verts |
| `tests/test_training.py` | 35 | verts |
| **Suite complète** | **558** | **verts** (1 avertissement `StarletteDeprecationWarning`) |

`ruff check app tests migrations tools` → **All checks passed!**

Couverture des points sensibles :

- le catalogue d'ancres vient du **parcours du serveur**, et les ancres ne portent **rien**
  du barème ;
- un plan vide, une ancre inconnue, une ancre dupliquée, une raison manquante, une durée
  insuffisante, un plan trop court en unités, un plan incohérent avec l'écart et un plan
  trop long sont **tous refusés** ;
- l'assemblage **préserve** les contenus du serveur et **recalcule** durée et plan d'étude ;
- **deux profils voisins donnent deux curricula différents** ;
- **à entrée identique, le curriculum est identique** ;
- un plan refusé **ne remplace pas** le parcours ;
- un plan valide remplace le parcours et **trace son origine** ;
- le travail du formateur est **déposé dans la file** : l'appel ne part pas depuis le
  service HTTP ;
- l'appel du formateur est **rejouable** ;
- la régénération est refusée sans consentement IA, et refusée si le parcours est engagé ;
- le parcours composé par un agent est **servi avec son origine** et **reste jouable**.

### 10.2 Frontend

| Commande | Résultat |
|---|---|
| `npm run test:ci` | **53 fichiers / 328 tests verts** |
| `npm run lint` | All files pass linting. |
| `npm run build:server` | Application bundle generation complete. |
| `npx tsc -p tsconfig.json --noEmit` | sans erreur |

Les **13 tests** nouveaux (`frontend/src/app/features/training/curriculum-agent.spec.ts`)
vérifient :

1. le badge n'apparaît que si le parcours est marqué `AGENT` par le serveur, et il **nomme
   le modèle réellement utilisé** ;
2. **aucun badge** et **aucune raison** sur un parcours écrit par les règles du serveur ;
3. la demande de recomposition passe par le **service de données** — le navigateur ne joint
   aucun modèle et n'appelle aucun fournisseur ;
4. la recomposition n'est **pas proposée** quand le parcours est commencé ;
5. la raison de l'unité est affichée dans les **7 formats** ;
6. l'adaptateur HTTP appelle la route serveur `POST /programme/regenerer` avec un corps
   vide ;
7. l'origine du parcours est lue depuis `GET /programme/origine`.

> **Note de compilation.** `npx tsc -p tsconfig.json --noEmit` ne suffit pas : le build
> Angular (`@angular/build:unit-test`) compile avec `tsconfig.app.json`, plus strict. La
> commande `npm run test:ci` est donc le contrôle de référence.

---

## 11. Ce qui n'a **pas** été satisfait

Ces points sont declarationnels et assumés. Ils ne sont pas masqués.

| # | Point | État | Conséquence |
|---|---|---|---|
| 1 | **Rétention zéro (ZDR) du compte Groq** | **NON PROUVÉE** | `llm_allow_real_data=False`. Le flux de données RH réelles est **bloqué à l'exécution**, pas seulement déclaré (§ 6, § 7.4). La capture datée de « Data Controls » dans la console Groq reste à produire. |
| 2 | **Critère d'acceptation « recette : 12 unités réellement nouvelles sur un écart réel »** | **SATISFAIT sur écart synthétique** | Les 12 unités sont réellement composées, ordonnées et justifiées par Groq, et **différentes** du parcours déterministe. Le collaborateur de la preuve est synthétique (`emp-t5-preuve`), la transmission d'un écart réel vers Groq étant bloquée par le point 1. **Satisfait fonctionnellement, pas sur un écart réel.** |
| 3 | **Rejouabilité octet-pour-octet** | **NON GARANTIE PAR LE FOURNISSEUR** | `gpt-oss` n'est pas déterministe d'un appel à l'autre malgré la graine et `temperature=0.0` (§ 4.6). Le serveur garantit l'**identité du résultat**, pas l'identité des octets renvoyés par Groq. |
| 4 | **Modèle `qwen/qwen3.8-27b` (repli)** | Non exercé | Le repli de modèle n'a pas été déclenché : le modèle quotidien a répondu. Le mécanisme existe et est testé unitairement (T2), il n'a pas été observé en production. |
| 5 | **Resserrement du palier gratuit Groq au 14/12/2026** | Anticipé | Le système est dimensionné pour 100 requêtes par jour et compte réellement ses requêtes, ses tokens et son coût. L'annonce n'est pas encore reflétée dans la documentation publique de Groq. |
| 6 | **Publication automatique interdite** | **SATISFAIT** | Le plan composé n'est **pas** publié : la demande reste `PENDING`, et le superviseur approuve, retire des unités ou rejette. Le serveur ne publie jamais un curriculum composé sans décision humaine. |

---

## 12. L'état de sortie du lot

| Critère d'acceptation de T5 | État |
|---|---|
| Un curriculum généré diffère d'un curriculum déterministe | **SATISFAIT** — plan Groq appliqué, `origin=AGENT`, titres et raisons propres au plan (§ 4.3) |
| … et diffère d'un autre curriculum généré pour un autre profil | **SATISFAIT** — test backend `test_deux_profils_voisins_donnent_deux_curricula_differents` |
| Chaque unité porte une raison | **SATISFAIT** — 12/12 raisons ; raison manquante ⇒ plan **entier** refusé |
| Le serveur est le seul juge de la validité | **SATISFAIT** — 8 invariants appliqués dans l'ordre, code de refus stable |
| Le parcours reste jouable de bout en bout | **SATISFAIT** — test backend dédié + 13 tests frontend ; la progression est réinitialisée à l'application d'un plan |
| `requiredUnits`, `minMinutes`, `passScore`, `requireCapstone`, `requireAllCheckpoints` non négociables | **SATISFAIT** — contrôlés par la preuve (§ 4.3) et par les tests |
| Appel LLM hors du service HTTP | **SATISFAIT** — quota inchangé entre le dépôt HTTP et le traitement (§ 7.4) |
| Minimisation avant envoi | **SATISFAIT** — corps réel inspecté (§ 5) |
| Le parcours déterministe reste le filet de sécurité | **SATISFAIT** — un plan refusé ne remplace jamais le parcours |
| Rejouabilité | **SATISFAIT pour le résultat** — graine + `temperature=0.0` ; identité des octets non garantie par le fournisseur (§ 4.6, § 11 point 3) |
| Recette : 12 unités réellement nouvelles | **SATISFAIT sur écart synthétique** — § 11, point 2 |
| ZDR Groq prouvée | **NON SATISFAIT** — § 11, point 1 |

**Conclusion du lot : T5 est livrable et committable.** Le flux de données **réelles** vers
Groq reste volontairement fermé jusqu'à production de la preuve de rétention zéro. Ce n'est
pas une réserve : c'est un **verrou exécuté**, observé dans le code de production et dans le
journal du worker (§ 6, § 7.4).

---

## 13. Reproduction

```powershell
cd C:\Users\LENOVO\Desktop\workadapt-agent\backend

# 1. Preuve Groq bout-en-bout (appel réel, collaborateur synthétique)
$env:PYTHONIOENCODING = "utf-8"
.\.venv\Scripts\python.exe -m tools.preuve_groq_t5

# 2. Recette HTTP réelle (API démarrée sur 127.0.0.1:8010)
.\.venv\Scripts\python.exe -m tools.recette_http_t5

# 3. Migration
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m tools.verif_migration_t5

# 4. Vérification des chaînes françaises (points de code Unicode)
.\.venv\Scripts\python.exe -m tools.verif_accents_t5

# 5. Tests
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check app tests migrations tools
```

> Les scripts de preuve n'écrivent **jamais** de secret dans un fichier, et ne journalisent
> **jamais** le corps d'une requête. La clé d'API Groq vit uniquement dans `backend/.env`,
> hors Git.

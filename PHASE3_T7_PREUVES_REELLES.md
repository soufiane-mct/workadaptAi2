# Preuves réelles — Lot T7 (agent « analyste » et inférence d'écart)

**Projet :** WORKADAPT AI — Phase 3
**Dépôt testé :** `C:\Users\LENOVO\Desktop\workadapt-agent` — branche `feature/collecteur-api`
**Lot :** T7 — « agent “analyste” quotidien + inférences d'écart »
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
| 1 | Agent « analyste » | `backend/app/agents/analyst.py` | Dépose l'analyse quotidienne **par organisation**, en lots de 15 écarts, et applique les inférences produites |
| 2 | Service d'inférence | `backend/app/services/inference.py` | Faits du fil permanent, divergence serveur, empreinte de contenu, validation, unicité, application |
| 3 | Domaine Analyse | `backend/app/services/analysis.py` | `inference_ecart()` : consomme l'inférence stockée quand elle vient d'un agent, rend sinon le texte **étiqueté** des règles du serveur |
| 4 | Déclaration d'agent | `backend/app/services/agent_registry.py` | `FaitCite`, `InferenceEcart`, `AnalystOutput` et `AGENT_ANALYSTE` v1 (`max_tokens=4096`, `politique_citations="FAIT"`, `cle_modele="quotidien"`, `rejouable=True`) |
| 5 | Prompt versionné | `backend/app/services/prompts/analyst_v1.md` | Consigne de rédaction, périmètre strict, exemple de format |
| 6 | Worker | `backend/app/worker.py` | Politique d'ancrage `FAIT`, `_controler_faits()`, déclenchement quotidien throttlé dans `boucle()` |
| 7 | Pont worker → domaine | `backend/app/agents/applicateurs.py` | Applicateur et gestionnaire d'incident de l'agent « analyste » |
| 8 | Modèle de données | `backend/app/models/skills.py` | `SkillGap.inference_origin`, `.inference_model`, `.inference_at`, `.inference_run_id`, `.inference_hash`, `.inference_sources`, `.inference_divergence` |
| 9 | Énumération | `backend/app/models/enums.py` | `InferenceOrigin` : `DETERMINISTE` / `AGENT` |
| 10 | Migration | `backend/migrations/versions/f7a8b9c0d123_origine_inference_ecart.py` | Sept colonnes (**additive** et réversible) |
| 11 | Schémas API | `backend/app/schemas/skills.py`, `backend/app/schemas/pilotage.py` | `GapOut.inference_*`, `AnalyseQuotidienneOut` |
| 12 | Routes API | `backend/app/api/v1/pilotage.py` | `POST /api/v1/rh/analyse-quotidienne` (RH et administrateur) |
| 13 | Garde-fou de confidentialité | `backend/app/core/config.py`, `backend/app/core/tenant.py` | `llm_synthetic_organization_slugs`, `slug_organisation_courante()` |
| 14 | Service Écarts | `backend/app/services/skills.py` | Le texte servi est celui que le **serveur** compose, marqueur compris |
| 15 | Interface (modèles) | `frontend/src/app/core/models.ts` | `InferenceOrigin`, `InferenceSource`, `InferenceDivergence`, `SkillGap.inferenceOrigin` |
| 16 | Interface (contrat) | `frontend/src/app/core/server/server.contract.ts` | `ServerGap.inference_origin` et champs optionnels |
| 17 | Interface (mappage) | `frontend/src/app/core/server/server.mappers.ts` | `toGap()` : origine reprise du serveur, repli prudent sur `DETERMINISTE` |
| 18 | Interface (écarts) | `frontend/src/app/features/employee/gaps.ts` | Badge « Règle serveur » / « Généré », date et modèle |
| 19 | Interface (détail) | `frontend/src/app/features/employee/gap-detail.ts` | Titre dynamique, divergence, faits cités |
| 20 | Interface (démonstration) | `frontend/src/app/core/data/mock-data.ts`, `gap.service.ts`, `tech-watch.service.ts` | Les contenus statiques de démonstration sont **préfixés** « Règle serveur : » |
| 21 | Preuve Groq réelle | `backend/tools/preuve_groq_t7.py` | Un appel réel bout-en-bout + inspection du corps parti + cache + lot + garde-fou |
| 22 | Recette HTTP réelle | `backend/tools/recette_http_t7.py` | Parcours visible par le RH et par le collaborateur |
| 23 | Vérification migration | `backend/tools/verif_migration_t7.py` | Cycle upgrade → downgrade → upgrade **exécuté par l'outil** |

---

## 2. Les décisions structurantes

### 2.1 L'agent **rédige** l'inférence, il ne décide rien

> **Écart assumé avec le plan Phase 3.** Le plan Phase 3 décrit l'agent « analyste » comme un
> « agent quotidien + inférences d'écart ». L'implémentation retenue lui confie la
> **rédaction** de l'inférence d'un écart — la phrase qui explique, à partir des faits, ce que
> l'écart recouvre — et **rien d'autre**.

| Élément de l'écart | Auteur | Pourquoi |
|---|---|---|
| Niveau courant, cible, déficit | **Serveur** | Ce sont des **décisions** : l'agent les cite, il ne les recalcule pas |
| Priorité, statut, dates | **Serveur** | Un agent ne modifie pas le cycle de vie d'un écart |
| Divergence entretien / poste | **Serveur** | Elle est **mesurée** par le serveur, jamais affirmée par un modèle |
| Faits du fil permanent | **Serveur** | Le fil est la source ; l'agent ne fait que le citer |
| **Texte de l'inférence** | **Agent** | C'est de la rédaction, appuyée sur des faits cités |

Le contrôle automatique (§ 4.4) vérifie qu'après application, le niveau, la cible, le déficit,
la priorité et le statut de l'écart sont **inchangés**.

### 2.2 Les faits viennent du **fil permanent**, pas des preuves

Le fil permanent (`collection_events`) porte, avec leur source et leur date, ce que le
collaborateur **dit** (CV, entretien) et ce que son poste **montre** (collecteur, applications
connectées). C'est ce qui permet au serveur de mesurer une divergence.

| Nature | Sources | Rôle |
|---|---|---|
| **Déclaratif** | `CV`, `INTERVIEW` | Ce que le collaborateur dit de lui-même |
| **Observé** | `COLLECTOR`, `CONNECTED_APP` | Ce que son poste montre |
| **Vérifié** | `TRAINING_COMPLETION`, `EVALUATION_RESULT`, `TRAINING_STEP`, `PAST_TRAINING` | Ce que le serveur a constaté |

Les `Evidence` (preuves d'écart) ne sont **pas** la source de l'inférence : elles ne portent pas
la distinction déclaration / observation, et ne permettent donc pas de mesurer une divergence.

### 2.3 La divergence est **détectée par le serveur**

| Divergence | Condition | Formulation serveur |
|---|---|---|
| `declaration_sans_observation` | Un fait déclaratif, **aucun** fait observé | « la compétence est déclarée, mais aucune activité correspondante n'a été observée sur le poste » |
| `observation_sans_declaration` | Un fait observé, **aucun** fait déclaratif | « une activité a été observée sur le poste, sans déclaration correspondante dans l'entretien ou le CV » |

L'agent peut **redécliner** cette divergence dans son texte ; il ne peut ni la créer ni la
supprimer. Une divergence annoncée qui n'est pas dans le catalogue fait refuser **toute** la
production du lot (`DIVERGENCE_INVENTEE`).

### 2.4 Le cache est **par contenu**

L'empreinte d'un écart est le SHA-256 de : son code de compétence, son niveau courant, sa
cible, les **identifiants** de ses faits et sa divergence. À contenu identique, l'inférence n'est
pas régénérée ; à contenu modifié, elle l'est.

> L'empreinte porte les **identifiants** des faits, pas leur libellé : un libellé qui change ne
> doit pas faire régénérer une inférence.

### 2.5 L'analyse est **agrégée par organisation**

C'est la contrainte de free-first qui décide de l'architecture : un appel par collaborateur
serait intenable en palier gratuit (30 collaborateurs = 30 requêtes). Les écarts ouverts de
l'organisation sont donc regroupés en **lots de 15**, et chaque lot donne lieu à **un** appel.

| Grandeur | Valeur |
|---|---|
| Taille d'un lot | `TAILLE_LOT = 15` |
| Trente collaborateurs | **2 lots**, donc **2 appels** |
| Tokens par lot | de l'ordre de 4 000 — sous le plafond de 8 000 tokens/minute |
| Plafonds journals | 1 000 requêtes, 200 000 tokens, 1 USD |

### 2.6 Le chemin « charge utile synthétique » est **restreint à une organisation déclarée**

> **Garde-fou ajouté pendant ce lot.** L'analyse quotidienne est **par organisation**. Sans
> restriction, une charge déclarée « synthétique » aurait pu envoyer à Groq les données de
> démonstration de l'organisation d'installation, en les déclarant synthétiques.

Le chemin `donnees_reelles=False` n'est accepté que si le **slug de l'organisation courante**
figure dans la configuration `LLM_SYNTHETIC_ORGANIZATION_SLUGS`. Sinon :

```
bloque : ORGANISATION_NON_SYNTHETIQUE
aucun travail déposé
```

La liste est explicite, elle est en configuration, et elle se relit. Les preuves T7 s'exécutent
dans deux organisations **dédiées** (`preuve-t7`, `preuve-t7-lot`), déclarées synthétiques.

### 2.7 Un refus ne dégrade rien, et ne trompe pas

Quand l'agent ne produit rien — accord retiré, quota atteint, circuit ouvert, sortie non
conforme, refus du domaine — les écarts visés reviennent **explicitement** aux règles du
serveur : origine `DETERMINISTE`, texte de repli **remplacé** (le texte de l'agent n'est pas
conservé, même étiqueté), aucun modèle, aucune date, aucun fait cité. Un journal d'audit est
écrit. **Aucune notification n'est envoyée** en cas d'échec : l'analyse quotidienne ne doit pas
devenir un spam.

### 2.8 Aucun contenu statique n'est présenté comme de l'IA

- Tout texte des **règles du serveur** porte le marqueur « Règle serveur ». Le marquage est
  appliqué **au moment du service**, ce qui couvre aussi les écarts écrits avant que
  l'origine de l'inférence ne soit tracée.
- Une inférence **d'agent** est reprise telle quelle : elle n'est jamais réétiquetée.
- L'interface affiche un badge différent selon l'origine : « Règle serveur » ou « Généré ».
- En **mode démonstration**, les contenus statiques sont préfixés « Règle serveur : » : ils ne
  peuvent pas être lus comme des productions d'IA.

---

## 3. Le chemin d'une inférence, de bout en bout

| Étape | Ce qui se passe | Qui décide |
|---|---|---|
| 1. `POST /api/v1/rh/analyse-quotidienne` | Vérification : le compte est RH ou administrateur | Serveur |
| 2. Dépôt | Les écarts ouverts de l'organisation sont examinés ; cache, consentements et garde-fou de confidentialité sont appliqués | Serveur |
| 3. Lots | Les écarts retenus sont regroupés par 15 ; un travail est déposé par lot | Serveur |
| 4. Worker | Consentement de collecte **puis** consentement IA revérifiés ; quota vérifié ; appel Groq | Serveur |
| 5. Requête sortante | `donnees_reelles`, `employee_id`, `kind`, `_cibles`, `_lot` et les clés `_` sont **retirés** | Worker |
| 6. Validation | Sortie validée par le schéma Pydantic strict (`extra="forbid"`) | Serveur |
| 7. Ancrage | Chaque fait cité est retrouvé dans le catalogue du serveur ; sinon sortie **entière** rejetée | Serveur |
| 8. Application | L'inférence est appliquée à l'écart ; **rien d'autre** n'est touché | Serveur |
| 9. Contrôle d'unicité | Deux écarts différents ne peuvent pas porter le même texte | Serveur |
| 10. Notification | **Une** notification par collaborateur traité | Serveur |

---

## 4. La preuve Groq réelle — chiffres observés

Script : `backend/tools/preuve_groq_t7.py`. Il exerce **le code du produit** contre **l'API Groq
réelle** : dépôt dans la file, worker, appel réseau, validation du schéma, vérification des
faits cités et de la cible, application, cache, mesure de lot, garde-fou fail-closed, relevé des
compteurs, inspection du corps de requête parti.

> **Données synthétiques, en organisation dédiée.** Le collaborateur de la preuve est
> `emp-t7-preuve` (`preuve.t7@exemple.invalid`, `ALPHA BETA`, `GAMMA`), dans l'organisation
> synthétique `preuve-t7` (id `1209ec03-bb11-47f8-95de-2fbcbb673b5e`). Aucune donnée réelle de
> collaborateur n'a été envoyée. La charge utile est déclarée `donnees_reelles=False`, et
> l'organisation est déclarée synthétique en configuration : c'est ce qui permet d'atteindre
> le fournisseur **sans** contourner le garde-fou fail-closed.

### 4.1 Le fil permanent synthétique

```
ecart docker      : 4792adef-e854-4403-9d1c-b33ae4889f48   niveau 30 / cible 70
ecart angular     : ab49ff01-de40-4cc5-98c3-6bb04308a0ef   niveau 30 / cible 70
ecart kubernetes  : 63d31d22-fba2-4349-8a30-444e5856a3ae   (cas de divergence)
origine avant analyse : DETERMINISTE (les trois)
```

| Écart | Faits | Divergence serveur |
|---|---|---|
| `docker` | entretien (déclaratif) + collecteur (observé) | aucune — le collaborateur déclare **et** son poste montre |
| `angular` | entretien (déclaratif) + collecteur (observé) | aucune — idem |
| `kubernetes` | entretien (déclaratif) **seul** | `declaration_sans_observation` |

### 4.2 Le dépôt de l'analyse quotidienne

```
ecarts examines       : 3
ecarts a analyser     : 3
lots deposes          : 1
job depose            : 779580f0-1c62-495b-a4ef-6f83791dbc8f
statut avant traitement: PENDING
marqueur donnees_reelles: False
ecarts dans le lot    : 3
```

### 4.3 Agent « analyste » v1 — un appel Groq réel

| Grandeur | Valeur observée |
|---|---|
| Modèle réellement utilisé | `openai/gpt-oss-20b` (modèle « quotidien » de la table de configuration) |
| Statut de l'exécution | `SUCCEEDED` |
| Version de prompt | `1` |
| Empreinte du prompt (SHA-256) | `3432877c6d2abb98b40aa6d0abcbc95b2a1f3dff51560e48345f847c20a8f3b5` |
| Tokens entrée / sortie | `2371` / `2569` (total `4940`) |
| Coût réel (tarifs configurés) | `0.001327910 USD` |
| Latence fournisseur | `2751 ms` |
| Requêtes Groq réellement parties | `1` |

**Inférences produites** (3, extrait) :

```
- ecart='a5c032a00753'   (Kubernetes)
  texte="Le collaborateur a mentionné Kubernetes lors de l'entretien, mais aucune activité
         observée sur son poste n'a été détectée. Cette situation ne permet pas d'évaluer la
         maîtrise de la compétence, et le niveau actuel de 30 reste non validé par rapport
         à la cible de 70."
  cible=70
  fait='4efe672f-c7ac-4cd2-a410-bc28810fa3e6' : 'Déclaration du collaborateur mentionnant
         Kubernetes, sans observation correspondante.'
- ecart='be6a32ff8527'   (Docker)
  texte="Le collaborateur a déclaré connaître Docker et une utilisation a été observée sur
         son poste. Cependant, aucune preuve de maîtrise approfondie n'est disponible, et le
         niveau actuel de 30 reste à valider par rapport à la cible de 70."
  cible=70
  fait='2d7c81ee-81b8-4305-8a97-7033a0ef9ffc' : "Observation d'une utilisation de Docker sur
         le poste, confirmant l'exposition à la technologie."
- ecart='19ac528a0df7'   (Angular)
```

Les trois textes disent **ce qui est établi et ce qui ne l'est pas** : aucun ne prononce de
verdict sur la maîtrise, et les trois **citent la cible 70** reçue du serveur.

### 4.4 L'écart après application — rien d'autre n'a changé

```
ecart docker - origine                : AGENT
  modèle réellement utilisé            : openai/gpt-oss-20b
  date de production                  : 2026-12-12 13:10:13.047611+00:00
  exécution liée                      : 6019295d-6c83-4e63-82fd-ebc31b29d2cd
  empreinte du contenu                : 3abf661267b62f75ef5849f059c6fd75d6bac2dd2a6bd284baa9f8b51c37ba56
  faits cités                         : 1
  divergence                          : None
  niveau/cible/déficit/priorité/statut inchangés : True
ecart angular - origine               : AGENT
  ...
  niveau/cible/déficit/priorité/statut inchangés : True
```

### 4.5 La divergence est bien celle du serveur

```
ecart kubernetes - faits dans la fenêtre : 1
  divergence détectée par le serveur     : declaration_sans_observation
  divergence stockée                     : declaration_sans_observation
  texte de la divergence                 : Divergence entretien/poste : la compétence est
                                          déclarée, mais aucune activité correspondante
                                          n'a été observée sur le poste.
ecart docker   - divergence (déclaration ET observation) : None
ecart angular  - divergence (déclaration ET observation) : None
```

Les deux écarts qui portent **à la fois** une déclaration et une observation n'ont **aucune**
divergence : le serveur ne fabrique pas de tension là où il n'y en a pas.

### 4.6 Le cache par contenu

```
ecarts en cache   : 3
ecarts à analyser : 0
lots déposés       : 0
message            : Toutes les inférences à jour sont déjà présentes : aucun appel n'est
                     nécessaire.
```

Un second dépôt, à contenu identique, **ne produit aucun appel**.

### 4.7 La propriété de lot — trente collaborateurs, deux appels

Mesure faite dans une organisation **dédiéee** (`preuve-t7-lot`), pour que le résultat ne
dépende d'aucun autre écart :

```
écarts examinés       : 30
écarts à analyser     : 30
lots déposés          : 2
taille maximale d'un lot : 15
appels du fournisseur double : 2
requêtes parties vers Groq pendant le lot : 0
```

> **Pourquoi un fournisseur double pour cette mesure.** Compter les appels est une propriété de
> **notre** code : elle se mesure avec un double qui compte sans consommer de quota. L'appel
> Groq **réel**, lui, est exercé sur le lot de la preuve (§ 4.3). Les deux mesures sont
> complémentaires, et aucune ne consomme de quota pour rien.

### 4.8 Le schéma réellement envoyé

```
schema strict   : True
nom du schema   : analyst_v1
champs requis   : ['inferences']
temperature     : 0.0
graine (seed)   : 527934775
max_tokens      : 4096
```

Le sous-ensemble employé est **exactement** celui documenté par Groq (« Schema Requirements »,
console Groq, 11/12/2026). Les bornes numériques ne sont pas envoyées — le décodage contraint ne
les supporte pas — mais elles sont appliquées côté serveur par le modèle Pydantic
(`extra="forbid"`, `min_length`, `max_length`).

### 4.9 Quotas et coût de la journée

Le compteur du produit est **cloisonné par organisation** : il compte la consommation de
l'organisation courante. Pour l'organisation d'installation (celle qui sert la démonstration) :

```
requetes         : 6
tokens           : 19143
cout_usd         : 0.006145
plafond_requetes : 1000
plafond_tokens   : 200000
plafond_cout_usd : 1.0
plafond_atteint  : False
```

Constat d'exploitation sur le **compte Groq** (toutes organisations, journée UTC du 12/12/2026,
à 13:15) :

```
organisation default      requetes=6  tokens=11764+7379  cout=0.006145440
organisation preuve-t7    requetes=13 tokens=16906+15272 cout=0.008413940
organisation preuve-t7-lot requetes=6 tokens=3000+1800  cout=0.001200000
TOTAL COMPTE GROQ         requetes=25 tokens=31670+24451 cout=0.015759380
```

Les 6 requêtes de l'organisation `default` sont celles des lots précédents : 3 pour T4 (lecture
de document ×2, entretien ×1), 1 pour T5 (formateur), 2 pour T6 (évaluateur + certificateur).
Les 13 de `preuve-t7` sont les exécutions de la preuve T7 (une par exécution du script). Les 6
de `preuve-t7-lot` sont les appels du **fournisseur double** de la mesure de lot : aucun n'est
parti sur le réseau, mais ils sont enregistrés comme des exécutions — le compteur est
volontairement **conservateur**, il vaut mieux compter une requête que trop que l'inverse.

Le plan de production est dimensionné pour 100 requêtes par jour : la marge est intacte.

### 4.10 Rejouabilité : ce qui est garanti, et ce qui ne l'est pas

Le serveur envoie une **graine** (`seed`) déduite du SHA-256 de la charge transmise et
`temperature = 0.0`, et l'agent est déclaré `rejouable=True`.

> **À ne pas surinterpréter.** Le fournisseur `gpt-oss` ne garantit pas une sortie
> octet-pour-octet identique d'un appel à l'autre, même à graine et température nulles. Ce qui
> est **garanti**, c'est que le **résultat serveur** est le même : les invariants du serveur
> étant déterministes, une rédaction différente qui respecte les mêmes invariants produit le
> même écart, avec la même origine, les mêmes faits cités et la même divergence.

> **Une exécution a été refusée par le fournisseur — et c'est utile de le dire.** L'une des
> exécutions de la preuve a reçu une réponse **4xx** de Groq (`REQUETE_REFUSEE`, 0 token
> comptabilisé, aucune inférence appliquée). Les écarts sont revenus aux règles du serveur,
> comme prévu. La preuve conserve désormais le **corps de la réponse refusée** et l'affiche :
> un refus du fournisseur est une information, pas un silence. L'exécution suivante a réussi
> sans modification du code.

---

## 5. L'inspection de la requête **réellement partie** sur le réseau

Le script intercepte le transport HTTP (`httpx.BaseTransport`) et examine le corps de la
requête **partie**, pas une charge utile reconstituée.

```
cles de la charge utilisateur      : ['date', 'ecarts', 'variante']
employee_id present                : False
kind present                       : False
donnees_reelles present            : False
_cibles present                    : False
_lot present                       : False
_pseudonymisation present          : False
_demande present                   : False
emp-t7-preuve present              : False
email present                      : False
valeurs personnelles presentes     : False
nombre d'écarts dans la charge     : 3
  ecart …  competence='Kubernetes' cible=70 faits=1 divergence='declaration_sans_observation'
  ecart …  competence='Angular'    cible=70 faits=2 divergence=None
  ecart …  competence='Docker'     cible=70 faits=2 divergence=None
```

Constats :

1. **Le matricule du collaborateur ne part pas.** Il sert au routage et au décompte côté
   serveur, il n'ajoute rien à la production.
2. **Les identifiants techniques ne partent pas.** `_cibles` (la table de correspondance entre
   l'empreinte d'un écart et son identifiant) et `_lot` sont retirés avec toutes les clés
   commençant par « `_` » : ce sont les discriminants privés du dépôt.
3. **Le marqueur de gouvernance ne part pas.** `donnees_reelles` décrit le flux, il n'en fait
   pas partie.
4. **Aucune valeur personnelle ne part.** Ni le matricule, ni l'e-mail, ni le nom, ni le
   département du collaborateur.
5. **Les charges sont minimisées.** Le modèle ne reçoit que la compétence, les trois nombres du
   serveur, les faits datés et la divergence déjà détectée.

---

## 6. Le garde-fou fail-closed — preuve exécutée

```
code de refus                     : DONNEES_REELLES_BLOQUEES
message                           : Le transfert de données réelles vers le fournisseur IA
                                   est bloqué : la rétention zéro (ZDR) du compte n'est pas
                                   prouvée.
requêtes parties pendant le refus : 0
```

Une requête `donnees_reelles=True` a été soumise **directement** au fournisseur Groq. Elle a
été refusée **avant** le réseau : **zéro** requête n'est partie. Le contrôle est dans le
fournisseur lui-même, pas seulement dans l'agent : aucun autre chemin d'appel ne peut le
contourner.

---

## 7. La preuve HTTP réelle

Script : `backend/tools/recette_http_t7.py` (API démarrée sur `127.0.0.1:8010`).

### 7.1 Déclenchement par le RH

```
statut                  : 200
ecarts_examines         : 18
ecarts_en_cache         : 0
ecarts_a_analyser       : 0
lots                    : 0
collaborateurs_ecartes  : 2
bloque                  : DONNEES_REELLES_BLOQUEES
message                 : Le transfert de données réelles vers le fournisseur IA est bloqué :
                          la rétention zéro (ZDR) du compte n'est pas prouvée. L'analyse
                          quotidienne n'est pas engagée ; les écarts conservent l'inférence
                          des règles du serveur, qui le dit explicitement.
travaux déposés          : 0
```

Les 2 collaborateurs écartés sont ceux dont l'accord de transfert IA n'est pas donné : ils ne
sont même pas comptés dans l'analyse.

### 7.2 Qui peut déclencher l'analyse

```
statut (administrateur) : 200
statut (collaborateur)  : 403
```

L'analyse quotidienne est une **décision d'entreprise** : un collaborateur ne peut pas la
déclencher.

### 7.3 Aucun appel au fournisseur depuis le service HTTP

```
requêtes de générations avant / après : 6 / 6
données réelles autorisées             : False
```

**Le quota est inchangé (6 → 6)** : la route n'a déclenché **aucun** appel. Le service HTTP
dépose un travail dans la file ; c'est le worker qui appelle le fournisseur.

### 7.4 L'origine de l'inférence, décidée par le serveur

```
statut                 : 200
écarts servis          : 6
écart cicd       - origine : DETERMINISTE / modèle None / faits cités 0
écart kubernetes  - origine : DETERMINISTE / modèle None / faits cités 0
écart angular    - origine : DETERMINISTE / modèle None / faits cités 0
écart tests      - origine : DETERMINISTE / modèle None / faits cités 0
écart docker     - origine : DETERMINISTE / modèle None / faits cités 0
écart git        - origine : DETERMINISTE / modèle None / faits cités 0
origines rencontrées   : ['DETERMINISTE']
```

### 7.5 Le texte ne laisse pas croire à une production d'IA

```
« Règle serveur : Les chaînes d'intégration échouent et aucune session d'intégration continue
   n'est observée : la pratique reste très limitée. »
« Règle serveur : La compétence est déclarée dans le CV sans projet ni manipulation observée :
   elle ne peut pas être considérée comme maîtrisée. »
« Règle serveur : Usage régulier de Docker sans optimisation d'image ni automatisation : les
   gestes de base sont acquis, la fiabilité industrielle ne l'est pas. »
```

> **Point corrigé pendant ce lot.** Les textes des règles du serveur écrits **avant** T7 ne
> portaient pas leur marqueur. Le serveur les étiquette désormais **au moment du service**
> (`analysis.etiqueter_regle()`), ce qui couvre les anciennes lignes sans réécrire la base.
> L'étiquetage est **idempotent** : un texte déjà marqué n'est pas marqué deux fois.

---

## 8. La migration de l'origine d'inférence

Migration `f7a8b9c0d123_origine_inference_ecart` (`e6f7a8b9c012` → `f7a8b9c0d123`), **additive
et réversible**. Elle ajoute sept colonnes, sans rien effacer ni réécrire.

### 8.1 Cycle exécuté par l'outil

`tools/verif_migration_t7.py` **exécute** le cycle (downgrade puis upgrade) et compare les
volumes avant/après :

```
base vérifiée               : postgresql+psycopg://…@localhost:5433/workadapt
version du schéma            : f7a8b9c0d123
écarts en base               : 53
après downgrade             : e6f7a8b9c012
écarts en base               : 53
après upgrade               : f7a8b9c0d123
écarts en base               : 53
écarts DETERMINISTE          : 53
écarts AGENT                 : 0
OK : migration T7 appliquée, cohérente et réversible.
```

**Aucune ligne perdue.** Après le cycle, les écarts sont à nouveau `DETERMINISTE` : c'est le
comportement attendu d'un retour arrière — le serveur redevient cohérent avec le schéma
précédent, et le contenu rédigé par l'agent n'est plus porté par la base.

### 8.2 État vérifié

```
colonne inference_at           : nullable=YES  défaut=None                type=timestamptz
colonne inference_divergence   : nullable=YES  défaut=None                type=jsonb
colonne inference_hash         : nullable=YES  défaut=None                type=varchar
colonne inference_model        : nullable=YES  défaut=None                type=varchar
colonne inference_origin       : nullable=NO   défaut='DETERMINISTE'      type=varchar
colonne inference_run_id       : nullable=YES  défaut=None                type=uuid
colonne inference_sources      : nullable=NO   défaut='[]'::jsonb         type=jsonb
contrainte ck_skill_gaps_inference_origin : CHECK (((inference_origin)::text = ANY
                                  (ARRAY['DETERMINISTE'::character varying, 'AGENT'::character varying])))
contrainte fk_skill_gaps_inference_run_id : FOREIGN KEY (inference_run_id) REFERENCES
                                  agent_runs(id) ON DELETE SET NULL
index ix_skill_gaps_inference_hash
index ix_skill_gaps_inference_run_id
```

> `alembic check` → « No new upgrade operations detected. »

---

## 9. Les tests

### 9.1 Backend

| Périmètre | Tests | Résultat |
|---|---|---|
| `tests/agents/test_analyst.py` | 16 | verts |
| `tests/agents/test_batch_quota.py` | 12 | verts |
| **Suite complète** | **618** | **verts** (1 avertissement `StarletteDeprecationWarning`) |

> Chiffre obtenu par `pytest -o addopts="" -q -p no:randomly` — sans cette surcharge,
> `addopts = "-q"` cumulé au `-q` de la ligne de commande **supprime la ligne de résumé** :
> le compte n'était pas vérifiable. La suite complète a duré 817,75 s.

`ruff check app tests migrations tools` → **All checks passed!**

Couverture des points sensibles :

- la charge transmise ne porte **ni matricule, ni e-mail, ni table de correspondance**, ni
  marqueur de gouvernance ;
- un écart **sans fait traçable** n'est pas proposé, et garde l'inférence des règles du
  serveur ;
- une inférence qui cite un fait inconnu, une cible différente, une divergence inventée, un
  écart oublié ou un écart inféré deux fois est **refusée en entier** ;
- deux écarts différents ne peuvent pas porter **le même texte** ;
- l'agent **ne modifie aucun** niveau, cible, déficit, priorité ou statut ;
- le cache évite le second appel, et un écart dont le contenu a bougé est de nouveau analysé ;
- un quota atteint met le lot en attente **sans le perdre**, et sans appel au fournisseur ;
- le chemin « charge utile synthétique » est **fermé** hors organisation déclarée synthétique ;
- le service HTTP **n'appelle jamais** le fournisseur ;
- un texte des règles du serveur est **étiqueté** au moment du service, même ancien ;
- une inférence d'agent est servie **telle quelle**, jamais réétiquetée.

### 9.2 Frontend

| Commande | Résultat |
|---|---|
| `npm run test:ci` | **55 fichiers / 344 tests verts** |
| `npm run lint` | All files pass linting. |
| `npx tsc -p tsconfig.json --noEmit` | sans erreur |

Les **7 tests** nouveaux (`frontend/src/app/features/employee/gaps-origine.spec.ts`) vérifient :

1. le badge « Règle serveur » pour une inférence des règles du serveur ;
2. le badge « Généré » pour une inférence d'agent ;
3. un titre de section qui **ne** parle pas d'IA pour une règle du serveur ;
4. un titre qui **parle** d'IA pour une inférence d'agent ;
5. la divergence détectée par le serveur est conservée ;
6. les faits cités sont conservés ;
7. le modèle réellement utilisé est conservé.

Deux tests de mappage complètent le lot : l'origine, le modèle, la date, les faits cités et la
divergence sont repris du serveur ; une origine inconnue retombe **prudemment** sur
`DETERMINISTE` — mieux vaut afficher une règle du serveur que présenter une règle comme une
production d'agent.

> **Note de compilation.** `npx tsc -p tsconfig.json --noEmit` ne suffit pas : le build
> Angular (`@angular/build:unit-test`) compile avec `tsconfig.app.json`, plus strict. La
> commande `npm run test:ci` est donc le contrôle de référence.

---

## 10. L'interface

| Écran | Ce qui est affiché |
|---|---|
| Liste des écarts (`gaps.ts`) | Badge « Règle serveur » ou « Généré » ; pour une inférence d'agent, la date et le modèle |
| Détail d'un écart (`gap-detail.ts`) | Titre « Inférence — règle du serveur » ou « Inférence de l'IA » ; le texte ; la date ; le modèle ; la divergence ; les faits cités |
| Mode démonstration | Les contenus statiques sont préfixés « Règle serveur : » : jamais présentés comme une production d'IA |

> L'interface ne **devine** jamais l'origine : elle lit `inference_origin` dans la donnée du
> serveur. Une valeur inconnue retombe sur « Règle serveur », jamais sur « Généré ».

---

## 11. Ce qui n'a **pas** été satisfait

Ces points sont declarationnels et assumés. Ils ne sont pas masqués.

| # | Point | État | Conséquence |
|---|---|---|---|
| 1 | **Rétention zéro (ZDR) du compte Groq** | **NON PROUVÉE** | `llm_allow_real_data=False`. Le flux de données RH réelles est **bloqué à l'exécution**, pas seulement déclaré (§ 6, § 7.1). La capture datée de « Data Controls » dans la console Groq reste à produire. |
| 2 | **Critère d'acceptation « une inférence d'écart sur un écart réel »** | **SATISFAIT FONCTIONNELLEMENT, NON SATISFAIT AU SENS STRICT** | L'inférence est bien produite par l'agent sur un **écart réel** de la base, mais l'écart appartient à une organisation **synthétique** et à un collaborateur **inventé** (`emp-t7-preuve`). Aucun collaborateur réel n'a été analysé. |
| 3 | **Rejouabilité octet-pour-octet** | **NON GARANTIE PAR LE FOURNISSEUR** | `gpt-oss` n'est pas déterministe d'un appel à l'autre malgré la graine et `temperature=0.0` (§ 4.10). Le serveur garantit l'**identité du résultat**, pas l'identité des octets renvoyés par Groq. |
| 4 | **Modèle `qwen/qwen3.8-27b` (repli)** | Non exercé | Le repli de modèle n'a pas été déclenché : le modèle quotidien a répondu. Le mécanisme existe et est testé unitairement (T2), il n'a pas été observé en production. |
| 5 | **Resserrement du palier gratuit Groq au 14/12/2026** | Anticipé | Le système est dimensionné pour 100 requêtes par jour et compte réellement ses requêtes, ses tokens et son coût. L'annonce n'est pas encore reflétée dans la documentation publique de Groq. |
| 6 | **Divergence démontrée sur un écart de production** | **SYNTHÉTIQUE** | La divergence `declaration_sans_observation` est démontrée sur l'écart `kubernetes` du collaborateur synthétique. La mesure elle-même est réelle ; les faits qui la produisent ne le sont pas. |
| 7 | **Compteur de quota cloisonné par organisation** | **À SURVEILLER EN MULTI-TENANT** | Le compteur compte la consommation de l'organisation courante. En V1 mono-entreprise, il correspond à la consommation du compte. En multi-tenant, plusieurs organisations pourraient partager le même compte Groq : un compteur **de plateforme** serait alors nécessaire. |

---

## 12. L'état de sortie du lot

| Critère d'acceptation de T7 | État |
|---|---|
| Un agent « analyste » produit l'inférence d'écart | **SATISFAIT** — 3 inférences produites par un appel Groq réel, validées par le schéma strict (§ 4.3) |
| L'inférence cite ses faits | **SATISFAIT** — faits cités vérifiés contre le catalogue du serveur, fait inconnu → refus total |
| La cible reste celle du serveur | **SATISFAIT** — cible 70 citée, écart de cible → refus |
| La divergence est détectée par le serveur | **SATISFAIT** — divergence mesurée par le serveur, stockée telle quelle, divergence inventée → refus (§ 4.5) |
| L'agent ne modifie aucun niveau ni statut | **SATISFAIT** — niveau, cible, déficit, priorité et statut inchangés (§ 4.4) |
| L'analyse est quotidienne et **incrémentale** | **SATISFAIT** — cache par contenu : à contenu identique, aucun appel (§ 4.6) |
| Tenable en palier gratuit | **SATISFAIT** — 30 collaborateurs = 2 appels, ~4 000 tokens par lot (§ 4.7) |
| Minimisation avant envoi | **SATISFAIT** — corps réel inspecté (§ 5) |
| Appel LLM hors du service HTTP | **SATISFAIT** — quota inchangé entre l'appel HTTP et le traitement (§ 7.3) |
| ZDR Groq prouvée | **NON SATISFAIT** — § 11, point 1 |

**Conclusion du lot : T7 est livrable et committable.** Le flux de données **réelles** vers Groq
reste volontairement fermé jusqu'à production de la preuve de rétention zéro. Ce n'est pas une
réserve : c'est un **verrou exécuté**, observé dans le code de production et dans le journal du
worker (§ 6, § 7.1).

---

## 13. Reproduction

```powershell
cd C:\Users\LENOVO\Desktop\workadapt-agent\backend

# 1. Preuve Groq bout-en-bout (un appel réel, organisation synthétique dédiée)
$env:PYTHONIOENCODING = "utf-8"
.\.venv\Scripts\python.exe -m tools.preuve_groq_t7

# 2. Recette HTTP réelle (API démarrée sur 127.0.0.1:8010)
.\.venv\Scripts\python.exe -m tools.recette_http_t7

# 3. Migration (le script exécute lui-même le cycle upgrade / downgrade / upgrade)
.\.venv\Scripts\python.exe -m tools.verif_migration_t7

# 4. Vérification des chaînes françaises (points de code Unicode)
.\.venv\Scripts\python.exe -m tools.verif_accents_t7

# 5. Tests
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check app tests migrations tools
```

> Les scripts de preuve n'écrivent **jamais** de secret dans un fichier, et ne journalisent
> **jamais** le corps d'une requête. La clé d'API Groq vit uniquement dans `backend/.env`,
> hors Git.

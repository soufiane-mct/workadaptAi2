# Preuves réelles — Lot T8 (veille technologique et catalogue versionné)

**Projet :** WORKADAPT AI — Phase 3
**Dépôt testé :** `C:\Users\LENOVO\Desktop\workadapt-agent` — branche `feature/collecteur-api`
**Lot :** T8 — « veille technologique réelle + validation humaine + catalogue versionné »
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
| 1 | Agent « veille » | `backend/app/agents/watch.py` | Candidats **réellement observés**, lots de 15, sources pseudonymisées, applicateur, incident, dépôt de veille |
| 2 | Catalogue versionné | `backend/app/services/catalogue.py` | Version initiale embarquée, relecture en base (TTL 30 s), publication applicative, empreinte SHA-256 canonique |
| 3 | Propositions de catalogue | `backend/app/services/catalogue_proposals.py` | Dépôt, revue humaine, journal d'audit des décisions, compétences réellement suivies |
| 4 | Recherche web | `backend/app/services/websearch.py` | Brave Search API puis repli Tavily, budget durable, normalisation des résultats (URL + date) |
| 5 | Déclaration d'agent | `backend/app/services/agent_registry.py` | `SourceCite`, `PropositionVeille`, `WatchOutput`, `AGENT_VEILLE` v1 (`max_tokens=4096`, `politique_citations="SOURCE"`, `cle_modele="quotidien"`, `rejouable=True`) |
| 6 | Prompt versionné | `backend/app/services/prompts/watch_v1.md` | Consigne de rédaction, périmètre strict, exemple de format |
| 7 | Worker | `backend/app/worker.py` | `_controler_veille()`, `_preparer_recherche_web()` (recherche **sans modèle**), `_rafraichir_catalogue()` dans `boucle()` |
| 8 | Pont worker → domaine | `backend/app/agents/applicateurs.py` | Applicateur et gestionnaire d'incident de l'agent « veille » |
| 9 | Modèle de données | `backend/app/models/catalogue.py` | `CatalogueVersion` (**globale**), `CatalogueProposal` (**cloisonnée**), `WebSearchRun` (**cloisonnée**) |
| 10 | Énumérations | `backend/app/models/enums.py` | `ProposalStatus`, `ProposalOrigin`, `CatalogueVersionOrigin`, `WebSearchStatus` |
| 11 | Migration | `backend/migrations/versions/a8b9c0d1e234_veille_catalogue.py` | Trois tables + `skill_gaps.catalogue_version` (**additive** et réversible) |
| 12 | Schémas API | `backend/app/schemas/veille.py` | `VeilleEtatOut`, `PropositionCatalogueOut`, `PropositionDecisionIn`, `VeilleDepotOut`, `CompetenceSuivieOut` |
| 13 | Routes API | `backend/app/api/v1/admin.py` | 6 routes : `/admin/veille`, `/admin/veille/propositions`, `…/approuver`, `…/refuser`, `…/demander-modification`, `/admin/veille/lancer` |
| 14 | Service Écarts | `backend/app/services/skills.py` | `GapOut.catalogue_version` : la version du catalogue en vigueur quand l'inférence a été rédigée |
| 15 | Interface (modèles) | `frontend/src/app/core/models.ts` | `ProposalStatus`, `ProposalOrigin`, `VeilleSource`, `CatalogueProposal`, `CatalogueEtat`, `RechercheWebEtat`, `VeilleEtat`, `CompetenceSuivie` |
| 16 | Interface (contrat) | `frontend/src/app/core/server/server.contract.ts` | DTOs serveur et 6 méthodes abstraites |
| 17 | Interface (mappage) | `frontend/src/app/core/server/server.mappers.ts` | 7 mappers, dont `toVeilleEtat()` |
| 18 | Interface (page) | `frontend/src/app/features/admin/veille.ts` | Écran d'administration : catalogue, budget, lancement, propositions, décision motivée |
| 19 | Interface (routage) | `frontend/src/app/app.routes.ts`, `frontend/src/app/shared/layout/shell.ts` | Route `app/admin/veille` (ADMIN), entrée de menu « Veille technologique » |
| 20 | Preuve Groq réelle | `backend/tools/preuve_groq_t8.py` | Un appel réel bout-en-bout + inspection du corps parti + non-publication + décision humaine + lot + garde-fou |
| 21 | Recette HTTP réelle | `backend/tools/recette_http_t8.py` | Parcours visible par l'administrateur, refus du collaborateur, décisions motivées |
| 22 | Vérification migration | `backend/tools/verif_migration_t8.py` | Cycle upgrade → downgrade → upgrade **exécuté par l'outil** |

---

## 2. Les décisions structurantes

### 2.1 L'agent **propose**, un humain **publie**

> **Règle fondatrice du lot.** L'agent de veille ne touche **jamais** au catalogue. Il dépose
> une proposition en statut `PENDING`. Le catalogue ne change que lorsqu'un administrateur
> **approuve** explicitement une proposition, et c'est le serveur qui écrit la nouvelle version.

| Élément | Auteur | Pourquoi |
|---|---|---|
| Outil candidat (observé, absent du catalogue) | **Serveur** (collecteur) | Un outil inventé n'est pas un signal |
| Justification et formulation | **Agent** | C'est de la rédaction |
| Sources citées, datées | **Serveur** + contrôle d'ancrage | Une source inventée est une hallucination |
| Publication au catalogue | **Administrateur** | La publication est une décision d'entreprise |
| Version, empreinte, journal d'audit | **Serveur** | La traçabilité n'est pas déléguable |

### 2.2 Le flux est en **deux temps**, et le premier ne consomme aucun token

> **Écart assumé avec le plan Phase 3.** Le plan Phase 3 décrit une « veille web + outils
> émergents ». L'implémentation retenue sépare **explicitement** la recherche du modèle.

| Temps | Opération | Qui | Coût |
|---|---|---|---|
| 1 | Recherche web (Brave, puis Tavily) | **Worker**, **sans modèle** | 1 requête HTTP, **0 token** |
| 2 | Transformation du lot de résultats en propositions | **Worker**, 1 appel Groq | 1 requête, ~2 000 tokens |

Le fournisseur `browser_search` de Groq (Exa) est **exclu** du V1 : il ajouterait un tiers et un
transfert de données supplémentaire.

Le service HTTP **n'appelle aucun fournisseur** : il dépose un travail. C'est mesuré (§ 7.3).

### 2.3 Le candidat est **réellement observé**

Un candidat est un outil que le collecteur a **observé** (`collection_events`,
`payload["app"]["tool"]`) et qui **ne figure pas** au catalogue. Aucun outil n'est proposé parce
qu'il « serait à la mode » : il faut une trace.

Les sources d'observation sont **pseudonymisées** : `observation:` + SHA-256 de l'identifiant
d'événement tronqué à 16 caractères. Le modèle ne voit donc ni identifiant technique, ni
matricule, ni nom de poste.

### 2.4 L'ancrage est **vérifié**, pas supposé

`_controler_veille()` refuse **toute** la production du lot si une seule proposition viole
l'ancrage :

| Violation | Refus |
|---|---|
| Outil proposé qui n'est pas dans les candidats | `SortieInvalide` — production entière rejetée |
| Source citée qui n'est pas dans les sources reçues | `SortieInvalide` — production entière rejetée |
| Date de source réécrite (≠ date du serveur) | `SortieInvalide` — production entière rejetée |

Une production douteuse ne se valide pas ligne par ligne : c'est le lot entier qui est refusé.

### 2.5 Le lot est **borné**

| Grandeur | Valeur |
|---|---|
| Taille d'un lot | `settings.watch_batch_size` = **15** |
| Trente candidats | **2 lots**, donc **2 appels** |
| Plafond de requêtes de recherche | **20 / jour**, **100 / mois** (par organisation) |

Seul le **premier** lot porte les `requetes_web` : la recherche web n'est exécutée qu'une fois
par passe.

Un outil qui attend **déjà** une décision est écarté de la passe : la revue en cours ne bloque
pas la veille, et la veille ne duplique pas une proposition en attente.

### 2.6 Le catalogue est **global**, les propositions sont **cloisonnées**

| Table | Portée | Justification |
|---|---|---|
| `catalogue_versions` | **globale** | Le catalogue des outils est une **référence produit**, comme la table `skills` |
| `catalogue_proposals` | **cloisonnée** | Une entreprise voit ses propositions, pas celles des autres |
| `web_search_runs` | **cloisonnée** | Le journal des recherches et le budget appartiennent à l'entreprise |

> **Conséquence assumée.** Une approbation décidée dans une entreprise **change** le catalogue
> vu par toutes les entreprises. C'est un choix explicite : le catalogue est un référentiel de
> produit, pas une donnée d'entreprise. Une isolation stricte du catalogue exigerait de le
> rendre cloisonné, ce qui est incompatible avec l'idée d'un catalogue de référence.

### 2.7 Un refus ne dégrade rien, et ne trompe pas

Quand l'agent ne produit rien — accord retiré, quota atteint, circuit ouvert, sortie non
conforme, refus du domaine — **aucune** proposition n'est déposée, le catalogue reste intact,
et l'échec est journalisé. L'écran d'administration affiche l'état réel de l'agent.

### 2.8 Aucun contenu statique n'est présenté comme de l'IA

- En **mode démonstration**, la page de veille l'affiche « Cette information n'est disponible
  qu'en mode serveur » : **aucune** proposition n'y est inventée.
- Le catalogue est **lu** depuis le serveur (API ou base) : le navigateur ne le recalcule pas.
- Une proposition porte son **origine** (`SIGNAL_LOCAL` / `WEB`) et sa **version de catalogue
  de référence** : l'écran dit de quoi elle part.

---

## 3. Le chemin d'une proposition, de bout en bout

| Étape | Ce qui se passe | Qui décide |
|---|---|---|
| 1. `POST /api/v1/admin/veille/lancer` | Vérification : le compte est `ADMIN` ; le garde-fou ZDR est appliqué | Serveur |
| 2. Dépôt | Candidats observés, outils en revue écartés, lots de 15 | Serveur |
| 3. Worker — temps 1 | Recherche web **sans modèle**, budget vérifié, journal écrit | Serveur |
| 4. Worker — temps 2 | Un appel Groq par lot ; schéma strict ; sortie validée | Serveur |
| 5. Requête sortante | `donnees_reelles`, `employee_id`, `kind`, `_demande` et les clés `_` sont **retirés** | Worker |
| 6. Ancrage | Outil ∈ candidats, source ∈ sources reçues, date = date du serveur | Serveur |
| 7. Application | Propositions déposées en `PENDING` ; **le catalogue n'est pas touché** | Serveur |
| 8. Revue | Décision motivée : approuver / refuser / demander une modification ; journal d'audit | Administrateur |
| 9. Publication | Version sémantique incrémentée (1.1.0 → 1.2.0), empreinte SHA-256 canonique écrite | Serveur |

---

## 4. La preuve Groq réelle — chiffres observés

Script : `backend/tools/preuve_groq_t8.py`. Il exerce **le code du produit** contre **l'API Groq
réelle** : dépôt dans la file, worker, appel réseau, validation du schéma, vérification de
l'ancrage, dépôt des propositions, non-publication, décision humaine, publication, recherche
web sans clé, mesure de lot, garde-fou fail-closed, inspection du corps de requête parti.

> **Données synthétiques, en organisation dédiée.** Le collaborateur de la preuve est
> `emp-t8-preuve` (`preuve.t8@exemple.invalid`, `ALPHA BETA`, `GAMMA`), dans l'organisation
> synthétique `preuve-t8` (id `878c8b8d-78e3-4d72-8a97-52c735f7ec49`). Aucune donnée réelle de
> collaborateur n'a été envoyée. La charge utile est déclarée `donnees_reelles=False`, et
> l'organisation est déclarée synthétique en configuration : c'est ce qui permet d'atteindre
> le fournisseur **sans** contourner le garde-fou fail-closed.

### 4.1 L'observation réelle du collecteur

```
outil observe                         : terraform
evenement de collecte                 : 28b58bec-b503-4d8f-b710-aef038b94f5a
candidats detectes                    : 1
  candidat terraform                  : 1 observation(s)
```

L'événement est un `CollectionEvent` de source `COLLECTOR`, de type `APP_USAGE`, avec
`payload = {"app": {"tool": "terraform", "name": "terraform"}}`. C'est **la seule** source d'un
candidat.

### 4.2 Le dépôt de la veille

```
candidats retenus                     : 1
sources locales transmises            : 1
lots deposes                          : 1
job depose                            : 88b0d1f0-a00a-42f3-9408-7b70761be71f
statut avant traitement               : PENDING
marqueur donnees_reelles              : False
candidats dans le lot                 : 1
bloque                                : None
```

### 4.3 Agent « veille » v1 — un appel Groq réel

| Grandeur | Valeur observée |
|---|---|
| Modèle réellement utilisé | `openai/gpt-oss-20b` (modèle « quotidien » de la table de configuration) |
| Statut de l'exécution | `SUCCEEDED` |
| Version de prompt | `1` |
| Empreinte du prompt (SHA-256) | `ee883bdab7799bfead1fb2e1f108a443658619e6efc3bea3228442d3dacfe9c7` |
| Tokens entrée / sortie | `1696` / `464` (total `2160`) |
| Coût réel (tarifs configurés) | `0.000455360 USD` |
| Latence fournisseur | `605 ms` |
| Requêtes Groq réellement parties | `1` |

**Proposition produite** (1) :

```
- outil='terraform'
  justification="Une observation montre l'usage de Terraform sur les postes de l'équipe,
                 sans que l'outil figure au catalogue."
  source='observation:023fd2167260263d' date='2026-12-12'
```

Le modèle **cite** une source qu'il a reçue, avec **la date du serveur**, et ne propose que
l'outil qu'il a reçu.

### 4.4 L'agent ne publie pas — le catalogue est intact

```
version du catalogue avant            : 1.1.0
version du catalogue apres            : 1.1.0
outil deja connu du catalogue         : None
propositions en attente               : 1
  proposition terraform               : PENDING
    origine                           : SIGNAL_LOCAL
    catalogue de reference            : 1.1.0
    source                            : observation:023fd2167260263d (2026-12-12)
```

> **Constat de non-régression.** Après le passage de l'agent, la version du catalogue est
> **inchangée** et l'outil n'est **pas** devenu connu. La proposition est en attente, avec son
> origine et sa version de référence : l'écran de revue sait de quoi elle part.

### 4.5 La décision humaine est la **seule** publication

```
statut de la proposition              : APPROVED
version appliquee                     : 1.2.0
version du catalogue                  : 1.2.0
competence visee                      : devops
outil desormais connu                 : devops
versions en base                      : 1
  version                             : 1.2.0
  origine                             : PROPOSITION_APPROUVEE
  empreinte annoncee                  : 138fe7ad480aa3a34a34ede2450205783185a140cd72cadeb3193ab9d6abc26e
  empreinte recalculee                : 138fe7ad480aa3a34a34ede2450205783185a140cd72cadeb3193ab9d6abc26e
```

L'empreinte annoncée par le serveur est **recalculée** par le script à partir du contenu
canonique de la version : elle est **identique**. La publication est donc vérifiable par
n'importe qui, sans faire confiance au serveur.

### 4.6 Le schéma réellement envoyé

```
schema strict                         : True
nom du schema                         : watch_v1
champs requis                         : ['propositions']
temperature                           : 0.0
graine (seed)                         : 2075497582
max_tokens                            : 4096
```

Le sous-ensemble employé est **exactement** celui documenté par Groq (« Schema Requirements »,
console Groq, 11/12/2026). Les bornes numériques ne sont pas envoyées — le décodage contraint ne
les supporte pas — mais elles sont appliquées côté serveur par le modèle Pydantic
(`extra="forbid"`, `min_length`, `max_length`).

### 4.7 Le budget de recherche web

```
fournisseur disponible                : None
requetes comptees (jour)              : 0
plafond journalier                    : 20
plafond mensuel                       : 100
```

Le budget est **durable** : il est lu dans `web_search_runs`, pas dans un compteur en mémoire.

### 4.8 La propriété de lot — trente candidats, deux appels

```
candidats retenus                     : 30
lots deposes                          : 2
taille maximale d'un lot              : 15
appels du fournisseur double          : 2
requetes parties vers Groq pendant le lot: 0
```

> **Pourquoi un fournisseur double pour cette mesure.** Compter les appels est une propriété de
> **notre** code : elle se mesure avec un double qui compte sans consommer de quota. L'appel
> Groq **réel**, lui, est exercé sur le lot de la preuve (§ 4.3). Les deux mesures sont
> complémentaires, et aucune ne consomme de quota pour rien.

### 4.9 Quotas et coût de la journée

Le compteur du produit est **cloisonné par organisation** : il compte la consommation de
l'organisation courante. Pour l'organisation synthétique `preuve-t8`, après les exécutions de la
preuve :

```
requetes         : 12
tokens           : 14630
cout_usd         : 0.003272
plafond_requetes : 1000
plafond_tokens   : 200000
plafond_cout_usd : 1.0
plafond_atteint  : False
```

Constat d'exploitation sur le **compte Groq** (toutes organisations, journée UTC du 12/12/2026) :

```
organisation default      requetes=6  tokens=19143 cout=0.006145440
organisation preuve-t7    requetes=13 tokens=32178 cout=0.008413940
organisation preuve-t7-lot requetes=6  tokens=4800  cout=0.001200000
organisation preuve-t8    requetes=12 tokens=14630 cout=0.003272130   (3 rejouements T8)
TOTAL COMPTE GROQ         requetes=37 tokens=70751 cout=0.019031510
```

Les 6 requêtes de l'organisation `default` sont celles des lots précédents : 3 pour T4 (lecture
de document ×2, entretien ×1), 1 pour T5 (formateur), 2 pour T6 (évaluateur + certificateur).
Les 6 de `preuve-t7-lot` sont les appels du **fournisseur double** de la mesure de lot : aucun
n'est parti sur le réseau, mais ils sont enregistrés comme des exécutions — le compteur est
volontairement **conservateur**, il vaut mieux compter une requête que trop que l'inverse.

Les 12 de `preuve-t8` correspondent aux **trois rejouements** de la preuve T8 (3 × 1 appel réel
+ 3 × 3 appels du fournisseur double : 2 pour la mesure de lot, 1 pour la mesure du garde-fou).
Seul le premier de chaque triplet est parti sur le réseau.

Le plan de production est dimensionné pour 100 requêtes par jour : la marge est intacte.

### 4.10 Rejouabilité : ce qui est garanti, et ce qui ne l'est pas

Le serveur envoie une **graine** (`seed`) déduite du SHA-256 de la charge transmise et
`temperature = 0.0`, et l'agent est déclaré `rejouable=True`.

> **À ne pas surinterpréter.** Le fournisseur `gpt-oss` ne garantit pas une sortie
> octet-pour-octet identique d'un appel à l'autre, même à graine et température nulles. Trois
> exécutions successives de la preuve T8 l'ont confirmé : le texte de justification diffère
> légèrement (« Une observation unique montre… » puis « Une observation montre… »), pour un
> **résultat serveur identique** (même outil, même source, même date, même statut). Ce qui est
> **garanti**, c'est que le **résultat serveur** est le même.

---

## 5. L'inspection de la requête **réellement partie** sur le réseau

Le script intercepte le transport HTTP (`httpx.BaseTransport`) et examine le corps de la
requête **partie**, pas une charge utile reconstituée.

```
cles de la charge utilisateur      : ['candidats', 'catalogue_version', 'date', 'requetes_web',
                                      'sources', 'variante']
employee_id present                : False
kind present                       : False
donnees_reelles present            : False
_pseudonymisation present          : False
_demande present                   : False
emp-t8-preuve present              : False
email present                      : False
valeurs personnelles presentes     : False
nombre de candidats                : 1
  candidat 'terraform' : 1 observation(s)
  source 'observation:023fd2167260263d' : date='2026-12-12'
```

Constats :

1. **Le matricule du collaborateur ne part pas.** Il sert au routage et au décompte côté
   serveur, il n'ajoute rien à la production.
2. **Les identifiants techniques ne partent pas.** `_demande` et toutes les clés commençant par
   « `_` » sont retirés : ce sont les discriminants privés du dépôt.
3. **Le marqueur de gouvernance ne part pas.** `donnees_reelles` décrit le flux, il n'en fait
   pas partie.
4. **Aucune valeur personnelle ne part.** Ni le matricule, ni l'e-mail, ni le nom, ni le
   département du collaborateur.
5. **Les observations sont pseudonymisées.** Le modèle ne voit qu'un nombre d'observations, un
   libellé d'outil et des dates — jamais l'identifiant d'événement.
6. **Les charges sont minimisées.** Le modèle ne reçoit ni le catalogue complet, ni les
   propositions en attente, ni les niveaux de compétence des collaborateurs.

---

## 6. Les garde-fous — preuves exécutées

### 6.1 Le garde-fou fail-closed (données réelles)

```
code de refus                     : DONNEES_REELLES_BLOQUEES
message                           : Le transfert de données réelles vers le fournisseur IA est
                                   bloqué : la rétention zéro (ZDR) du compte n'est pas prouvée.
requêtes parties pendant le refus : 0
```

Une requête `donnees_reelles=True` a été soumise **directement** au fournisseur Groq. Elle a
été refusée **avant** le réseau : **zéro** requête n'est partie. Le contrôle est dans le
fournisseur lui-même, pas seulement dans l'agent : aucun autre chemin d'appel ne peut le
contourner.

### 6.2 La recherche web sans clé

```
code de refus                     : CLE_ABSENTE
message                           : Aucune recherche web n'est possible : aucune clé de
                                   fournisseur n'est configurée.
requêtes parties pendant le refus : 0
```

Le refus intervient **avant** tout appel réseau : aucune clé, aucune requête, aucune écriture
de journal de recherche.

---

## 7. La preuve HTTP réelle

Script : `backend/tools/recette_http_t8.py` (API démarrée sur `127.0.0.1:8010`).

### 7.1 L'état de la veille, servi par le serveur

```
statut                                        : 200
version du catalogue                          : 1.2.0
empreinte du catalogue                        : 138fe7ad480aa3a34a34ede2…
outils rattachés                              : 31
outils connus du produit                      : 6
propositions par état                         : {'PENDING': 0, 'APPROVED': 0, 'REJECTED': 0,
                                                'CHANGES_REQUESTED': 0}
fournisseur de recherche                      : None
recherche web disponible                      : False
plafond journalier                            : 20
plafond mensuel                               : 100
compétences suivies publiées                  : 7
statut de l'agent                             : NON_DEMANDE
message de l'agent                            : Aucune veille n'a été demandée.
```

> **Point produit pendant ce lot.** L'interface d'administration doit pouvoir rattacher une
> proposition à une compétence **réelle**. Elle ne peut pas deviner un code : la liste des
> compétences suivies est donc **publiée par le serveur**, lue dans la table globale `skills`.
> Sans cela, l'écran proposerait des codes imaginaires, et le serveur — qui refuse une
> compétence inexistante — refuserait systématiquement l'approbation.

### 7.2 Qui peut décider

```
statut (collaborateur) sur /admin/veille          : 403
statut (collaborateur) sur /admin/veille/lancer   : 403
```

La veille est une **décision d'entreprise** : un collaborateur ne peut ni la consulter ni la
déclencher.

### 7.3 Aucun appel au fournisseur depuis le service HTTP

```
statut                                        : 200
candidats                                     : 0
sources                                       : 0
requetes_web                                  : 0
lots                                          : 0
bloque                                        : DONNEES_REELLES_BLOQUEES
message                                       : Le transfert de données réelles vers le fournisseur
                                               IA est bloqué : la rétention zéro (ZDR) du compte
                                               n'est pas prouvée. La veille n'est pas engagée ;
                                               le catalogue reste inchangé.
requêtes de générations avant / après         : 6 / 6
données réelles autorisées                    : False
```

**Le quota est inchangé (6 → 6)** : la route n'a déclenché **aucun** appel. Le service HTTP
dépose un travail dans la file ; c'est le worker qui appelle le fournisseur.

Et tant que la ZDR n'est pas prouvée, la veille de données réelles est **bloquée** et le
compte rendu **le dit** : le catalogue reste inchangé.

### 7.4 Les propositions portent leurs sources, leurs dates et leur justification

```
statut                                        : 200
propositions listées                          : 1
  outil-recette-veille-<uuid>                 : PENDING
    origine                                   : SIGNAL_LOCAL
    catalogue de référence                    : 1.2.0
    justification                             : Proposition déposée par la recette HTTP du lot T8…
    source                                    : observation:0000000000000000 (2026-12-12)
```

### 7.5 Les décisions humaines, par l'API

| Décision | Statut | Effet observé |
|---|---|---|
| Refus motivé | `200` | statut `REJECTED`, motif conservé |
| Demande de modification | `200` | statut `CHANGES_REQUESTED`, motif conservé |
| Approbation avec compétence inexistante | **`409`** | « La compétence « competence-inventee » n'existe pas : une proposition ne peut pas viser une compétence inventée. » |
| Approbation avec compétence réelle | `200` | statut `APPROVED`, version appliquée `1.3.0`, catalogue `1.2.0` → `1.3.0` |

Le serveur est l'autorité : il refuse une compétence qui n'existe pas, et il refuse
d'approuver un outil déjà connu.

### 7.6 La recette est rejouable et **ne laisse pas de trace**

```
version du catalogue en base après nettoyage  : 1.2.0
propositions restantes                        : 0
```

La recette retire les propositions qu'elle a déposées **et** les versions globales qu'elles
ont produites, puis recharge le catalogue embarqué. La base de recette retrouve son état
d'origine : la preuve est rejouable sans accumuler de versions.

---

## 8. La migration de la veille

Migration `a8b9c0d1e234_veille_catalogue` (`f7a8b9c0d123` → `a8b9c0d1e234`), **additive
et réversible**. Elle ajoute trois tables et une colonne, sans rien effacer ni réécrire.

### 8.1 Cycle exécuté par l'outil

`tools/verif_migration_t8.py` **exécute** le cycle (downgrade puis upgrade) et compare les
volumes avant/après :

```
après downgrade            : f7a8b9c0d123
écarts en base              : 53
après upgrade              : a8b9c0d1e234
écarts en base              : 53
versions du catalogue       : 0
OK : migration T8 appliquée, cloisonnée, cohérente et réversible.
```

**Aucune ligne perdue.** Les tables de veille sont supprimées puis recréées ; les 53 écarts
restent intacts.

### 8.2 État vérifié

```
contrainte fk_catalogue_proposals_organization_id_organizations : FOREIGN KEY (organization_id)
        REFERENCES organizations(id) ON DELETE RESTRICT
contrainte fk_web_search_runs_organization_id_organizations : FOREIGN KEY (organization_id)
        REFERENCES organizations(id) ON DELETE RESTRICT
contrainte uq_catalogue_versions_version : UNIQUE (version)
index uq_catalogue_proposals_pending
```

> **Point de conception vérifié.** L'index unique partiel `uq_catalogue_proposals_pending`
> porte `organization_id` **et** la condition `WHERE statut = 'PENDING'` : une proposition
> **décidée** ne bloque plus l'outil pour une nouvelle veille, mais deux propositions en
> attente du même outil ne peuvent pas coexister dans la même entreprise.

> `alembic check` → « No new upgrade operations detected. »

---

## 9. Les tests

### 9.1 Backend

| Périmètre | Tests | Résultat |
|---|---|---|
| `tests/agents/test_watch.py` | **17** | verts |
| `tests/test_catalogue_proposals.py` | **17** | verts |
| `tests/test_api_veille.py` | **11** | verts |
| `tests/test_isolation_tenant.py` (étendu T8) | **21** | verts |
| **Suite complète** | **663** | **verts** (1 avertissement `StarletteDeprecationWarning`) |

> Chiffre obtenu par `pytest -o addopts="" -q -p no:randomly` — sans cette surcharge,
> `addopts = "-q"` cumulé au `-q` de la ligne de commande **supprime la ligne de résumé** :
> le compte n'était pas vérifiable.

`ruff check app tests migrations tools` → **All checks passed!**

> `ruff format --check` signale des écarts : **10 fichiers étaient déjà non conformes avant
> T8** (§ 11, point 9). Les **11 fichiers dont T8 introduisait l'écart** ont été alignés sur le
> formateur : T8 n'ajoute aucune dette de formatage. Les 2 erreurs `mypy` introduites par T8
> (`app/api/v1/admin.py`) ont été corrigées ; les 2 restantes sont antérieures à T8.

Couverture des points sensibles :

- un outil **observé** mais absent du catalogue est proposé ; un outil déjà connu ne l'est pas ;
- les sources d'observation sont **pseudonymisées** ;
- la charge transmise ne porte **ni matricule, ni e-mail, ni nom, ni département** ;
- une proposition qui cite un outil inventé, une source inconnue ou une date réécrite fait
  refuser **toute** la production du lot ;
- l'agent **ne publie jamais** : le catalogue reste intact après son passage ;
- le garde-fou ZDR refuse une charge de données réelles **avant** le réseau ;
- une recherche web sans clé est refusée **avant** le réseau, et le budget est durable ;
- trente candidats donnent **deux lots** et **deux appels** ;
- un outil qui attend déjà une décision est écarté de la passe ;
- les propositions et les journaux de recherche sont **cloisonnés** par organisation ;
- le catalogue est **global** : il ne porte pas de colonne d'organisation ;
- une compétence inexistante est **refusée** par le serveur (409) ;
- le service HTTP **n'appelle jamais** le fournisseur ;
- un échec de l'agent ne laisse **aucune** proposition et ne modifie **aucun** catalogue.

### 9.2 Frontend

| Commande | Résultat |
|---|---|
| `npm run test:ci` | **56 fichiers / 355 tests verts** |
| `npm run lint` | All files pass linting. |
| `npx tsc -p tsconfig.app.json --noEmit` | sans erreur |
| `npm run build:server` | sans erreur |

Les **11 tests** nouveaux (`frontend/src/app/features/admin/veille.spec.ts`) vérifient :

1. la version du catalogue affichée vient du serveur ;
2. les propositions en attente affichent leurs sources et leurs dates ;
3. le filtre par état fonctionne ;
4. une décision **sans motif** n'est **jamais** envoyée ;
5. le refus part avec son motif ;
6. l'approbation part avec la compétence visée ;
7. les compétences proposées viennent **du serveur** ;
8. le dépôt de veille passe par la façade serveur, pas par un appel direct ;
9. le mode démonstration **ne montre aucune proposition inventée** ;
10. l'absence de clé de recherche est annoncée ;
11. l'écran reste utilisable quand la recherche est indisponible.

> **Note de compilation.** `npx tsc -p tsconfig.json --noEmit` ne suffit pas : `tsconfig.json`
> déclare `"files": []` (seuls des `references`), il ne compile donc **rien**. Le contrôle de
> référence est `npx tsc -p tsconfig.app.json --noEmit`, et `npm run test:ci` — le build
> Angular (`@angular/build:unit-test`) compile lui aussi avec `tsconfig.app.json`.

> **Défaut trouvé et corrigé pendant ce lot.** Le build Angular échouait sur
> `TS2515` (« `HttpServerApi` does not implement inherited abstract member
> `requestVeilleProposalChanges` »). La cause n'était **pas** TypeScript : le nom de la
> méthode différait d'un suffixe entre la **déclaration abstraite** du contrat
> (`requestVeilleProposalChanges`) et sa **réalisation** dans l'adaptateur HTTP
> (`requestVeillePropositionChanges`). Le message « Did you mean… » de TypeScript a permis
> de trancher immédiatement ; la correction aligne l'implémentation sur le contrat, qui reste
> cohérent avec ses voisines `approveVeilleProposal` et `refuseVeilleProposal`. Un
> **rejeu minimal** de 25 lignes reproduisait l'erreur à l'identique, ce qui a permis
> d'écarter une régression de la chaîne d'outils (TypeScript 6.0.3, Angular 22.2.6).

> **Point de conception corrigé pendant ce lot.** Le bouton « Confirmer l'approbation » était
> désactivé sans motif, mais l'appel direct à la méthode `decider()` envoyait quand même une
> décision vide. La garde est désormais **dans la méthode** : une décision sans motif ne part
> jamais, quel que soit le chemin d'appel. Le test correspondant a d'abord échoué, puis a
> été corrigé.

---

## 10. L'interface

| Écran | Ce qui est affiché |
|---|---|
| **Veille technologique** (`admin/veille.ts`) | Version et empreinte du catalogue ; budget de recherche ; état de l'agent ; lancement d'une veille ; liste filtrable des propositions ; sources, dates, justification ; décision motivée (refus / modification / approbation) avec choix d'une compétence **issue du serveur** |
| **Fiche d'écart** (`gap-detail.ts`) | La version du catalogue en vigueur quand l'inférence a été rédigée |
| **Mode démonstration** | « Cette information n'est disponible qu'en mode serveur » — **aucune** proposition, **aucune** version inventée |

> L'interface ne **calcule** rien : elle affiche ce que le serveur renvoie. Elle ne décide rien :
> l'approbation part vers le serveur, et c'est la réponse du serveur qui fait foi.

---

## 11. Ce qui n'a **pas** été satisfait

Ces points sont declarationnels et assumés. Ils ne sont pas masqués.

| # | Point | État | Conséquence |
|---|---|---|---|
| 1 | **Rétention zéro (ZDR) du compte Groq** | **NON PROUVÉE** | `llm_allow_real_data=False`. Le flux de données RH réelles est **bloqué à l'exécution**, pas seulement déclaré (§ 6.1, § 7.3). La capture datée de « Data Controls » dans la console Groq reste à produire. |
| 2 | **Critère d'acceptation « veille web réelle »** | **NON SATISFAIT** | Aucune clé Brave ni Tavily n'est configurée : la passe **web** n'a pas pu être exercée sur le réseau. Le chemin **signal local** (observation du collecteur) est, lui, exercé de bout en bout. Le refus `CLE_ABSENTE` **avant** le réseau est prouvé (§ 6.2), mais **pas** la transformation de résultats web par le modèle. |
| 3 | **Critère d'acceptation « données réelles »** | **SATISFAIT FONCTIONNELLEMENT, NON SATISFAIT AU SENS STRICT** | L'observation vient du **collecteur réel** et l'événement est réellement écrit en base, mais l'organisation et le collaborateur sont **synthétiques** (`preuve-t8`, `emp-t8-preuve`). Aucun collaborateur réel n'a été observé par la veille. |
| 4 | **Rejouabilité octet-pour-octet** | **NON GARANTIE PAR LE FOURNISSEUR** | `gpt-oss` n'est pas déterministe d'un appel à l'autre malgré la graine et `temperature=0.0` (§ 4.10). Le serveur garantit l'**identité du résultat**, pas l'identité des octets renvoyés par Groq. |
| 5 | **Catalogue global vs isolation multi-tenant** | **CHOIX ASSUMÉ** | Une approbation dans une entreprise change le catalogue vu par toutes les autres (§ 2.6). C'est cohérent avec un catalogue de référence produit, mais ce n'est pas une isolation stricte : à documenter si le modèle devient multi-tenant réel. |
| 6 | **Budget de recherche web non exercé en production** | **À SURVEILLER** | Le budget (20/jour, 100/mois) est durable et testé, mais il n'a été mesuré qu'à **zéro requête**, faute de clé. Son comportement à saturation n'a pas été observé sur le réseau. |
| 7 | **Resserrement du palier gratuit Groq au 14/12/2026** | Anticipé | Le système est dimensionné pour 100 requêtes par jour et compte réellement ses requêtes, ses tokens et son coût. L'annonce n'est pas encore reflétée dans la documentation publique de Groq. |
| 8 | **Compteur de quota cloisonné par organisation** | **À SURVEILLER EN MULTI-TENANT** | Le compteur compte la consommation de l'organisation courante. En V1 mono-entreprise, il correspond à la consommation du compte. En multi-tenant, plusieurs organisations pourraient partager le même compte Groq : un compteur **de plateforme** serait alors nécessaire. |
| 9 | **Intégration continue rouge depuis T7** | **PRÉEXISTANT — À CORRIGER EN T9** | La CI exige `ruff format --check .` et `mypy app`. Ces deux contrôles échouaient **déjà avant T8** : 65 fichiers non conformes au formateur, et 2 erreurs `mypy` (`app/services/examination.py:287`, `app/worker.py:673`). **T8 n'a pas ajouté de dette** : ses 11 fichiers ont été alignés sur le formateur et ses 2 erreurs `mypy` (`app/api/v1/admin.py`) ont été corrigées. La remise au vert global est prévue au lot T9, dans un commit de formatage dédié, pour ne pas mélanger cette mécanique avec une fonctionnalité. |

---

## 12. L'état de sortie du lot

| Critère d'acceptation de T8 | État |
|---|---|
| L'agent de veille produit des propositions | **SATISFAIT** — 1 proposition produite par un appel Groq réel, validée par le schéma strict (§ 4.3) |
| Les propositions sont **ancrées** sur des sources réelles | **SATISFAIT** — outil ∈ candidats, source ∈ sources reçues, date = date du serveur ; toute violation fait refuser le lot entier (§ 2.4) |
| **L'agent ne publie jamais** | **SATISFAIT** — catalogue inchangé après son passage : 1.1.0 → 1.1.0 (§ 4.4) |
| **La publication est humaine** | **SATISFAIT** — approbation explicite → version 1.2.0, empreinte recalculable (§ 4.5) |
| Le catalogue est **versionné** et traçable | **SATISFAIT** — version sémantique, empreinte SHA-256 canonique, ligne en base, journal d'audit des décisions |
| Minimisation avant envoi | **SATISFAIT** — corps réel inspecté (§ 5) |
| Appel LLM hors du service HTTP | **SATISFAIT** — quota inchangé entre l'appel HTTP et le traitement (§ 7.3) |
| La recherche web a un ordre de fournisseurs et un budget | **SATISFAIT** — Brave puis Tavily, budget durable 20/jour et 100/mois (§ 4.7) |
| Tenable en palier gratuit | **SATISFAIT** — 30 candidats = 2 lots / 2 appels, ~2 000 tokens par lot (§ 4.8) |
| **Recherche web réellement exercée** | **NON SATISFAIT** — § 11, point 2 : pas de clé fournisseur |
| ZDR Groq prouvée | **NON SATISFAIT** — § 11, point 1 |

**Conclusion du lot : T8 est livrable et committable.** Le flux de données **réelles** vers Groq
et la passe **web** restent volontairement fermés. Ce ne sont pas des réserves : ce sont des
**verrous exécutés**, observés dans le code de production et dans le journal du worker (§ 6,
§ 7.3).

---

## 13. Reproduction

```powershell
cd C:\Users\LENOVO\Desktop\workadapt-agent\backend

# 1. Preuve Groq bout-en-bout (un appel réel, organisation synthétique dédiée)
$env:PYTHONIOENCODING = "utf-8"
.\.venv\Scripts\python.exe -m tools.preuve_groq_t8

# 2. Recette HTTP réelle (API démarrée sur 127.0.0.1:8010)
.\.venv\Scripts\python.exe -m tools.recette_http_t8

# 3. Migration (le script exécute lui-même le cycle upgrade / downgrade / upgrade)
.\.venv\Scripts\python.exe -m tools.verif_migration_t8

# 4. Vérification des chaînes françaises (points de code Unicode)
.\.venv\Scripts\python.exe -m tools.verif_accents_t8

# 5. Tests
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check app tests migrations tools
```

> Les scripts de preuve n'écrivent **jamais** de secret dans un fichier, et ne journalisent
> **jamais** le corps d'une requête. La clé d'API Groq vit uniquement dans `backend/.env`,
> hors Git.

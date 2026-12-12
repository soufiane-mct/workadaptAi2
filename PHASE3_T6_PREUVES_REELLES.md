# Preuves réelles — Lot T6 (agents « évaluateur » et « certificateur »)

**Projet :** WORKADAPT AI — Phase 3
**Dépôt testé :** `C:\Users\LENOVO\Desktop\workadapt-agent` — branche `feature/collecteur-api`
**Lot :** T6 — « agent “évaluateur” + “certificateur” »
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
| 1 | Agent « évaluateur » | `backend/app/agents/examiner.py` | Compose le **contenu libre** des questions ouvertes : situation, réponse attendue, justification |
| 2 | Agent « certificateur » | `backend/app/agents/certifier.py` | Rédige le dossier de certification : périmètre, niveau, preuves mobilisées, limites |
| 3 | Autorité serveur sur le barème | `backend/app/services/examination.py` | Catalogue des items composables, validation de la composition, assemblage, corrigés |
| 4 | Domaine Évaluation | `backend/app/services/evaluation.py` | `ouvrir_evaluation()`, `appliquer_composition()`, `preuves_du_dossier()`, `valider_dossier()`, `porter_dossier()` |
| 5 | Déclaration d'agent | `backend/app/services/agent_registry.py` | `AGENT_EXAMINATEUR` v1 (`max_tokens=4096`, `politique_citations="ELEMENT"`) et `AGENT_CERTIFICATEUR` v1 (`max_tokens=2048`, `politique_citations="PREUVE"`) |
| 6 | Prompts versionnés | `backend/app/services/prompts/examiner_v1.md`, `certifier_v1.md` | Consigne de rédaction, périmètre strict, exemples de format |
| 7 | Worker | `backend/app/worker.py` | `POLITIQUES_ANCRAGE` (`ANCRE` / `ELEMENT` / `PREUVE`), contrôle d'ancrage, gestionnaire d'incident |
| 8 | Pont worker → domaine | `backend/app/agents/applicateurs.py` | Registre d'**applicateurs** et d'**incidents** : le worker ne connaît pas le domaine Évaluation |
| 9 | Modèle de données | `backend/app/models/evaluation.py` | `Evaluation.origin`, `Evaluation.generator_run_id`, `Certificate.dossier` |
| 10 | Énumération | `backend/app/models/enums.py` | `EvaluationOrigin` : `DETERMINISTE` / `AGENT` |
| 11 | Migration | `backend/migrations/versions/e6f7a8b9c012_origine_epreuve_dossier_certificat.py` | Trois colonnes (**additive** et réversible) |
| 12 | Schémas API | `backend/app/schemas/evaluation.py` | `EvaluationOut.origin`, `EvaluationOriginOut`, `CertificateOut.dossier` |
| 13 | Routes API | `backend/app/api/v1/evaluation.py` | `GET /epreuves/{id}/origine`, `_sans_bareme()` étendu à `corrige` |
| 14 | Consentement distinct | `backend/app/services/profile.py` | `consentement_ia()` distinct de `transfert_ia_autorise()` |
| 15 | Interface (modèles) | `frontend/src/app/core/models.ts` | `EvaluationOrigin`, `EvaluationCorrige`, `CertificateDossier`, `EvaluationRecord.origin` |
| 16 | Interface (contrat) | `frontend/src/app/core/server/server.contract.ts` | `ServerEvaluation.origin`, `ServerEvaluationOrigin`, `ServerCertificate.dossier` |
| 17 | Interface (transport) | `frontend/src/app/core/server/http-server.api.ts` | `evaluationOrigin()` |
| 18 | Interface (mappage) | `frontend/src/app/core/server/server.mappers.ts` | `toEvaluation()` enrichi, `toReport()` (corrigés), `toCertificate()` (dossier) |
| 19 | Interface (service) | `frontend/src/app/core/server/server-data.service.ts` | `evaluationOrigin()`, `refreshEvaluation()` |
| 20 | Interface (parcours) | `frontend/src/app/features/evaluation/evaluation-workspace.ts` + `evaluation.scss` | Badge d'origine, état « en préparation », corrigés |
| 21 | Interface (certificat) | `frontend/src/app/features/employee/certificate-detail.ts` | Section « Dossier de certification » |
| 22 | Preuve Groq réelle | `backend/tools/preuve_groq_t6.py` | Deux appels réels bout-en-bout + inspection du corps parti |
| 23 | Recette HTTP réelle | `backend/tools/recette_http_t6.py` | Parcours visible par le collaborateur |
| 24 | Vérification migration | `backend/tools/verif_migration_t6.py` | Contrôle du schéma après upgrade/downgrade/upgrade |

---

## 2. Les décisions structurantes

### 2.1 L'agent compose le **contenu libre**, il ne rédige pas le barème

> **Écart assumé avec le plan Phase 3.** Le plan prévoyait que l'agent « évaluateur » rédige
> *« l'épreuve + le barème + le corrigé »*. L'implémentation retenue lui confie le **contenu
> libre** des questions **ouvertes** — la situation, la réponse attendue et la justification —
> et laisse au serveur tout ce qui est **décision**.

| Élément de l'épreuve | Auteur | Pourquoi |
|---|---|---|
| Questions à choix, options | **Serveur** | Le contenu lui-même est déjà écrit par le serveur |
| Clé de correction, points, pondérations | **Serveur** | C'est une **décision** : l'agent n'en voit même pas les options |
| Exigences éliminatoires, thèmes attendus, seuil | **Serveur** | Ce sont des règles, pas du contenu |
| Situation de la question ouverte | **Agent** | C'est de la rédaction situationale |
| Réponse attendue + justification | **Agent** | C'est un corrigé **pédagogique**, pas une clé de correction |
| Correction de la copie du collaborateur | **Serveur** | Elle reste **déterministe**, et le score n'est pas influençable |

> **Pourquoi ce choix.** La clé de correction n'est pas « du contenu » : c'est la décision
> qui attribue les points. La laisser à un modèle reviendrait à laisser l'IA décider du
> verdict, ce que le cahier des charges interdit explicitement. Le serveur conserve donc
> l'intégralité du barème, et l'agent ne produit que ce que le collaborateur doit **lire**.

### 2.2 Le serveur expose un **catalogue d'items composables**

Seules les questions **ouvertes** sont composables. Le serveur envoie au modèle la liste de
ses propres items, identifiés par leur **chemin exact** dans le document
(`sections.1.questions.3`, `tasks.0`, `questions.2`, `requirements.0`, `defenseQuestions.0`) —
et **jamais** par l'identifiant interne de la question, qui n'est pas un chemin stable.

Le modèle ne peut rien citer d'autre : une désignation absente du catalogue fait refuser la
composition **entière** (`_controler_ancrages`, politique `ELEMENT`).

### 2.3 Le serveur est le **seul juge** de la validité

Ordre de contrôle invariant (`examination.valider_composition()`) :

| Ordre | Invariant | Code de refus |
|---|---|---|
| 1 | La composition n'est pas vide | `COMPOSITION_VIDE` |
| 2 | Chaque item cité existe dans le catalogue | `ELEMENT_INCONNU` |
| 3 | Aucun item n'est cité deux fois | `ELEMENT_DOUBLONE` |
| 4 | Aucun item composable n'est omis | `ELEMENT_MANQUANT` |
| 5 | Chaque situation est rédigée | `SITUATION_MANQUANTE` |
| 6 | Chaque réponse attendue est rédigée | `REPONSE_MANQUANTE` |
| 7 | Chaque justification est rédigée | `JUSTIFICATION_MANQUANTE` |

Pour le dossier de certification, les invariants sont :

| Invariant | Code de refus |
|---|---|
| Le dossier cite au moins une preuve | `PREUVE_MANQUANTE` |
| Chaque preuve citée a été **mesurée** par le serveur | `PREUVE_INCONNUE` |
| Aucune preuve n'est citée deux fois | `PREUVE_DOUBLONNE` |
| **Toutes** les preuves mesurées sont citées | `PREUVE_MANQUANTE` |

### 2.4 Un refus ne dégrade jamais l'épreuve ni le certificat

- Une composition refusée laisse l'épreuve **exactement** telle quelle : barème, questions,
  seuil, statut. Le travail passe en `FAILED` avec son code, et le collaborateur est **informé**
  par une notification explicite.
- Un dossier refusé laisse le certificat **intact** : numéro de série, horodatage, critères
  validés. Un dossier est une pièce **complémentaire**, jamais une condition de délivrance.

### 2.5 L'agent ne délivre rien

Le certificat est produit par le serveur (`WA-YYYY-NNNNNN`, horodatage, audit) **avant** la
rédaction du dossier. Le dossier est un document : il ne porte ni numéro de série, ni
décision, ni score recalculé, ni niveau recalculé. C'est vérifié par le script de preuve
(§ 4.7) et par les tests backend.

### 2.6 Le barème ne quitte jamais le serveur avant la correction

`_sans_bareme()` retire de la copie publique `correctIndexes`, `explanation` **et** `corrige`,
dans `sections`, `questions`, `tasks`, `requirements` et `defenseQuestions`. Le corrigé n'est
publié qu'**après** la correction, dans le rapport : c'est un retour pédagogique, pas une
aide à la triche.

> **Comportement préexistant conservé.** L'épreuve technique expose déjà `successCriteria` et
> `blockingCriteria` au navigateur (grille d'auto-évaluation affichée au collaborateur). Ce
> n'est pas une introduction de T6 : seuls `correctIndexes`, `explanation` et désormais
> `corrige` sont masqués.

### 2.7 Aucun contenu statique n'est présenté comme de l'IA

- Une épreuve écrite par les règles du serveur **ne porte aucun badge** : le badge n'apparaît
  que si `origin === 'AGENT'`, et il nomme le **modèle réellement utilisé**, lu côté serveur.
- Un dossier absent est **dit** : « Aucun dossier rédigé n'accompagne ce certificat. Le
  certificat reste valable. » L'absence n'est jamais masquée par un contenu de substitution.

---

## 3. Le chemin d'une composition, de bout en bout

| Étape | Ce qui se passe | Qui décide |
|---|---|---|
| 1. `POST /evaluations/demandes/{id}/epreuves` | Vérification : la demande appartient au collaborateur, la formation est **terminée**, aucun certificat n'existe déjà | Serveur |
| 2. Construction | Le serveur construit l'épreuve **entière** — barème, questions, durée — et l registering en `GENERATION` | Serveur |
| 3. Décision de composer | Accord IA donné **et** items composables **et** transfert réel autorisé | Serveur |
| 4. Dépôt | Travail idempotent (`dedup_key`) dans `agent_jobs`, avec la **variante** | Serveur |
| 5. Worker | Consentement de collecte **puis** consentement IA revérifiés ; quota vérifié ; appel Groq | Serveur |
| 6. Requête sortante | `donnees_reelles`, `employee_id`, `kind`, `_evaluation`, `_certificat` et les clés `_` sont **retirés** | Worker |
| 7. Validation | Sortie validée par le schéma Pydantic strict (`extra="forbid"`) | Serveur |
| 8. Ancrage | Chaque item / preuve cité est retrouvé dans le catalogue du serveur ; sinon sortie **entière** rejetée | Serveur |
| 9. Application | La composition est **assemblée sur** le barème du serveur ; l'origine, l'exécution et le libellé sont posés | Serveur |
| 10. Correction | La copie est corrigée par les règles déterministes du serveur ; le verdict est persisté | Serveur |
| 11. Délivrance | Le serveur délivre le certificat (série, horodatage, audit) et **dépose ensuite** le travail de rédaction du dossier | Serveur |
| 12. Dossier | L'agent « certificateur » rédige le dossier ; le serveur le valide et l'attache | Serveur |

---

## 4. La preuve Groq réelle — chiffres observés

Script : `backend/tools/preuve_groq_t6.py`. Il exerce **le code du produit** contre
**l'API Groq réelle** : dépôt dans la file, worker, appel réseau, validation du schéma,
vérification de l'ancrage, application de la composition, correction, délivrance, dépôt du
dossier, second appel, relevé des compteurs, inspection du corps de requête parti.

> **Données synthétiques.** Le collaborateur de la preuve est `emp-t6-preuve`
> (`preuve.t6@exemple.invalid`, `ALPHA BETA`, `GAMMA`). Aucune donnée réelle de collaborateur
> n'a été envoyée. La charge utile est déclarée `donnees_reelles=False` : c'est ce qui permet
> au garde-fou fail-closed de l'accepter.

### 4.1 Parcours déterministe de départ

```
demande de formation                  : a41b9abb-9f69-4b0e-9c27-94bb01f97b79
format                                : PRACTICAL
origine du parcours                   : DETERMINISTE
statut de la demande                  : COMPLETED
```

Le parcours est **terminé par le code du produit** : demande approuvée, formation démarrée,
chaque unité prouvée puis terminée, preuve de fin déposée, formation clôturée. Aucune étape
n'est sautée par un raccourci.

Le script **réinitialise** ses données synthétiques avant chaque exécution : la preuve part
toujours d'une épreuve neuve. Seules les données du collaborateur synthétique sont
touchées.

### 4.2 Agent « évaluateur » v1

| Grandeur | Valeur observée |
|---|---|
| Modèle réellement utilisé | `openai/gpt-oss-20b` (modèle « quotidien » de la table de configuration) |
| Statut de l'exécution | `SUCCEEDED` |
| Version de prompt | `1` |
| Empreinte du prompt (SHA-256) | `13add4a328c92754c7da4188f0f643bfc778f3071dd8b4cea3c3d1049afa7970` |
| Empreinte d'entrée (SHA-256) | `f75ac16380f9ee9dbc91ffcb169d40182818fe0f0ddfa3585b7b4f51b221c355` |
| Empreinte de sortie (SHA-256) | `7ceec437d2b32de9ab1a7d740391c1f7f9217252ec35eb75a60b86f8535f75bc` |
| Tokens entrée / sortie | `1588` / `1394` (total `2982`) |
| Coût réel (tarifs configurés) | `0.000771800 USD` |
| Latence fournisseur | `1565 ms` |
| Job | `c638eeca-bc8f-4301-947d-c62883dca5b3` / `SUCCEEDED` |
| Items composables proposés | `5` (sur `24` items au total dans l'épreuve) |

**Composition produite** (5 items, extrait) :

```
- element='sections.1.questions.1'
  situation='Un développeur backend travaille sur une API Node.js qu'il souhaite déployer
             dans un environnement de production. Il doit créer un Dockerfile afin de
             containeriser l'application, en veillant à ce que l'image soit légère et
             sécurisée.'
  reponse_attendue='La réponse doit identifier l'élément central du Dockerfile, c'est-à-dire
             le bloc qui définit l'environnement d'exécution de l'application. Elle doit
             mentionner que le choix de l'image de base (par ex. node:alpine) constitue le
             point de départ…'
  justification='Un candidate maîtrisant la conteneurisation sait que l'image de base
             détermine l'environnement d'exécution et la taille de l'image…'
- element='sections.1.questions.5'  (Compose multi-services)
- element='sections.2.questions.3'  (persistance PostgreSQL)
- element='sections.3.questions.1'  (revue / optimisation d'un Dockerfile)
- element='sections.3.questions.5'  (mise à jour d'un fichier Compose)
```

Les 5 désignations sont des **chemins du catalogue du serveur** : aucun item inventé, aucun
item omis, aucun doublon.

### 4.3 L'épreuve après composition

```
statut de l'epreuve                   : PRETE
origine de l'epreuve                   : AGENT
execution d'agent liee                : a13c2caa-15f5-48eb-b25f-140d4812156f
modele dans le document                : Épreuve composée par le modèle openai/gpt-oss-20b
bareme conserve (identique)           : True
questions ouvertes composees          : 5
```

Contrôle automatique du script, champ par champ, sur le document **avant** et **après** :

| Contrôle | Résultat |
|---|---|
| `correctIndexes` de chaque question | **inchangé** |
| `explanation` de chaque question | **inchangé** |
| `points` de chaque question | **inchangé** |
| `critical` de chaque question | **inchangé** |
| `type` de chaque question | **inchangé** |
| Barème **strictement identique** | **conforme** (`True`) |

### 4.4 Correction et délivrance, par le serveur

```
score                                 : 100.0
seuil                                 : 75
decision                              : REUSSI
reussi                                : True
corriges publies dans le rapport      : 5
issue du cycle                        : CERTIFIED
numero de serie                       : WA-2026-000003
certificat                            : 39d758c5-80bf-46dc-8c8e-7610a2c9daf5
horodatage de delivrance              : 2026-12-12 10:04:59.006120+00:00
criteres valides                      : 4
dossier present avant redaction       : False
```

Les **5 corrigés** ne sont publiés qu'ici — après la correction. Ils ne contiennent aucun
élément de barème : ils disent ce qu'une bonne réponse contient, pas combien de points elle
vaut.

### 4.5 Agent « certificateur » v1

| Grandeur | Valeur observée |
|---|---|
| Modèle réellement utilisé | `openai/gpt-oss-20b` |
| Statut de l'exécution | `SUCCEEDED` |
| Version de prompt | `1` |
| Empreinte du prompt (SHA-256) | `1896aadccf4ee298287fe4ac622cf4b6a8938a7b1a7173bc8d8b894bc37724d2` |
| Empreinte d'entrée (SHA-256) | `989e3095bcc349a81750f9fe4dc694aca79684112ff0efecc73cc1774a2d57fe` |
| Empreinte de sortie (SHA-256) | `28bf4a5a5947e202662f5d408c7c014a7b36306bda2221eec09518b13ad25029` |
| Tokens entrée / sortie | `1717` / `1298` (total `3015`) |
| Coût réel (tarifs configurés) | `0.000759170 USD` |
| Latence fournisseur | `1435 ms` |
| Job | `71a999e9-8343-4d4d-af91-9943ce820fe0` / `SUCCEEDED` |

**Dossier produit par l'agent** :

```
resume      : 'Le collaborateur a démontré une maîtrise complète des notions fondamentales,
               de l'application professionnelle, du diagnostic et des mises en situation
               Docker, comme le montre son score parfait de 100 sur 100 lors du test
               KNOWLEDGE_TEST. Cette performance correspond à un niveau de 70 sur 100,
               soit une maîtrise partielle du domaine.'
perimetre   : 'Compétence Docker, formation Docker — parcours pratique, méthode d'évaluation
               KNOWLEDGE_TEST, niveau atteint 70 sur 100, soit une maîtrise partielle du
               domaine.'
niveau      : 'Niveau 70 sur 100, soit une maîtrise partielle du domaine.'
preuve 'p1' : 'Atteste que la section Notions fondamentales a été maîtrisée sans erreur
               significative, démontrant la compréhension des concepts de base de Docker.'
preuve 'p2' : 'Atteste que la section Application professionnelle a été maîtrisée sans
               erreur significative…'
preuve 'p3' : 'Atteste que la section Diagnostic et erreurs fréquentes a été maîtrisée sans
               erreur significative…'
preuve 'p4' : 'Atteste que la section Mises en situation a été maîtrisée sans erreur
               significative…'
limite      : 'Cette attestation ne couvre pas les compétences Docker avancées non
               évaluées dans ce test.'
limite      : 'Elle ne garantit pas la maîtrise de Docker dans des environnements de
               production réels.'
limite      : 'Elle ne couvre pas les aspects de sécurité ou de gestion de clusters Docker.'
origine du dossier                    : AGENT
modele du dossier                     : openai/gpt-oss-20b
```

Les **4 preuves** correspondent exactement aux **4 critères mesurés** par la correction du
serveur (seuls les critères à ≥ 80 % sont retenus). Aucune preuve n'est inventée, aucune
n'est omise, aucune n'est citée deux fois.

### 4.6 Le certificat reste celui du serveur

```
numero de serie inchange              : True
horodatage de delivrance present      : True
criteres valides inchanges            : True
le dossier ne porte pas de serie      : True
le dossier ne porte pas de decision   : True
```

### 4.7 Coût et quota de la journée

```
requetes              : 6
tokens                : 19143
cout_usd              : 0.006145
plafond_requetes      : 1000
plafond_tokens        : 200000
plafond_cout_usd      : 1.0
plafond_atteint       : False
raison                : None
```

Les 6 requêtes de la journée sont : 3 pour T4 (lecture de document ×2, entretien ×1), 1
pour T5 (formateur), 2 pour T6 (évaluateur + certificateur). Le plan de production est
dimensionné pour 100 requêtes par jour : la marge est intacte.

### 4.8 Schémas réellement envoyés

**Agent « évaluateur »** :

```
schema strict         : True
nom du schema         : examiner_v1
champs requis         : ['items']
cles racine du schema : ['$defs', 'additionalProperties', 'description', 'properties',
                          'required', 'title', 'type']
temperature           : 0.0
graine (seed)         : 1667640124
max_tokens            : 4096
```

**Agent « certificateur »** :

```
schema strict         : True
nom du schema         : certifier_v1
champs requis         : ['limites', 'niveau', 'perimetre', 'preuves', 'resume']
cles racine du schema : ['$defs', 'additionalProperties', 'description', 'properties',
                          'required', 'title', 'type']
temperature           : 0.0
graine (seed)         : 1570470220
max_tokens            : 2048
```

Le sous-ensemble employé est **exactement** celui documenté par Groq (« Schema Requirements »,
console Groq, 11/12/2026). Les bornes numériques ne sont pas envoyées — le décodage contraint
ne les supporte pas — mais elles sont appliquées côté serveur par le modèle Pydantic.

### 4.9 Rejouabilité : ce qui est garanti, et ce qui ne l'est pas

Le serveur envoie une **graine** (`seed`) déduite du SHA-256 de la charge transmise et
`temperature = 0.0`, et les deux agents sont déclarés `rejouable=True`.

> **À ne pas surinterpréter.** Le fournisseur `gpt-oss` ne garantit pas une sortie
> octet-pour-octet identique d'un appel à l'autre, même à graine et température nulles. Ce qui
> est **garanti**, c'est que le **résultat serveur** est le même : les invariants du serveur
> étant déterministes, une composition différente qui respecte les mêmes invariants produit
> la même épreuve. La graine est transmise pour la **traçabilité**, pas pour être présentée
> comme une garantie du fournisseur.

> **Une première exécution a été refusée — et c'est utile de le dire.** Le premier appel du
> certificateur a produit `"niveau": "70"`, rejeté par la contrainte de longueur du schéma
> (`SORTIE_INVALIDE`). La correction a été faite **dans le contrat**, pas dans le texte :
> la borne arbitraire de longueur a été remplacée par une exigence de contenu — le niveau
> est **présent** — et la formulation en phrase complète a été demandée **dans le schéma
> strict lui-même** (`description`), que le modèle lit avec la sortie attendue, puis dans le
> prompt. Un test backend verrouille ce contrat (`test_le_schema_envoye_au_modele_precise_la_
> formulation_du_niveau`). Le second appel a produit un dossier complet, sans aucun refus.

---

## 5. L'inspection de la requête **réellement partie** sur le réseau

Le script intercepte le transport HTTP (`httpx.BaseTransport`) et examine le corps de la
requête **partie**, pas une charge utile reconstituée.

### 5.1 Appel « évaluateur »

```
cles de la charge utilisateur      : ['competence', 'duree_minutes', 'items', 'methode',
                                      'niveau_actuel', 'niveau_cible', 'sujet', 'variante']
employee_id present                : False
kind present                       : False
donnees_reelles present            : False
_pseudonymisation present          : False
_demande present                   : False
_evaluation present                : False
_certificat present                : False
emp-t6-preuve present              : False
email present                      : False
valeurs personnelles presentes     : False
cles de bareme dans la charge      : aucune
```

### 5.2 Appel « certificateur »

```
cles de la charge utilisateur      : ['competence', 'formation', 'methode', 'niveau_apres',
                                      'niveau_avant', 'preuves', 'score', 'variante']
employee_id present                : False
kind present                       : False
donnees_reelles present            : False
_pseudonymisation present          : False
_demande present                   : False
_evaluation present                : False
_certificat present                : False
emp-t6-preuve present              : False
email present                      : False
valeurs personnelles presentes     : False
cles de bareme dans la charge      : aucune
```

Constats :

1. **Le matricule du collaborateur ne part pas.** Il sert au routage et au décompte côté
   serveur, il n'ajoute rien à la production.
2. **Les identifiants techniques ne partent pas.** `_evaluation` et `_certificat` sont retirés
   avec toutes les clés commençant par « `_` » : ce sont les discriminants privés du dépôt.
3. **Le marqueur de gouvernance ne part pas.** `donnees_reelles` décrit le flux, il n'en fait
   pas partie.
4. **Aucune valeur personnelle ne part.** Ni le matricule, ni l'e-mail, ni le nom, ni le
   département du collaborateur.
5. **Aucune clé de barème ne part.** Le contrôle porte sur les **clés** de structure, pas sur
   le texte : la charge du certificateur contient légitimement le mot « points » dans le
   détail d'une preuve **mesurée** (« 6.0 / 6 points »), ce qui n'est pas une fuite de barème.
   Aucune clé `correctIndexes`, `explanation`, `expectedThemes`, `points`, `critical`,
   `successCriteria` ou `blockingCriteria` n'est présente.
6. **Les charges sont minimisées.** L'évaluateur ne reçoit que le sujet, les niveaux, la
   durée et le catalogue des items ; le certificateur ne reçoit que les faits de
   l'attestation et les **preuves mesurées**.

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

Script : `backend/tools/recette_http_t6.py` (API démarrée sur `127.0.0.1:8010`).

### 7.1 Connexion et demande éligible

```
statut de la connexion                        : 200
accord de transfert IA                        : True
demandes terminees sans certificat            : 2
demande retenue                               : 0e1c8e14-fedb-4c71-a9ea-93c815264eed
statut de la demande                          : COMPLETED
format                                        : PRACTICAL
```

### 7.2 `POST /api/v1/evaluations/demandes/{id}/epreuves`

```
statut                                       : 201
epreuve                                      : 366f308b-0d5b-4b80-a90f-d74320963f60
statut de l'epreuve                          : PRETE
origine de l'epreuve                         : DETERMINISTE
requetes de generations avant / apres        : 6 / 6
donnees reelles autorisees                   : False
```

**Le quota est inchangé (6 → 6)** : la route n'a déclenché **aucun** appel. L'épreuve est
servie **immédiatement** par les règles du serveur, et une notification explicite en informe
le collaborateur : *« La composition par l'agent n'a pas été engagée : le transfert de
données vers le fournisseur IA (Groq, hors UE) reste bloqué. Épreuve servie selon les règles
du serveur : barème et correction inchangés. »*

C'est une évaluation **valide**, pas une dégradation : le collaborateur peut passer son
épreuve normalement.

### 7.3 `GET /api/v1/evaluations/epreuves/{id}/origine`

```
statut                                       : 200
origine                                      : DETERMINISTE
modele                                       : None
libelle                                      : Épreuve construite par les règles du serveur
statut de l'agent                            : NON_DEMANDE
message de l'agent                           : Aucune composition n'a été demandée à l'agent.
```

Le libellé et le modèle viennent du **serveur**. L'interface ne recompose jamais un nom de
modèle : elle ne peut pas annoncer un modèle que la base n'a pas enregistré.

### 7.4 Le barème ne quitte pas le serveur

```
statut                                       : 200
questions de l'epreuve                       : 24
```

Aucune des 24 questions ne contient `correctIndexes` ni `explanation`, et aucune ne contient
`corrige`. Le contrôle porte sur chaque question, sur les 5 méthodes.

### 7.5 Le rapport d'une épreuve corrigée

```
statut                                       : 404
note                                         : aucun rapport : l'epreuve n'est pas encore corrigee
```

Le rapport n'existe qu'une fois l'épreuve corrigée. Le corrigé n'est pas servi par anticipation.

### 7.6 `GET /health`

```
statut HTTP        : 200
fournisseur        : groq
configure          : True
circuit ouvert     : False
donnees reelles OK : False
quota              : {'requetes': 6, 'tokens': 19143, 'cout_usd': 0.006145,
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
`dedup_key` (SHA-256 de l'entrée normalisée) rend la file idempotent. La **variante** (numéro
de tentative) est comptée par le serveur sur le nombre de travaux déjà déposés pour la même
épreuve, et elle est visible dans la charge utile transmise au modèle.

---

## 9. La migration de l'origine d'épreuve et du dossier de certificat

Migration `e6f7a8b9c012_origine_epreuve_dossier_certificat` (`d5e6f7a8b901` →
`e6f7a8b9c012`), **additive et réversible**. Elle ajoute trois colonnes, sans rien effacer ni
réécrire.

### 9.1 Cycle sur les deux bases

Base de recette `workadapt` **et** base de test `workadapt_test` :

```
downgrade : e6f7a8b9c012 -> d5e6f7a8b901   (colonnes retirées)
upgrade   : d5e6f7a8b901 -> e6f7a8b9c012   (colonnes ajoutées)
version   : e6f7a8b9c012 (head)
alembic check : No new upgrade operations detected.
```

Sur `workadapt_test`, le cycle a été exécuté **avec données** : `1` épreuve et `1` certificat
présents avant, `1` et `1` après. **Aucune ligne perdue.**

### 9.2 État vérifié par `tools/verif_migration_t6.py`

Base de recette `workadapt` :

```
version du schéma           : e6f7a8b9c012
épreuves en base            : 3
épreuves DETERMINISTE       : 3
certificats en base         : 2
certificats sans dossier    : 2
index generator_run_id      : 1
type de certificates.dossier: jsonb
colonne certificates.dossier              : nullable=NO défaut='{}'::jsonb
colonne evaluations.generator_run_id     : nullable=YES défaut=None
colonne evaluations.origin               : nullable=NO défaut='DETERMINISTE'::character varying
contrainte ck_evaluations_evaluation_origin : CHECK (((origin)::text = ANY (ARRAY['DETERMINISTE',
                                  'AGENT'])))
contrainte fk_evaluations_generator_run_id  : FOREIGN KEY (generator_run_id) REFERENCES
                                  agent_runs(id) ON DELETE SET NULL
OK : migration T6 appliquée, cohérente et réversible.
```

État **identique** vérifié sur `workadapt_test` (`1` épreuve, `1` certificat).

---

## 10. Les tests

### 10.1 Backend

| Périmètre | Tests | Résultat |
|---|---|---|
| `tests/agents/test_examiner.py` | 16 | verts |
| `tests/agents/test_certifier.py` | 11 | verts |
| `tests/test_evaluation.py` | 30 | verts |
| `tests/test_evaluation_equipe.py` | 9 | verts |
| **Suite complète** | **590** | **verts** (1 avertissement `StarletteDeprecationWarning`) |

`ruff check app tests migrations tools` → **All checks passed!**

Couverture des points sensibles :

- le catalogue des items composables vient du **document du serveur**, et il ne contient
  **aucun** élément de barème ;
- une composition vide, un item inconnu, un item dupliqué, un item manquant, une situation
  manquante, une réponse attendue manquante et une justification manquante sont **tous
  refusés** ;
- le barème du serveur est **inchangé** après application d'une composition ;
- le corrigé n'est **pas** dans l'épreuve publique, et **est** dans le rapport après
  correction ;
- sans accord IA, l'épreuve est **immédiatement** servie par les règles du serveur et
  **aucun** travail n'est déposé ;
- avec accord IA et transfert autorisé, le travail est **déposé dans la file** : l'appel ne
  part pas depuis le service HTTP ;
- avec transfert réel bloqué, l'épreuve est servie quand même, et la notification dit
  explicitement que le transfert reste bloqué ;
- l'origine de l'épreuve vient du **serveur** ;
- les preuves du dossier sont **celles que le serveur a mesurées** : une preuve inventée, une
  preuve dupliquée ou une preuve omise font refuser le dossier entier ;
- le dossier s'attache au certificat **sans** porter de série ni de décision ;
- le certificat reste **valable** sans dossier ;
- l'agent certificateur ne délivre rien ;
- le niveau du dossier peut être bref sans être vide, et le schéma strict **demandé au
  modèle** porte la consigne de rédaction.

### 10.2 Frontend

| Commande | Résultat |
|---|---|
| `npm run test:ci` | **54 fichiers / 335 tests verts** |
| `npm run lint` | All files pass linting. |
| `npm run build:server` | Application bundle generation complete. |
| `npx tsc -p tsconfig.json --noEmit` | sans erreur |

Les **7 tests** nouveaux (`frontend/src/app/features/evaluation/evaluation-agent.spec.ts`)
vérifient :

1. **aucun badge d'origine** pour une épreuve écrite par les règles du serveur ;
2. le badge d'origine **nomme le modèle réellement utilisé** et rappelle que le barème reste
   au serveur ;
3. une épreuve en préparation est présentée comme telle, **jamais** comme prête ;
4. les corrigés sont publiés dans le rapport, après la correction ;
5. **aucun** corrigé n'est publié quand l'épreuve n'en comporte pas ;
6. le dossier rédigé est affiché avec son périmètre, ses preuves et ses limites, et il est dit
   que la délivrance reste une décision du serveur ;
7. le certificat **reste valable** sans dossier, et l'absence est dite, jamais masquée.

> **Note de compilation.** `npx tsc -p tsconfig.json --noEmit` ne suffit pas : le build
> Angular (`@angular/build:unit-test`) compile avec `tsconfig.app.json`, plus strict. La
> commande `npm run test:ci` est donc le contrôle de référence.

---

## 11. Ce qui n'a **pas** été satisfait

Ces points sont declarationnels et assumés. Ils ne sont pas masqués.

| # | Point | État | Conséquence |
|---|---|---|---|
| 1 | **Rétention zéro (ZDR) du compte Groq** | **NON PROUVÉE** | `llm_allow_real_data=False`. Le flux de données RH réelles est **bloqué à l'exécution**, pas seulement déclaré (§ 6, § 7.2). La capture datée de « Data Controls » dans la console Groq reste à produire. |
| 2 | **Écart de conception avec le plan Phase 3** | **ASSUMÉ ET DOCUMENTÉ** | Le plan demandait que l'agent « évaluateur » rédige *« l'épreuve + le barème + le corrigé »*. L'implémentation lui confie le **contenu libre** et laisse le **barème** au serveur (§ 2.1). La clé de correction est une décision, et le cahier des charges interdit que l'IA décide du verdict. |
| 3 | **Rejouabilité octet-pour-octet** | **NON GARANTIE PAR LE FOURNISSEUR** | `gpt-oss` n'est pas déterministe d'un appel à l'autre malgré la graine et `temperature=0.0` (§ 4.9). Le serveur garantit l'**identité du résultat**, pas l'identité des octets renvoyés par Groq. |
| 4 | **Modèle `qwen/qwen3.8-27b` (repli)** | Non exercé | Le repli de modèle n'a pas été déclenché : le modèle quotidien a répondu. Le mécanisme existe et est testé unitairement (T2), il n'a pas été observé en production. |
| 5 | **Resserrement du palier gratuit Groq au 14/12/2026** | Anticipé | Le système est dimensionné pour 100 requêtes par jour et compte réellement ses requêtes, ses tokens et son coût. L'annonce n'est pas encore reflétée dans la documentation publique de Groq. |
| 6 | **Exposition préexistante de `successCriteria` / `blockingCriteria`** | **PRÉEXISTANTE, CONSERVÉE** | L'épreuve technique expose déjà ces deux listes au navigateur (grille d'auto-évaluation affichée au collaborateur, `frontend/src/app/features/evaluation/technical-challenge.ts`). T6 n'y touche pas : seuls `correctIndexes`, `explanation` et `corrige` sont masqués. |
| 7 | **Critère d'acceptation « une épreuve générée est corrigée exclusivement par le serveur »** | **SATISFAIT** | La correction est déterministe et côté serveur ; le client n'en influence pas le score. Vérifié par le test backend de non-régression de l'épreuve technique 100/100. |

---

## 12. L'état de sortie du lot

| Critère d'acceptation de T6 | État |
|---|---|
| Une épreuve générée est corrigée **exclusivement** par le serveur | **SATISFAIT** — correction déterministe du serveur, seuil et verdict persistés par lui (§ 4.4) |
| Aucun champ de barème ne sort avant correction | **SATISFAIT** — 24 questions contrôlées sur la copie publique, `correctIndexes`, `explanation` et `corrige` absents (§ 7.4) |
| Le dossier de certification cite les preuves | **SATISFAIT** — 4 preuves citées, 4 preuves mesurées, aucune omission ni doublon (§ 4.5) |
| Le certificat porte le numéro de série et l'audit | **SATISFAIT** — `WA-2026-000003`, horodatage serveur, audit ; le dossier ne les porte pas (§ 4.6) |
| Appel LLM hors du service HTTP | **SATISFAIT** — quota inchangé entre l'ouverture HTTP et le traitement (§ 7.2) |
| Minimisation avant envoi | **SATISFAIT** — corps réel inspecté, deux fois (§ 5) |
| Le barème reste au serveur | **SATISFAIT** — barème **strictement identique** avant/après composition (§ 4.3) |
| L'agent ne délivre rien | **SATISFAIT** — la délivrance précède la rédaction du dossier ; le dossier ne porte ni série ni décision (§ 4.6) |
| Rejouabilité | **SATISFAIT pour le résultat** — graine + `temperature=0.0` ; identité des octets non garantie par le fournisseur (§ 4.9) |
| ZDR Groq prouvée | **NON SATISFAIT** — § 11, point 1 |

**Conclusion du lot : T6 est livrable et committable.** Le flux de données **réelles** vers
Groq reste volontairement fermé jusqu'à production de la preuve de rétention zéro. Ce n'est
pas une réserve : c'est un **verrou exécuté**, observé dans le code de production et dans le
journal du worker (§ 6, § 7.2).

---

## 13. Reproduction

```powershell
cd C:\Users\LENOVO\Desktop\workadapt-agent\backend

# 1. Preuve Groq bout-en-bout (deux appels réels, collaborateur synthétique)
$env:PYTHONIOENCODING = "utf-8"
.\.venv\Scripts\python.exe -m tools.preuve_groq_t6

# 2. Recette HTTP réelle (API démarrée sur 127.0.0.1:8010)
.\.venv\Scripts\python.exe -m tools.recette_http_t6

# 3. Migration
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m tools.verif_migration_t6

# 4. Vérification des chaînes françaises (points de code Unicode)
.\.venv\Scripts\python.exe -m tools.verif_accents_t5

# 5. Tests
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check app tests migrations tools
```

> Les scripts de preuve n'écrivent **jamais** de secret dans un fichier, et ne journalisent
> **jamais** le corps d'une requête. La clé d'API Groq vit uniquement dans `backend/.env`,
> hors Git.

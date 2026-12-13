# Exigences pour les agents IA — tirées de la recette en conditions réelles

**Phases 1, 2 et 3 — Projet WORKADAPT AI**
Source Phase 1/2 : `REAL_LIFE_TESTING_RESULTS.md` (recette réelle du 8 et 9 décembre 2026,
collaborateur `emp-0010`, API `127.0.0.1:8010`, PostgreSQL `127.0.0.1:5433`)
Source Phase 3 : `REAL_LIFE_TESTING_RESULTS_PHASE3.md` (recette du 13 décembre 2026)

> **Ce document ne décrit pas une vision.** Chaque exigence ci-dessous répond à un
> constat **observé** pendant la recette : une commande exécutée, une réponse HTTP
> lue, une ligne PostgreSQL relevée, un écran qui affichait quelque chose de faux.
> Les exigences non justifiées par un constat n'y figurent pas.
>
> **Aucun agent n'a été écrit en Phase 1/2.** Tout ce qui suit est à faire en
> Phase 3, sur une base dont le serveur est l'autorité — une propriété que la
> recette a prouvée (voir § 2). **La Phase 3 est livrée** : l'état réel de chaque
> exigence, avec ses preuves et ses limites, est au **§ 9 et suivants**.

---

## 1. Ce que la recette a réellement mis en défaut

| # | Constat vérifié pendant la recette | Où c'est vérifiable |
|---|---|---|
| C1 | Un CV réel (`prompt.txt`, 86 607 o) n'a produit **que 5 compétences citées** ; expériences, certifications et projets sont **restés vides** | `employee_profiles.cv` |
| C2 | Un document réel citant « CI/CD » (14 occurrences dans le cahier des charges du collaborateur) est **ignoré** : la forme n'existe pas dans la carte outil → compétence (29 entrées) | `app/services/analysis.py::OUTILS_VERSES` |
| C3 | VS Code, Chrome, Terminal, n8n, PostgreSQL, Spring Boot **ne mappent vers aucune compétence** | idem |
| C4 | L'entretien ne relance que par **compte de mots-clés** ; une réponse citant 1 mot-clé sur 3 a été relancée, une réponse citant 3 a été acceptée | entretien réel du 9 décembre |
| C5 | Le **barème des drills** est servi au navigateur : **82 occurrences** de `correctIndexes` dans la réponse HTTP du programme INTERACTIVE, avec l'explication et l'indice de bonne réponse | `GET /formations/demandes/{id}/programme` |
| C6 | Une estimation `DECLARED` est traitée comme **évaluée** par `est_evalue` | `app/services/analysis.py` |
| C7 | `gap.priority` n'est **jamais recalculée** après une progression | idem |
| C8 | L'inférence affichée sur la fiche d'écart est un **texte statique** (`INFERENCE_DECLARATION`) | idem |
| C9 | Le serveur **ne vérifie aucune exécution** : les 12 preuves de commande du parcours Docker ont été validées sur la seule forme des sorties | `app/services/training.py::verify_step` |
| C10 | Le programme est généré par **règles déterministes**, sans personnalisation | `app/services/training_content.py` |
| C11 | L'instance PostgreSQL portable s'est **arrêtée en cours de recette** (`server process was terminated by exception 0x40010004`), sans perte de données mais avec interruption de service | `pgdata/server.log` |
| C12 | L'interface annonce une « IA » là où il n'y a qu'une règle déterministe (« Inférence de l'IA », « Retour de l'IA ») ; les libellés d'action ont été corrigés pendant la recette (`b2db567`), mais le vocabulaire descriptif et les données de démonstration restent trompeurs | écrans Écart et Évaluation |
| C13 | **Deux collaborateurs distincts portent le même nom affiché** (`emp-0001` et `emp-0010`, tous deux « Soufiane Mechta ») : la file de validation de l'encadrant présente deux lignes identiques par le nom, avec des `employee_id` différents | `GET /api/v1/formations/validations` (jeton `MANAGER`) |

---

## 2. Invariants non négociables

Ces règles ne sont pas négociables : elles ont été **éprouvées** pendant la
recette, et c'est la raison pour laquelle la boucle fonctionne.

| # | Invariant | Preuve de la recette |
|---|---|---|
| I1 | **Le serveur est l'autorité.** Un score, un seuil, une priorité, un diagnostic ou un barème est calculé et conservé côté serveur. Le navigateur ne fait que le lire. | Après correction, un score injecté par le navigateur est bien recalculé et ignoré (test `test_le_diagnostic_du_navigateur_n_est_jamais_repris`) |
| I2 | **Une déclaration n'est jamais une preuve.** Un CV, un entretien, un formulaire de profil : sources `observed = false`, confiance propre, jamais de niveau évalué. | Docker est restée `CERTIFIED 80` après deux déclarations successives |
| I3 | **Toute écriture est datée, sourcée et journalisée.** | 151 événements, 35 notifications, 83 entrées d'audit dans la base (101 événements et 31 entrées d'audit pour le collaborateur testé) |
| I4 | **Aucune donnée n'est effacée** par un calcul : purge = suspension, jamais destruction non tracée. | `DELETE /profil/collecte` conserve consents, audit, niveaux vérifiés, certificats |
| I5 | **Le périmètre est filtré par le rôle et le consentement** côté serveur. | RH : agrégats seuls ; encadrant : équipe réelle et partage consenti |
| I6 | **L'interface ne devine rien** : pas de compétence déduite d'un nom de fichier, pas de score calculé dans le navigateur. | Un fichier `docker.pdf` ne produit aucune compétence tant que le serveur n'a pas répondu (test `cv-serveur.spec.ts`) |
| I7 | **Le collaborateur peut lire et contester** ce qui est écrit sur lui : chaque déclaration est rattachée à sa source et à ses lignes. | Fiche Profil : « angular — lignes 998, 1000, 1006, 1804 » |
| I8 | **Une interface française** qui ne promet pas ce que le code ne fait pas. | Correction des libellés « simulé » / « IA » |
| I9 | **Un fait est rattaché à un identifiant technique, jamais à un nom affiché.** | Deux collaborateurs portent le nom « Soufiane Mechta » ; une attribution par le nom est donc ambiguë (C13) |

> Un agent IA ne dispense d'aucun de ces invariants : il **produit un contenu**,
> jamais une autorité. Le serveur conserve, sérialise, attribue la source et
> applique les règles de promotion (`DECLARED` → `ASSESSED` → `CERTIFIED`).

---

## 3. Exigences fonctionnelles

### A1 — Lecture compréhensionlle de documents (priorité **P1**)

**Constat (C1).** Le serveur ne sait extraire que des **termes cités**. Sur le
CV réel du collaborateur, il a produit 5 compétences et **rien d'autre** :
`experiences`, `certifications` et `projects` sont vides par construction, et
l'interface le dit honnêtement (« Non extraites : elles exigent une lecture du
document, pas une recherche de termes »).

**Problème.** Un CV contient l'essentiel de la carrière — poste, dates,
missions, responsabilités, projets, certifications — et rien de cela n'atteint
le profil unifié. L'écart de compétence se calcule sur une liste d'outils,
pas sur un parcours.

**Comportement attendu.** Un agent qui lit le document et en extrait des
**éléments structurés**, chacun rattaché à sa source vérifiable :
poste et employeur avec dates, missions (lieu, période, actions, résultats
chiffrés), projets, certifications (organisme, date, validité), formations
antérieures, outils **et leur contexte** (un outil cité dans une mission vaut
plus qu'un outil cité dans une ligne de présentation).

**Critères d'acceptation.**
1. Sur `prompt.txt` et sur un CV professionnel réel, l'agent restitue **au moins
   une expérience datée** avec les lignes du document d'origine.
2. Chaque élément porte **une citation** (page ou ligne) : aucun élément sans
   source n'est accepté.
3. Un élément absent du document n'apparaît **jamais** : le taux de
   non-hallucination mesuré sur 10 documents réels doit être **100 %** des
   éléments cités (vérification : chaque élément est contrôlé par un relecture
   humaine ou par une recherche exacte du texte source).
4. Les compétences extraites **ne modifient jamais** un niveau observé, évalué
   ou certifié : elles alimentent la boucle exactement comme le fait le CV
   aujourd'hui (`DECLARED`, `observed = false`).

**Contraintes.** Traitement **local ou sur l'infrastructure de l'organisation**
(le collaborateur a un dossier de compétences : l'envoi à un service tiers
impose un consentement explicite, absent aujourd'hui). Sortie **structurée**
(JSON schema fixe), **jamais de prose libre** dans la base. Journalisation de
la version du modèle et de l'empreinte du document dans la charge utile.

---

### A2 — Entretien conversationnel adaptatif (priorité **P1**)

**Constat (C4).** L'entretien fonctionne, mais il est **mécanique** : cinq
questions fixes, une relance déclenchée par un compte de mots-clés. Pendant la
recette, la réponse « Je vise la maîtrise de Kubernetes : l'objectif est
observable, un déploiement Helm réussi sur un cluster de recette, avec un
rollback mesuré » a été **relancée** — elle citait 1 mot-clé sur 3 — puis
retenue telle quelle à la troisième tentative. Le collaborateur a donc été
relancé pour une réponse qui était bonne.

**Problème.** Un entretien qui produit des scores arbitraires (98/100 sur la
recette) à partir d'un décompte de mots-clés n'est pas un diagnostic : c'est un
compteur. Il ne pose pas les bonnes questions, et il ne sait pas distinguer
« j'ai lu sur Internet » de « j'ai fait ».

**Comportement attendu.** Un agent qui conduit l'entretien : relance **contextuelle**
(à partir de ce qui a été dit, pas d'une liste), reformulation, silence possible,
approfondissement d'un point faible, et synthèse des zones couvertes et non
couvertes.

**Critères d'acceptation.**
1. **Reformulation** : sur une réponse de moins de 40 caractères ou sans fait
   vérifiable, l'agent pose **une question de relance spécifique au propos**,
   et non une relance générique répétée.
2. **Adaptation** : l'ordre et le nombre de questions varient selon les réponses
   (sur 10 entretiens simulés, **au moins 3 profils de parcours différents**).
3. **Ancrage** : toute question de relance cite un élément de la réponse
   précédente (« vous mentionnez le rollback : qu'est-ce qui a été mesuré ? »).
4. **Traçabilité** : l'entretien conserve, pour chaque question, la réponse
   brute, le statut (`VALIDE` / `RELANCE` / `PASSEE`), le motif de la relance et
   la version de l'agent.
5. **Non-blocage** : l'entretien se termine toujours ; au plus de `maxRelances`
   relances, la réponse est retenue telle quelle et signalée comme déclarative.
6. **Déclaration** : les compétences citées dans les réponses restent des
   déclarations (`observed = false`) et un écart peut en découler — jamais un
   niveau évalué.

**Contraintes.** Le serveur reste l'autorité : le questionnaire, le barème et
la conservation sont côté serveur ; l'agent produit le contenu, le serveur
l'écrit. **Aucun envoi de la conversation à un service tiers** sans consentement.
Le collaborateur doit pouvoir **relire et corriger** une réponse déclarative
avant qu'elle ne soit conservée.

---

### A3 — Inférence d'écart argumentée (priorité **P1**)

**Constat (C8).** La fiche d'un écart affiche « Inférence de l'IA » et un texte
**figé** : `INFERENCE_DECLARATION` pour toutes les déclarations,
`_inference_exposition` pour toutes les expositions. Deux écarts de
compétences différentes affichent la même phrase.

**Problème.** L'interface promet une inférence ; elle n'en fournit pas. Le
collaborateur et l'encadrant lisent un texte qui n'apporte rien et ne peut
expliquer **pourquoi** cet écart existe et **ce qui le réduirait**.

**Comportement attendu.** Un agent qui produit, pour chaque écart, une
inférence **spécifique**, appuyée sur les faits disponibles (citations du CV,
réponses d'entretien, observations du collecteur, niveau cible, format
recommandé), qui distingue explicitement **ce qui est observé** de **ce qui
est déclaré**.

**Critères d'acceptation.**
1. L'inférence cite **au moins un fait traçable** (source + date) et **la cible**
   visée.
2. Elle distingue les deux natures de preuve : « d'après votre CV (lignes 316,
   320) et l'entretien du 9 décembre, vous avez construit des images Docker ;
   la cible est 80, le niveau évalué est 80 » — jamais « l'IA pense que… ».
3. Elle **propose une action** exécutable dans le produit (parcours,
   évaluation, document à fournir).
4. Deux écarts de compétences différentes **n'affichent jamais le même texte**
   (contrôle automatique sur 100 écarts générés : unicité 100 %).
5. Une inférence **n'affecte aucun niveau** : elle est stockée dans
   `skill_gaps.inference`, avec la version de l'agent et l'identifiant des
   sources citées.

**Contraintes.** Génération **déterministe en température** (une même situation
redonne la même inférence), sortie bornée (≤ 600 caractères), ton factuel,
français, sans jugement sur la personne. La chaîne `sources` de l'écart
continue d'indiquer les documents à l'origine du constat : l'inférence **ne
remplace pas** la source.

---

### A4 — Génération personnalisée de curriculum (priorité **P2**)

**Constat (C10).** Le curriculum est produit par des règles : format choisi par
`formats_recommandes(code)`, unités découpées par des gabarits, durée et seuil
par défaut. La recette a produit un parcours Docker de **12 unités / 15 h /
5 jours**, identique pour tous les écarts Docker. Le parcours « Tests
automatisés » créé pendant la recette (format `INTERACTIVE`, lot L0) est de la
même veine : **12 decks de drills, 11 h, 4 jours**, seuil 75, lui aussi calculé
par gabarit et non par le besoin réel du collaborateur.

**Problème.** Deux collaborateurs au même niveau Docker suivent exactement le
même parcours, alors que l'un vient d'un incident de production et l'autre
d'un projet sans déploiement. La carte de validation promet pourtant au
superviseur qu'il « voit tout : unités, volume et conditions de fin ».

**Comportement attendu.** Un agent qui compose le curriculum à partir du
**besoin réel** : niveau cible, écart, preuves déjà accumulées (y compris les
échecs d'atelier), outils réellement observés, temps disponible déclaré, et
format choisi.

**Critères d'acceptation.**
1. Deux collaborateurs **au même niveau mais avec des profils différents**
   (observés vs déclarés, temps disponible différent) reçoivent des curricula
   **différents**, et la différence est **justifiée dans le curriculum**.
2. Chaque unité porte une **raison** explicite (« parce que l'atelier 7 a échoué
   sur le redémarrage du conteneur »).
3. Le **volume** (heures, unités, durée minimale) reste **compatible avec les
   règles serveur** (`completion.minMinutes`, `requiredUnits`) : l'agent
   propose, le serveur **vérifie et refuse** si les invariants ne sont pas
   tenus.
4. Le curriculum reste **reproductible** : même écart, même profil → même
   curriculum (versionné).

**Contraintes.** L'agent **ne valide rien** : approbation, volume et conditions
de fin restent la décision de l'encadrant et du serveur. Aucun contenu ne peut
introduire d'évaluation non prévue par le référentiel.

---

### A5 — Analyse de cohérence des preuves de formation (priorité **P1**)

**Constat (C9).** `verify_step` contrôle la **forme** d'une preuve : étapes
imposées faites, critères couverts avec un détail de ≥ 20 caractères, sorties
de commande d'au moins 10 caractères et distinctes, narration d'au moins 60
caractères, ancrage dans les notions. Sur le poste de recette, **aucun démon
Docker n'était disponible** : les preuves déposées contenaient les sorties
réelles des commandes qui échouaient (`docker build` sans démon). Elles ont
été acceptées, parce qu'elles sont **bien formées**. Un collaborateur aurait
pu déposer des sorties inventées : elles auraient été acceptées de la même
façon.

**Problème.** C'est le point faible de confiance le plus important de tout le
dispositif : **une preuve de formation est déclarative, mais l'interface la
présente comme une preuve**.

**Comportement attendu.** Un agent qui **analyse la cohérence** d'une preuve
avant validation : la sortie correspond-elle à la commande demandée ? La
commande et sa sortie se correspondent-elles ? Le résultat announced est-il
compatible avec la commande ? Un échec est-il traité comme un échec ou
présenté comme une réussite ?

**Critères d'acceptation.**
1. Une preuve contenant une sortie **incohérente avec sa commande** (sortie
   d'une commande qui ne peut pas produire ce texte, sortie d'une autre
   commande) est **signalée** et n'est pas validée automatiquement.
2. Une preuve qui déclare une **réussite** alors que la sortie contient une
   erreur canonique (`error`, `cannot`, `failed`, code de sortie non nul) est
   **signalée**.
3. Le collaborateur reçoit un retour **explicite** : « cette preuve indique un
   échec ; le parcours n'est pas validé pour cette étape ».
4. La preuve reste **déclarative** : l'analyse de cohérence **ne crée
   jamais** une preuve d'exécution vérifiée. Elle **modifie la confiance** et
   déclenche une **vérification complémentaire** (commande à rejouer sur un
   poste équipé, document à fournir).
5. L'issue de l'analyse est **journalisée** dans l'audit et visible par
   l'encadrant.

**Contraintes.** L'agent ne peut pas **rejouer** une commande sur le poste du
collaborateur : l'exécution vérifiée suppose un agent de terrain sur une
machine contrôlée (voir A6). Le signal produit est un **avis**, pas une
décision ; la règle serveur tranche.

---

### A6 — Vérification d'exécution sur poste contrôlé (priorité **P2**)

**Constat (C9, C11).** Aucun composant ne vérifie qu'une commande a réellement
été exécutée, et le poste de recette n'avait **aucun runtime de conteneur**
(`docker version` → « failed to connect to the docker API »).

**Problème.** La chaîne « observer → former → prouver → certifier » repose,
en dernière instance, sur une déclaration du collaborateur.

**Comportement attendu.** Un agent de terrain, exécuté sur un poste
**contrôlé** (poste de l'organisation, environnement d'exécution réel), qui
rejoue les commandes du parcours et en **atteste** : horodatage, hôte, version
de l'outil, empreinte du résultat. Le certificat peut alors s'appuyer sur une
preuve **vérifiée**, distincte d'une preuve **déclarée**.

**Critères d'acceptation.**
1. Chaque preuve de type `COMMANDES` peut porter **deux niveaux** : `déclarée`
   (par le collaborateur) et `vérifiée` (par l'agent de terrain).
2. La promotion `déclarée → vérifiée` est **tracée** (qui, quand, sur quel hôte,
   quelle empreinte) et **visible** dans la fiche de preuve.
3. Une étape dont la preuve est vérifiée reçoit une confiance **supérieure** à
   celle d'une preuve seulement déclarée, et l'interface le distingue.
4. En l'absence d'agent de terrain, le parcours **reste possible** en mode
   déclaré — la distinction est alors **affichée**, jamais masquée.

**Contraintes.** L'agent de terrain s'exécute **sur l'infrastructure de
l'organisation**, sur un poste autorisé, avec un compte nominatif. Aucune
donnée personnelle du collaborateur n'est collectée hors du périmètre du
parcours. L'artefact produit (Dockerfile, compose, rapport de commande) est
conservé comme **preuve de formation**, au même titre qu'une preuve d'évaluation.

---

### A7 — Correction serveur des drills INTERACTIVE (priorité **P0 — sécurité**)

**Constat (C5).** Vérifié par lecture de la réponse HTTP, en conditions
réelles : pour une demande réelle au format INTERACTIVE
(`3539e4d1-dc86-4475-af0c-46350d51b604`, écart « Tests automatisés » de
`emp-0010`, statut `PENDING`),
`GET /formations/demandes/{id}/programme` a renvoyé **82 occurrences** de
`correctIndexes`, et par exemple :

```json
{
  "id": "deck-…-1-q1",
  "type": "QCM",
  "prompt": "Quel test coûte généralement le plus cher ?",
  "options": ["Unitaire", "Intégration", "Bout en bout", "Statique"],
  "critical": true,
  "explanation": "L’E2E est le plus lent et le plus fragile.",
  "correctIndexes": [2]
}
```

Le collaborateur dispose donc de **la bonne réponse et de son explication** avant
de répondre. Le grading se fait ensuite **dans le navigateur**
(`interactive-workspace.ts` compare `picked` à `question.correctIndexes`).

**Pourquoi c'est P0.** Le barème des évaluations, lui, est déjà protégé :
`app/api/v1/evaluation.py` retire `correctIndexes` et `explanation` du document
servi au navigateur (`_sans_bareme`) et corrige à partir de la copie **conservée
en base**. La même protection doit être appliquée au programme de formation.
Sans cela, **aucun score de drill n'est une preuve** et aucun certificat ne
peut reposer dessus.

**Comportement attendu.** Le serveur conserve le barème ; le client reçoit les
questions **sans** réponse ni explication ; il transmet ses choix ; le serveur
corrige, applique le seuil de maîtrise, conserve le verdict et **n'envoie que
le score, le détail par question (juste / faux) et l'explication après
réponse**.

**Critères d'acceptation.**
1. La réponse HTTP du programme **ne contient plus** `correctIndexes` ni
   `explanation` : contrôle automatique sur tous les formats.
2. Le score d'un drill est **calculé par le serveur** ; le client ne peut pas
   l'infliger (un score transmis par le navigateur est ignoré, comme c'est déjà
   le cas pour l'entretien et pour le CV).
3. Le verdict et le seuil de maîtrise sont **persistés** au même titre que
   les preuves d'étape, et **relus** au rechargement.
4. L'agent peut **rédiger** l'explication pédagogique *après* la correction,
   à partir du barème conservé — sans jamais l'exposer avant.
5. Un test de non-régression vérifie que le document public ne contient
   **aucun** champ de barème (liste explicite, comme `_sans_bareme`).

**Contraintes.** L'agent ne sert **qu'à expliquer**, jamais à noter : la
correction reste une règle serveur déterministe, reproductible et rejouable.

---

### A8 — Gouvernance de la cartographie outil → compétence (priorité **P1**)

**Constat (C2, C3).** La carte compte **29 entrées**. Elle ne reconnaît pas
« CI/CD » (la forme avec la barre oblique, employée 14 fois dans le cahier des
charges du collaborateur) alors qu'elle reconnaît `github actions`,
`gitlab ci`, `jenkins`, `circleci`. Elle ignore VS Code, Chrome, Terminal,
n8n, PostgreSQL et Spring Boot — des outils pourtant présents dans les
documents réels du collaborateur.

**Problème.** Chaque citation non reconnue est **silencieusement perdue** : le
collaborateur voit « 0 compétence citée » alors que son document en contient.
C'est le mécanisme exact qui rend le CV inexploitable.

**Comportement attendu.** Une cartographie **gouvernée** : formes reconnues,
aliases, synonymes, numéros de version, et signalement des citations **non
mappées** au collaborateur (« 3 termes de votre document ne sont pas encore
rattachés à une compétence suivie »).

**Critères d'acceptation.**
1. Chaque terme cité dans un document est soit **mappé** à une compétence
   suivie, soit **explicitement signalé** comme non mappé — jamais perdu en
   silence.
2. « CI/CD », `cicd`, `CI CD`, `github actions`, `gitlab ci` mappent tous vers
   la compétence `cicd` (test de non-régression sur les variantes).
3. Les outils **réellement observés** sur le poste (Terminal, VS Code, Chrome)
   sont cartographiés **ou** explicitement listés comme « sans compétence
   suivie » — la distinction est visible dans l'interface.
4. La carte est **versionnée** : un document analysé conserve la version de la
   cartographie utilisée, pour que l'analyse soit rejouable.

**Contraintes.** Un agent peut **proposer** un mapping ; c'est une règle
déterministe versionnée qui l'applique. Un mapping ne peut pas créer une
compétence suivie sans validation : le référentiel reste administré.

---

### A9 — Recalcul des écarts après progression (priorité **P1**)

**Constat (C6, C7).** `est_evalue` traite une estimation `DECLARED` comme
évaluée ; `gap.priority` n'est jamais recalculée après une progression. Sur la
recette, l'écart Docker est bien passé à `RESOLU` (la formation l'a résorbé),
mais la priorité est restée celle de sa création, et une simple déclaration de
CV aurait pu être présentée comme une compétence évaluée.

**Comportement attendu.** Deux corrections de règles, assistées par l'agent
pour la **justification** :

1. Seuls `ASSESSED` et `CERTIFIED` comptent comme « évalué » ; `DECLARED` et
   `EXPOSITION` sont distingués partout (interface comprise).
2. `priority` est **recalculée** à chaque changement de niveau, de cible ou de
   statut d'écart, avec la date du recalcul.

**Critères d'acceptation.**
1. Une compétence `DECLARED` est affichée comme **déclarée**, jamais comme
   évaluée (contrôle sur tous les écrans : Tableau de bord, Écarts, Profil,
   Équipe).
2. Après une progression, la priorité de l'écart reflète **le déficit
   courant** et sa date de recalcul est visible.
3. Le recalcul est **idempotent** et **journalisé**.

---

### A10 — Retour pédagogique et rapport d'évaluation (priorité **P2**)

**Constat.** Cinq méthodes d'évaluation existent (`KNOWLEDGE_TEST`,
`TECHNICAL_CHALLENGE`, `CASE_ANALYSIS`, `PROFESSIONAL_DOSSIER`,
`DEFENSE_INTERVIEW`). La recette n'a validé que la première en conditions
réelles (épreuve technique : **100/100**, seuil 75, certificat
`WA-2026-000002`). La correction serveur existe et fonctionne ; **le contenu
du retour**, lui, reste générique.

**Comportement attendu.** Un agent qui rédige le rapport : ce qui a été réussi
(avec la preuve), ce qui a manqué, l'écart entre le déclaré et l'évalué, et
la prochaine action.

**Critères d'acceptation.**
1. Le rapport **cite les réponses** et les critères de l'épreuve ; il ne peut
   pas produire un retour générique.
2. Il est **distinct** du rapport précédent du même collaborateur (contrôle de
   non-duplication).
3. Il est **modifiable** par l'évaluateur humain, et la version validée est
   celle qui est conservée et liée au certificat.
4. Il ne modifie **jamais** le score : le score est produit par les règles
   serveur.

---

## 4. Exigences transverses

### 4.1 Sécurité

| Exigence | Critère |
|---|---|
| Aucun barème, seuil ou bonne réponse ne quitte le serveur avant correction | Contrôle automatique sur toutes les réponses HTTP (A7) |
| Aucun secret dans le code, les journaux ou les charges utiles | Analyse de dépendances + revue des journaux d'audit |
| Toute écriture d'agent est attribuée | `agent`, `version`, `modele`, `empreinte_source`, `horodatage` dans la charge utile |
| Isolation des agents entre collaborateurs | Un agent ne voit que les données de la demande courante ; test de non-fuite sur 2 collaborateurs |
| **Attribution par identifiant technique, jamais par nom affiché** | Deux collaborateurs portent le nom « Soufiane Mechta » (C13) : toute production d'agent porte l'`employee_id` (ou `user_id`), et le test vérifie qu'une production concernant `emp-0010` ne peut pas être rattachée à `emp-0001` |

### 4.2 Données et conformité

* **Minimisation** : l'agent ne reçoit que les extraits nécessaires à la tâche
  (le paragraphe concerné, pas le document entier), sauf pour A1 où le document
  complet est nécessaire et doit faire l'objet d'un consentement explicite.
* **Consentement** : le retrait du consentement de collecte **interdit** les
  appels d'agent ; le retrait du partage **interdit** la transmission à
  l'encadrant. Les deux sont déjà implémentés côté serveur : les agents doivent
  s'y conformer.
* **Droit de rectification** : le collaborateur peut corriger ou supprimer une
  déclaration ; une correction d'agent suit le même chemin.
* **Conservation** : les productions d'agents sont conservées **avec** leur
  version et leur source, comme les autres preuves.

### 4.3 Exploitabilité

| Exigence | Critère |
|---|---|
| Le mode sans agent reste **pleinement fonctionnel** | La recette Phase 1/2 doit rester rejouable sans aucun agent : c'est l'état actuel du dépôt |
| Panne d'agent = dégradation, pas panne | Un agent indisponible n'empêche ni le dépôt d'un CV, ni la soumission d'une preuve, ni l'évaluation |
| Rejouabilité | Même entrée + même version d'agent = même sortie |
| Coût maîtrisé | Le coût par collaborateur et par document est journalisé ; un plafond est configurable |
| Latence | Une opération d'agent ne bloque pas l'interface : traitement asynchrone avec état visible (« en cours », « terminé », « indisponible ») |
| Observabilité | Métriques : appels, latence, coût, erreurs, taux de rejet de l'agent, taux de reprise humaine |

### 4.4 Langue

Toute production d'agent destinée à l'interface est en **français**, et le
vocabulaire est celui du produit (« écart », « preuve », « déclaration »,
« évaluation »). L'interface ne doit plus annoncer une « IA » là où il n'y a
qu'une règle déterministe : c'est le constat **C12**, à traiter en même temps
que l'introduction des agents.

Un agent qui écrit dans l'interface doit en outre **dire ce qu'il a fait** :
« extraction réalisée par le modèle `X`, version `Y`, sur le document `Z` »
plutôt que « analysé par l'IA ». Le mode démonstration reste une simulation
locale et doit le dire.

---

## 5. Contrats attendus côté serveur

Les agents s'insèrent **derrière** le serveur. Le serveur expose des points
d'extension, pas des agents.

```text
POST /api/v1/profil/cv            → dépôt du document (déjà en place)
GET  /api/v1/profil/entretien      → questionnaire + dernier entretien (déjà en place)
POST /api/v1/profil/entretien      → conservation + diagnostic recalculé (déjà en place)
POST /api/v1/formations/demandes/{id}/preuves      → preuve d'étape (déjà en place)
PUT  /api/v1/formations/demandes/{id}/unites/{u}/notes → notes libres (déjà en place)
POST /api/v1/evaluations/{id}/soumettre            → soumission d'une épreuve
```

À ajouter (propositions) :

```text
GET  /api/v1/formations/demandes/{id}/programme      → SANS barème (A7)
POST /api/v1/formations/demandes/{id}/drills/{deck}/reponses
                                                 → réponses de drill, corrigées par le serveur (A7)
GET  /api/v1/profil/documents/{id}/analyse          → analyse structurée d'un document (A1)
POST /api/v1/ecarts/{id}/inference                  → inférence produite et conservée (A3)
```

Chaque contrat d'entrée d'agent est versionné ; le serveur conserve la
**version du modèle** et l'**empreinte de la source** avec le résultat.

---

## 6. Plan de mise en œuvre proposé

| Lot | Contenu | Agent | Critère de sortie du lot |
|---|---|---|---|
| **L0 — Sécurité** | Retrait du barème des programmes, correction des drills côté serveur | aucun modèle (A7) | La réponse HTTP du programme ne contient plus `correctIndexes` ; le score est calculé par le serveur ; test de non-régression |
| **L1 — Règles** | `est_evalue` et recalcul de `gap.priority` | aucun modèle (A9) | Une estimation `DECLARED` n'est plus affichée comme évaluée ; la priorité suit le déficit courant |
| **L2 — Cohérence** | Analyse de cohérence des preuves | modèle + règles (A5) | Une sortie incohérente est signalée ; l'issue est journalisée et visible |
| **L3 — Lecture** | Extraction structurée de documents | modèle (A1) | Expériences et certifications extraites et **citées**, sur documents réels |
| **L4 — Inférence** | Inférence d'écart spécifique | modèle (A3) | 100 écarts de test, textes uniques, faits cités, aucun niveau modifié |
| **L5 — Entretien** | Entretien adaptatif | modèle (A2) | Relance contextuelle ; entretien non bloquant ; réponses conservées et rejouables |
| **L6 — Curriculum** | Curriculum personnalisé | modèle (A4) | Deux profils voisins → deux curricula différents et justifiés ; invariants serveur respectés |
| **L7 — Terrain** | Vérification d'exécution sur poste contrôlé | agent de terrain (A6) | Une preuve peut être élevée de « déclarée » à « vérifiée », avec traçabilité |
| **L8 — Rapport** | Retour pédagogique d'évaluation | modèle (A10) | Rapport cité, non générique, modifiable, sans effet sur le score |

**Règle de sequencing : L0 et L1 d'abord.** Tant que le barème est exposé et
qu'une déclaration est traitée comme une évaluation, **aucun score produit par
un agent ne vaut une preuve** : la Phase 3 produirait des scores non fiables
sur une chaîne encore perméable.

---

## 7. Ce qui reste hors périmètre des agents

Ces éléments ne relèvent pas d'un modèle et ne doivent pas lui être confiés :

* le **seuil** de réussite, le **poids** des critères et le **niveau** après
  évaluation : règles serveur ;
* l'**attestation** d'un certificat : le serveur ;
* la **délégation de consentement** et le périmètre des rôles : le serveur ;
* la **suppression** d'une donnée : le serveur, avec trace ;
* le **découpage** d'un curriculum et ses **conditions de fin** : règles
  serveur, l'agent propose ;
* la **correction** d'une épreuve : règles déterministes, l'agent explique ;
* l'**identité** d'un collaborateur : le serveur la détermine, l'agent ne fait
  que la recopier. L'homonymie relevée en C13 se corrige dans l'interface
  (affichage de l'identifiant technique), **pas** par un agent.

---

## 8. Verdict de la Phase 3

La recette en conditions réelles a montré que **la plomberie fonctionne** :
collecte, déclaration, conservation, traçabilité, formation, évaluation,
certification — avec un serveur qui reste l'autorité et une trace persistée à
chaque étape. Sept bugs d'intégration critiques ont été trouvés **par l'usage
réel de l'interface**, pas par les tests.

Elle a montré aussi **trois zones où un agent apporte une vraie valeur** :
la lecture compréhensionlle d'un CV, l'entretien adaptatif, et l'inférence
argumentée d'un écart — trois choses qu'aucune règle déterministe ne peut
faire correctement aujourd'hui.

Et **deux zones où un agent serait un danger tant que les règles ne sont pas
corrigées** : le barème exposé au navigateur (L0) et la déclaration traitée
comme une évaluation (L1). C'est par là que la Phase 3 doit commencer.

Ces deux lots ne demandent **aucun modèle** : ils consistent à appliquer au
programme de formation la protection que le serveur applique déjà aux épreuves
(`_sans_bareme`), et à distinguer `DECLARED` de `ASSESSED`. L'introduction
d'agents sans ces lots produirait des scores non fiables sur une chaîne encore
perméable : le premier travail de la Phase 3 est donc **fermer la fuite, pas
ouvrir un modèle**.

---

# Phase 3 — état des exigences après la recette T10 (13 décembre 2026)

> **Ce qui a changé depuis la Phase 1/2.** Les agents sont écrits et branchés.
> Chaque production est tracée (`agent_runs` : modèle, version de prompt, empreintes,
> tokens, coût, latence, statut) et validée par un schéma strict côté serveur. La
> recette T10 a mesuré **10 appels réseau réels**, 31 135 tokens et 0,008 027 81 USD.
> Les preuves détaillées sont dans `REAL_LIFE_TESTING_RESULTS_PHASE3.md` et
> `PHASE3_T4_PREUVES_REELLES.md` … `PHASE3_T8_PREUVES_REELLES.md`.
>
> **Réserve globale, valable pour toutes les lignes ci-dessous :** la ZDR de Groq
> n'étant pas prouvée, `LLM_ALLOW_REAL_DATA=false`. Les recettes ont donc été faites
> sur des **organisations et des contenus synthétiques**. Une exigence « satisfaite »
> l'est **fonctionnellement**, pas encore sur des données RH réelles.

## 9. Exigences fonctionnelles

| # | Exigence | État Phase 3 | Preuve / limite |
|---|---|---|---|
| **A1** | Lecture compréhensionlle de documents | **Partielle** | Agent `lecture_document` v3 : expériences, certifications, projets et outils, chacun avec citation et ligne recalculée par le serveur ; rattachement outil → compétence **décidé par le serveur**. Critère « 10 documents réels » non atteint : contenus synthétiques (ZDR) |
| **A2** | Entretien conversationnel adaptatif | **Partielle** | Agent `interviewer` v1 : relance contextuelle ancrée sur la réponse, question unique, repli déterministe étiqueté, réponses conservées. Le **questionnaire, son ordre et son nombre** restent ceux du serveur : l'adaptation porte sur la relance, pas sur le parcours complet |
| **A3** | Inférence d'écart argumentée | **Satisfaite (synthétique)** | Agent `analyst` v1, traitement par lots de 15, faits datés cités, cible imposée par le serveur, contrôle d'unicité, aucun niveau modifié. Divergence entretien/poste uniquement si le serveur la fournit |
| **A4** | Génération personnalisée de curriculum | **Satisfaite (synthétique)** | Agent `trainer` v1 : plan composé depuis un catalogue d'ancres, objectif et **raison** par unité, validation du volume et des invariants par le serveur, repli déterministe si l'agent est indisponible |
| **A5** | Analyse de cohérence des preuves de formation | **Non livrée** | `app/services/verification.py` reste une analyse **déterministe** de forme ; aucun agent ne vérifie la cohérence commande / sortie. L'exigence reste ouverte |
| **A6** | Vérification d'exécution sur poste contrôlé | **Non livrée** | Aucun agent de terrain dans le V1. La preuve reste déclarative, et l'interface doit continuer de le dire |
| **A7** | Correction serveur des drills | **Satisfaite** | Barème retiré de la réponse publique, score calculé et conservé côté serveur, test de non-régression (lot T0) |
| **A8** | Gouvernance de la cartographie outil → compétence | **Partielle** | Catalogue **versionné**, propositions d'outils `PENDING` avec revue humaine (lot T8), mappings appliqués par le serveur. Le **signalement explicite des termes non mappés** au collaborateur n'est pas livré |
| **A9** | Recalcul des écarts après progression | **Satisfaite** | `est_evalue` ne retient que `ASSESSED` / `CERTIFIED` ; `recalculer_priorite` est appelé après progression et date le recalcul (lot T1) |
| **A10** | Retour pédagogique et rapport d'évaluation | **Partielle** | L'agent `examiner` compose les mises en situation et corrigés, l'agent `certifier` rédige le dossier de certification avec preuves citées et limites. Le **rapport pédagogique distinct, modifiable par l'évaluateur** n'est pas livré |

## 10. Invariants non négociables

| # | Invariant | État Phase 3 | Preuve |
|---|---|---|---|
| **I1** | Le serveur est l'autorité | **Tenue** | Tous les schémas d'agents produisent du **contenu** ; scores, seuils, niveaux, barèmes et attestations restent calculés et conservés par le serveur |
| **I2** | Une déclaration n'est jamais une preuve | **Tenue** | Les extractions d'agent alimentent le profil en `DECLARED`, `observed = false` ; aucun niveau évalué n'est créé |
| **I3** | Toute écriture est datée, sourcée et journalisée | **Tenue** | `agent_runs` (modèle, prompt, empreintes, tokens, coût, latence, statut), `origin` sur les parcours, audit applicatif |
| **I4** | Aucune donnée n'est effacée par un calcul | **Tenue** | La purge volontaire et la conservation ne détruisent pas ce qui porte une preuve ; le retrait de consentement **annule** le travail, il n'efface pas l'historique |
| **I5** | Périmètre filtré par rôle et consentement | **Tenue** | `ai_transfer` est un consentement distinct, vérifié **avant chaque job** ; retrait → `CANCELLED`, 0 requête |
| **I6** | L'interface ne devine rien | **Tenue** | Les écrans lisent le serveur ; les productions d'agent portent leur origine (`agent`, `regle serveur`) |
| **I7** | Le collaborateur peut lire et contester | **Tenue** | Chaque élément extrait porte sa citation et sa ligne ; l'écran « Origine des résultats » expose la source |
| **I8** | Interface française qui ne promet pas ce que le code ne fait pas | **Partielle** | Les libellés et l'écran d'origine sont livrés ; **l'écran « génération IA temporairement indisponible » n'est pas rendu** (NOT READY) |
| **I9** | Identification par identifiant technique | **Tenue** | Les travaux et productions portent `employee_id` ; le worker ne journalise jamais le nom |

## 11. Exigences transverses

| Exigence | État | Preuve / limite |
|---|---|---|
| Minimisation et pseudonymisation avant envoi | **Tenue** | Extraits nécessaires seulement, identité non transmise |
| Consentement explicite nommant Groq et le transfert hors UE | **Tenue** | `ai_transfer`, distinct et révocable |
| Aucun secret dans le code, les journaux ou les charges utiles | **Tenue** | Scanner de secrets en CI ; 0 violation sur 5 journaux de recette |
| Sortie structurée, schéma strict | **Tenue** | Registre d'agents, `extra="forbid"`, schémas vérifiés à la déclaration |
| Timeouts, retries bornés, 429 et pannes gérés | **Tenue** | `retry-after` transporté et borné ; coupe-circuit 5 échecs / 60 s ; quota quotidien distinct |
| Coût et latence journalisés, plafond configurable | **Tenue** | Coût réel par exécution ; p50 1 415 ms, p95 4 046 ms sur la recette |
| Mode sans agent pleinement fonctionnel | **Tenue** | Suite backend verte **sans clé Groq** ; repli déterministe étiqueté |
| Rejouabilité | **Partielle** | Rejouabilité **serveur** prouvée (mêmes faits, même prompt, même schéma) ; `gpt-oss` ne garantit pas l'octet-pour-octet malgré `seed` et `temperature=0.0` |
| Observabilité | **Tenue** | `agent_runs`, `/health`, quota, circuit, origine des résultats |

## 12. Ce qui reste ouvert après la Phase 3

1. **A5** — analyse de cohérence des preuves (avis, jamais décision).
2. **A6** — agent de terrain sur poste contrôlé.
3. **A10** — rapport pédagogique distinct et modifiable par l'évaluateur.
4. **A2** — adaptation du **parcours** d'entretien, au-delà de la relance.
5. **A8** — signalement des termes non mappés au collaborateur.
6. **ZDR Groq** — condition d'exploitation sur données réelles.
7. **Écran « génération IA indisponible »** — réversibilité visible côté interface.

# WorkAdapt AI — Frontend de démonstration

Interface Angular autonome de **WorkAdapt AI** pour la boucle de développement
continu des compétences : collecte permanente, détection d'écarts, formation,
évaluation, certification interne et pilotage.

> **Statut : produit de démonstration frontend autonome.**
> Aucun serveur métier n'est requis. Les données sont fictives, amorcées
> localement puis persistées dans le navigateur. L'interface et ses messages
> sont en français ; les statuts et codes internes ne sont jamais affichés bruts.

Ce frontend est distinct du collecteur Python du dépôt. Ce dernier n'est pas
branché à l'application et ne constitue pas le backend du produit.

## Sommaire

1. [Démarrage](#1-démarrage)
2. [Comptes et espaces](#2-comptes-et-espaces)
3. [Boucle produit](#3-boucle-produit)
4. [Sept formats de formation](#4-sept-formats-de-formation)
5. [Cinq méthodes d'évaluation](#5-cinq-méthodes-dévaluation)
6. [Certification et reprise](#6-certification-et-reprise)
7. [Rôles, propriété et consentement](#7-rôles-propriété-et-consentement)
8. [Collecte permanente](#8-collecte-permanente)
9. [Seam API, environnements et mode serveur](#9-seam-api-environnements-et-mode-serveur)
10. [Persistance et réinitialisation](#10-persistance-et-réinitialisation)
11. [Architecture](#11-architecture)
12. [Qualité, CI et packaging](#12-qualité-ci-et-packaging)
13. [Limites de la démonstration](#13-limites-de-la-démonstration)
14. [Documentation](#14-documentation)

---

## 1. Démarrage

Prérequis : Node.js 22 ou 24 LTS, ou Node.js 26, et npm 11.

```powershell
cd frontend
npm ci
npm start
```

L'application est ensuite disponible sur `http://localhost:4200`.

Commandes de validation :

```powershell
npm run lint          # ESLint + angular-eslint
npm run test:ci       # suite Vitest, une seule passe
npm run build         # build de production
npm run e2e           # recette navigateur (nécessite un build préalable)
npm run verify        # lint + tests + build + e2e
```

- le build de production est généré dans `frontend/dist/frontend` ;
- les tests utilisent Vitest via le builder Angular ;
- la recette e2e démarre un serveur statique local et pilote Chrome sans
  interface ; elle réutilise `dist/frontend/browser` et échoue si le build n'a
  pas été exécuté ;
- `CHROME_BIN` permet d'indiquer un Chrome installé hors des chemins usuels ;
- les budgets de styles de composants sont 14 kB (avertissement) et 20 kB
  (erreur).

---

## 2. Comptes et espaces

La page de connexion (`/connexion`) propose quatre comptes de démonstration,
sans mot de passe. Tous les rôles rejoignent le tableau de bord dispatcher par
rôle.

La page d'inscription (`/inscription`) demande l'identité et le rôle. Le compte
est créé, mais le **rôle demandé reste en attente de validation** : l'écran
`/compte-en-attente` s'affiche et aucun espace métier n'est accessible. Les
quatre rôles sont inscriptibles ; la validation est faite par un
administrateur, dans la zone d'administration (pastille « N en attente » et
bandeau de validation). Le rôle accordé n'est utilisable qu'une fois validé.

| Rôle | Compte | Périmètre |
| --- | --- | --- |
| Employé | Soufiane Mechta — Développeur serveur | Son profil, ses écarts, ses formations, ses évaluations et ses certificats |
| Superviseur | Ahmed El Fellah — Responsable ingénierie | Validation des parcours et suivi consenting de son équipe |
| Ressources humaines | Kawtar Souiyah — Responsable développement RH | Agrégats, besoins, tendances, rapports et certifications agrégées |
| Administrateur | Yassine Berrada — Administrateur plateforme | Paramètres, agents, journal d'audit, annuaire et réinitialisation globale |

Des comptes peuvent aussi être créés depuis la page d'inscription. Ils restent
disponibles sur le navigateur utilisé, avec le rôle **demandé**, en attente
jusqu'à validation administrative.

Quatre clés `localStorage` sont employées :

| Clé | Contenu |
| --- | --- |
| `workadapt.session` | Session et rôle courants |
| `workadapt.accounts` | Comptes créés localement, avec l'état de validation de leur rôle |
| `workadapt.account-roles` | Rôles accordés à l'inscription, recoupés à la restauration |
| `workadapt.demo-state.v1` | État de démonstration versionné |

Les gardes `authGuard`, `roleGuard`, `publicOnlyGuard` et
`pendingAccountGuard` contrôlent les routes : la dernière écarte un compte
dont le rôle n'est pas validé de tous les espaces métier. Les adresses
`/login` et `/register` sont conservées comme redirections vers `/connexion`
et `/inscription`. Dans cette démonstration, ce contrôle est côté client et ne
remplace pas une autorisation serveur future.

---

## 3. Boucle produit

Le parcours principal démontré est le suivant :

1. **Collecte** — la collecte continue alimente les observations et les écarts.
2. **Choix du parcours** — l'employé choisit un écart et l'un des sept formats.
3. **Validation humaine** — le superviseur approuve, ajuste ou rejette le
   curriculum complet, déjà visible avant la décision.
4. **Formation** — chaque unité produit une preuve vérifiée ; la progression
   n'est validée que sur les activités réellement réalisées.
5. **Fin de formation** — la preuve de fin est réinjectée dans la collecte et
   l'écart est recalculé.
6. **Choix de l'évaluation** — après la fin de la formation, l'employé choisit
   l'un des cinq instruments d'évaluation.
7. **Résultat** — la réussite délivre un certificat interne ; l'échec crée une
   remédiation non bloquante et permet de recommencer.
8. **Pilotage** — le superviseur suit les collaborateurs qui ont consenti au
   partage ; les RH restent sur des agrégats ; l'administrateur administre le
   système.

Les fins de formation et les résultats d'évaluation sont réinjectés comme
événements de collecte. Les notifications, preuves, décisions, évaluations et
certificats restent rattachés à leur collaborateur.

---

## 4. Sept formats de formation

Chaque format possède une structure, une interaction et une preuve distinctes.

| Format | Expérience |
| --- | --- |
| Multimédia | Épisodes guidés avec progression, notes et validation d'activité |
| Interactive | Séances de révision par cartes et questions à reveal |
| Pratique | Laboratoires, commandes, contrôles et restitution |
| Projet | Livrable structuré, jalons et démonstration de résultat |
| Simulation | Scénarios, décisions et débriefing |
| Tuteur IA | Dialogue guidé et teach-back documenté |
| Collaboratif | Contributions, revues croisées et synthèse collective |

Les sept catalogues sont construits dans
`src/app/core/data/training/builders.ts`. Les espaces interactifs se trouvent
dans `src/app/features/training/`.

Le temps crédité correspond à la durée du curriculum et aux jalons prévus ; il
ne provient jamais du temps d'écran réellement observé.

---

## 5. Cinq méthodes d'évaluation

Le collaborateur choisit sa méthode **après** la formation. Chaque méthode a
son propre document, son mode de passation et sa correction.

| Méthode | Instrument | Preuve principale |
| --- | --- | --- |
| Test de connaissances | Examen écrit, choix multiples, questions ouvertes et techniques | Score par section et analyse des erreurs |
| Épreuve technique | Tâches vérifiables dans un environnement simulé | Critères observés, note d'exécution et journal |
| Analyse de cas | Diagnostic, hypothèses, décisions et justification | Raisonnement évalué par grille |
| Dossier professionnel | Livrable complet et entretien de vérification | Conformité du dossier et défense des choix |
| Soutenance professionnelle | Questions de fond, relances, contre-exemples et situations | Grille d'entretien |

Les documents sont construits dans
`src/app/core/data/evaluation/builders.ts`. Les cinq épreuves sont dans
`src/app/features/evaluation/`.

Le score final est une **moyenne pondérée normalisée sur 100**, et non une
somme brute de points. Il est comparé au seuil
`program.completion.passScore`, actuellement **75/100** pour les programmes de
démonstration.

Les exigences éliminatoires sont déclarées explicitement dans les documents.
Une exigence non satisfaite invalide l'épreuve quel que soit le score ; la
longueur d'une réponse ne neutralise jamais cette règle.

---

## 6. Certification et reprise

### Réussite

- le score atteint le seuil du programme ;
- aucune exigence éliminatoire n'est violée ;
- le certificat interne est délivré ;
- le résultat est réinjecté dans la collecte et l'écart est recalculé ;
- les remédiations ouvertes sur le même écart sont closes ;
- aucune nouvelle évaluation n'est ouverte pour cette formation.

### Échec

- aucun certificat n'est émis ;
- l'interface distingue le seuil non atteint d'une exigence bloquante ;
- une remédiation distincte est créée et soumise au superviseur ;
- cette remédiation est **non bloquante** ;
- l'employé peut relire le parcours et choisir une nouvelle méthode ;
- la reprise reste possible jusqu'à la délivrance du certificat.

Le certificat est un **document interne de démonstration**. Il n'a aucune
valeur réglementaire et ne constitue ni une certification officielle ni une
habilitation. Le bouton « Imprimer via le navigateur » déclenche réellement
l'impression du navigateur ; aucun PDF natif n'est fabriqué.

---

## 7. Rôles, propriété et consentement

### Routes par rôle

| Espace | Employé | Superviseur | RH | Administrateur |
| --- | :---: | :---: | :---: | :---: |
| Tableau de bord, notifications, confidentialité | ✔ | ✔ | ✔ | ✔ |
| Profil, écarts, formations, évaluations, certificats, veille, collecte | ✔ | — | — | — |
| Validation des parcours | — | ✔ | — | — |
| Suivi, résultats et équipe | — | ✔ | — | ✔ |
| Pilotage RH agrégé | — | — | ✔ | ✔ |
| Agents IA | — | — | ✔ | ✔ |
| Administration | — | — | — | ✔ |
| Journal d'audit et annuaire | — | — | — | ✔ |

### Propriété des données

- Les lectures et actions personnelles sont filtrées par l'`employeeId` de la
  session, et pas seulement masquées visuellement.
- Deux employés peuvent utiliser le même navigateur sans partager leur profil,
  leurs preuves, leurs formations, leurs évaluations, leurs certificats ou
  leurs notifications.
- L'équipe du superviseur est dérivée du flux de travail réel. Chaque collaborateur
  n'y apparaît que si le partage avec le superviseur est consenti.
- Un collaborateur a **au plus un encadrant direct**, décidé par
  l'administrateur (`manager_id`) : un superviseur ne voit que les
  collaborateurs qui lui sont rattachés, jamais ceux d'un autre superviseur.
  Un collaborateur sans encadrant affecté n'apparaît chez aucun superviseur.
  Le rôle canonique reste `MANAGER` : il n'existe aucun rôle `SUPERVISOR`, le
  libellé « Superviseur » est un libellé d'affichage.
- Les vues RH sont agrégées et non nominatives : aucun nom, e-mail, niveau
  individuel, écart individuel ou résultat individuel n'y est exposé.
- Le journal d'audit et l'annuaire nominatif sont réservés à
  l'administrateur.
- L'approbation d'un curriculum est réservée au superviseur.
- L'approbation d'un **rôle demandé** est réservée à l'administrateur, à
  deux niveaux : la racine plateforme approuve tous les rôles, y compris un
  compte administrateur ; un administrateur validé n'approuve ni lui-même ni un
  compte administrateur. L'auto-approbation est impossible. Un refus exige un
  motif (5 à 400 caractères) : le compte est désactivé et le motif est présenté
  à la personne concernée à sa connexion.

### Approbation d'une inscription

| Situation | Effet |
| --- | --- |
| Inscription | Compte créé, session ouverte, rôle demandé marqué « en attente » |
| Compte en attente | Aucun accès métier ; l'écran `/compte-en-attente` l'annonce |
| Rôle validé | L'espace du rôle validé s'ouvre |
| Rôle refusé | Compte désactivé ; le motif est présenté à la connexion |

Le serveur est l'autorité : le rôle demandé, son état de validation, la file
et son effectif sont lus sur l'API. L'interface ne recalcule rien et ne
décide rien.

### Consentements

Deux consentements sont distincts :

- **Collecte permanente** : son retrait bloque l'envoi du profil à l'IA,
  suspend le parcours en cours, empêche l'envoi de preuves et l'enregistrement
  de nouveaux événements pour le collaborateur. La cadence de collecte reste
  active et trace son exécution sans constituer un événement de données.
- **Partage avec le superviseur** : son retrait masque progression, résultats
  et certificats au superviseur. Le superviseur peut néanmoins statuer sur une
  demande déjà transmise.

Le détail contractuel figure dans
[`docs/matrice-roles-ownership.md`](docs/matrice-roles-ownership.md).

---

## 8. Collecte permanente

La collecte frontend démarre avec le shell et s'arrête lorsque l'application
est fermée. Sa cadence métier de démonstration est de trois minutes ; une
vérification interne est réalisée toutes les quinze secondes.

Elle :

- simule les sources autorisées et conserve les événements horodatés ;
- persiste les événements dans l'état local ;
- n'enregistre aucune donnée pour un collaborateur sans consentement de
  collecte ;
- réinjecte les fins de formation et les résultats d'évaluation ;
- alimente les écarts, les compétences et les indicateurs de la boucle.

Le collecteur Python réel du dépôt est un composant séparé. Il n'est ni
simulé par, ni connecté à, ce frontend dans la démonstration actuelle.

---

## 9. Seam API, environnements et mode serveur

Les actions destinées au backend passent par un port unique,
`WorkAdaptApi` (`src/app/core/api/api.contract.ts`). Les écrans, les services
métier et les tests ne connaissent que ce port :

| Élément | Rôle |
| --- | --- |
| `WorkAdaptApi` | Contrat asynchrone : envoi du profil, collecte initiale, collecte quotidienne, reprise |
| `DemoWorkAdaptApi` | Adaptateur par défaut ; exécute les mêmes règles dans le navigateur |
| `HttpWorkAdaptApi` | Adaptateur REST du futur backend |
| `provideWorkAdaptApi()` | Choisit l'adaptateur selon `environment.apiMode` et ne fournit `HttpClient` qu'en mode serveur |
| `ApiError` / `apiErrorMessage` | Normalisent les erreurs : seul un message français est affiché, jamais un code HTTP |

Le contrat HTTP minimal est volontairement stable :

| Méthode et route | Corps | Réponse |
| --- | --- | --- |
| `POST /ai/profile` | Profil d'onboarding | `{ accepted, summary }` |
| `POST /collection/initial` | Profil d'onboarding | Cycle de collecte |
| `POST /collection/run` | `{ simulateFailure? }` | Cycle de collecte |
| `POST /collection/retry` | `{}` | Cycle de collecte |

La configuration est séparée par environnement :

| Fichier | Usage |
| --- | --- |
| `src/environments/environment.model.ts` | Type `AppEnvironment` |
| `src/environments/environment.ts` | Développement (`apiMode: 'demo'`) |
| `src/environments/environment.production.ts` | Production (`apiMode: 'demo'`, `apiBaseUrl: '/api'`) |
| `src/environments/environment.server.ts` | Cible serveur (`apiMode: 'server'`, `apiBaseUrl: 'http://127.0.0.1:8010/api/v1'`) |

### Mode serveur

La cible `server` d'`angular.json` remplace le fichier d'environnement par
`environment.server.ts` et fournit la pile serveur (`src/app/core/server/`) :
client HTTP avec rotation du jeton, session, magasin de jetons, état serveur et
mappage vers les types de l'interface.

```powershell
npm run start:server     # développement sur http://localhost:4200
npm run build:server     # build livrable branchée sur l'API
```

Points importants :

- la pile serveur n'existe **que** dans cette cible : en démonstration elle est
  absente de l'injecteur, aucun chemin de code ne peut donc appeler le serveur
  par accident ;
- la façade `DataService` est commune aux deux modes : elle lit des signaux et
  délègue les mutations, en mode serveur comme en démonstration ;
- le serveur reste l'autorité : score, seuil, certification, consentement,
  propriété des ressources, rôle effectif et agrégats sont décidés par l'API ;
- une session est restaurée avec le jeton d'accès d'abord ; le jeton de
  rafraîchissement n'est échangé (et l'ancien n'est révoqué) que si le
  jeton d'accès n'est plus valable ;
- la build serveur doit être servie sur `http://localhost:4200`, seule origine
  autorisée par le CORS du backend.

### Approbation administrative en mode serveur

La pile serveur expose les quatre opérations de la file d'attente, via
`src/app/core/server/http-server.api.ts` :

| Méthode et route | Effet |
| --- | --- |
| `GET /admin/comptes/en-attente` | File des comptes dont le rôle demandé attend une validation |
| `GET /admin/comptes` | Annuaire des comptes, avec l'état de validation de chaque rôle |
| `POST /admin/comptes/{id}/valider-role` | Valide le rôle demandé |
| `POST /admin/comptes/{id}/refuser-role` | Refuse le rôle demandé, avec son motif |

La pile ne demande que les surfaces qui concernent le rôle connecté : le
superviseur interroge la file de validation des parcours, l'administrateur
interroge l'audit, l'annuaire et la file des comptes, les ressources humaines
interrogent les agrégats. Un espace qui n'appartient pas au rôle n'est jamais
demandé — le serveur le refuserait.

L'API de développement répond sur `http://127.0.0.1:8010`
(voir `backend/README.md`).

Les écrans concernés exposent des états explicites de chargement, de succès et
d'erreur, avec une action de reprise : collecte (exécution, échec simulé,
nouvelle tentative), enregistrement du profil et envoi au service d'analyse,
validation de l'onboarding.

---

## 10. Persistance et réinitialisation

`DemoStateStore` conserve l'état dans une enveloppe versionnée :

```json
{
  "version": 1,
  "savedAt": "2026-11-21T05:00:00.000Z",
  "data": {}
}
```

Une enveloppe de version incompatible est ignorée proprement. Les changements
importants sont persistés immédiatement : parcours, preuves, évaluations,
certificats, collection, notifications et audit restent disponibles après un
rechargement.

Deux réinitialisations sont proposées avec confirmation explicite :

| Action | Portée | Compte et session |
| --- | --- | --- |
| **Rétablir les données** — Administrateur | Restaure le jeu de démonstration global | Conservés |
| **Effacer mon espace** — Employé | Efface uniquement l'espace du collaborateur connecté | Conservés |

Les confirmations utilisent la fenêtre native du navigateur et sont écrites en
français.

---

## 11. Architecture

```text
src/app/
├─ app.config.ts                 providers Angular, animations et port API
├─ app.routes.ts                 routes françaises et gardes de rôle
├─ core/
│  ├─ api/                       port WorkAdaptApi, adaptateurs démo et HTTP
│  ├─ auth/                      session locale, gardes et comptes locaux
│  ├─ models.ts                  contrats typés du domaine
│  └─ data/
│     ├─ demo-state.store.ts     persistance locale versionnée
│     ├─ data.service.ts         façade de projections et d'actions
│     ├─ training.service.ts     règles du parcours et des preuves
│     ├─ evaluation.service.ts   correction, score et règles éliminatoires
│     ├─ certification.service.ts     issuance du certificat et remédiation
│     ├─ collection.service.ts   collecte permanente et réinjection
│     ├─ training/               constructeurs des sept formats
│     └─ evaluation/             constructeurs des cinq méthodes
├─ features/
│  ├─ auth/                      connexion, inscription, compte en attente et accès refusé
│  ├─ dashboard/                 dispatch par rôle
│  ├─ employee/                  espace collaborateur
│  ├─ training/                  sept expériences de formation
│  ├─ evaluation/                cinq expériences d'évaluation
│  ├─ supervisor/                validation et suivi avec consentement
│  ├─ hr/                        agrégats RH
│  ├─ admin/                     administration
│  └─ legal/                     confidentialité et consentement
└─ shared/                       structure, navigation mobile et composants d'interface

src/environments/                configuration développeur et production
e2e/                             serveur statique et recette navigateur
Dockerfile, nginx.conf           image de démonstration et service SPA
eslint.config.js                 règles ESLint et angular-eslint
```

Les règles métier restent dans les services Angular. `DataService` est la
façade principale utilisée par les écrans, mais des fixtures de présentation
locales restent possibles. Le port `WorkAdaptApi` isole déjà les actions qui
appartiendront au serveur : une future API remplacera l'adaptateur de
démonstration sans déplacer ces règles dans les composants.

Les composants sont standalone, utilisent les signaux et
`ChangeDetectionStrategy.OnPush`. Les écrans personnels sont explicitement limités
par `employeeId` ; la navigation mobile expose `aria-expanded`, rend le tiroir
fermé `inert`, ferme avec Échap et piège le focus pendant son ouverture.

---

## 12. Qualité, CI et packaging

### Suite automatisée

La suite de référence contient 32 fichiers de tests et 203 cas. Elle couvre
notamment :

- les sept formats, les cinq méthodes, les 13 KPI et le seuil de réussite ;
- la restauration des notes et de la progression de chaque format ;
- la collecte permanente, sa persistance et la réinjection des fins de
  formation et des résultats d'évaluation ;
- une réponse de soutenance longue mais hors sujet ;
- la conservation des brouillons d'évaluation ;
- l'isolation `employeeId` et la persistance après rechargement ;
- le consentement de collecte et le partage superviseur ;
- la matrice des routes et des rôles ;
- les confirmations de réinitialisation ;
- les messages d'échec de l'interface d'évaluation ;
- le tiroir mobile, son état accessible et le piège de focus ;
- le port API : mode démonstration, refus sans consentement, reprise après
  échec et message français d'une erreur HTTP ;
- l'inscription dédiée aux quatre rôles, le registre local des rôles, les
  redirections des adresses historiques ;
- l'approbation administrative : compte en attente écarté des espaces métier,
  validation, refus motivé, file d'attente et mappage de l'état du rôle.

```powershell
npm run lint
npm run test:ci
npm run build
npm run e2e
# ou, en une seule commande :
npm run verify
```

### Recette navigateur

`e2e/run.mjs` démarre un serveur statique sur `http://127.0.0.1:4310` à partir
de `dist/frontend/browser`, lance Chrome sans interface avec le protocole de
débogage, puis exécute `e2e/smoke.mjs` : **20 contrôles** couvrant
l'inscription et l'attente de validation de son rôle, l'approbation
administrative, les quatre espaces, les gardes de rôle, le parcours de
démonstration et le tiroir mobile à 390 px. La variable `CHROME_BIN` permet
de désigner un Chrome particulier.

### Recette navigateur du mode serveur

`e2e/run-server.mjs` sert la cible `server` sur `http://localhost:4200` — la
seule origine autorisée par le CORS du backend — puis exécute
`e2e/server-smoke.mjs` : **33 contrôles** contre l'API réelle, sans amorcer
d'état local. Le parcours couvre la connexion serveur, l'identité et les
écarts servis par le serveur, le curriculum et les méthodes d'évaluation, la
session restaurée, la garde du journal d'audit, la déconnexion avec révocation
du jeton, les agrégats RH sans nom, l'approbation d'une inscription et le
refus motivé présenté à la connexion.

```powershell
npm run build:server
npm run e2e:server
# ou, en une seule commande :
npm run verify:server
```

La recette refuse de démarrer si l'API ne répond pas ou si la build servie
n'est pas la cible serveur ; elle échoue si une exception JavaScript apparaît,
si une requête échoue ou si l'interface affiche autre chose que ce que le
serveur a décidé.

Le pilotage DevTools est factorisé : `e2e/cdp.mjs` fournit la session Chrome,
l'évaluation d'expressions et les attentes, `e2e/harness.mjs` fournit le
lancement de Chrome et le serveur statique. Les deux recettes — démonstration
et serveur — s'appuient sur ce socle commun.

#### Un échec reste diagnosticable

Le journal détaillé d'un job GitHub Actions exige des droits d'administration
sur le dépôt. Les recettes publient donc leur cause d'échec comme **annotation**
de job, lisible dans l'interface et dans l'API publique du dépôt :

- la sortie du navigateur est capturée au lieu d'être ignorée, et restituée
  en cas d'échec ;
- la version du navigateur et les drapeaux d'environnement contraint sont
  affichés (`--no-sandbox`, `--disable-dev-shm-usage` quand `CI` est défini) ;
- une attente expirée rappelle l'adresse affichée, le titre de la page, le
  texte visible et les exceptions JavaScript observées ;
- un contrôle raté, un arrêt inattendu ou un lancement impossible produit une
  annotation nommant la cause.

`CHROME_BIN` peut désigner un navigateur précis ; si le chemin indiqué n'existe
pas, la recette retombe sur un Chrome ou Chromium installé par le système.

Cette mécanique est née de l'échec de la recette sous Linux : le harnais
lançait Chrome sans les drapeaux exigés par l'environnement contraint du
runner (`--no-sandbox`, `--disable-dev-shm-usage`), ignorait sa sortie et ne
tarda pas de cible de type page. Les deux recettes — démonstration et mode
serveur — sont vertes en intégration continue depuis cette correction.

### Intégration continue

`.github/workflows/frontend-ci.yml` s'exécute sur chaque modification de
`frontend/` ou du workflow :

1. installation de Node.js 24 avec cache npm ;
2. `npm ci` ;
3. `npm run lint` ;
4. `npm run test:ci` ;
5. `npm run build` ;
6. installation de Chrome puis `npm run e2e` ;
7. publication de `frontend/dist/frontend/browser` comme artefact sur `main`.

`.github/workflows/integration-ci.yml` complète cette couverture : il vérifie
le **mode serveur** contre une API réelle, sur une base PostgreSQL neuve.

1. PostgreSQL 16 (service éphémère), migrations et jeu de démonstration ;
2. démarrage de l'API sur le port 8010, attente de sa santé ;
3. `python scripts/recette_api.py` — 63 contrôles d'API ;
4. `npm run build:server` ;
5. installation de Chrome puis `npm run e2e:server` — 33 contrôles navigateur ;
6. journal de l'API publié en cas d'échec.

### Image Docker

Le frontend est livrable comme image statique nginx :

```powershell
docker build -t workadapt-frontend .\frontend
docker run --rm -p 8080:80 workadapt-frontend
```

L'application est alors servie sur `http://localhost:8080`. `nginx.conf`
assure le repli des routes Angular vers `index.html`, un cache long pour les
fichiers hachés, `no-cache` pour `index.html`, la compression gzip et des
en-têtes de sécurité de base. L'image expose un `HEALTHCHECK` sur `/`.

Les 13 KPI de démonstration restent inchangés : couverture de collecte,
précision d'identification des compétences, pertinence des écarts, pertinence
des recommandations, temps de génération d'un parcours, taux d'approbation,
taux de complétion, taux de réussite aux évaluations, amélioration des
compétences, réduction des écarts, taux de boucles terminées, taux de
réussite des flux de travail et temps de réponse API.

Les exports RH CSV/PDF sont **simulés** : l'interface ne fabrique aucun
fichier. Ils sont explicitement étiquetés comme tels.

---

## 13. Limites de la démonstration

Ces limites décrivent le **mode démonstration**, qui reste la référence par
défaut. Le mode serveur, lui, s'appuie sur l'API de `backend/` : c'est là que
les données, les scores, les certificats et les agrégats sont calculés.

- Les données sont fictives et locales à un navigateur ; aucune
  synchronisation multi-appareil n'est disponible.
- L'authentification et les gardes sont simulés côté client.
- Dans le **mode démonstration**, l'IA, les preuves, les agents et la génération de
  curriculum sont déterministes et simulés ; aucun modèle de langage n'est appelé.
  En **mode serveur**, les agents sont branchés côté backend (worker Groq, schéma
  strict, consentement `ai_transfer`, ZDR bloquée par défaut) et l'interface lit
  leurs productions avec leur origine.
- Les KPI, besoins, tendances et exports reposent sur des jeux de
  démonstration statiques.
- Les certificats sont des documents internes sans valeur réglementaire.
- L'impression dépend du navigateur et des imprimantes installées.
- En mode serveur, l'origine servie doit être `http://localhost:4200` (CORS du
  backend) et l'API doit être démarrée sur `http://127.0.0.1:8010`.
- L'image Docker n'est pas construite par la recette locale (Docker n'est pas
  requis pour développer) ; le `Dockerfile` et `nginx.conf` sont versionnés
  pour le déploiement.

Le collecteur Python, ses tests et ses données ne font pas partie de ce
frontend. Il a été **raccordé à l'API sans être modifié** : le poste émetteur
s'enregistre auprès du backend, qui lui délivre un jeton de synchronisation, et
le collecteur envoie ensuite ses relevés à `POST /api/v1/collecte/evenements`.
La configuration locale du collecteur n'est pas versionnée.

---

## 14. Documentation

- [Guide de démonstration](docs/guide-demo.md)
- [Matrice des rôles et de la propriété des données](docs/matrice-roles-ownership.md)
- [Traçabilité des exigences](docs/tracabilite.md)

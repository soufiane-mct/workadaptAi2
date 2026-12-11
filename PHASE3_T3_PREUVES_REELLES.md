# Preuves réelles — Lot T3 (isolation par entreprise)

**Projet :** WORKADAPT AI — Phase 3
**Dépôt testé :** `C:\Users\LENOVO\Desktop\workadapt-agent` — branche `feature/collecteur-api`
**Lot :** T3 — « le cloisonnement structurel par organisation »
**Date de recette :** 11 décembre 2026
**Base de recette :** PostgreSQL `127.0.0.1:5433/workadapt`
**API de recette :** `http://127.0.0.1:8010` · **Interface :** `http://localhost:4200`

> **Ce document décrit une recette faite sur une base et une API réelles, pas une
> démonstration.** Chaque affirmation chiffrée provient d'une exécution observée : ligne
> PostgreSQL réelle, réponse HTTP réelle, sortie de commande réelle. Les points qui n'ont
> **pas** pu être vérifiés sont déclarés comme tels (§ 8).

---

## 1. Ce que le lot livre

| # | Composant | Fichier | Rôle |
|---|---|---|---|
| 1 | Cœur du cloisonnement | `backend/app/core/tenant.py` | Contexte d'organisation, filtre global SQLAlchemy, attribution à l'écriture, garde de `Session.get` |
| 2 | Entreprise | `backend/app/models/organization.py` | Registre des entreprises (une ligne en V1) |
| 3 | Mixin | `backend/app/db/base.py` | `TenantMixin` : `organization_id` non nul, référencé, indexé |
| 4 | Session | `backend/app/core/db.py` | `SessionCloisonnee` : la lecture par clé primaire respecte le périmètre |
| 5 | Jeton | `backend/app/core/security.py` | Le jeton d'accès porte `organization_id` |
| 6 | Middleware | `backend/app/main.py` | L'organisation est déduite du jeton **avant** toute lecture |
| 7 | Migration | `backend/migrations/versions/b8c9d0e1f203_organization_id.py` | 28 tables cloisonnées, backfill, unicités par organisation |
| 8 | Tests | `backend/tests/test_isolation_tenant.py` | 18 tests d'isolation, y compris le refus par défaut |

---

## 2. Le modèle retenu

### 2.1 Isolation **structurelle**, pas applicative

Le cloisonnement n'est pas laissé à la vigilance de chaque service. Un filtre SQLAlchemy
global (`do_orm_execute`) restreint **toute** lecture, mise à jour ou suppression portant
sur une table cloisonnée à l'organisation courante. Un `SELECT` oublié dans un service ne
renvoie pas « les données de tout le monde » : il **échoue**.

Trois pièces, complémentaires :

| Pièce | Événement | Rôle |
|---|---|---|
| Filtre global | `do_orm_execute` | Restreint les requêtes ; refuse toute lecture sans organisation |
| Attribution | `before_flush` | Rattache chaque nouvelle ligne à l'organisation courante ; refuse l'écriture sans organisation |
| Garde de clé | `SessionCloisonnee.get` | Neutralise la fuite par le cache d'identité |

### 2.2 Ce qui est cloisonné — et ce qui ne l'est pas

**28 tables cloisonnées** portent `organization_id` (non nul, clé étrangère `RESTRICT`
vers `organizations.id`, index automatique) :

```
agent_artifacts  agent_jobs  agent_runs  audit_entries  certificates
collection_events  collection_runs  consent_events  consents  data_sources
devices  employee_profiles  evaluation_records  evaluations  evidence
kpi_snapshots  notifications  programs  refresh_tokens  remediations
skill_estimate_history  skill_estimates  skill_gaps  step_evidence
tech_signals  training_progress  training_requests  users
```

**3 tables restent globales**, et leur statut est justifié :

| Table | Pourquoi elle reste partagée |
|---|---|
| `skills` | Référentiel produit versionné : le dupliquer par entreprise serait du multi-tenant applicatif, pas du cloisonnement |
| `agent_prompts` | Catalogue de prompts versionné : même raison |
| `organizations` | C'est le registre des entreprises : sans lui, on ne pourrait pas nommer l'organisation courante |

Le test `test_la_migration_couvre_toutes_les_tables_cloisonnees` compare la liste du
modèle SQLAlchemy et celle de la migration : **ajouter une table cloisonnée sans la
migrer fait échouer la suite**, pas seulement un test de non-régression.

### 2.3 L'organisation de l'installation

| Attribut | Valeur |
|---|---|
| Identifiant | `11111111-1111-4111-8111-111111111111` (**fixe**) |
| `slug` | `default` |
| `name` | `WorkAdapt AI` |

L'identifiant est fixe : la migration d'installation le crée sous cet identifiant, le
seed le retrouve tel quel, et les jeux de test le partagent. Deux installations successives
de la même base ne se rattachent donc pas à la mauvaise entreprise.

### 2.4 Deux exceptions, strictement délimitées

| Exception | Où | Pourquoi | Vérifié par |
|---|---|---|---|
| `resolution_identite()` | `auth.py`, `deps.py` (jeton de synchronisation) | À la connexion, l'organisation ne peut pas être connue avant d'avoir trouvé le compte | `test_la_resolution_d_identite_retrouve_l_organisation` |
| `portee_plateforme()` | `worker.py` (sélection du prochain travail) | Le worker doit choisir son travail parmi toutes les entreprises ; le **traitement** revient dans le périmètre du travail | `test_le_worker_traite_un_seul_job_a_la_fois` |

`uq_users_email` reste **globale** : l'adresse e-mail est l'identité de connexion dans
toute l'installation. Rendre cette unicité propre à chaque organisation obligerait l'écran
de connexion à demander l'entreprise — c'est du multi-tenant applicatif, hors du V1.

---

## 3. La migration — « aucune ligne perdue », mesuré

Migration `b8c9d0e1f203_organization_id` (`a4b5c6d708e9` → `b8c9d0e1f203`), **additive et
réversible**. Elle n'efface aucune ligne : elle ajoute une colonne, rattache les lignes
existantes, puis resserre les unicités.

### 3.1 Comptes avant / après, table par table

Script : `wa_t3_preuve_migration.py` (avant / après), exécuté sur `workadapt`.

| Table | Avant | Après | Table | Avant | Après |
|---|---:|---:|---|---:|---:|
| `users` | 19 | **19** | `evidence` | 10 | **10** |
| `employee_profiles` | 10 | **10** | `step_evidence` | 26 | **26** |
| `collection_runs` | 65 | **65** | `remediations` | 0 | **0** |
| `collection_events` | 153 | **153** | `notifications` | 43 | **43** |
| `consents` | 10 | **10** | `kpi_snapshots` | 1 | **1** |
| `consent_events` | 7 | **7** | `audit_entries` | 90 | **90** |
| `evaluations` | 3 | **3** | `data_sources` | 13 | **13** |
| `evaluation_records` | 2 | **2** | `devices` | 2 | **2** |
| `certificates` | 2 | **2** | `refresh_tokens` | 180 | **180** |
| `training_requests` | 6 | **6** | `agent_jobs` | 1 | **1** |
| `programs` | 6 | **6** | `agent_runs` | 1 | **1** |
| `training_progress` | 6 | **6** | `agent_artifacts` | 1 | **1** |
| `skill_estimates` | 17 | **17** | `skills` *(partagée)* | 6 | **6** |
| `skill_gaps` | 18 | **18** | `agent_prompts` *(partagée)* | 1 | **1** |
| `skill_estimate_history` | 38 | **38** | | | |

```
total des lignes métier (avant) : 731   (28 tables : 27 cloisonnées + `agent_prompts`)
total des lignes métier (après) : 737   (+ 6 = lignes de `skills`, table partagée
                                        qui n'était pas comptée avant coup)
lignes sans organisation                 : 0
lignes rattachées à une autre organisation : 0
organisations enregistrées                : 1  (`default` / « WorkAdapt AI »)
```

**Aucune ligne perdue, aucune ligne dupliquée, aucune ligne orpheline.** La seule ligne
créée par la migration est celle du registre `organizations` — c'est l'entreprise
elle-même, pas une donnée de collaboration.

### 3.2 Les unicités devenues propres à une organisation

| Table | Avant | Après |
|---|---|---|
| `users` | `UNIQUE (employee_id)` | `UNIQUE (organization_id, employee_id)` |
| `devices` | `UNIQUE (device_id)` | `UNIQUE (organization_id, device_id)` |
| `employee_profiles` | `UNIQUE (employee_id)` | `UNIQUE (organization_id, employee_id)` |
| `consents` | `UNIQUE (employee_id)` | `UNIQUE (organization_id, employee_id)` |
| `skill_estimates` | `UNIQUE (employee_id, skill_id)` | `UNIQUE (organization_id, employee_id, skill_id)` |
| `collection_events` | `UNIQUE (employee_id, event_id)` | `UNIQUE (organization_id, employee_id, event_id)` |
| `data_sources` | `UNIQUE (employee_id, code)` | `UNIQUE (organization_id, employee_id, code)` |
| `agent_jobs` | `UNIQUE (dedup_key)` | `UNIQUE (organization_id, dedup_key)` |

Deux entreprises peuvent employer la même matricule, relever le même fait, ou produire la
même charge utile pour un agent : **sans se cannibaliser**. En particulier, la clé
d'idempotence de la file est désormais propre à l'entreprise : sinon, la seconde
entreprise verrait son travail absorbé par celui de la première et ne déclencherait
jamais son propre appel.

`uq_users_email` reste `UNIQUE (email)` — voir § 2.4.

### 3.3 Réversibilité et absence de dérive

```
python -m alembic downgrade a4b5c6d708e9   -> OK
python -m alembic upgrade head               -> OK
python -m alembic check                      -> No new upgrade operations detected.
```

Le cycle a été rejoué sur la base de **test** (`workadapt_test`) après chaque évolution de
la migration, et le contrôle de dérive est passé sur la base de **recette**.

---

## 4. Le filtre global — formes de requêtes vérifiées

Le filtre descend dans les sous-requêtes et couvre les agrégats et la lecture par clé
primaire. Chaque forme a été vérifiée **sur la base de recette, avec le code du
produit** (script `wa_t3_preuve_vivante.py`) :

```
organisation de l'installation : 11111111-1111-4111-8111-111111111111
identifiant fixe attendu      : 11111111-1111-4111-8111-111111111111
identiques                    : True

1. lecture avec organisation      : un compte trouve
2. lecture sans organisation :
   TenantNonDefini leve tel quel : Aucune organisation courante n'est declaree : cette
   requete toucherait des donnees cloisonnees sans perimetre...
3. resolution d'identite :
   compte retrouve hors cloisonnement : ahmed.elfellah@workadapt.demo
   organisation portee               : 11111111-1111-4111-8111-111111111111
4. lecture par cle primaire sous une autre organisation :
   session.get(User, id) -> None
   la ligne est-elle invisible ? True
   apres chargement en cache, sous l'autre organisation -> None
   la ligne est-elle toujours invisible ? True
5. tables partagees :
   une competence reste lisible sous une autre organisation : True
```

Points à souligner :

- **le refus est « fail-closed »** : sans organisation déclarée, la lecture échoue ;
- **l'exception remonte telle quelle** (`TenantNonDefini`, pas enveloppée dans un
  `StatementError`) : l'appelant peut la traiter, et le message reste lisible ;
- **le cache d'identité ne laisse rien fuiter** : une ligne chargée dans une organisation
  reste invisible dans une autre ;
- **le catalogue partagé reste lisible** partout.

Le filtre a été validé sur les formes suivantes (test automatisé et diagnostic) :
`session.get`, `select(Model)`, `select(func.count()).select_from(Model)`,
sous-requête `select_from(select(...).subquery())`, et `IN (sous-requête)`.

---

## 5. La preuve API — réelle, sur la base de recette

API redémarrée sur le code du lot, base `workadapt`, migration appliquée.

### 5.1 La sonde

```
GET /health -> 200
{
  "status": "ok",
  "database": "up",
  "environment": "development",
  "worker": {"file": "up", "jobs_en_attente": 0},
  "llm": {
    "fournisseur": "groq",
    "configure": true,
    "circuit_ouvert": false,
    "donnees_reelles_autorisees": false,
    "quota": {"requetes": 1, "tokens": 2340, "cout_usd": 0.000983,
              "plafond_requetes": 1000, "plafond_tokens": 200000,
              "plafond_cout_usd": 1.0, "plafond_atteint": false, "raison": null}
  }
}
```

Le quota est **inchangé** par la migration (1 requête / 2340 tokens, la preuve T2). La
sonde tient sa session dans le bloc `with` : aucune connexion ne reste « idle in
transaction ».

### 5.2 Le jeton porte l'organisation

```
POST /api/v1/auth/login (soufiane.mechta@workadapt.demo) -> 200
jeton decode :
{
  "sub": "6bf2d31c-a448-5433-b133-385075864db8",
  "role": "EMPLOYEE",
  "employee_id": "emp-0001",
  "organization_id": "11111111-1111-4111-8111-111111111111",
  "type": "access", "iat": ..., "exp": ..., "jti": ...
}
```

L'organisation est **déduite du jeton signé**, jamais d'un paramètre : le client ne la
choisit pas.

### 5.3 Le V1 mono-entreprise fonctionne sans changer de code

```
GET /api/v1/profil (collaborateur)         -> 200
   email : soufiane.mechta@workadapt.demo
   employee_id : emp-0001

POST /api/v1/auth/login (ahmed.elfellah@workadapt.demo, encadrant) -> 200
   organisation du jeton : 11111111-1111-4111-8111-111111111111
GET /api/v1/equipe/membres                -> 200
   collaborateurs visibles : 2
   - emp-0010 | Soufiane Mechta
   - emp-0001 | Soufiane Mechta
GET /api/v1/equipe/competences             -> 200
   competences de l'equipe : 12
   - cicd | niveau affiche : None | evalue : False
   - docker | niveau affiche : None | evalue : True
   ...
```

Les règles de T1 restent respectées : `niveau_affiche` vaut `None` uniquement pour une
exposition, et `evaluated` ne vaut `True` que pour une compétence réellement évaluée.

### 5.4 Un jeton forgé n'ouvre rien

```
jeton signe SANS organization_id      -> HTTP 401 {"detail":"Authentification requise."}
jeton signe AVEC une autre organisation -> HTTP 401 {"detail":"Authentification requise."}
le corps contient-il une donnee du collaborateur ? False
```

Un jeton qui ne porte pas d'organisation est **rejeté** : le serveur ne devine pas le
périmètre, il le vérifie. Un jeton qui porte une organisation qui n'est pas celle du
compte ne trouve **aucune** ligne.

---

## 6. Les tests automatisés

`backend/tests/test_isolation_tenant.py` — **18 tests** :

| # | Test | Ce qu'il prouve |
|---|---|---|
| 1 | `test_une_lecture_sans_organisation_est_refusee` | Le refus par défaut |
| 2 | `test_une_ecriture_sans_organisation_est_refusee` | L'écriture est refusée elle aussi, et l'erreur remonte **telle quelle** |
| 3 | `test_une_sous_requete_sans_organisation_est_refusee` | La détection descend dans les sous-requêtes |
| 4 | `test_le_contexte_est_restaure_a_la_sortie` | Une requête ne déforme pas la suivante |
| 5 | `test_les_comptes_sont_cloisonnes_par_entreprise` | Deux entreprises, deux périmètres disjoints |
| 6 | `test_un_compte_d_autre_entreprise_est_invisible` | La lecture par clé primaire respecte le périmètre |
| 7 | `test_le_cache_d_identite_ne_fuit_pas_d_une_entreprise_a_l_autre` | La brèche du cache d'identité est fermée |
| 8 | `test_les_ecarts_sont_cloisonnes_par_entreprise` | Les données métier ne traversent pas la frontière |
| 9 | `test_les_comptages_agreges_ne_melange_pas_les_entreprises` | Un agrégat ne compte que l'organisation courante |
| 10 | `test_les_tables_de_catalogue_restent_partagees` | Le catalogue n'est pas dupliqué |
| 11 | `test_la_resolution_d_identite_retrouve_l_organisation` | La connexion retrouve l'organisation du compte |
| 12 | `test_le_jeton_d_accesse_porte_l_organisation` | Le jeton signé porte l'organisation |
| 13 | `test_un_jeton_d_une_entreprise_n_ouvre_pas_l_autre` | Un jeton B ne donne aucun accès sur A |
| 14 | `test_un_jeton_sans_organisation_est_refuse` | Un jeton sans organisation est rejeté |
| 15 | `test_l_idempotence_de_la_file_est_propre_a_l_entreprise` | La dédup est propre à l'entreprise |
| 16 | `test_la_migration_couvre_toutes_les_tables_cloisonnees` | Aucune table ne peut oublier la colonne |
| 17 | `test_le_backfill_de_la_migration_ne_perd_aucune_ligne` | Le backfill conserve toutes les lignes |
| 18 | `test_la_colonne_organisation_est_non_nulle_et_referencee` | Colonne obligatoire, clé étrangère présente |

### 6.1 Les trois défauts trouvés et corrigés pendant le lot

La recette a fait remonter **trois défauts réels**, corrigés avant le commit :

1. **Les organisations n'étaient purgées entre les tests.** La table `organizations` était
   volontairement exclue du `TRUNCATE` : une entreprise de test survivait au test suivant
   et heurtait l'unicité du `slug`. **Corrigé** : toutes les tables sont purgées, et
   l'organisation de l'installation est recréée aussitôt avec son identifiant fixe.
2. **L'erreur d'écriture était enveloppée.** `TenantNonDefini`, levée par le défaut de la
   colonne, ressortait en `sqlalchemy.exc.StatementError` — l'appelant ne pouvait plus la
   traiter, et le message était noyé. **Corrigé** : l'attribution se fait dans
   `before_flush`, donc **avant** la compilation ; l'erreur remonte telle quelle (comportement
   vérifié par le test 2 et par la preuve vivante § 4).
3. **La clé d'idempotence de la file était unique globalement.** Deux entreprises
   produisant la même charge utile se collisionnaient. **Corrigé** : contrainte
   `(organization_id, dedup_key)`, migration comprise, et recherche de dédup scopée par
   l'organisation dans le worker.

Deux autres corrections ont été nécessaires pour aligner le schéma sur le nouveau
cloisonnement : l'`ON CONFLICT` de l'ingestion porte désormais les trois colonnes
`(organization_id, employee_id, event_id)`, et les commandes en ligne de commande
(`admin`, `device`) utilisent l'identifiant d'organisation là où elles attendaient un
objet.

---

## 7. Vérifications d'étaticité

| Vérification | Résultat |
|---|---|
| `ruff check app tests migrations` | **All checks passed** |
| `pytest` (suite backend complète) | **486 tests — 100 % verts**, 0 échec, 0 erreur |
| `npm run test:ci` (frontend) | **305 tests — 100 % verts** (50 fichiers) |
| `alembic check` (recette) | **No new upgrade operations detected.** |
| Cycle `upgrade → downgrade → upgrade` | **OK** (base de test et base de recette) |
| Scan de secrets sur le diff commité | **Aucun secret, aucune donnée personnelle** |

> **Note de méthode sur les tests frontend.** Une première exécution, lancée **en
> parallèle** de la suite backend, a fait expirer 4 tests (`niveau-non-evalue`,
> `evaluation-draft`) : la machine était saturée, ce sont des **timeouts à 5 000 ms**,
> pas des assertions en échec. Ces deux fichiers rejoués seuls, puis la suite frontend
> complète seule, passent **305/305**. La concurrence entre deux suites de test n'est
> pas un défaut du code.

---

## 8. Ce qui n'est **pas** satisfait, ou reste hors périmètre

Rien n'est masqué dans ce lot. Les points suivants sont explicites.

| Point | Statut | Conséquence |
|---|---|---|
| **Rétention zéro (ZDR) Groq** | **Toujours non prouvée** (`GET /limits`, `/organization/data-controls`, `/data-controls` → 404) | `LLM_ALLOW_REAL_DATA` reste `False`. Le lot T3 **n'en dépend pas** : aucun appel LLM n'a été nécessaire à la preuve. La levée du blocage exige toujours une capture console datée. |
| **Multi-tenancy réel** | **Non construit — et c'est voulu** | Le produit reste mono-entreprise : une installation, une organisation. Le schéma est *préparé* pour plusieurs, mais aucune interface de sélection d'entreprise n'existe, et aucune ligne de démonstration ne contient de seconde entreprise. |
| **Resserrerrement du palier gratuit Groq au 14/12/2026** | Non reflété dans la documentation publique | Sans effet sur ce lot : le worker reste dimensionné pour 100 requêtes par jour. |
| **Fuite par une requête SQL brute** (`session.execute(text(...))`) | **Hors du périmètre du filtre** | Le filtre global agit sur les instructions SQLAlchemy **ORM**. Une requête texte écrite à la main n'est pas réécrite. Aucun service du produit n'en contient : les rares usages (tests, scripts de preuve) sont des mesures de contrôle, pas des lectures de production. **Point de vigilance pour les lots suivants** : toute requête texte future doit porter explicitement son `organization_id`. |

---

## 9. Ce qui change pour l'utilisateur

**Rien.** C'est le point essentiel du lot : l'isolation est une garantie **invisible**.

- Le collaborateur, l'encadrant et le RH_connectent avec **les mêmes identifiants** et
  **le même mot de passe** qu'avant ;
- les écrans ne changent pas, aucune nouvelle donnée n'est demandée ;
- les URL ne changent pas, aucun paramètre d'entreprise n'est ajouté ;
- les **403 / 404 déjà en place** (profil d'un autre collaborateur, rôle non validé) sont
  inchangés — ils reposaient sur des règles serveur, pas sur une convention d'écran ;
- la base de recette conserve **exactement** les mêmes données (731 lignes avant, 737
  après : + 6 lignes de `skills` comptées séparément, + 1 ligne `organizations` qui est
  le registre des entreprises).

La seule chose qui change, c'est la **garantie** : demain, une deuxième entreprise
pourrait être installée sur la même base sans qu'aucune de ses données ne soit visible
par l'autre — et cela sans que le moindre service applicatif n'ait à s'en soucier.

---

## 10. Critères d'acceptation du lot

| Critère du plan | Verdict | Preuve |
|---|---|---|
| L'isolation est **structurelle** (filtre global), pas seulement applicative | **SATISFAIT** | § 4 — refus fail-closed sur lecture, écriture, sous-requête, agrégat, lecture par clé |
| Le V1 fonctionne **mono-entreprise sans changer de code** | **SATISFAIT** | § 5.3 — API réelle, comptes et écrans inchangés |
| Le passage multi-tenant ultérieur n'exige qu'**une colonne de plus par table** | **SATISFAIT** | § 2.2 — 28 tables migrées, `organizations` prête ; aucune interface de sélection d'entreprise n'est requise |
| Le backfill **n'a perdu aucune ligne** | **SATISFAIT** | § 3.1 — comptes avant/après table par table, 0 ligne perdue |
| La migration est **réversible** | **SATISFAIT** | § 3.3 — cycle `upgrade → downgrade → upgrade` rejoué |
| Aucune **requête ne lit la ligne de l'autre organisation** | **SATISFAIT** | § 4 et tests 5 à 10 |

**Verdict du lot T3 : SATISFAIT.** Le seul carry-over du lot est le **blocage ZDR Groq**,
déjà documenté au lot T2 et sans effet ici.

# WORKADAPT AI — FINAL ACTION PLAN

Plan d'action court, ordonné pour finir **le plus vite possible**. Détail technique et preuves : `WORKADAPT_COMPLETE_PROJECT_ATLAS.md`. Aucun secret n'y figure.

**Verdict en une ligne (révision du 2026-12-18)** : le produit est **prêt pour une démonstration synthétique** et pour un **pilote contrôlé sur données synthétiques** (avec le build de déploiement contrôlé), **pas prêt pour un pilote réel** tant que ZDR/DPA et le service PostgreSQL ne sont pas réglés, **pas prêt commercialement**.

### Révision du 2026-12-18 — ce qui est fait depuis la rédaction initiale

- **Blocage « message IA indisponible »** : résolu (affiché sur l'épreuve et la page d'origine).
- **Build livré maîtrisé** : mode démo isolé dans `environment.demo.ts`, builds serveur/déploiement contrôlés par `scripts/check-build.mjs` (le build démo est refusé à la livraison).
- **Worker supervisé** : `scripts/supervise_worker.py` ; correctif de purge de conservation (flush dans le contexte entreprise, plus de `TenantNonDefini`).
- **Tableau de bord agents réel** (`GET /admin/agents/etat`, lecture `agent_jobs`/`agent_runs`), signaux de veille branchés (`/profil/signaux`, promouvoir/écarter), exports RH CSV téléchargés réellement, promesse PDF d'export retirée.
- **Certification** : PDF de certificat, vérification publique par numéro, révocation auditée.
- **IA** : `formateur` (7 formats), `tuteur` conversationnel persisté et reprenable, `relecteur` (relecture qualitative des réponses libres, sans effet sur score/seuil/décision), `interviewer_questions` (questions contextualisées ancrées sur sources).
- **Référentiel multi-domaines** : 10 domaines (DEV + 9 domaines), 71 compétences / 137 requêtes déclarées ; veille sourcée réelle via registres keyless (npm, PyPI, GitHub) ; preuves E2E rejouables sur `preuve-t7` (veille, relecture, tuteur).
- **Tests** : suite backend complète verts, frontend 67 fichiers / 425 tests, `alembic check` propre, scan de secrets 0 secret, scan d'encodage 0 suspect.

Ce qui reste ouvert est listé ci-dessous, avec les mêmes numéros de sections que le plan initial.

---

## 0. Les blocages T10 — état réel au 2026-12-18

| # | Blocage | État | Effort pour clore | Dépendance |
|---|---|---|---|---|
| 1 | ZDR Groq non prouvée | **Ouvert** | 0,5 j technique + délai contractuel | Fournisseur / DPA |
| 2 | Clés Brave/Tavily absentes | **Ouvert** (le chemin keyless couvre 71 compétences / 137 requêtes sur registres publics ; la recherche généraliste non-dev, dont `droit-social` et `relation-sociale`, reste refusée `CLE_ABSENTE`) | 2 h après obtention des clés | Achat/abonnement |
| 3 | Message « IA indisponible » non affiché | **Résolu** (route `GET /evaluations/epreuves/{id}/origine` branchée) | 0 | — |
| 4 | Service PostgreSQL Windows non enregistré | **Non prouvé** | **0,5 j** (PowerShell élevé) | Accès admin poste |
| 5 | Réversibilité octet-pour-octet | **Ouvert par nature** | 0 — à **acter au contrat** | Fournisseur |
| 6 | Plafond du palier Groq gratuit (8 000 tokens/min, budget de veille quotidien) | **Ouvert** — les lots sont clos `BUDGET_JOUR_ATTEINT` sans appel modèle | Souscription d'un palier supérieur | Fournisseur |

> Le blocage 5 ne se « corrige » pas : il se **documente** (réversibilité serveur : mêmes faits, même prompt, même schéma). Toute promesse de reproductibilité bit-à-bit doit être retirée des engagements.

---

## 1. P0 — À faire avant tout pilote réel

| Ordre | Action | Fichiers concernés | Effort | Critère de fin | État 2026-12-18 |
|---|---|---|---|---|---|
| 1 | **Afficher le message d'indisponibilité IA** sur l'épreuve et la page d'origine | `frontend/src/app/features/evaluation/evaluation-workspace.ts`, `features/origines/origines.html` | 0,5 j | Un test affiche `agentStatus=INDISPONIBLE` + `agentMessage` | **Fait** |
| 2 | **Sécuriser le build livré** | `frontend/angular.json`, `src/environments/environment.demo.ts`, `scripts/check-build.mjs` | 0,5 j | `npm run build:deploiement` + contrôle ; le build démo est refusé | **Fait** |
| 3 | **Prouver le service PostgreSQL** | `backend/scripts/install-db-service.ps1` | 0,5 j | `Get-Service WorkAdaptPostgreSQL` = Running après redémarrage | **Ouvert** (droits admin) |
| 4 | **Superviser le worker** | `scripts/supervise_worker.py`, tâche planifiée/service | 0,5–1 j | Worker relancé automatiquement après arrêt brutal ; `/health` le confirme | **Fait** (script livré ; tâche Windows à activer sur le poste) |
| 5 | **ZDR + DPA** | configuration + dossier contractuel | 0,5 j tech + délai | Preuve écrite du fournisseur → `LLM_ALLOW_REAL_DATA=true` **uniquement** ensuite | **Ouvert** (externe) |

**Ne pas** activer les données réelles avant la preuve ZDR : le code refuse déjà (fail-closed), c'est un garde-fou à conserver.

---

## 2. P1 — Fiabilité et transparence

| Action | Fichiers | Effort | Pourquoi maintenant | État 2026-12-18 |
|---|---|---|---|---|
| **Tableau de bord réel des agents** (remplacer les données statiques `AGENTS`/`WORKFLOWS`) | `data.service.ts`, `features/admin/agents.ts`, `GET /admin/agents/etat` sur `agent_jobs`/`agent_runs` | 1,5–2 j | Sinon l'admin surveille une fiction | **Fait** |
| **Clés de recherche web + preuve de bout en bout** | `BRAVE_API_KEY`/`TAVILY_API_KEY`, `services/websearch.py` | 2 h + achat | Débloque la recherche généraliste non-dev | **Ouvert** (externe) ; le chemin keyless registres publics est opérationnel (71 compétences / 137 requêtes) |
| **Téléchargement réel des exports** | `features/hr/hr-reports.ts` (Blob depuis `content`), `services/pilotage.py` | 0,5 j | Le CSV existe déjà côté serveur | **Fait** |
| **Retirer la promesse PDF ou l'implémenter** | `services/pilotage.py` (`FORMATS_EXPORT`) | 0,5 j | Une constante qui annonce un format non produit est une dette trompeuse | **Fait** (`FORMATS_EXPORT = ("CSV",)`) |
| **Fusionner les deux clients HTTP** | `core/api/http.api.ts` + `core/server/http-server.api.ts` + `api.provider.ts` | 1–2 j | Deux contrats pour la même API = bugs divergents à terme | **Ouvert** |

---

## 3. P2 — Valeur probante et produit

| Action | Effort | Commentaire | État 2026-12-18 |
|---|---|---|---|
| **PDF de certificat + page de vérification par numéro** | 2–3 j | Nécessaire dès qu'un certificat sort de l'entreprise | **Fait** (+ révocation auditée) |
| **PDF d'export RH signé** | 1 j | Réutilise la chaîne d'anonymisation existante | **Non fait** (non annoncé dans l'interface) |
| **Renommer honnêtement les formats « tuteur IA » et « collaboratif »** | 0,5 j | Tuteur conversationnel réel désormais ; format collaboratif explicitement signalé comme simulé | **Fait** |
| **Notifications e-mail** (si exigé par le client) | 1–2 j | Aujourd'hui : in-app uniquement | **Ouvert** (décision produit) |
| ~~**Supprimer ou brancher `tech_signals`**~~ — **branchée le 2026-12-18** | fait | Projection sourcée de la veille sur les compétences suivies (`/profil/signaux`, promouvoir/écarter) | **Fait** |
| **Expiration automatique des certificats + notification de révocation** | 1 j | Conditions serveur déjà en place ; il manque le traitement planifié et l'avertissement | **Ouvert** |
| **Décision sur les intégrations SI** (GitHub/Jira/M365) | 0 (décision) | Sinon, à retirer explicitement du discours commercial | **Ouvert** (décision produit) |
| **Alerting/APM d'exploitation** | 2–3 j | `/health` existe ; pas de métriques externes | **Ouvert** |

---

## 4. Duplications et dette à corriger (sans urgence)

| Duplication / dette | Verdict | Action |
|---|---|---|
| `services/catalogue.py` vs `services/catalogue_proposals.py` | **Pas une duplication** — l'un versionne la correspondance outil→compétence, l'autre gère les propositions avec revue humaine | Ne rien faire |
| `HttpWorkAdaptApi` vs `HttpServerApi` | **Vraie duplication** de couche HTTP | P1 |
| `AGENTS`/`WORKFLOWS` statiques vs `agent_jobs` réels | **Résolu** — le tableau de bord lit `GET /admin/agents/etat` ; les constantes statiques ne subsistent qu'en mode démo explicitement étiqueté | Clos |
| `knowledge.json` (83 Ko) en code vs référentiel en base | Dette de contenu | Reporter (acceptable en V1) |
| Dépôt `workadapt-collector` (prototype ActivityWatch, sans envoi serveur) | **Abandonné de fait** | Archiver ou supprimer après décision écrite |
| `FORMATS_EXPORT` incluant `PDF` | **Résolu** — réduit à `("CSV",)` | Clos |

---

## 5. Ce qui peut être laissé pour plus tard

- Migration du référentiel de connaissances vers une table versionnée.
- MFA étendu à tous les rôles (aujourd'hui ADMIN/RH, ce qui est le bon périmètre).
- Optimisation des performances de `/health` et des listes (aucun problème mesuré).
- Internationalisation (interface entièrement française).
- Multi-tenant à grande échelle (isolé et testé, non chargé).
- Notifications push.
- Refonte des formats de formation.

---

## 6. Séquence recommandée

```mermaid
flowchart LR
  A["Sprint A — 3 j<br/>P0 : message IA, build,<br/>service PG, worker"] --> B["Sprint B — 4-6 j<br/>P1 : agents réels, clés web,<br/>exports, client HTTP unique"]
  B --> C["Pilote contrôlé<br/>données synthétiques puis réelles<br/>(après ZDR + DPA)"]
  C --> D["Sprint C — 6-10 j<br/>P2 : PDF, vérification,<br/>renommages honnêtes"]
  D --> E["Commercial<br/>après pilote mesuré"]
```

| Jalon | Condition de passage |
|---|---|
| **Démo synthétique vendable** | Sprint A terminé + `npm run build:deploiement` + jeu de démonstration seedé — **atteint au 2026-12-18** (pilote synthétique `preuve-t7` prouvé) |
| **Pilote contrôlé** | ZDR + DPA signés, `LLM_ALLOW_REAL_DATA=true`, service PG prouvé, worker supervisé, message IA affiché |
| **Commercial** | Pilote mesuré (KPI avant/après), PDF + vérification, supervision/alerting, restauration testée, décision intégrations |

---

## 7. Vérifications à faire pour fermer les « NON VERIFIED »

| Sujet | Action | Effort |
|---|---|---|
| Anti-triche des épreuves (temps, onglet, reprise) | Lire la gestion `duration_minutes`/`opened_at` et les workspaces ; décider la politique | 0,5 j |
| Signature du collecteur | `scripts/build_windows.ps1` + contrôle Authenticode | 0,5 j |
| Restauration de sauvegarde | Exécuter `restore-db.ps1` sur une base jetable | 0,5 j |
| Isolation multi-organisations à l'échelle | Jeu de charge sur `test_isolation_tenant` | 1 j |

---

## 8. Règles à ne pas casser en corrigeant

1. Le **barème reste au serveur** : aucun correctif ne doit laisser un agent modifier une note ou un seuil.
2. **Trois verrous** sur le transfert de données : consentement, drapeau serveur, refus dans le fournisseur. Ne jamais en retirer un « pour simplifier ».
3. **Repli déterministe étiqueté** : un contenu de règle ne doit jamais être présenté comme une inférence.
4. `DECLARED`/`OBSERVED` ne sont **jamais** une maîtrise : seule une évaluation (`ASSESSED`/`CERTIFIED`) produit un niveau.
5. Toute nouvelle donnée envoyée au fournisseur passe par la minimisation et la pseudonymisation existantes.

---

*Effort total estimé pour un pilote réel : **≈ 7 à 9 jours techniques** (hors délais contractuels ZDR/DPA). Pour un produit commercialisable : **≈ 17 à 25 jours** après le pilote.*

*Révision du 2026-12-18 : l'état de chaque chantier ci-dessus reflète la livraison du 2026-12-18 ; les blocages externes restants (ZDR/DPA, clés Brave/Tavily, service PostgreSQL Windows, réversibilité, quota Groq gratuit) sont détaillés dans `WORKADAPT_REMAINING_EXTERNAL_BLOCKERS.md`.*

# WORKADAPT AI — FINAL ACTION PLAN

Plan d'action court, ordonné pour finir **le plus vite possible**. Détail technique et preuves : `WORKADAPT_COMPLETE_PROJECT_ATLAS.md`. Aucun code n'a été modifié.

**Verdict en une ligne** : le produit est **prêt pour une démonstration synthétique** (avec le bon build), **pas prêt pour un pilote réel** (3 blocages sur 5 encore ouverts), **pas prêt commercialement**.

---

## 0. Les 5 blocages T10 — état réel

| # | Blocage | État | Effort pour clore | Dépendance |
|---|---|---|---|---|
| 1 | ZDR Groq non prouvée | **Ouvert** | 0,5 j technique + délai contractuel | Fournisseur / DPA |
| 2 | Clés Brave/Tavily absentes | **Ouvert** | 2 h après obtention des clés | Achat/abonnement |
| 3 | Message « IA indisponible » non affiché | **Ouvert** (route correcte : `GET /evaluations/epreuves/{id}/origine`, pas `/profil/origines`) | **0,5 j** | — |
| 4 | Service PostgreSQL Windows non enregistré | **Non prouvé** | **0,5 j** (PowerShell élevé) | Accès admin poste |
| 5 | Réversibilité octet-pour-octet | **Ouvert par nature** | 0 — à **acter au contrat** | Fournisseur |

> Le blocage 5 ne se « corrige » pas : il se **documente** (réversibilité serveur : mêmes faits, même prompt, même schéma). Toute promesse de reproductibilité bit-à-bit doit être retirée des engagements.

---

## 1. P0 — À faire avant tout pilote réel (≈ 3 jours techniques)

| Ordre | Action | Fichiers concernés | Effort | Critère de fin |
|---|---|---|---|---|
| 1 | **Afficher le message d'indisponibilité IA** sur l'épreuve et la page d'origine | `frontend/src/app/features/evaluation/evaluation-workspace.ts` (données déjà chargées), `features/origines/origines.html` | 0,5 j | Un test affiche `agentStatus=INDISPONIBLE` + `agentMessage` ; capture d'écran |
| 2 | **Sécuriser le build livré** | `frontend/angular.json`, `src/environments/environment.production.ts` | 0,5 j | `npm run build` ne peut plus produire la démo par accident ; contrôle CI `apiMode === 'server'` |
| 3 | **Prouver le service PostgreSQL** | `backend/scripts/install-db-service.ps1` | 0,5 j | `Get-Service WorkAdaptPostgreSQL` = Running après redémarrage |
| 4 | **Superviser le worker** | nouveau service Windows / tâche planifiée avec redémarrage | 0,5–1 j | Worker relancé automatiquement après arrêt brutal ; `/health` le confirme |
| 5 | **ZDR + DPA** | configuration + dossier contractuel | 0,5 j tech + délai | Preuve écrite du fournisseur → `LLM_ALLOW_REAL_DATA=true` **uniquement** ensuite |

**Ne pas** activer les données réelles avant la preuve ZDR : le code refuse déjà (fail-closed), c'est un garde-fou à conserver.

---

## 2. P1 — Fiabilité et transparence (≈ 4 à 6 jours)

| Action | Fichiers | Effort | Pourquoi maintenant |
|---|---|---|---|
| **Tableau de bord réel des agents** (remplacer les données statiques `AGENTS`/`WORKFLOWS`) | `data.service.ts:217-218`, `features/admin/agents.ts`, nouvel endpoint `GET /admin/agents/etat` sur `agent_jobs`/`agent_runs` | 1,5–2 j | Sinon l'admin surveille une fiction — risque de crédibilité immédiat en démo |
| **Clés de recherche web + preuve de bout en bout** | `BRAVE_API_KEY`/`TAVILY_API_KEY`, `services/websearch.py` | 2 h + achat | Débloque la veille « réelle » et le blocage 2 |
| **Téléchargement réel des exports** | `features/hr/hr-reports.ts` (Blob depuis `content`), `services/pilotage.py` | 0,5 j | Le CSV existe déjà côté serveur ; seul le fichier manque |
| **Retirer la promesse PDF ou l'implémenter** | `services/pilotage.py:882` (`FORMATS_EXPORT`) | 0,5 j | Une constante qui annonce un format non produit est une dette trompeuse |
| **Fusionner les deux clients HTTP** | `core/api/http.api.ts` + `core/server/http-server.api.ts` + `api.provider.ts` | 1–2 j | Deux contrats pour la même API = bugs divergents à terme |

---

## 3. P2 — Valeur probante et produit (≈ 6 à 10 jours)

| Action | Effort | Commentaire |
|---|---|---|
| **PDF de certificat + page de vérification par numéro** | 2–3 j | Nécessaire dès qu'un certificat sort de l'entreprise |
| **PDF d'export RH signé** | 1 j | Réutilise la chaîne d'anonymisation existante |
| **Renommer honnêtement les formats « tuteur IA » et « collaboratif »** | 0,5 j | Aujourd'hui : tuteur scripté, revue par les pairs simulée |
| **Notifications e-mail** (si exigé par le client) | 1–2 j | Aujourd'hui : in-app uniquement |
| **Supprimer ou brancher `tech_signals`** | 0,5 j | Table morte |
| **Décision sur les intégrations SI** (GitHub/Jira/M365) | 0 (décision) | Sinon, à retirer explicitement du discours commercial |

---

## 4. Duplications et dette à corriger (sans urgence)

| Duplication / dette | Verdict | Action |
|---|---|---|
| `services/catalogue.py` vs `services/catalogue_proposals.py` | **Pas une duplication** — l'un versionne la correspondance outil→compétence, l'autre gère les propositions avec revue humaine | Ne rien faire |
| `HttpWorkAdaptApi` vs `HttpServerApi` | **Vraie duplication** de couche HTTP | P1 |
| `AGENTS`/`WORKFLOWS` statiques vs `agent_jobs` réels | **Contenu statique présenté comme un état** | P1 |
| `knowledge.json` (83 Ko) en code vs référentiel en base | Dette de contenu | Reporter (acceptable en V1) |
| Dépôt `workadapt-collector` (prototype ActivityWatch, sans envoi serveur) | **Abandonné de fait** | Archiver ou supprimer après décision écrite |
| `FORMATS_EXPORT` incluant `PDF` | Promesse non tenue | P1 |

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
| **Démo synthétique vendable** | Sprint A terminé + `npm run build:deploiement` + jeu de démonstration seedé |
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

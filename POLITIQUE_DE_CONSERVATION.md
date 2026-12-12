# Politique de conservation — WorkAdapt AI

**Version :** 1.0 — 12/12/2026
**Base :** article 5.1.e du RGPD (limitation de la conservation), article 17
(droit à l'effacement), article 30 (registre des traitements).

Cette politique est **appliquée**, pas seulement déclarée : les durées
ci-dessous sont paramétrées dans l'installation et appliquées chaque jour
par le worker. Le service de conservation est
`backend/app/services/retention.py` ; il écrit une entrée d'audit par
entreprise concernée, avec le nombre de lignes retirées par catégorie.

---

## 1. Principes

1. **Une preuve ne se purge pas automatiquement.** Ce qui porte une trace
   de décision — niveaux vérifiés, historique de formation et d'évaluation,
   certificats, remédiations, journal d'audit — n'est jamais effacé par
   le mécanisme quotidien. Il est effacé au terme du contrat, ou sur
   demande explicite, et toujours par une opération tracée.
2. **Les données brutes se purgent.** Les faits observés sur le poste ont
   une valeur décroissante et un volume croissant. Ils partent au bout de
   la fenêtre d'analyse.
3. **Les durées sont configurables.** C'est l'exploitant qui décide, et le
   code ne tranche pas. Les valeurs par défaut sont documentées ici.
4. **Une purge est toujours traçable.** L'entrée d'audit porte le détail
   des lignes retirées : on peut vérifier ce qui a disparu, et quand.

---

## 2. Données purgées automatiquement

La purge est quotidienne. Elle porte sur les données **brutes**, et elle
s'arrête strictement à ce qui est listé ici.

| Donnée | Table | Durée | Réglage |
| --- | --- | --- | --- |
| Relevés bruts de collecte | `collection_events` | **30 jours** | `RETENTION_COLLECTE_JOURS` |
| Exécutions de collecte | `collection_runs` | **30 jours** | `RETENTION_COLLECTE_JOURS` |
| Preuves de collecte (source `COLLECTOR`) | `evidence` | **30 jours** | `RETENTION_COLLECTE_JOURS` |
| Jetons de session révoqués et expirés | `refresh_tokens` | **30 jours** | `RETENTION_JETONS_JOURS` |
| Productions d'agents (contenu généré) | `agent_artifacts` | **365 jours** | `RETENTION_AGENTS_JOURS` |
| Compteurs de limitation de débit | `rate_limit_counters` | **7 jours** | `RATE_LIMIT_COUNTER_RETENTION_DAYS` |

La date de référence est l'**occurrence** du fait
(`collection_events.occurred_at`, `evidence.observed_at`), et non sa date
d'ingestion : un lot de collecte tardif ne prolonge pas la conservation.

Les **traces** d'exécution des agents (`agent_runs` : modèle, version de
prompt, empreintes d'entrée et de sortie, tokens, coût, latence, statut)
ne sont pas purgées automatiquement. Elles ne contiennent aucune donnée
personnelle — seulement des empreintes et des mesures — et elles portent
le registre des usages exigé par le règlement européen sur l'intelligence
artificielle. Leur conservation est donc alignée sur l'obligation légale
applicable, et signalée comme telle dans le registre des traitements.

---

## 3. Données conservées

| Donnée | Tables | Durée | Fondement |
| --- | --- | --- | --- |
| Estimations de niveau, écarts, historique de niveau | `skill_estimates`, `skill_gaps`, `skill_estimate_history` | Durée du parcours, **5 ans** | Preuve de compétence et de parcours professionnel |
| Programmes, progression, preuves d'étape | `programs`, `training_progress`, `step_evidence` | **6 ans** | Code du travail, art. L6243-3 (documents de la formation professionnelle) |
| Évaluations, rapports, certificats, remédiations | `evaluations`, `evaluation_records`, `certificates`, `remediations` | **6 ans** | Idem — le certificat est une attestation interne opposable |
| Dossiers de certification | `certificates.dossier` | **6 ans** | Idem |
| Consentements et historique des consentements | `consents`, `consent_events` | Durée du traitement, **3 ans** après le retrait | Preuve du consentement (recommandation CNIL) |
| Journal d'audit | `audit_entries` | **10 ans** | Sécurité et preuve des décisions prises sur les personnes |
| Traces d'exécution des agents | `agent_runs` | Obligation légale applicable (registre des usages) | Registre des appels d'IA |
| Catalogue des compétences et ses versions | `catalogue_versions`, `catalogue_proposals`, `web_search_runs` | Sans suppression | Traçabilité de la version en vigueur |
| Prompts versionnés | `agent_prompts` | Sans suppression | Reproductibilité et preuve de la version utilisée |
| Notifications | `notifications` | Durée du traitement | Information des personnes concernées |

---

## 4. Purge volontaire

Le collaborateur peut demander, à tout moment, l'effacement de ses
**données brutes de collecte** :

```http
DELETE /api/v1/profil/collecte
```

Cette purge est **plus large** que la purge automatique : elle porte sur
toute la collecte, quelle que soit sa date.

**Elle efface :** les relevés bruts, les exécutions de collecte, les
preuves de collecte, les écarts d'exposition sans demande de formation,
les estimations d'exposition, l'historique de niveau qui n'est ni formation
ni évaluation, et les notifications d'exposition.

**Elle conserve :** les consentements et leur historique, le journal
d'audit, les estimations évaluées ou certifiées, les écarts vérifiés,
l'historique de formation et d'évaluation, les demandes, programmes,
progressions et preuves d'étape, les évaluations, rapports, certificats et
remédiations.

L'opération renvoie un **compte rendu** detailing ce qui a disparu et ce
qui a été conservé, et elle est **journalisée**.

---

## 5. Données hors de la plateforme

### Sur le poste du collaborateur

L'agent de collecte conserve une copie brute de l'activité, en local :
base SQLite et fichiers JSONL journaliers. Elle est purgée au bout de
**30 jours** (`config.json`, champ `privacy.retention_days`), et l'effacement
manual est possible à tout moment :

```powershell
Remove-Item .\data\agent_state.db, .\data\agent_state.db-wal, .\data\agent_state.db-shm -ErrorAction SilentlyContinue
Remove-Item .\data\workadapt_events_v3*.jsonl -ErrorAction SilentlyContinue
```

Le serveur ne peut pas effacer cette copie : c'est pourquoi le nettoyage
local fait partie de la procédure de fin de collaboration.

### Chez le fournisseur d'IA

Aucune donnée n'est conservée chez Groq **si la rétention zéro (ZDR) est
active**, ce qui est une exigence bloquante avant toute donnée RH réelle.
Sans ZDR, la rétention de fiabilité et d'abus est de 30 jours maximum :
c'est la raison pour laquelle l'absence de ZDR interdit l'activation du
transfert.

### Dans les sauvegardes

Les sauvegardes `pg_dump` conservent les données purgées jusqu'à leur
rotation. Les sauvegardes sont donc conservées **35 jours** au maximum, et
leur destruction suit la même cadence que les sauvegardes.

---

## 6. Fin de contrat

À la fin du contrat, les données sont supprimées et rendues irrécupérables
dans un délai de **30 jours**, sauf si l'entreprise cliente demande leur
conservation en archive pendant une durée de conservation strictement
déterminée, ou si une obligation légale s'y oppose.

Un **rapport de suppression** est remis à l'entreprise cliente : il
indique les tables concernées et le nombre de lignes retirées.

---

## 7. Vérifier l'application

La purge quotidienne est vérifiable :

- **Par le journal d'audit** : une entrée `Purge de conservation` par
  entreprise concernée, avec le détail des lignes retirées.
- **Par le worker** : la purge est faite une fois par jour, au premier tour
  de boucle, comme la purge des compteurs de débit.
- **Par les tests** : `backend/tests/test_retention.py` vérifie que les
  données hors délai disparaissent, que celles qui portent une preuve
  restent, et que la purge est journalisée.

Pour un état des lieux sans rien supprimer :

```python
from app.core.db import SessionLocal
from app.services import retention

with SessionLocal() as session:
    print(retention.etat(session))
```

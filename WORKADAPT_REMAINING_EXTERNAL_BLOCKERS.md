# WORKADAPT AI — BLOCAGES EXTERNES RESTANTS

**Date** : 2026-12-18 (révision ; état initial du 2026-12-13 conservé pour l'historique)
**Périmètre** : ce document ne liste **que** ce qui ne peut pas être résolu dans le
dépôt — décisions de fournisseurs, achats, droits système, engagement contractuel.
Le travail interne restant est listé en § 5, clairement séparé.

Chaque blocage est décrit avec : son **état réel**, la **preuve** apportée, la
**condition de levée** exacte, et la **commande ou le document** qui matérialisera la
levée.

---

## 1. Vue d'ensemble

| # | Blocage | Type | Qui peut le lever | Effet tant qu'il est ouvert |
|---|---|---|---|---|
| 1 | ZDR (rétention zéro) Groq non prouvée | Fournisseur | Groq + DPO | Les **données réelles** ne peuvent pas sortir : `LLM_ALLOW_REAL_DATA=false` reste obligatoire |
| 2 | DPA fournisseur non signée | Contractuel | Direction + Groq | Pas de transfert lawful de données personnelles vers un tiers |
| 3 | Clés Brave Search / Tavily absentes | Achat | Achat / budget | La veille **réelle** est indisponible : aucun appel web n'est émis |
| 4 | Service PostgreSQL Windows non enregistré | Système | Opérateur (PowerShell élevé) | La base ne survit pas à un redémarrage du poste |
| 5 | Réversibilité octet-pour-octet impossible chez le fournisseur | Fournisseur (par nature) | À acter au contrat | Aucune promesse de reproductibilité bit-à-bit |
| 6 | Plafond du palier Groq gratuit (8 000 tokens/min, budget de recherche web quotidien) | Fournisseur / plan | Achat ou augmentation de quota | Les lots de veille sont clos `BUDGET_JOUR_ATTEINT` sans appel modèle ; aucune donnée n'est inventée |

---

## 2. Les blocages, en détail

### 2.1 Blocage 1 — ZDR Groq non prouvée

| | |
|---|---|
| **État** | Ouvert. `LLM_ALLOW_REAL_DATA=false` par défaut (`backend/app/core/config.py:122`). |
| **Preuve** | `app/services/llm/groq.py` refuse **avant tout appel réseau** toute charge déclarée « données réelles » lorsque le drapeau est abaissé. Les points de contrôle ZDR interrogés lors de la recette T10 renvoyaient **404** : la preuve n'existe pas encore. |
| **Ce qui est déjà fait** | Le code est **fail-closed** : la protection ne dépend pas de la discipline de l'exploitant. Retirer le consentement `ai_transfer` annule les travaux en attente **sans aucune requête réseau** (prouvé par `tests/test_recette_t10.py`). |
| **Condition de levée** | Une **attestation écrite** du fournisseur Groq confirmant que les contenus transmis ne sont pas conservés (rétention zéro) pour le compte concerné, ou un accord contractuel équivalent. |
| **Action technique ensuite** | `LLM_ALLOW_REAL_DATA=true` dans `backend/.env`, **puis** `alembic`/redémarrage. Le flag est fail-closed : le forgetting est impossible sans le poser explicitement. |
| **Action de conformité en parallèle** | Déclarer le transfert dans le registre des traitements (`REGISTRE_DES_TRAITEMENTS.md`), faire signer la DPA, informer les collaborateurs (le consentement `ai_transfer` nomme déjà le fournisseur et le transfert hors UE). |
| **Ce qu'il ne faut pas faire** | Activer le drapeau « parce que la recette fonctionne ». La recette T10 a parfaitement fonctionné **avec** des données synthétiques : c'est la preuve que le garde-fou est actif, pas la preuve qu'il peut être contourné. |

### 2.2 Blocage 2 — DPA fournisseur non signée

| | |
|---|---|
| **État** | Ouvert. Le document d'analyse existe (`WORKADAPT_AI_DPA.md`) ; le **contrat signé** n'existe pas. |
| **Ce qui est déjà fait** | Le consentement `ai_transfer` est **séparé** du consentement de collecte, il est révocable, et il nomme le fournisseur. La minimisation (pseudonymisation, filtrage du CV) est en place avant tout appel. Les traces d'exécution sont conservées 365 jours, sans donnée personnelle, pour le registre des usages exigé par le règlement européen sur l'IA. |
| **Condition de levée** | DPA signée avec Groq, cohérente avec `WORKADAPT_AI_DPA.md`, plus l informing des collaborateurs. |
| **Sans elle** | Le produit reste utilisable en **démonstration** et en **pilote synthétique**. Toute donnée réelle de collaborateur reste exclue. |

### 2.3 Blocage 3 — Clés Brave Search / Tavily absentes

| | |
|---|---|
| **État** | Ouvert. `fournisseur_disponible()` renvoie `None` : **aucun appel** n'est tenté. |
| **Preuve** | `app/services/websearch.py` — chemin `CLE_ABSENTE`. Mesures T10 : 0 requête web émise, budget intact. |
| **Impact réel** | La veille technologique fonctionne en mode **signal local** (ce que le collecteur observe sur le poste). L'agent `watch` (synthèse d'outils, propositions de catalogue) reste donc **inactif** en production, et les propositions de catalogue n'ont que la source « signal local ». |
| **Condition de levée** | Deux clés d'API : `BRAVE_API_KEY` (principal) et, en repli, `TAVILY_API_KEY`. |
| **Budget** | Le dimensionnement retenu est **20 requêtes/jour** et **100/mois** (`WEB_DAILY_REQUEST_BUDGET`, `WEB_MONTHLY_REQUEST_BUDGET`), avec 5 résultats conservés par requête. Les compteurs sont **durables** : ils sont lus dans les exécutions de recherche enregistrées. |
| **Ce qui fonctionne sans clé (vérifié le 2026-12-18)** | Les registres publics **npm**, **PyPI** et **GitHub** sont interrogés en direct (préfixes `npm:`, `pypi:`, `github:`), avec repli GitHub sur le flux Atom. Le référentiel `sources_metier.json` déclare, compétence par compétence, la source réelle à consulter : **71 compétences / 137 requêtes** sont couvertes par ce chemin keyless. La preuve E2E `scripts/preuve_veille_e2e.py` a produit **4 signaux sourcés** (URL, date de source, date de consultation), les a projetés sans doublon, puis a promu un signal en écart `VERIFIED` et écarté les autres. |
| **Ce qui reste réellement impossible sans clé** | La **recherche par mot-clé généraliste** pour les exigences non couvertes par un registre public, notamment `droit-social` et `relation-sociale` : le code renvoie `CLE_ABSENTE` et **n'invente ni source, ni date, ni exigence**. Ces compétences sont signalées comme non couvertes, jamais simulées. |
| **Attention** | Une clé activée sans plafond côté fournisseur peut être facturée sans limite. Le plafond du fournisseur doit être positionné **en même temps** que la clé. |

### 2.4 Blocage 4 — Service PostgreSQL Windows non enregistré

| | |
|---|---|
| **État** | **Non prouvé** : le script existe et est correct, mais son exécution exige un PowerShell **élevé** (droit administrateur), qui n'a pas été accordé sur cette machine. |
| **Commande** | ```powershell
# PowerShell **administrateur**
cd C:\Users\LENOVO\Desktop\workadapt-agent\backend
.\scripts\install-db-service.ps1
Get-Service WorkAdaptPostgreSQL     # attendu : Running
``` |
| **Alternative sans droits admin** | Lancer `.\scripts\start-db.ps1` après chaque démarrage de poste, ou faire ouvrir la session sur une session qui exécute cette commande. C'est acceptable en développement, pas en exploitation. |
| **Ce que le service apporte** | Démarrage automatique, redémarrage par le superviseur Windows (3 tentatives, 1 minute d'intervalle), compte système disposant des droits sur le répertoire de données. |
| **Vérification** | `Get-Service WorkAdaptPostgreSQL` puis un **redémarrage du poste** : la base doit revenir seule. C'est cette seconde vérification qui manquait jusqu'ici. |

### 2.5 Blocage 5 — Réversibilité octet-pour-octet

| | |
|---|---|
| **État** | Ouvert **par nature** : aucun fournisseur de modèle ne garantit qu'une même requête produira, deux mois plus tard, un texte identique. |
| **Ce qui est prouvé** | La réversibilité **serveur** : mêmes faits en base, même version de prompt (empreinte SHA-256 dans `agent_prompts`), même schéma de sortie strict, mêmes validations, même résultat applicatif. Un contenu généré peut être **reconstruit** par les règles déterministes. |
| **Ce qui n'est pas prouvé** | L'égalité octet-pour-octet des sorties du fournisseur. |
| **Conséquence** | Ne pas promettre de reproductibilité bit-à-bit dans un engagement contractuel. La formulation correcte : *« le système est reproductible côté serveur et auditable ; la formulation générée peut différer à chaque appel »*. |
| **Action** | Acter cette formulation dans le contrat et dans la documentation client. Aucun développement ne fermera ce blocage. |

### 2.6 Blocage 6 — Plafond du palier Groq gratuit

| | |
|---|---|
| **État** | Ouvert. Le compte utilisé est sur le **palier gratuit** : 8 000 tokens par minute, et un budget de recherche web quotidien qui borne la veille. |
| **Preuve** | Les journaux du worker montrent des jobs de veille clos `BUDGET_JOUR_ATTEINT` **sans source consultée et sans appel au modèle** ; les lots de génération peuvent être remis en attente (`PENDING`) par le quota, jamais présentés comme réussis. |
| **Condition de levée** | Augmenter le quota Groq (offre payante) ou réduire le volume de veille. Le code respecte déjà le plafond : il ne contourne pas la limite. |
| **Ce qu'il ne faut pas faire** | Rejouer en boucle pour « forcer » un lot : le quota est une protection de coût et de débit, pas un bug à contourner. |

---

## 3. Pourquoi ces blocages ne sont pas des bugs

| Blocage | Nature | Pourquoi le code ne peut pas le lever |
|---|---|---|
| 1 — ZDR | Contractuel | Le code peut **refuser** d'envoyer ; il ne peut pas obtenir une garantie du fournisseur. |
| 2 — DPA | Juridique | Un document contractuel se signe, il ne se code pas. |
| 3 — Clés web | Achat | Une clé est un achat ; le chemin technique est déjà écrit et testé. |
| 4 — Service Windows | Droits système | L'enregistrement d'un service exige des privilèges administrateur sur le poste. |
| 5 — Reproductibilité | Physique du fournisseur | Aucune garde applicative ne peut rendre un modèle déterministe. |
| 6 — Quota Groq | Plan fournisseur | Le code peut attendre ou refuser proprement ; il ne peut pas augmenter un plafond contractuel. |

---

## 4. Effet combinés sur les trois niveaux de préparation

| Niveau | État | Ce qui manque exactement |
|---|---|---|
| **DEMO** | ✅ prêt | rien |
| **PILOTE CONTRÔLÉ (synthétique)** | ✅ prêt | rien — c'est le mode recommandé jusqu'à preuve ZDR. Les parcours de veille sourcée, de tuteur conversationnel et de relecture qualitative ont été prouvés de bout en bout sur l'organisation synthétique `preuve-t7`. |
| **PILOTE CONTRÔLÉ (données réelles)** | ⚠️ conditionnel | blocages 1 et 4 levés (et 6 pour le volume de veille) ; pour la recherche généraliste non-dev, clé Brave/Tavily (blocage 2). Puis `LLM_ALLOW_REAL_DATA=true` |
| **COMMERCIAL** | ❌ non prêt | les blocages externes **plus** un pilote mesuré, une exploitation supervisée et alerting, une restauration rejouée |

---

## 5. Travail **interne** restant (pas un blocage, mais pas fait)

Ces points ne dépendent d'aucun tiers. Ils sont classés par valeur.

| # | Point | Effort | Pourquoi il n'a pas été fait |
|---|---|---|---|
| 1 | Expiration automatique des certificats (`expires_at` + migration + tâche) | 1 j | Le modèle ne le prévoit pas ; la révocation couvre le besoin immédiat |
| 2 | Notification de révocation au collaborateur | 0,5 j | La contrainte `CHECK` du type `notification_type` est en `native_enum=False` : ajouter une valeur exige une migration plus lourde. La révocation est **auditée** et **visible**, ce qui est le niveau atteint |
| 3 | Alertes et supervision d'exploitation (APM, seuils, notifications) | 2–3 j | Nécessite une infrastructure cible, pas décidée |
| 4 | Fusion des deux clients HTTP (`HttpServerApi` / `HttpWorkAdaptApi`) | 1–2 j | Refactorisation large, sans gain fonctionnel immédiat ; le contrat serveur est désormais étendu proprement |
| 5 | ~~`tech_signals` : table morte (aucune lecture, aucune écriture)~~ — **branchée le 2026-12-18** (projection sourcée de la veille) | 0,5 j | Résolu par la migration additive `b2c3d4e5f607` : la table n'a pas été supprimée, elle sert désormais `GET /profil/signaux` (promouvoir / écarter) |
| 6 | Pagination sur certaines listes longues | 0,5 j | Aucun volume mesuré ne le justifie aujourd'hui |
| 7 | Migrer le référentiel de connaissances (`knowledge.json`, 83 Ko) vers une table versionnée | 2–3 j | Dette de contenu, assumée en V1 |
| 8 | Intégrations SI (GitHub, Jira, Microsoft 365) | à décider | Décision **commerciale**, pas technique |
| 9 | Signature électronique du certificat PDF | 1–2 j + PKI | Hors périmètre d'un document interne |
| 10 | Export RH au format PDF (aujourd'hui CSV seulement) | 1 j | `FORMATS_EXPORT` ne promet plus que du CSV |

---

## 6. Feuille de route de levée, dans l'ordre

```mermaid
flowchart TB
  ZDR["1. Preuve ZDR écrite<br/>(fournisseur)"] --> FLIP["LLM_ALLOW_REAL_DATA=true<br/>+ DPA signée"]
  DPA["2. DPA signée"] --> FLIP
  FLIP --> PILOT["Pilote encadré<br/>données réelles<br/>déclarées synthétiques d'abord"]
  SVC["4. Service PostgreSQL<br/>(PowerShell élevé)"] --> PILOT
  WEB["3. Clés Brave/Tavily<br/>+ plafond fournisseur"] --> VEILLE["Veille réelle"]
  PILOT --> MESURE["Pilotage mesuré<br/>KPI avant/après"]
  MESURE --> COMMERCIAL["Commercial"]
  VEILLE --> COMMERCIAL
```

| Ordre | Action | Durée indicative | Critère de sortie vérifiable |
|---|---|---|---|
| 1 | Obtenir l'attestation ZDR + signer la DPA | délai contractuel | document signé, `LLM_ALLOW_REAL_DATA` activé **ensuite seulement** |
| 2 | Enregistrer la base comme service | 30 min (droits admin) | `Get-Service WorkAdaptPostgreSQL` → `Running` **après redémarrage du poste** |
| 3 | Activer les clés web + plafond fournisseur | 1 h | une recherche réelle aboutit, le compteur de budget progresse |
| 4 | Rejouer la restauration sur base jetable | 30 min | `python -m tools.verif_restauration_t9` se termine sans erreur |
| 5 | Piloter sur 5 à 10 collaborateurs | 2–4 semaines | KPI `LOOP_COMPLETION`, `EVAL_SUCCESS`, `SKILL_GAIN` mesurés avant/après |
| 6 | Décider la suite : alerting, expiration, intégrations | 1 semaine | arbitrage écrit |

---

## 7. Comment vérifier aujourd'hui qu'un blocage est bien levé

| Blocage | Commande de vérification |
|---|---|
| ZDR + drapeau | `GET /api/v1/admin/agents/etat` → `real_data_allowed: true` **et** une attestation ZDR archivée |
| DPA | document signé, référencé dans `REGISTRE_DES_TRAITEMENTS.md` |
| Clés web | `GET /health` → section recherche web : fournisseur disponible ; une veille manuelle aboutit |
| Service PostgreSQL | `Get-Service WorkAdaptPostgreSQL` puis redémarrage du poste, puis `/health` |
| Reproductibilité | aucun test automatique ne peut la prouver : elle s'**acte** au contrat |

---

*Ce document décrit l'état des blocages au 2026-12-18, sur la branche
`feature/collecteur-api`. Il ne contient aucun secret et ne préjuge pas des
négociations commerciales.*

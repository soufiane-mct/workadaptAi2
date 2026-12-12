# Registre des traitements — WorkAdapt AI

**Version :** 1.0 — 12/12/2026
**Base légale de l'article 30 du RGPD**
**Responsable de traitement :** l'entreprise cliente (l'employeur), seule partie
qui décide des finalités et des moyens.
**Sous-traitant :** WorkAdapt AI, pour le compte de l'entreprise cliente.

Ce registre décrit les traitements réalisés par la plateforme WorkAdapt AI.
Il est **living** : toute évolution du produit doit y être reflétée avant
mise en production.

---

## 1. Cadre et lecture

| Question | Réponse |
| --- | --- |
| Qui décide ? | L'entreprise cliente. Le paramétrage d'une installation (une entreprise par installation en V1) ne change pas ce partage de responsabilité. |
| Qui traite pour le compte de qui ? | WorkAdapt AI, sur instruction documentée de l'entreprise cliente. Voir `WORKADAPT_AI_DPA.md`. |
| Où sont les données ? | Base PostgreSQL de l'installation, sur le serveur de l'entreprise cliente ou sur un hébergeur choisi par elle. Les données **ne sortent pas** de cette installation, sauf activation explicite du transfert vers un fournisseur d'IA. |
| Qui est le fournisseur d'IA ? | Groq (hébergement Google Cloud, **États-Unis**). Voir §5. |
| Le transfert vers l'IA est-il possible par défaut ? | **Non.** `LLM_ALLOW_REAL_DATA=false` par défaut : sans bascule explicite en production, aucun appel sortant ne porte de donnée réelle. |

---

## 2. Traitements

### T-01 — Collecte permanente d'activité professionnelle

| | |
| --- | --- |
| Finalité | Détecter les compétences mobilisées et les écarts, sur une fenêtre de travail, sans evaluation automatique de la personne. |
| Données | Application active, outil déduit, type de document (extension), nom de fichier **haché**, domaine professionnel, catégorie de tâche, langue de programmation, durée, position dans la session, statut actif/inactif. **Aucune frappe, aucun texte saisi, aucune capture d'écran, aucun presse-papiers.** |
| Source | Agent de collecte installé sur le poste du collaborateur (`workadapt_agent.py`). |
| Titulaire | Collaborateur. |
| Base légale | Consentement explicite (`consents.collect`), révocable à tout moment. |
| Destinataires | Administrateur de l'installation (technique), RH (vues **agrégées**), encadrant (uniquement l'équipe concernée, et seulement si le consentement de partage est actif). |
| Transfert hors UE | **Aucun** en V1 : la collecte ne part pas vers un tiers. |
| Conservation | **30 jours** sur le serveur (fenêtre d'analyse), puis purge automatique. Voir `POLITIQUE_DE_CONSERVATION.md`. |
| Base | `collection_events`, `collection_runs`, `evidence` (source `COLLECTOR`). |
| Application | `app/services/collection.py`, `app/api/v1/collection.py`, `app/services/purge.py`. |

### T-02 — Profil et parcours d'onboarding

| | |
| --- | --- |
| Finalité | Constituer le profil de compétences initial : CV analysé, entretien adaptatif, objectifs professionnels. |
| Données | Données d'identité du compte (adresse e-mail, nom, matricule `employee_id`, service, fonction), contenu du CV **réduit aux termes cités** (extraction déterministe), réponses aux questions d'entretien, statut d'avancement. |
| Source | Le collaborateur lui-même. |
| Base légale | Exécution du contrat de travail et consentement (`consents.collect`). |
| Destinataires | Administrateur (technique), encadrant (avec consentement de partage), RH (agrégats). |
| Transfert hors UE | **Conditionnel** : l'agent de lecture de document et l'agent d'entretien n'envoient le texte à Groq que si `consents.ai_transfer` est actif **et** `LLM_ALLOW_REAL_DATA=true`. Voir T-06. |
| Conservation | Pendant la relation de travail ; suppression des données de compte à la fin du parcours, hors obligations légales. |
| Base | `users`, `employee_profiles`, `data_sources`. |

### T-03 — Analyse de compétences et détection d'écarts

| | |
| --- | --- |
| Finalité | Transformer les faits observés et déclarés en estimations de niveau et en écarts de compétence, avec une priorité et une justification. |
| Données | Faits d'observation (outil, durée, tâche), déclarations du collaborateur, niveaux, deficits, priorités, sources de l'inférence. |
| Base légale | Exécution du contrat de travail et consentement de collecte. |
| Destinataires | Collaborateur, encadrant (équipe), RH (agrégats), administrateur (technique). |
| Transfert hors UE | **Conditionnel** (T-06). |
| Conservation | 5 ans (preuve de compétence et de parcours professionnel). |
| Base | `skills`, `skill_estimates`, `skill_estimate_history`, `skill_gaps`, `evidence`. |
| Point de contrôle | Un niveau observé ou déclaré **n'est jamais** présenté comme évalué : seules l'évaluation et la certification portent un niveau vérifié. |

### T-04 — Formation, évaluation et certification

| | |
| --- | --- |
| Finalité | Développer les compétences, mesurer l'atteinte des objectifs, attester des acquis. |
| Données | Demandes de formation, programmes, progression, preuves d'étape, sujets d'épreuve, réponses, notes, barème, certificats, remédiations. |
| Base légale | Exécution du contrat de travail ; pour l'usage de l'IA, consentement distinct (T-06). |
| Destinataires | Collaborateur, encadrant (décision de validation), RH (agrégats), administrateur (technique). |
| Transfert hors UE | **Conditionnel** (T-06) : le formateur, l'examinateur et le certificateur sont des agents. |
| Conservation | 6 ans (formation professionnelle) ; certificats conservés 6 ans également. |
| Base | `training_requests`, `programs`, `training_progress`, `step_evidence`, `evaluations`, `evaluation_records`, `certificates`, `remediations`. |
| Point de contrôle | Le **serveur** reste l'autorité : le barème, les seuils, la correction, la décision de certification et l'attestation ne sont **jamais** produits par un modèle. Un agent propose un contenu ; il ne décide rien. |

### T-05 — Veille technologique et catalogue de compétences

| | |
| --- | --- |
| Finalité | Détecter les outils qui apparaissent dans l'activité réelle mais sont absents du catalogue, et proposer leur intégration. |
| Données | Outils observés (désignation seule), sources de veille (URL, date, titre), proposition de compétence (libellé, famille, justification), décision humaine de validation. |
| Base légale | Intérêt légitime de l'entreprise cliente (amélioration de l'outil) — **aucune donnée nominative** n'est concernée. |
| Destinataires | Administrateur et responsable des compétences. |
| Transfert hors UE | **Conditionnel** (T-06), sur lots de résultats de recherche, sans donnée de collaborateur. |
| Conservation | Historique du catalogue conservé sans limite (traçabilité de la version en vigueur). |
| Base | `catalogue_versions`, `catalogue_proposals`, `web_search_runs`, `tech_signals`. |
| Point de contrôle | **Publication automatique interdite.** Une proposition entre au catalogue par décision humaine motivée, et le catalogue est versionné. |

### T-06 — Production de contenu par un modèle d'IA chez Groq

| | |
| --- | --- |
| Finalité | Rédiger un plan de formation, un contenu d'épreuve ouvert, un dossier de certification, une explication d'écart ou une proposition de veille. |
| Données transmises | **Minimisées et pseudonymisées avant l'envoi** : identifiants de collaborateur, clés de requête et types internes sont retirés ; les faits sont remplacés par des repères neutres (`observation:<empreinte>`). Aucun nom, aucune adresse, aucun matricule, aucun contenu de CV ou de verbatim d'entretien n'est transmis sous forme identifiante. |
| Sous-traitant en cascade | **Groq** (États-Unis), hébergement Google Cloud. |
| Base légale | **Consentement distinct et révocable** (`consents.ai_transfer`), qui nomme explicitement Groq et le transfert hors UE. |
| Condition technique | `LLM_ALLOW_REAL_DATA=true` **et** `consents.ai_transfer=true` **et** consentement de collecte actif. Le retrait coupe **immédiatement** tout appel sortant : le worker refuse le travail (`CONSENTEMENT_IA_RETIRE`) avant l'appel. |
| ZDR | **Exigence bloquante.** La rétention zéro doit être activée et **prouvée** (capture datée de *Data Controls*) sur le compte Groq du client avant toute donnée RH réelle. Tant que ce n'est pas fait, `LLM_ALLOW_REAL_DATA` reste à `false` et le flux de données réelles est **exécutable mais non activé**. |
| Conservation chez Groq | **Aucune** si le ZDR est actif. **30 jours maximum** (rétention de fiabilité et d'abus) si le ZDR ne l'est pas — raison pour laquelle l'absence de ZDR est bloquante. |
| Destinataires | Équipe technique de l'entreprise cliente (pour la configuration et la supervision). |
| Base | `agent_prompts`, `agent_jobs`, `agent_runs`, `agent_artifacts`. |
| Point de contrôle | Un contenu généré est **identifié comme tel** dans l'interface, avec son modèle, sa version de prompt et sa date. Un contenu statique est explicitement étiqueté « règle serveur ». Aucun repli statique n'est présenté comme de l'IA. |

### T-07 — Journal d'audit

| | |
| --- | --- |
| Finalité | Tracer les accès, les décisions, les consentements, les purges et les refus, pour rendre le système auditables et contestable. |
| Données | Acteur (adresse e-mail du compte connecté), action, cible, détail non nominatif, matricule du collaborateur concerné le cas échéant, horodatage, adresse IP le cas échéant. |
| Base légale | Obligation légale (preuve des décisions de formation et d'évaluation) et intérêt légitime (sécurité). |
| Destinataires | Administrateur de l'installation **seulement**. Les autres rôles n'y ont pas accès. |
| Transfert hors UE | Aucun. |
| Conservation | **10 ans** (durée de conservation des documents sociaux et professionnels, code du travail art. L3171-4 : 5 ans ; 10 ans retenus par prudence pour les parcours et décisions associés). |
| Base | `audit_entries`. |

### T-08 — Sécurité de la session et limitation de débit

| | |
| --- | --- |
| Finalité | Protéger l'accès aux espaces métier et borner l'usage du service. |
| Données | Adresse IP **pseudonymisée** en HMAC-SHA256 avec une clé secrète du serveur, identifiant de compte pour le compteur, horodatage de fenêtre, compteur. |
| Base légale | Intérêt légitime (sécurité du service). |
| Destinataires | Administrateur technique (table technique). |
| Transfert hors UE | Aucun. |
| Conservation | **7 jours** (les compteurs d'une fenêtre refermée ne servent plus à rien). |
| Base | `rate_limit_counters`. |
| Point de contrôle | Aucune adresse IP en clair n'est conservée ; la table ne porte aucune donnée métier. |

---

## 3. Synthèse des transferts

| Destinataire | Pays | Données | Base | Condition |
| --- | --- | --- | --- | --- |
| Groq (Google Cloud) | États-Unis | Faits pseudonymisés, extraits minimisés | Consentement distinct | `ai_transfer` actif **et** `LLM_ALLOW_REAL_DATA=true` **et** ZDR prouvé |
| Brave Search API | États-Unis | Requête de recherche formulée à partir d'un outil observé, sans donnée de collaborateur | Intérêt légitime | Clé configurée ; budget 20/jour, 100/mois |
| Tavily (repli) | États-Unis | Idem | Intérêt légitime | Si Brave est absent ou en échec |

Aucun autre transfert sortant n'est effectué. La recherche web du fournisseur
`browser_search` de Groq (Exa) est **exclue du périmètre V1** : elle
ajouterait un tiers et un transfert supplémentaires.

---

## 4. Droits des personnes

| Droit | Comment l'exercer | Mise en œuvre |
| --- | --- | --- |
| Information | Page « Confidentialité et usage des données » | `frontend/src/app/features/legal/confidentiality.ts` |
| Accès | Espace collaborateur : profil, preuves, historique | `GET /api/v1/profil/**` |
| Rectification | Espace collaborateur | `PUT /api/v1/profil` |
| Effacement | `DELETE /api/v1/profil/collecte` | `app/services/purge.py` : efface les données brutes de collecte, **conserve** consentements, audit, niveaux vérifiés, historique de formation et évaluation, certificats et remédiations. Opération journalisée. |
| Retrait du consentement | Page « Confidentialité » | Retrait **immédiat** : plus aucun appel sortant, plus aucune collecte acceptée. |
| Opposition | Page « Confidentialité » | Retrait du partage avec l'encadrant. |

Le retrait du consentement **IA** est distinct et n'affecte pas le consentement
de collecte : c'est ce qui permet de conserver un diagnostic de compétences
produit par règles serveur sans transférer la moindre donnée à un tiers.

---

## 5. Mesures de sécurité attachées aux traitements

- **Cloisonnement structurel** : filtre global SQLAlchemy, en échec fermé. Une
  requête sans organisation courante est refusée ; les exceptions sont
  explicites (`resolution_identite`, `portee_plateforme`).
- **Mots de passe** : Argon2id, jamais stockés ni journalisés en clair.
- **Session** : jeton d'accès court (15 min), jeton de rafraîchissement opaque
  et rotatif, révocation à la déconnexion ; en production, session servie par
  cookie `httpOnly`, `SameSite=Strict`, `Secure`.
- **Double authentification** : TOTP obligatoire pour l'administrateur et les
  ressources humaines ; secret chiffré au repos (Fernet), code anti-rejeu,
  enrôlement, activation, désactivation et refus journalisés.
- **Limitation de débit** : compteurs en base, pseudonymisation de l'adresse IP,
  plafonds par IP, par authentification, par utilisateur et par jour.
- **Traçabilité IA** : modèle, version de prompt, empreinte d'entrée et de
  sortie, tokens, coût, latence et statut de chaque exécution — sans donnée
  personnelle.
- **Reprise** : le retrait du consentement ou la révocation de la clé
  Groq fait basculer le service en « génération IA temporairement indisponible » ;
  le mode déterministe continue de fonctionner, et il est **étiqueté comme
  tel**.

---

## 6. Registre des sous-traitants

| Sous-traitant | Finalité | Pays | Garantie |
| --- | --- | --- | --- |
| Groq LLC | Fourniture du modèle d'IA | États-Unis | SCC module 2, ZDR activé et prouvé (exigence bloquante) |
| Brave Search Inc. | Recherche web pour la veille | États-Unis | Accord de sous-traitance à concluded par l'entreprise cliente avant activation |
| Tavily | Repli de recherche web | États-Unis | Idem |

L'hébergeur de l'installation PostgreSQL et celui de l'interface sont choisis
par l'entreprise cliente : ils sont des sous-traitants à déclarer par elle.

---

## 7. Registre des appels d'IA (AI Act — article 12)

Chaque exécution d'agent est enregistrée dans `agent_runs` : identifiant de
l'agent, modèle, version de prompt, empreinte SHA-256 de l'entrée et de la
sortie, tokens d'entrée et de sortie, coût, latence, statut, et pourcentrage
d'inférence. Ce journal ne contient aucune donnée personnelle : il est
opposable sans exposer le contenu des échanges.

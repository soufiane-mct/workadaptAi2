# Accord de traitement des données — WorkAdapt AI

**Modèle à faire valider par un juriste avant signature.** Ce document est un
modèle technique fourni avec le produit ; il ne constitue pas un conseil
juridique et ne remplace pas l'avis d'un professionnel du droit.

- **Version :** 1.0 — 12/12/2026
- **Article 28 du RGPD** (sous-traitance) et **articles 44 à 49** (transferts)

---

## Parties

| | |
| --- | --- |
| **Responsable de traitement** (« l'Entreprise ») | `raison sociale`, `siège`, `n° SIREN`, représentée par `nom`, `qualité` |
| **Sous-traitant** (« WorkAdapt ») | WorkAdapt AI, `adresse`, `n° SIREN`, représentée par `nom`, `qualité` |
| **Installation** | instance mono-entreprise identifiée par le slug `slug`, sur le serveur `hôte` |

L'Entreprise est seule responsable des finalités. WorkAdapt traite les
données **pour le compte** de l'Entreprise, sur instruction documentée.

---

## Article 1 — Objet et périmètre

Le présent accord encadre le traitement des données à caractère personnel
réalisé par la plateforme WorkAdapt AI, conformément à l'article 28 du
RGPD. Il couvre l'ensemble des traitements listés dans
`REGISTRE_DES_TRAITEMENTS.md`, qui en fait partie intégrante.

L'Empresa ne peut pas activer le transfert vers un fournisseur d'IA sans que
le consentement distinct prévu à l'article 6 soit recueilli **par elle**, de
manière libre, éclairée, spécifique et révocable, auprès de chaque
collaborateur concerné.

---

## Article 2 — Instructions documentées

WorkAdapt ne traite les données que sur instruction documentée de l'Entreprise,
qui comprend :

1. la finalité du traitement, décrite dans `REGISTRE_DES_TRAITEMENTS.md` ;
2. les catégories de personnes concernées (collaborateurs, encadrants,
   ressources humaines, administrateurs) ;
3. les catégories de données, décrites dans le même registre ;
4. les durées de conservation, fixées par `POLITIQUE_DE_CONSERVATION.md` et
   paramétrables par l'Entreprise ;
5. les modalités techniques d'authentification et de cloisonnement.

Toute instruction supplémentaire reçue par écrit de l'Entreprise est exécutée
dans un délai raisonnable. Si une instruction contrevient au RGPD ou à une
obligation de sécurité, WorkAdapt s'en abstient et en informe l'Entreprise
sans délai.

---

## Article 3 — Confidentialité

WorkAdapt s'engage à :

- traiter les données uniquement aux fins prévues ;
- ne pas les divulguer à des tiers, hormis les sous-traitants listés à
  l'article 8 et les Transferts hors UE visés à l'article 9 ;
- faire porter à ses personnels l'obligation de confidentialité ;
- ne pas les utiliser à ses propres fins, y compris pour son propre
  apprentissage automatique ;
- ne pas transférer les données vers un pays tiers en dehors des cas prévus
  aux articles 8 et 9.

---

## Article 4 — Sécurité

Compte tenu du risque, WorkAdapt met en œuvre les mesures techniques et
organisationnelles décrites dans `WORKADAPT_AI_OPERATIONS_GUIDE.md`, dont les
principales sont :

| Domaine | Mesure |
| --- | --- |
| Cloisonnement | Filtre global SQLAlchemy en échec fermé ; 30 tables cloisonnées par `organization_id` ; exceptions explicites et limitées. |
|authentification | Argon2id ; session par cookie `httpOnly` / `SameSite=Strict` / `Secure` en production ; rotation et révocation des jetons de rafraîchissement. |
| Second facteur | TOTP obligatoire pour l'administrateur et les ressources humaines ; secret chiffré au repos (Fernet) ; anti-rejeu ; journalisation des enrôlements, activations, désactivations et refus. |
| Limitation de débit | Compteurs en base ; pseudonymisation de l'adresse IP en HMAC-SHA256 ; plafonds par IP, par authentification, par utilisateur et par jour. |
| Secret de signature | Refus de démarrer en production si le secret est celui de développement, absent ou trop court. |
| Journalisation | Aucun secret, aucun mot de passe et aucune donnée personnelle nominative dans les journaux applicatifs. |
| Sauvegarde | `pg_dump` quotidien ; **restauration testée** ; procédure documentée et rejouable. |
| Traçabilité IA | Chaque exécution d'agent est enregistrée (modèle, version de prompt, empreintes, tokens, coût, latence, statut) **sans donnée personnelle**. |

En cas de violation de données personnelles, WorkAdapt en informe l'Entreprise
sans délai excessif et au plus tard dans les 72 heures suivant sa prise de
connaissance, avec les informations prévues à l'article 33 du RGPD.

---

## Article 5 — Droits des personnes

L'Entreprise est responsable de l'exercice des droits d'accès, de
rectification, d'effacement, de limitation, d'opposition et de portabilité.
WorkAdapt lui apporte une assistance raisonnable, sous 15 jours, par les
mécanismes documentés :

| Droit | Mécanisme |
| --- | --- |
| Information | Page « Confidentialité et usage des données » de l'interface. |
| Accès | Espace collaborateur : profil, preuves, historique de parcours. |
| Rectification | Espace collaborateur. |
| Effacement | `DELETE /api/v1/profil/collecte` — efface les données brutes de collecte, conserve consentements, audit, niveaux vérifiés, historique de formation et d'évaluation, certificats et remédiations. Opération journalisée. |
| Retrait | Retrait immédiat des consentements ; plus aucun appel sortant ; jetons de poste révoqués. |
| Portabilité | Export des données du collaborateur depuis l'espace profil. |

L'interface expose par ailleurs une page **« Comment sont produits vos
résultats »** qui indique, pour chaque contenu, son origine : règle serveur,
ou modèle avec sa version et sa date.

---

## Article 6 — Consentement IA et transfert vers Groq

Le consentement au transfert vers un fournisseur d'IA est **distinct** du
consentement de collecte et du consentement de partage :

- il nomme explicitement **Groq** et le **transfert hors Union européenne** ;
- il est révocable à tout moment, depuis l'interface ;
- son retrait prend effet **immédiatement** : le worker refuse le travail
  avant tout appel sortant (`CONSENTEMENT_IA_RETIRE`) ;
- il ne conditionne pas l'accès aux espaces métier ni le maintien du
  diagnostic produit par règles serveur.

Aucune donnée réelle n'est transmise à Groq tant que les trois conditions
suivantes ne sont **pas** réunies :

1. `consents.ai_transfer` est actif pour le collaborateur concerné ;
2. `LLM_ALLOW_REAL_DATA=true` dans la configuration de l'installation ;
3. la **rétention zéro (ZDR)** est activée sur le compte Groq et **prouvée**
   (capture datée de *Data Controls*), puis re-vérifiée lors de l'onboarding.

En l'absence de la troisième condition, le flux de données réelles reste
**exécutable mais non activé** : l'interface bascule en « génération IA
temporairement indisponible », et le mode déterministe continue de
fonctionner, avec un étiquetage explicite.

L'Entreprise peut révoquer la clé API Groq à tout moment ; l'effet est
immédiat et coupe les appels sortants.

---

## Article 7 — Pseudonymisation

Avant tout envoi à un fournisseur d'IA, WorkAdapt applique une minimisation
et une pseudonymisation **obligatoires** : retrait des identifiants directs
(identifiant de collaborateur, clés de requête, types internes), remplacement
des faits par des repères neutres (`observation:<empreinte tronquée>`),
absence de verbatim de CV ou d'entretien sous forme identifiante.

La redaction est appliquée **côté serveur**, dans la couche de service des
agents. L'interface n'a aucun accès aux clés de configuration du fournisseur.

---

## Article 8 — Sous-traitants

L'Entreprise autorise WorkAdapt à recourir aux sous-traitants suivants :

| Sous-traitant | Finalité | Pays | Garantie |
| --- | --- | --- | --- |
| Groq LLC | Fourniture du modèle d'IA | États-Unis | SCC module 2 + ZDR ; liste limitative des modèles autorisés : `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`. |
| Brave Search Inc. | Recherche web (veille) | États-Unis | Accord de sous-traitance à concluded par l'Entreprise avant activation. |
| Tavily Inc. | Repli de recherche web | États-Unis | Idem. |

L'ajout d'un sous-traitant est notifié à l'Entreprise ; l'Entreprise dispose
d'un délai d'un mois pour s'opposer, à défaut de quoi le sous-traitant est
considéré comme accepté. WorkAdapt n'utilise **aucun** autre fournisseur
d'IA, et n'utilise pas le service `browser_search` de Groq.

---

## Article 9 — Transferts hors Union européenne

Les transferts vers les États-Unis reposent sur :

1. des **clauses contractuelles types** de la Commission européenne
   (décision d'exécution (UE) 2021/914, module 2 — « contrôleur vers
   sous-traitant »), avec les mesures additionnelles décrites au §7 ;
2. une **analyse d'impact du transfert** (TIA) à établir et documenter par
   l'Entreprise avant la première activation du transfert IA ;
3. l'activation effective de la **rétention zéro** chez Groq, vérifiée par
   une capture datée de l'écran *Data Controls*.

En l'absence de ZDR, la rétention de fiabilité et d'abus de Groq (jusqu'à 30
jours) s'applique : le transfert de données RH réelles est alors **interdit**
par l'article 6, et l'Entreprise ne peut pas l'activer.

---

## Article 10 — Conservation et suppression

Les durées sont documentées dans `POLITIQUE_DE_CONSERVATION.md` et appliquées
automatiquement par le service : la purge est quotidienne, journalisée, et ne
touche jamais ce qui porte une preuve de maîtrise ou une trace de décision.

À la fin du contrat, WorkAdapt supprime les données et les rend irrécupérables
dans un délai de **30 jours**, sauf si l'Entreprise demande leur conservation
en archive pendant une durée de conservation strictement déterminée, ou si une
obligation légale s'y oppose. Le rapport de suppression est remis à
l'Entreprise.

---

## Article 11 — Audit

L'Entreprise peut auditer le traitement, y compris par un tiers mandaté, sous
un préavis raisonnable, une fois par an, et en cas d'incident de sécurité
suspecté sans délai. L'audit porte sur les mesures techniques et
organisationnelles, sur le journal d'audit et sur les traces d'exécution des
agents — **jamais** sur le contenu des échanges avec le fournisseur d'IA,
qui n'est pas conservé chez WorkAdapt.

---

## Article 12 — Responsabilité

Chaque partie répond de ses propres manquements. WorkAdapt ne peut être
tenue responsable d'un manquement de l'Entreprise, notamment :

- l'absence ou la caducité du consentement au transfert IA ;
- l'activation de `LLM_ALLOW_REAL_DATA` sans ZDR prouvé ;
- l'utilisation des certificats produits par la plateforme à des fins
  réglementées ou de sanction ;
- l'absence d'information des salariés sur le dispositif.

Les certificats produits par WorkAdapt sont des **attestations internes**.
Ils n'ont aucune valeur réglementaire.

---

## Article 13 — Durée et résiliation

Le présent accord produit ses effets pendant toute la durée du contrat de
sous-traitance. Il se termine de plein droit à son échéance, ou à la
résiliation du contrat de sous-traitance, sans préjudice des obligations de
survival (confidentialité, conservation, audit, responsabilité).

---

## Annexe 1 — Mesures techniques et organisationnelles

Le détail figure dans `WORKADAPT_AI_OPERATIONS_GUIDE.md`, qui est mis à jour à
chaque version et fait partie du présent accord.

## Annexe 2 — Registre des traitements

`REGISTRE_DES_TRAITEMENTS.md`.

## Annexe 3 — Politique de conservation

`POLITIQUE_DE_CONSERVATION.md`.

---

**Signatures**

| | Responsable de traitement | Sous-traitant |
| --- | --- | --- |
| Nom | | |
| Qualité | | |
| Date | | |
| Signature | | |

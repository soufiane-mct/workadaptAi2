"""Agent « analyste » : inférence d'écart quotidienne, agrégée par organisation.

L'analyste ne décide rien. Il **rédige** l'inférence d'un écart — la phrase
qui explique, à partir des faits relevés, ce que l'écart recouvre — et il le
fait en citant ses faits et la cible que le serveur lui a donnée.

Cinq règles, non négociables :

1. **un appel par lot, pas par collaborateur** — l'analyse quotidienne est
   agrégée par organisation et par jour : une trentaine de collaborateurs
   tient en quelques appels, jamais en trente, et chaque lot est borné par
   le budget de tokens par minute du compte ;
2. **rien n'est inventé** — l'inférence cite des faits du fil permanent, et
   un fait qui n'appartient pas à l'écart fait rejeter la production
   entière ;
3. **la cible reste celle du serveur** — l'agent la cite, il ne la
   recalcule pas ;
4. **la divergence est détectée par le serveur** — l'agent peut la
   redécliner, il ne peut pas l'inventer ;
5. **un refus ne dégrade rien** — l'écart garde son inférence de règles du
   serveur, et le collaborateur voit pourquoi l'agent n'a rien produit.

Le cache est **par contenu** : à écart identique, l'inférence n'est pas
régénérée. C'est ce qui rend l'analyse quotidienne tenable en palier gratuit.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import applicateurs
from app.agents.base import (
    ResultatAgent,
    StatutAgent,
    dernier_travail,
    resultat_de,
)
from app.core.config import settings
from app.models import SkillGap
from app.models.enums import GapLifecycle, InferenceOrigin
from app.services import analysis, audit, inference, notifications, profile

#: Nom de l'agent, tel que déclaré au registre.
AGENT = "analyst"

#: Nature de l'artefact produit.
KIND = "analyse_quotidienne"

#: Nombre maximal d'écarts dans un lot.
#:
#: C'est la **contrainte de quota** : l'analyse quotidienne ne fait pas un
#: appel par collaborateur. Le lot effectif est en outre réduit, au dépôt,
#: pour que l'entrée estimée et le plafond de sortie de l'agent tiennent
#: sous le plafond de tokens par minute du compte : un lot de quinze écarts
#: très fournis ne doit pas être refusé définitivement par le fournisseur.
TAILLE_LOT = 15

#: Clé **privée** du payload qui porte la table de correspondance entre
#: l'empreinte d'un écart et son identifiant. Elle commence par « _ » : elle
#: ne part donc jamais vers le fournisseur, et elle permet au serveur de
#: retrouver l'écart visé sans exposer son identifiant au modèle.
CLE_CIBLES = "_cibles"

#: Clé **privée** qui porte le numéro du lot.
CLE_LOT = "_lot"

#: Statuts d'écart qui ne sont plus analysés : l'écart est clos, ou le
#: collaborateur a retiré son consentement de collecte.
STATUTS_IGNORES = (GapLifecycle.RESOLU, GapLifecycle.SUSPENDU)


@dataclass
class ResultatDepot:
    """Ce que le dépôt de l'analyse quotidienne a réellement produit."""

    #: Nombre d'écarts examinés par le serveur.
    ecarts_examines: int = 0
    #: Nombre d'écarts déjà pourvus d'une inférence à jour (cache).
    ecarts_en_cache: int = 0
    #: Nombre d'écarts retenus pour un lot.
    ecarts_a_analyser: int = 0
    #: Nombre de lots déposés dans la file.
    lots: int = 0
    #: Nombre de collaborateurs écartés (consentement absent, ou fait
    #: absent).
    collaborateurs_ecartes: int = 0
    #: Travaux déposés, par identifiant.
    jobs: list[str] = field(default_factory=list)
    #: Motif du blocage, quand l'analyse n'a pas pu être engagée.
    bloque: str | None = None
    #: Message lisible du blocage.
    message: str | None = None


def _gaps_a_analyser(session: Session) -> list[SkillGap]:
    """Écarts encore ouverts, tous collaborateurs confondus."""
    return list(
        session.scalars(
            select(SkillGap)
            .where(SkillGap.status.not_in(STATUTS_IGNORES))
            .order_by(SkillGap.employee_id, SkillGap.id)
        ).all()
    )


def _organisation_synthetique(session: Session) -> bool:
    """Vrai si l'organisation courante est explicitement synthétique.

    La règle est **partagée** avec les autres agents : c'est
    `app.core.tenant.organisation_synthetique` qui la porte.
    """
    from app.core.tenant import organisation_synthetique

    return organisation_synthetique(session)


def _consentements(session: Session, employee_ids: set[str]) -> set[str]:
    """Collaborateurs qui ont consenti au transfert vers le fournisseur IA.

    Le consentement de **collecte** est revérifié par le worker, mais pas
    pour un travail d'organisation : c'est ici qu'il est vérifié, une fois
    pour toutes, pour chaque collaborateur concerné.
    """
    if not employee_ids:
        return set()
    from app.models import Consent

    lignes = session.scalars(select(Consent).where(Consent.employee_id.in_(employee_ids))).all()
    return {ligne.employee_id for ligne in lignes if ligne.collect and ligne.ai_transfer}


def preparer_charge(
    *,
    lot: int,
    jour: date,
    ecarts: list[dict[str, Any]],
    cibles: dict[str, str],
    variante: int = 1,
    donnees_reelles: bool = True,
) -> dict[str, Any]:
    """Charge utile de l'agent, minimisée.

    Elle contient le catalogue des écarts à analyser : compétence, niveaux,
    faits datés et divergence détectée par le serveur. Elle ne contient ni
    matricule, ni nom, ni e-mail : le modèle n'a rien à faire de ces
    éléments.

    `donnees_reelles` vaut `True` par défaut : une charge utile est présumée
    contenir des données personnelles tant qu'elle ne déclare pas le
    contraire.
    """
    return {
        "kind": KIND,
        CLE_CIBLES: dict(cibles),
        CLE_LOT: int(lot),
        "date": jour.isoformat(),
        "ecarts": list(ecarts),
        "variante": max(1, int(variante)),
        "donnees_reelles": donnees_reelles,
    }


def _requete_tient_dans_le_budget(charge: dict[str, Any]) -> bool:
    """Vrai si l'entrée estimée et la sortie maximale tiennent sous le plafond.

    La règle est **partagée** avec le worker et le formateur : c'est
    `agent_registry.requete_tient_dans_le_budget` qui la porte. Le dépôt
    découpe le lot **avant** l'appel : un lot refusé par la vérification de
    taille échouerait définitivement, alors qu'un lot réduit passe.
    """
    from app.services import agent_registry

    return agent_registry.requete_tient_dans_le_budget(
        agent_registry.obtenir(AGENT), charge
    )


def deposer_analyse_quotidienne(
    session: Session,
    *,
    jour: date | None = None,
    donnees_reelles: bool = True,
) -> ResultatDepot:
    """Dépose les travaux de l'analyse quotidienne de l'organisation.

    L'analyse est **agrégée** : tous les écarts encore ouverts de
    l'organisation sont regroupés en lots de `TAILLE_LOT` écarts, et chaque
    lot donne lieu à **un** appel. Une journée de trente collaborateurs
    tient donc en deux appels, pas en trente.

    Trois filtres s'appliquent avant le dépôt :

    1. le **cache** — un écart dont le contenu n'a pas bougé n'est pas
       renvoyé au modèle ;
    2. les **consentements** — un collaborateur qui n'a pas consenti au
       transfert vers le fournisseur IA n'est pas inclus ;
    3. le **garde-fou de confidentialité** — tant que la rétention zéro du
       compte fournisseur n'est pas prouvée, aucune donnée réelle ne part :
       l'analyse n'est pas engagée, et les écarts gardent leur inférence de
       règles du serveur.

    Le chemin « charge utile synthétique » (`donnees_reelles=False`) est
    **restreint** : il n'est accepté que pour une organisation dont le
    slug figure dans `LLM_SYNTHETIC_ORGANIZATION_SLUGS`. C'est ce qui
    empêche une déclaration abusive de contourner l'exigence de ZDR : la
    liste est explicite, elle est en configuration, et elle se relit.
    """
    from app.worker import deposer

    jour = jour or datetime.now(UTC).date()
    resultat = ResultatDepot()

    if not donnees_reelles and not _organisation_synthetique(session):
        resultat.bloque = "ORGANISATION_NON_SYNTHETIQUE"
        resultat.message = (
            "L'analyse quotidienne ne peut pas être déclarée synthétique : "
            "l'organisation courante ne figure pas dans la liste "
            "LLM_SYNTHETIC_ORGANIZATION_SLUGS. Sans cette déclaration "
            "explicite, le transfert de données vers le fournisseur IA "
            "n'est pas autorisé."
        )
        return resultat

    gaps = _gaps_a_analyser(session)
    resultat.ecarts_examines = len(gaps)
    if not gaps:
        resultat.message = "Aucun écart ouvert : l'analyse quotidienne n'a rien à traiter."
        return resultat

    collaborateurs = {gap.employee_id for gap in gaps}
    autorises = _consentements(session, collaborateurs) if donnees_reelles else collaborateurs
    resultat.collaborateurs_ecartes = len(collaborateurs - autorises)

    if donnees_reelles and not settings.llm_allow_real_data:
        resultat.bloque = "DONNEES_REELLES_BLOQUEES"
        resultat.message = (
            "Le transfert de données réelles vers le fournisseur IA est bloqué : "
            "la rétention zéro (ZDR) du compte n'est pas prouvée. L'analyse "
            "quotidienne n'est pas engagée ; les écarts conservent l'inférence "
            "des règles du serveur, qui le dit explicitement."
        )
        return resultat

    catalogue: list[dict[str, Any]] = []
    cibles: dict[str, str] = {}
    for gap in gaps:
        if gap.employee_id not in autorises:
            continue
        skill, faits, divergence, empreinte = inference.cible_ecart(session, gap)
        if not faits:
            # Aucun fait traçable : l'inférence n'a rien sur quoi s'appuyer.
            # L'écart garde donc son inférence de règles du serveur.
            continue
        if inference.en_cache(gap, empreinte):
            resultat.ecarts_en_cache += 1
            continue
        #: Les exigences du **marché** connues pour cette compétence sont
        #: jointes au catalogue : l'agent peut alors comparer l'écart à ce
        #: que le monde attend aujourd'hui, et le serveur vérifie chaque
        #: exigence citée.
        catalogue.append(
            inference.catalogue_ecart(
                skill,
                gap,
                faits,
                divergence,
                empreinte,
                inference.exigences_de_marche(session, skill.code),
            )
        )
        cibles[empreinte] = str(gap.id)

    resultat.ecarts_a_analyser = len(catalogue)
    if not catalogue:
        resultat.message = (
            "Toutes les inférences à jour sont déjà présentes : aucun appel n'est nécessaire."
        )
        return resultat

    lots: list[list[dict[str, Any]]] = []
    courant: list[dict[str, Any]] = []
    for entree in catalogue:
        if len(courant) >= TAILLE_LOT:
            lots.append(courant)
            courant = []
        essai = [*courant, entree]
        charge_essai = preparer_charge(
            lot=len(lots) + 1,
            jour=jour,
            ecarts=essai,
            cibles={element["id"]: cibles[element["id"]] for element in essai},
            variante=len(lots) + 1,
            donnees_reelles=donnees_reelles,
        )
        if courant and not _requete_tient_dans_le_budget(charge_essai):
            lots.append(courant)
            courant = [entree]
        else:
            courant = essai
    if courant:
        lots.append(courant)

    for numero, tranche in enumerate(lots, start=1):
        tranche_cibles = {entree["id"]: cibles[entree["id"]] for entree in tranche}
        charge = preparer_charge(
            lot=numero,
            jour=jour,
            ecarts=tranche,
            cibles=tranche_cibles,
            variante=numero,
            donnees_reelles=donnees_reelles,
        )
        job = deposer(
            session,
            agent=AGENT,
            payload=charge,
            employee_id=None,
        )
        resultat.lots += 1
        resultat.jobs.append(str(job.id))

    resultat.message = (
        f"{resultat.ecarts_a_analyser} écart(s) à analyser, répartis en "
        f"{resultat.lots} lot(s) : {resultat.ecarts_en_cache} écart(s) étaient "
        "déjà à jour."
    )
    return resultat


def applicateur(
    session: Session,
    job: Any,
    contenu: dict[str, Any],
    run_id: uuid.UUID,
) -> None:
    """Applique les inférences produites aux écarts visés.

    C'est le pont entre l'artefact d'agent et le domaine Compétences. Il ne
    décide de rien : chaque inférence est confrontée au catalogue du
    serveur, et **rien** d'autre n'est touché — ni le niveau, ni la cible,
    ni la priorité, ni le statut.

    La production est **complète ou refusée** : un écart sans inférence, ou
    un écart inféré deux fois, fait échouer le lot entier. Les écarts
    gardent alors leur inférence de règles du serveur.
    """
    cibles = dict((job.payload or {}).get(CLE_CIBLES) or {})
    catalogue = {
        str(entree.get("id")): entree
        for entree in ((job.payload or {}).get("ecarts") or [])
        if isinstance(entree, dict)
    }
    modele = inference.modele_de(session, run_id)
    reelles = bool((job.payload or {}).get("donnees_reelles", True))

    productions = [item for item in (contenu.get("inferences") or []) if isinstance(item, dict)]
    vus = [str(item.get("ecart") or "") for item in productions]
    if len(set(vus)) != len(vus):
        raise applicateurs.ApplicationRefusee(
            "Un écart est inféré deux fois dans la même production.",
            code="INFERENCE_DOUBLONNE",
        )
    manquants = [identifiant for identifiant in catalogue if identifiant not in vus]
    if manquants:
        raise applicateurs.ApplicationRefusee(
            "La production ne couvre pas tous les écarts du lot.",
            code="INFERENCE_MANQUANTE",
        )

    traites: set[str] = set()
    a_appliquer: list[tuple[SkillGap, dict[str, Any], dict[str, Any], str | None]] = []
    for production in productions:
        identifiant = str(production.get("ecart") or "")
        cible = catalogue.get(identifiant)
        gap_id = cibles.get(identifiant)
        if cible is None or gap_id is None:
            continue
        try:
            gap = session.get(SkillGap, uuid.UUID(gap_id))
        except ValueError:
            continue
        if gap is None:
            continue

        # Le contenu de l'écart a pu changer entre le dépôt et le traitement :
        # l'inférence ne s'y applique plus, et l'écart garde la précédente.
        _, _, divergence, empreinte = inference.cible_ecart(session, gap)
        if empreinte != identifiant:
            continue

        # Le consentement est revérifié au moment de l'application : un
        # collaborateur qui l'a retiré entre le dépôt et le traitement ne
        # reçoit pas d'inférence produite par un agent. Le contrôle ne
        # s'applique qu'aux charges **réelles** : une charge synthétique
        # ne porte aucune donnée personnelle.
        if reelles and not profile.transfert_ia_autorise(session, gap.employee_id):
            continue

        try:
            valide = inference.valider_inference(production, cible)
        except inference.InferenceRefusee as erreur:
            raise applicateurs.ApplicationRefusee(
                str(erreur),
                code=erreur.code,
            ) from erreur

        a_appliquer.append((gap, valide, cible, divergence))

    # Deux écarts différents ne doivent jamais porter la même inférence : le
    # contrôle porte sur le lot, et sur les inférences déjà en base.
    autres = [
        autre.inference
        for autre in session.scalars(
            select(SkillGap).where(SkillGap.inference_origin == InferenceOrigin.AGENT)
        ).all()
        if str(autre.id) not in set(cibles.values())
    ]
    try:
        inference.verifier_unicite([valide["texte"] for _, valide, _, _ in a_appliquer] + autres)
    except inference.InferenceRefusee as erreur:
        raise applicateurs.ApplicationRefusee(
            str(erreur),
            code=erreur.code,
        ) from erreur

    for gap, valide, cible, divergence in a_appliquer:
        inference.appliquer(
            session,
            gap,
            inference=valide,
            cible=cible,
            divergence=divergence,
            run_id=run_id,
            model=modele,
        )
        # L'analyse **cite la version du catalogue** qu'elle a utilisée :
        # le catalogue est versionné, et une analyse doit pouvoir être
        # relue dans le contexte de sa version.
        from app.services import catalogue as service_catalogue

        gap.catalogue_version = service_catalogue.version()
        traites.add(gap.employee_id)

    for employee_id in sorted(traites):
        notifications.notifier(
            session,
            employee_id=employee_id,
            type=_type_notification(),
            title="Analyse de vos écarts mise à jour",
            message=(
                "L'inférence de vos écarts a été rédigée à partir des faits "
                "relevés et validée par le serveur. Elle est affichée à côté "
                "des faits, avec sa date et le modèle qui l'a produite. "
                "Aucun niveau n'a été modifié."
            ),
            audience=["EMPLOYEE"],
            link="/app/ecarts",
        )


def _type_notification():
    """Type de notification utilisé pour l'analyse quotidienne."""
    from app.models.enums import AppNotificationType

    return AppNotificationType.GAP_DETECTED


def incident(session: Session, job: Any, code: str) -> None:
    """Répond à l'absence de production : la règle du serveur reste affichée.

    L'agent n'a rien produit — appel refusé, sortie non conforme, quota
    atteint, accord retiré. Les écarts visés gardent alors leur inférence de
    **règles du serveur**, dont le texte le dit explicitement, et le
    collaborateur n'est pas trompé : rien n'est présenté comme produit par un
    agent qui n'a rien produit.

    Un journal d'audit est écrit : l'administrateur voit que l'analyse
    quotidienne n'a pas abouti, et pourquoi.
    """
    cibles = dict((job.payload or {}).get(CLE_CIBLES) or {})
    if not cibles:
        return
    for gap_id in sorted(cibles.values()):
        try:
            gap = session.get(SkillGap, uuid.UUID(gap_id))
        except ValueError:
            continue
        if gap is None:
            continue
        # L'écart revient **explicitement** aux règles du serveur : le
        # badge « règle serveur » doit refléter l'absence de production, et
        # le texte affiché doit l'annoncer aussi.
        gap.inference_origin = InferenceOrigin.DETERMINISTE
        gap.inference_model = None
        gap.inference_run_id = None
        gap.inference_at = None
        gap.inference_hash = None
        gap.inference_sources = []
        gap.inference_divergence = None
        # Le texte de l'agent est **remplacé** par celui des règles du
        # serveur : le garder, même étiqueté, laisserait croire que
        # l'agent a produit quelque chose alors qu'il n'a rien produit.
        gap.inference = analysis.repli_inference(gap, session=session)

    audit.journaliser(
        session,
        actor="Agent analyste (analyse quotidienne)",
        action="Analyse quotidienne des écarts",
        target=str(job.id),
        detail=(
            f"Aucune inférence produite (motif : {code}). Les écarts visés "
            "conservent l'inférence des règles du serveur."
        ),
    )


#: L'applicateur et le gestionnaire d'incident sont enregistrés ici, dans le
#: module de l'agent : le worker ne connaît que le contrat, et le registre
#: reste la source de vérité.
applicateurs.enregistrer(AGENT, applicateur)
applicateurs.enregistrer_incident(AGENT, incident)

#: Le producteur d'inférence est branché sur le service d'analyse : la fiche
#: d'écart consomme l'inférence **stockée** quand elle vient d'un agent, et
#: le repli des règles du serveur dans les autres cas.
analysis.enregistrer_producteur_inference(inference.produire)


def statut(session: Session, employee_id: str | None = None) -> ResultatAgent:
    """État de l'agent analyste, pour l'organisation ou un collaborateur."""
    travail = dernier_travail(
        session,
        agent=AGENT,
        employee_id=employee_id,
        kind=KIND,
    )
    return resultat_de(session, travail)


def etat(session: Session) -> dict[str, Any]:
    """État complet de l'agent analyste, pour l'interface."""
    resultat = statut(session)
    return {
        "statut": resultat.statut.value,
        "message": statut_lisible(resultat),
        "code_erreur": resultat.code_erreur,
        "job_id": resultat.job_id,
        "termine_le": resultat.termine_le,
    }


def statut_lisible(resultat: ResultatAgent) -> str:
    """Statut de l'agent, en clair, pour l'interface."""
    if resultat.statut == StatutAgent.NON_DEMANDE:
        return "Aucune analyse quotidienne n'a été demandée."
    if resultat.statut == StatutAgent.EN_ATTENTE:
        return "Analyse quotidienne en attente du worker."
    if resultat.statut == StatutAgent.EN_COURS:
        return "Analyse quotidienne en cours."
    if resultat.statut == StatutAgent.PRET:
        return "Inférences d'écart rédigées et validées par le serveur."
    return (
        "Analyse quotidienne indisponible : les inférences affichées restent "
        "celles des règles du serveur."
    )

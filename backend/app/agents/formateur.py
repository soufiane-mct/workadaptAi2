"""Agent « formateur » : le **contenu** pédagogique d'un parcours.

L'agent « formateur » du plan (`trainer`) compose un curriculum : il
choisit des unités déjà rédigées par le serveur, et il dit pourquoi elles
sont là. L'agent « formateur » du contenu (`formateur`) écrit ce que le
collaborateur va **lire et faire** dans chaque unité.

Les deux sont distincts, et complémentaires :

- le plan décide **quelles** unités, dans **quel** ordre ;
- le contenu décide **ce qui est dit** dans chaque unité.

Cinq règles y sont inscrites :

1. **les sept formats, un seul schéma** — le format est une donnée du
   serveur, pas une variante de contrat : un même schéma couvre les sept
   formats, et le serveur applique les champs au format demandé ;
2. **rien n'est inventé** — l'agent ne produit qu'une entrée par unité
   **reçue**, et l'identifiant est repris tel quel ; une unité inconnue
   fait rejeter la production entière ;
3. **le serveur garde la main** — durée, seuil de maîtrise, critères de
   validation, volume, date de validité : l'agent n'y touche pas, et le
   contenu qu'il produit est **ajouté** au parcours, pas substitué à ses
   décisions ;
4. **une raison par unité** — c'est elle qui dit au collaborateur pourquoi
   cette unité est là ;
5. **un refus ne dégrade rien** — le parcours déterministe reste en place,
   et l'échec est journalisé.

Une sixième règle vient du **plafond du compte** : le fournisseur compte
les tokens d'entrée et de sortie dans un plafond de tokens par minute, et
un parcours compte six à douze unités. Le serveur découpe donc le parcours
en **lots** : un lot d'unités, un appel. Le parcours n'est remplacé que
lorsque **tous** les lots sont là — jamais avec un contenu partiel.

La charge utile ne contient **ni matricule, ni nom, ni e-mail** : elle
porte le sujet, les niveaux, le catalogue d'unités et les exigences de
marché. Le niveau du collaborateur y est présent — c'est nécessaire pour
personnaliser — mais il ne l'est qu'avec son accord au transfert IA.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Integer, cast, select
from sqlalchemy.orm import Session

from app.agents import applicateurs
from app.agents.base import ResultatAgent, StatutAgent
from app.models import AgentArtifact, AgentJob
from app.models.enums import AgentJobStatus
from app.services import agent_registry, curriculum, market, training_content

#: Nom technique de l'agent, tel qu'il apparaît dans la file de travaux.
AGENT = "formateur"

#: Nature du travail, pour le retrouver dans la file.
KIND = "contenu-ia"

#: Nombre d'unités par lot de travail.
#:
#: Un lot donne lieu à **un** appel de modèle : le nombre d'appels reste
#: donc borné, et chaque appel tient dans le plafond de tokens par minute
#: du compte. La taille est calée pour que l'entrée (prompt, catalogue du
#: lot, schéma de sortie) et la sortie demandée tiennent ensemble sous
#: ce plafond.
TAILLE_LOT = 4

#: Intervalle minimal entre deux lots, en secondes.
#:
#: Le plafond du compte est **par minute** : deux lots traités dans la
#: même minute le font tomber. Le serveur espace donc les lots, au lieu de
#: laisser le fournisseur refuser l'appel.
INTERVALLE_LOT_S = 60


#: Clé **privée** du payload qui porte l'identifiant de la demande.
#: Elle commence par « _ » : elle ne part donc jamais vers le fournisseur,
#: et elle sert à retrouver le travail correspondant à une demande.
CLE_DEMANDE = "_demande"

#: Clé **privée** du payload qui porte le numéro du lot.
#: Elle permet de réunir les lots d'une même rédaction, et de les ordonner.
CLE_LOT = "_lot"

#: Clé **privée** du payload qui porte le numéro de la **variante**.
#: Une variante est une rédaction : elle se décompose en plusieurs lots,
#: et c'est cette clé qui les réunit. Deux variantes ne se mélangent
#: jamais.
CLE_VARIANTE = "_variante"


def _unites_vers_payload(programme: dict[str, Any]) -> list[dict[str, Any]]:
    """Catalogue des unités du parcours, transmises au modèle.

    L'agent reçoit l'**identifiant** de chaque unité : c'est la seule
    façon de la désigner, et c'est ce que le serveur vérifiera ensuite.
    """
    catalogue: list[dict[str, Any]] = []
    for unite in training_content.program_units(programme):
        brute = next(
            (
                item
                for item in programme.get(curriculum.collection_unites(programme), [])
                if isinstance(item, dict) and item.get("id") == unite["id"]
            ),
            {},
        )
        titre = brute.get(curriculum.CHAMP_TITRE.get(str(programme.get("format") or ""), "title"))
        objectif = brute.get(
            curriculum.CHAMP_OBJECTIF.get(str(programme.get("format") or ""), "")
        )
        catalogue.append(
            {
                "id": str(unite["id"]),
                "titre": str(titre or unite.get("title") or ""),
                "objectif": str(objectif or unite.get("title") or ""),
                "minutes": int(unite.get("minutes") or 0),
                "notions": list(training_content.unit_notions(programme, unite["id"])),
            }
        )
    return catalogue


def preparer_charge(
    *,
    demande: Any,
    programme: dict[str, Any],
    exigences: list[dict[str, Any]] | None = None,
    unites: list[dict[str, Any]] | None = None,
    lot: int = 1,
    lots: int = 1,
    variante: int = 1,
    donnees_reelles: bool = True,
) -> dict[str, Any]:
    """Charge utile de l'agent « formateur », minimisée.

    Elle contient ce que le serveur sait déjà de la demande, et le
    catalogue d'unités que l'agent doit personnaliser. Elle ne contient ni
    identifiant du collaborateur, ni barème, ni seuil : le modèle n'a rien
    à faire de ces éléments.

    `unites` est le **catalogue du lot** : c'est la seule liste d'unités que
    l'agent voit, et c'est aussi la seule qu'il peut désigner. Le serveur
    refuse toute unité qui ne figure pas dans ce catalogue.

    `donnees_reelles` vaut `True` par défaut : une charge utile est présumée
    contenir des données personnelles tant qu'elle ne déclare pas le
    contraire.
    """
    catalogue = (
        list(unites) if unites is not None else _unites_vers_payload(programme)
    )
    return {
        "kind": KIND,
        CLE_DEMANDE: str(demande.id),
        CLE_LOT: max(1, int(lot)),
        CLE_VARIANTE: max(1, int(variante)),
        "format": str(getattr(demande.format, "value", demande.format)),
        "competence": programme.get("skillLabel", ""),
        "competence_code": programme.get("skillCode", ""),
        "subject": programme.get("subject", ""),
        "niveau_actuel": programme.get("levelFrom", 0),
        "niveau_cible": programme.get("levelTo", 0),
        "ecart": max(0, int(programme.get("levelTo") or 0) - int(programme.get("levelFrom") or 0)),
        "unites": catalogue,
        "lot": max(1, int(lot)),
        "lots": max(1, int(lots)),
        "exigences_marche": list(exigences or []),
        "variante": max(1, int(variante)),
        "donnees_reelles": donnees_reelles,
    }


@dataclass
class ResultatDepot:
    """Ce que le dépôt d'une rédaction de contenu a produit."""

    #: Nombre de lots déposés.
    lots: int = 0
    #: Nombre d'unités couvertes par les lots.
    unites: int = 0
    #: Numéro de la variante déposée.
    variante: int = 1
    #: Identifiants des travaux déposés, dans l'ordre des lots.
    jobs: list[str] = field(default_factory=list)


def deposer_contenu(
    session: Session,
    *,
    demande: Any,
    programme: dict[str, Any],
    donnees_reelles: bool = True,
) -> ResultatDepot:
    """Dépose le travail de rédaction du contenu dans la file.

    Le travail est idempotent : rédiger deux fois la **même** variante ne
    déclenche pas deux appels. Le numéro de variante est compté par le
    serveur : une nouvelle demande produit une variante nouvelle, donc des
    travaux nouveaux.

    Le parcours est découpé en **lots** : un lot d'unités, un appel. Les
    lots sont espacés dans le temps, parce que le plafond du compte est
    par minute. Le parcours n'est remplacé que lorsque tous les lots sont
    là : tant qu'il en manque un, le parcours déterministe reste en place.
    """
    from app.worker import deposer

    exigences = [
        {
            "id": exigence["id"],
            "exigence": exigence["exigence"],
            "importance": exigence["importance"],
            "source_url": exigence["source_url"],
            "source_date": exigence.get("source_date"),
        }
        for exigence in market.exigences_pour_ecart(
            session, str(programme.get("skillCode") or "")
        )
    ]

    catalogue = _unites_vers_payload(programme)
    if not catalogue:
        return ResultatDepot(lots=0, unites=0)

    variante = _variante_suivante(session, demande)
    maintenant = datetime.now(UTC)
    agent = agent_registry.obtenir(AGENT)

    # Découpage **sous le budget** : le plafond du compte est par minute, et
    # une unité très fournie — ou des exigences de marché longues — peut faire
    # dépasser le budget avant même d'atteindre `TAILLE_LOT`. Le lot est donc
    # réduit avant l'appel : un lot refusé par la vérification de taille
    # échouerait définitivement, alors qu'un lot réduit passe.
    lots: list[list[dict[str, Any]]] = []
    courant: list[dict[str, Any]] = []
    for unite in catalogue:
        if len(courant) >= TAILLE_LOT:
            lots.append(courant)
            courant = []
        essai = [*courant, unite]
        charge_essai = preparer_charge(
            demande=demande,
            programme=programme,
            exigences=exigences,
            unites=essai,
            lot=len(lots) + 1,
            lots=1,
            variante=variante,
            donnees_reelles=donnees_reelles,
        )
        if courant and not agent_registry.requete_tient_dans_le_budget(agent, charge_essai):
            lots.append(courant)
            courant = [unite]
        else:
            courant = essai
    if courant:
        lots.append(courant)

    resultat = ResultatDepot(lots=len(lots), unites=len(catalogue), variante=variante)
    for numero, unites in enumerate(lots, start=1):
        charge = preparer_charge(
            demande=demande,
            programme=programme,
            exigences=exigences,
            unites=unites,
            lot=numero,
            lots=len(lots),
            variante=variante,
            donnees_reelles=donnees_reelles,
        )
        travail = deposer(
            session,
            agent=AGENT,
            payload=charge,
            employee_id=str(demande.employee_id),
            # Les lots sont espacés : le plafond du compte est par minute.
            disponible_a=maintenant + timedelta(seconds=(numero - 1) * INTERVALLE_LOT_S),
        )
        resultat.jobs.append(str(travail.id))
    return resultat


def _variante_suivante(session: Session, demande: Any) -> int:
    """Numéro de la variante demandée, compté par le serveur.

    Le client ne choisit pas ce numéro : il demande une rédaction, et le
    serveur détermine s'il s'agit d'une nouvelle variante ou d'un rejeu de
    la précédente.

    Ce sont les **variantes** qui sont comptées, et non les travaux : une
    variante se décompose en plusieurs lots, et c'est la variante qui
    identifie une rédaction.
    """
    variantes = session.scalars(
        select(AgentJob.payload[CLE_VARIANTE].as_string())
        .where(
            AgentJob.agent_name == AGENT,
            AgentJob.payload[CLE_DEMANDE].as_string() == str(demande.id),
        )
        .distinct()
    ).all()
    connus = [int(valeur) for valeur in variantes if valeur and str(valeur).isdigit()]
    return max(connus, default=0) + 1


def _travaux_de_la_variante(
    session: Session, request_id: str, variante: int
) -> list[AgentJob]:
    """Travaux d'une même variante, dans l'ordre des lots."""
    return list(
        session.scalars(
            select(AgentJob)
            .where(
                AgentJob.agent_name == AGENT,
                AgentJob.payload[CLE_DEMANDE].as_string() == request_id,
                AgentJob.payload[CLE_VARIANTE].as_string() == str(variante),
            )
            .order_by(
                cast(AgentJob.payload[CLE_LOT].as_string(), Integer),
                AgentJob.created_at,
            )
        ).all()
    )


def _contenu_reunis(
    session: Session, request_id: str, variante: int, run_id: uuid.UUID
) -> list[dict[str, Any]]:
    """Contenu des **tous** les lots déjà produits d'une variante.

    Les artefacts sont lus, pas recomposés : chacun porte une production
    qui a déjà passé le schéma strict et le contrôle d'ancrage. Le contenu
    réuni est donc, par construction, conforme.
    """
    run_ids = [
        travail.run_id
        for travail in _travaux_de_la_variante(session, request_id, variante)
        if travail.run_id is not None
    ]
    run_ids.append(run_id)
    unites: list[dict[str, Any]] = []
    for artefact in session.scalars(
        select(AgentArtifact).where(AgentArtifact.run_id.in_(run_ids))
    ).all():
        for unite in artefact.content.get("unites") or []:
            if isinstance(unite, dict):
                unites.append(dict(unite))
    return unites


def applicateur(
    session: Session,
    job: Any,
    contenu: dict[str, Any],
    run_id: uuid.UUID,
) -> None:
    """Applique le contenu produit au parcours de la demande visée.

    C'est le pont entre l'artefact d'agent et le domaine Formation. Il ne
    décide de rien : il transmet le contenu au service de domaine, qui en
    vérifie les invariants et remplace le parcours si — et seulement si —
    le contenu est valide.

    Un contenu refusé laisse le parcours déterministe **exactement** tel
    quel.

    Le parcours est écrit **par lots** : un lot qui arrive ne remplace
    rien. Le parcours n'est remplacé que lorsque **tous** les lots de la
    variante sont réunis — jamais avec un contenu partiel.
    """
    from app.services import training

    payload = job.payload or {}
    request_id = str(payload.get(CLE_DEMANDE) or "")
    if not request_id:
        raise applicateurs.ApplicationRefusee(
            "Le travail ne porte pas de demande de formation.",
            code="DEMANDE_ABSENTE",
        )
    variante = int(payload.get(CLE_VARIANTE) or 1)

    try:
        program = training.programme(session, uuid.UUID(request_id))
    except training.UnknownRequest as erreur:
        raise applicateurs.ApplicationRefusee(
            "La demande de formation visée est introuvable.",
            code="DEMANDE_ABSENTE",
        ) from erreur

    attendus = {
        unite["id"] for unite in training_content.program_units(dict(program.content))
    }
    reuni = _contenu_reunis(session, request_id, variante, run_id)
    couverts = {str(unite.get("unite") or "") for unite in reuni}

    if not attendus or not attendus.issubset(couverts):
        # Le parcours n'est pas encore complet : il reste des lots. Le
        # parcours déterministe reste donc en place — c'est le filet.
        return

    try:
        training.appliquer_contenu(
            session,
            request_id=uuid.UUID(request_id),
            contenu={"unites": reuni},
            run_id=run_id,
        )
    except training.UnknownRequest as erreur:
        raise applicateurs.ApplicationRefusee(
            "La demande de formation visée est introuvable.",
            code="DEMANDE_ABSENTE",
        ) from erreur
    except curriculum.CurriculumInvalide as erreur:
        raise applicateurs.ApplicationRefusee(
            str(erreur),
            code=erreur.code,
        ) from erreur


def incident(session: Session, job: Any, code: str) -> None:
    """Répond à l'absence de production : le parcours reste inchangé.

    Le collaborateur voit alors le parcours déterministe, et le superviseur
    voit pourquoi l'agent n'a rien produit.
    """
    from app.services import audit

    audit.journaliser(
        session,
        actor="Agent formateur (contenu)",
        action="Rédaction du contenu pédagogique",
        target=str(job.id),
        detail=(
            f"Aucun contenu produit (motif : {code}). "
            "Le parcours déterministe reste appliqué."
        ),
    )


#: L'applicateur et le gestionnaire d'incident sont enregistrés ici : le
#: worker ne connaît que le contrat, et le registre reste la source de
#: vérité.
applicateurs.enregistrer(AGENT, applicateur)
applicateurs.enregistrer_incident(AGENT, incident)


def _variante_recente(session: Session, request_id: uuid.UUID | str) -> int | None:
    """Numéro de la dernière variante demandée pour une demande."""
    variantes = session.scalars(
        select(AgentJob.payload[CLE_VARIANTE].as_string())
        .where(
            AgentJob.agent_name == AGENT,
            AgentJob.payload[CLE_DEMANDE].as_string() == str(request_id),
        )
        .distinct()
    ).all()
    connus = [int(valeur) for valeur in variantes if valeur and str(valeur).isdigit()]
    return max(connus) if connus else None


def statut(session: Session, request_id: uuid.UUID | str) -> ResultatAgent:
    """État de l'agent « formateur » (contenu) pour une demande.

    La rédaction se fait **par lots** : l'état est donc celui de la
    variante entière. Un lot en attente rend l'ensemble « en attente » ;
    un lot en échec rend l'ensemble « indisponible » ; l'ensemble n'est
    « prêt » que lorsque tous les lots sont produits et que le parcours a
    été remplacé.
    """
    variante = _variante_recente(session, request_id)
    if variante is None:
        return ResultatAgent(statut=StatutAgent.NON_DEMANDE)

    travaux = _travaux_de_la_variante(session, str(request_id), variante)
    if not travaux:
        return ResultatAgent(statut=StatutAgent.NON_DEMANDE)

    en_attente = [t for t in travaux if t.status == AgentJobStatus.PENDING]
    en_cours = [t for t in travaux if t.status == AgentJobStatus.RUNNING]
    en_echec = [t for t in travaux if t.status in (AgentJobStatus.FAILED, AgentJobStatus.CANCELLED)]
    termines = [t for t in travaux if t.status == AgentJobStatus.SUCCEEDED]

    code_erreur = next((t.error_code for t in en_echec if t.error_code), None)
    termine_le = next(
        (t.updated_at.isoformat() for t in travaux if t.status == AgentJobStatus.SUCCEEDED),
        None,
    )

    if en_echec:
        return ResultatAgent(
            statut=StatutAgent.INDISPONIBLE,
            code_erreur=code_erreur,
            termine_le=termine_le,
            job_id=str(travaux[-1].id),
        )
    if en_cours:
        return ResultatAgent(
            statut=StatutAgent.EN_COURS,
            job_id=str(travaux[-1].id),
        )
    if en_attente:
        return ResultatAgent(
            statut=StatutAgent.EN_ATTENTE,
            job_id=str(travaux[-1].id),
        )

    contenu = None
    if len(termines) == len(travaux):
        reuni = _contenu_reunis(session, str(request_id), variante, travaux[-1].run_id)
        if reuni:
            contenu = {"unites": reuni}
    return ResultatAgent(
        statut=StatutAgent.PRET if contenu is not None else StatutAgent.INDISPONIBLE,
        contenu=contenu,
        code_erreur=code_erreur,
        termine_le=termine_le,
        job_id=str(travaux[-1].id),
    )


def contenu_propose(session: Session, request_id: uuid.UUID | str) -> dict[str, Any] | None:
    """Contenu proposé par l'agent, s'il en a produit un.

    Le contenu n'est renvoyé que s'il a été **validé par le serveur** : il
    est lu dans les artefacts, donc des sorties qui ont passé le schéma
    strict et le contrôle d'ancrage.
    """
    resultat = statut(session, request_id)
    if resultat.contenu is None:
        return None
    return dict(resultat.contenu)


def etat(session: Session, request_id: uuid.UUID | str) -> dict[str, Any]:
    """État complet de l'agent « formateur » (contenu), pour l'interface."""
    resultat = statut(session, request_id)
    return {
        "statut": resultat.statut.value,
        "message": statut_lisible(resultat),
        "code_erreur": resultat.code_erreur,
        "job_id": resultat.job_id,
        "termine_le": resultat.termine_le,
        "contenu": contenu_propose(session, request_id),
    }


def statut_lisible(resultat: ResultatAgent) -> str:
    """Statut de l'agent, en clair, pour l'interface."""
    if resultat.statut == StatutAgent.NON_DEMANDE:
        return "Aucun contenu pédagogique n'a été demandé à l'agent."
    if resultat.statut == StatutAgent.EN_ATTENTE:
        return "Contenu pédagogique en préparation par l'agent."
    if resultat.statut == StatutAgent.EN_COURS:
        return "Contenu pédagogique en cours de rédaction."
    if resultat.statut == StatutAgent.PRET:
        return "Contenu pédagogique rédigé et validé par le serveur."
    return "Contenu pédagogique indisponible : le parcours déterministe reste appliqué."

"""Agent « veille » : propositions d'outils à revoir, à partir de l'observation.

La veille ne **publie** rien. Elle produit des propositions, et un humain
décide. Cinq règles y sont inscrites :

1. **deux temps, jamais un seul** — la recherche web est exécutée
   d'abord, **sans** modèle ; le modèle ne voit qu'un lot de résultats déjà
   collectés, et ne fait **qu'un** appel pour ce lot ;
2. **les candidats sont observés** — un outil proposé est un outil que le
   collecteur a **réellement observé** sur un poste et qui ne figure pas
   encore au catalogue ;
3. **les sources sont citées** — chaque proposition cite au moins une
   source reçue, dont la date est celle du serveur ;
4. **la publication est humaine** — l'agent dépose une proposition en
   attente ; il ne touche jamais au catalogue ;
5. **un refus ne dégrade rien** — une veille qui échoue ne laisse aucune
   trace d'agent : le catalogue reste ce qu'il était, et l'échec est
   journalisé.

Le flux de données réelles reste bloqué tant que la rétention zéro du
fournisseur n'est pas prouvée : c'est le même verrou que pour les autres
agents, et il s'applique ici aussi.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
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
from app.models import CatalogueProposal, CollectionEvent
from app.models.enums import CollectionSource, ProposalOrigin, ProposalStatus
from app.services import audit, catalogue, catalogue_proposals, websearch

#: Nom de l'agent, tel que déclaré au registre.
AGENT = "watch"

#: Nature de l'artefact produit.
KIND = "veille"

#: Préfixe des références d'observation : elles sont **pseudonymes** et ne
#: portent ni matricule, ni identifiant d'événement en clair.
PREFIXE_OBSERVATION = "observation:"


@dataclass
class ResultatDepot:
    """Ce que le dépôt de veille a réellement produit."""

    #: Nombre de candidats observés et retenus.
    candidats: int = 0
    #: Nombre de sources transmises au modèle.
    sources: int = 0
    #: Nombre de requêtes web réellement émises.
    requetes_web: int = 0
    #: Nombre de travaux déposés dans la file.
    lots: int = 0
    #: Travaux déposés, par identifiant.
    jobs: list[str] = field(default_factory=list)
    #: Motif du blocage, quand la veille n'a pas pu être engagée.
    bloque: str | None = None
    #: Message lisible du blocage.
    message: str | None = None


@dataclass(frozen=True)
class Candidat:
    """Un outil observé sur un poste, absent du catalogue."""

    #: Nom normalisé de l'outil.
    outil: str
    #: Libellé lisible.
    libelle: str
    #: Nombre d'observations relevées.
    observations: int
    #: Date de la première observation.
    premiere_le: str
    #: Date de la dernière observation.
    derniere_le: str


def _normaliser(outil: str) -> str:
    """Forme normalisée d'un nom d'outil."""
    return " ".join((outil or "").strip().lower().split())


def _reference_observation(evenement_id: Any) -> str:
    """Référence **pseudonyme** d'une observation.

    Elle ne permet pas de retrouver le collaborateur : elle est dérivée de
    l'identifiant de l'événement, sans le contenir.
    """
    empreinte = hashlib.sha256(str(evenement_id).encode("utf-8")).hexdigest()
    return f"{PREFIXE_OBSERVATION}{empreinte[:16]}"


def _outil_de(evenement: CollectionEvent) -> str:
    """Outil observé dans un événement collecté."""
    payload = evenement.payload or {}
    application = payload.get("app")
    if not isinstance(application, dict):
        return ""
    return str(application.get("tool") or application.get("name") or "").strip()


def candidats_locaux(session: Session) -> list[Candidat]:
    """Outils réellement observés, absents du catalogue.

    Les observations sont **agrégées par outil** : le modèle ne reçoit
    ni matricule, ni identifiant d'événement, ni nombre d'observations par
    personne. Il reçoit un nom d'outil, un compte global et des dates.
    """
    debut = datetime.now(UTC) - timedelta(days=max(int(settings.analysis_window_days), 1))
    evenements = session.scalars(
        select(CollectionEvent)
        .where(
            CollectionEvent.source == CollectionSource.COLLECTOR,
            CollectionEvent.occurred_at >= debut,
        )
        .order_by(CollectionEvent.occurred_at.desc())
        .limit(2_000)
    ).all()

    groupes: dict[str, dict[str, Any]] = {}
    for evenement in evenements:
        outil = _normaliser(_outil_de(evenement))
        if not outil or outil == "poste de travail":
            continue
        if catalogue.est_outil_catalogue(outil):
            continue
        groupe = groupes.setdefault(
            outil,
            {
                "libelle": _outil_de(evenement).strip()[:160],
                "observations": 0,
                "premiere": evenement.occurred_at,
                "derniere": evenement.occurred_at,
            },
        )
        groupe["observations"] += 1
        if evenement.occurred_at < groupe["premiere"]:
            groupe["premiere"] = evenement.occurred_at
        if evenement.occurred_at > groupe["derniere"]:
            groupe["derniere"] = evenement.occurred_at

    return [
        Candidat(
            outil=outil,
            libelle=str(groupe["libelle"]) or outil,
            observations=int(groupe["observations"]),
            premiere_le=groupe["premiere"].astimezone(UTC).date().isoformat(),
            derniere_le=groupe["derniere"].astimezone(UTC).date().isoformat(),
        )
        for outil, groupe in sorted(groupes.items())
    ]


def sources_observation(
    session: Session,
    candidats: list[Candidat],
    *,
    maximum_par_outil: int = 3,
) -> list[dict[str, Any]]:
    """Sources d'observation, pseudonymisées et datées.

    Chaque source porte la **référence pseudonyme** de l'observation et sa
    date. Aucune donnée personnelle n'y figure.
    """
    debut = datetime.now(UTC) - timedelta(days=max(int(settings.analysis_window_days), 1))
    evenements = session.scalars(
        select(CollectionEvent)
        .where(
            CollectionEvent.source == CollectionSource.COLLECTOR,
            CollectionEvent.occurred_at >= debut,
        )
        .order_by(CollectionEvent.occurred_at.desc())
        .limit(2_000)
    ).all()

    connus = {candidat.outil for candidat in candidats}
    vues: dict[str, int] = {}
    sources: list[dict[str, Any]] = []
    for evenement in evenements:
        outil = _normaliser(_outil_de(evenement))
        if outil not in connus:
            continue
        if vues.get(outil, 0) >= maximum_par_outil:
            continue
        vues[outil] = vues.get(outil, 0) + 1
        sources.append(
            {
                "url": _reference_observation(evenement.id),
                "date": evenement.occurred_at.astimezone(UTC).date().isoformat(),
                "titre": f"Usage observé de {outil}",
                "type": "OBSERVATION",
                # L'outil concerné est indiqué **explicitement** : c'est ce
                # qui permet de rattacher chaque source à son candidat, et
                # de ne transmettre à chaque lot que les sources qui le
                # concernent.
                "outil": outil,
            }
        )
    return sources


def preparer_charge(
    *,
    jour: datetime,
    candidats: list[Candidat],
    sources: list[dict[str, Any]],
    requetes_web: list[str] | None = None,
    variante: int = 1,
    donnees_reelles: bool = True,
) -> dict[str, Any]:
    """Charge utile de l'agent de veille, minimisée.

    Elle ne contient ni matricule, ni nom de collaborateur, ni e-mail : le
    modèle n'a rien à faire de ces éléments. Les observations y sont
    pseudonymisées.

    Les requêtes web y sont **déclarées**, pas exécutées : c'est le
    worker qui fait la première passe, sans modèle, et qui joint ensuite
    les résultats à la charge.
    """
    return {
        "kind": KIND,
        "catalogue_version": catalogue.version(),
        "date": moment_date(jour),
        "candidats": [
            {
                "outil": candidat.outil,
                "libelle": candidat.libelle,
                "observations": candidat.observations,
                "premiere_le": candidat.premiere_le,
                "derniere_le": candidat.derniere_le,
            }
            for candidat in candidats
        ],
        "sources": list(sources),
        "requetes_web": list(requetes_web or []),
        "variante": max(1, int(variante)),
        "donnees_reelles": donnees_reelles,
    }


def moment_date(moment: datetime) -> str:
    """Date d'un instant, au format ISO."""
    return moment.astimezone(UTC).date().isoformat()


def deposer_veille(
    session: Session,
    *,
    jour: datetime | None = None,
    requetes_web: list[str] | None = None,
    donnees_reelles: bool = True,
) -> ResultatDepot:
    """Dépose le travail de veille de l'organisation.

    Le flux est en **deux temps** :

    1. la recherche web est exécutée **sans modèle** — c'est le worker
       qui interroge Brave, puis Tavily en repli, et qui conserve les
       URL et les dates ;
    2. **un seul** appel de modèle transforme ce lot de résultats en
       propositions structurées.

    Sans clé de recherche, la veille web est **refusée** : le signal local
    reste disponible, et le compte rendu le dit.

    Les candidats sont découpés en **lots de quinze** : c'est la taille
    maximale d'une production, et le nombre d'appels reste ainsi borné
    quel que soit le nombre d'outils observés. Chaque lot ne reçoit que
    les sources qui le concernent ; la recherche web, elle, n'est demandée
    qu'au **premier** lot — elle enrichit la veille sans être répétée.

    Un outil qui attend déjà une décision humaine n'est pas proposé une
    seconde fois : il est écarté de la passe, et il reviendra à la veille
    suivante seulement si sa proposition a été refusée.
    """
    from app.worker import deposer

    moment = jour or datetime.now(UTC)
    resultat = ResultatDepot()

    if not donnees_reelles and not _organisation_synthetique(session):
        resultat.bloque = "ORGANISATION_NON_SYNTHETIQUE"
        resultat.message = (
            "La veille ne peut pas être déclarée synthétique : "
            "l'organisation courante ne figure pas dans la liste "
            "LLM_SYNTHETIC_ORGANIZATION_SLUGS. Sans cette déclaration "
            "explicite, le transfert de données vers le fournisseur IA "
            "n'est pas autorisé."
        )
        return resultat

    if donnees_reelles and not settings.llm_allow_real_data:
        resultat.bloque = "DONNEES_REELLES_BLOQUEES"
        resultat.message = (
            "Le transfert de données réelles vers le fournisseur IA est bloqué : "
            "la rétention zéro (ZDR) du compte n'est pas prouvée. La veille "
            "n'est pas engagée ; le catalogue reste inchangé."
        )
        return resultat

    catalogue.rafraichir(session, force=True)
    observes = candidats_locaux(session)
    en_revue = _outils_en_revue(session)
    candidats = [candidat for candidat in observes if candidat.outil not in en_revue]
    resultat.candidats = len(candidats)

    sources = sources_observation(session, candidats)
    requetes = [r.strip() for r in (requetes_web or []) if r and r.strip()]

    if not candidats:
        resultat.message = (
            "Aucun outil observé n'est absent du catalogue et en attente de "
            "décision : la veille n'a rien à proposer."
        )
        return resultat
    if not sources and not requetes:
        resultat.bloque = "SOURCE_ABSENTE"
        resultat.message = (
            "Aucune source n'a pu être constituée : la veille n'est pas "
            "engagée, et le catalogue reste inchangé."
        )
        return resultat

    par_outil: dict[str, list[dict[str, Any]]] = {}
    for source in sources:
        par_outil.setdefault(str(source.get("outil") or ""), []).append(source)

    taille = max(1, settings.watch_batch_size)
    lots = [candidats[index : index + taille] for index in range(0, len(candidats), taille)]
    for numero, tranche in enumerate(lots):
        sources_tranche = [
            source for candidat in tranche for source in par_outil.get(candidat.outil, [])
        ]
        charge = preparer_charge(
            jour=moment,
            candidats=tranche,
            sources=sources_tranche,
            requetes_web=requetes if numero == 0 else [],
            variante=numero + 1,
            donnees_reelles=donnees_reelles,
        )
        job = deposer(session, agent=AGENT, payload=charge, employee_id=None)
        resultat.lots += 1
        resultat.jobs.append(str(job.id))

    resultat.sources = len(sources)
    resultat.requetes_web = len(requetes)
    resultat.message = (
        f"{len(candidats)} candidat(s) observé(s), {len(sources)} source(s) "
        f"locale(s), {len(requetes)} requête(s) web, {resultat.lots} lot(s) : "
        "les propositions attendent une revue humaine."
    )
    return resultat


def _organisation_synthetique(session: Session) -> bool:
    """Vrai si l'organisation courante est explicitement synthétique.

    La règle est **partagée** avec les autres agents : c'est
    `app.core.tenant.organisation_synthetique` qui la porte.
    """
    from app.core.tenant import organisation_synthetique

    return organisation_synthetique(session)


def _outils_en_revue(session: Session) -> set[str]:
    """Outils qui attendent déjà une décision humaine.

    Un outil déjà proposé **n'est pas proposé une seconde fois** : le lot
    suivant ne porte donc pas de doublon, et l'administrateur ne voit pas
    deux fois la même demande.
    """
    lignes = session.scalars(
        select(CatalogueProposal.outil).where(CatalogueProposal.statut == ProposalStatus.PENDING)
    ).all()
    return {str(outil) for outil in lignes}


def applicateur(
    session: Session,
    job: Any,
    contenu: dict[str, Any],
    run_id: uuid.UUID,
) -> None:
    """Dépose les propositions produites — sans publier quoi que ce soit.

    L'agent ne fait qu'ajouter des propositions **en attente**. Le
    catalogue n'est modifié que par une décision humaine, journalisée.
    """
    payload = job.payload or {}
    sources = {
        str(source.get("url") or ""): source
        for source in (payload.get("sources") or [])
        if isinstance(source, dict) and source.get("url")
    }
    version = str(payload.get("catalogue_version") or catalogue.version())

    for proposition in contenu.get("propositions") or []:
        if not isinstance(proposition, dict):
            continue
        cites = []
        for cite in proposition.get("sources") or []:
            if not isinstance(cite, dict):
                continue
            source = sources.get(str(cite.get("url") or "").strip())
            if source is None:
                continue
            cites.append(
                {
                    "url": str(source.get("url") or ""),
                    "date": str(source.get("date") or ""),
                    "date_publication": source.get("date_publication"),
                    "titre": str(source.get("titre") or "")[:255],
                    "type": str(source.get("type") or "OBSERVATION"),
                }
            )
        if not cites:
            continue
        origine = (
            ProposalOrigin.WEB
            if all(source["type"] == "WEB" for source in cites)
            else ProposalOrigin.SIGNAL_LOCAL
        )
        try:
            catalogue_proposals.deposer(
                session,
                outil=str(proposition.get("outil") or ""),
                libelle=str(proposition.get("libelle") or ""),
                famille=str(proposition.get("famille") or "Autre"),
                justification=str(proposition.get("justification") or ""),
                sources=cites,
                origine=origine,
                catalogue_version=version,
            )
        except catalogue_proposals.PropositionRefusee as erreur:
            raise applicateurs.ApplicationRefusee(
                str(erreur),
                code=erreur.code,
            ) from erreur


def incident(session: Session, job: Any, code: str) -> None:
    """Répond à l'absence de production : le catalogue reste inchangé.

    Une veille qui échoue ne laisse **aucune** proposition : ni vide, ni
    demi-remplie. L'échec est journalisé, et l'administrateur le voit.
    """
    audit.journaliser(
        session,
        actor="Agent veille",
        action="Veille technologique",
        target=str(job.id),
        detail=(f"Aucune proposition produite (motif : {code}). Le catalogue reste inchangé."),
    )


#: L'applicateur et le gestionnaire d'incident sont enregistrés ici : le
#: worker ne connaît que le contrat, et le registre reste la source de
#: vérité.
applicateurs.enregistrer(AGENT, applicateur)
applicateurs.enregistrer_incident(AGENT, incident)


def statut(session: Session, employee_id: str | None = None) -> ResultatAgent:
    """État de l'agent de veille, pour l'organisation."""
    travail = dernier_travail(
        session,
        agent=AGENT,
        employee_id=employee_id,
        kind=KIND,
    )
    return resultat_de(session, travail)


def etat(session: Session) -> dict[str, Any]:
    """État complet de l'agent de veille, pour l'interface."""
    resultat = statut(session)
    return {
        "statut": resultat.statut.value,
        "message": statut_lisible(resultat),
        "code_erreur": resultat.code_erreur,
        "job_id": resultat.job_id,
        "termine_le": resultat.termine_le,
        "recherche_web": websearch.etat(session),
        "catalogue": catalogue.etat(session),
    }


def statut_lisible(resultat: ResultatAgent) -> str:
    """Statut de l'agent, en clair, pour l'interface."""
    if resultat.statut == StatutAgent.NON_DEMANDE:
        return "Aucune veille n'a été demandée."
    if resultat.statut == StatutAgent.EN_ATTENTE:
        return "Veille en attente du worker."
    if resultat.statut == StatutAgent.EN_COURS:
        return "Veille en cours."
    if resultat.statut == StatutAgent.PRET:
        return "Propositions rédigées : elles attendent une revue humaine."
    return "La dernière veille n'a pas abouti : le catalogue reste inchangé."

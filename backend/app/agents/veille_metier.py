"""Agent « veille métier » : ce que le marché attend aujourd'hui.

L'agent de veille (`watch`) observe le **poste** : il propose de revoir un
outil parce qu'il l'a vu. L'agent de veille métier (`veille_metier`)
observe le **marché** : il énonce ce que le monde attend aujourd'hui d'une
compétence, et **d'où** il le tient.

Cinq règles y sont inscrites :

1. **deux temps, jamais un seul** — la consultation des registres publics
   est exécutée d'abord, **sans modèle** ; le modèle ne voit qu'un lot de
   sources déjà collectées, et ne fait **qu'un** appel pour ce lot ;
2. **les sources sont réelles** — une exigence cite une source que le
   serveur a réellement consultée ; le serveur refuse toute source
   inventée, et une exigence sans source n'est pas enregistrée ;
3. **la compétence est désignée par le serveur** — l'agent reprend un code
   de compétence reçu ; il n'en invente aucun ;
4. **rien n'est décidé sur le collaborateur** — l'agent parle du marché,
   jamais du niveau, de la cible ou de l'écart d'une personne ;
5. **un refus ne dégrade rien** — une veille qui échoue laisse le
   référentiel des exigences exactement tel quel, et l'échec est
   journalisé.

La charge utile de cet agent ne contient **aucune donnée personnelle** :
elle porte des codes de compétence du référentiel global et des sources
publiques. Elle est donc toujours déclarée synthétique, sans que cela
constitue une déclaration abusive : il n'y a, dans cette charge, ni
collaborateur, ni entreprise, ni même d'organisation.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import applicateurs
from app.agents.base import ResultatAgent, dernier_travail, resultat_de, StatutAgent
from app.models import Skill, SkillEstimate
from app.services import audit, market

#: Nom technique de l'agent, tel qu'il apparaît dans la file de travaux.
AGENT = "veille_metier"

#: Nature du travail, pour le retrouver dans la file.
KIND = "veille-metier"

#: Nombre de compétences par lot.
#:
#: Un lot donne lieu à **un** appel de modèle : le nombre d'appels reste
#: donc borné quel que soit le nombre de compétences suivies. La taille du
#: lot est calée pour que les requêtes de recherche d'un lot restent sous
#: le plafond de requêtes par exécution.
TAILLE_LOT = 4


@dataclass
class ResultatDepot:
    """Ce que le dépôt d'une veille métier a produit."""

    #: Nombre de lots déposés.
    lots: int = 0
    #: Nombre de compétences couvertes.
    competences: int = 0
    #: Nombre de sources déjà connues.
    sources: int = 0
    #: Nombre de requêtes prévues.
    requetes: int = 0
    #: Identifiants des travaux déposés.
    jobs: list[str] = field(default_factory=list)
    #: Code de blocage, quand la veille n'a pas pu être engagée.
    bloque: str | None = None
    #: Message lisible, destiné à l'interface.
    message: str | None = None


def preparer_charge(
    *,
    jour: datetime,
    competences: list[dict[str, Any]],
    requetes_web: list[str],
    sources: list[dict[str, Any]] | None = None,
    variante: int = 1,
    donnees_reelles: bool = False,
) -> dict[str, Any]:
    """Charge utile de l'agent de veille métier, minimisée.

    Elle ne contient ni matricule, ni nom, ni e-mail : le modèle n'a rien à
    faire de ces éléments. Les requêtes y sont **déclarées**, pas
    exécutées : c'est le worker qui fait la première passe, sans modèle, et
    qui joint ensuite les résultats à la charge.
    """
    return {
        "kind": KIND,
        "date": jour.astimezone(UTC).date().isoformat(),
        "competences": [
            {
                "code": str(competence.get("code") or ""),
                "libelle": str(competence.get("libelle") or ""),
                "requetes": [str(requete) for requete in (competence.get("requetes") or [])],
            }
            for competence in competences
        ],
        "sources": list(sources or []),
        "requetes_web": [str(requete) for requete in requetes_web],
        "variante": max(1, int(variante)),
        "donnees_reelles": donnees_reelles,
    }


def deposer_veille(
    session: Session,
    *,
    jour: datetime | None = None,
    donnees_reelles: bool = False,
    competences: Sequence[str] | None = None,
) -> ResultatDepot:
    """Dépose les travaux de veille métier de l'organisation.

    Le flux est en **deux temps** :

    1. les registres publics sont consultés **sans modèle** — c'est le
       worker qui interroge npm, PyPI et GitHub, et qui conserve les URL,
       les dates de publication et les dates de consultation ;
    2. **un seul** appel de modèle transforme ce lot de sources en
       exigences structurées.

    Les compétences sont découpées en **lots** : c'est la taille maximale
    d'une production, et le nombre d'appels reste ainsi borné quel que
    soit le nombre de compétences suivies.

    La veille **rafraîchit** : une exigence déjà connue n'est pas
    dupliquée, elle est datée à jour.

    `competences` restreint la veille à un périmètre — un métier, un lot.
    Sans lui, la veille porte tout le référentiel professionnel : c'est
    ce qui permet de voir apparaître un besoin nouveau, même dans une
    organisation où personne ne le suit encore.
    """
    from app.worker import deposer

    moment = jour or datetime.now(UTC)
    resultat = ResultatDepot()

    if donnees_reelles:
        # Cette charge utile ne peut pas porter de données réelles : elle
        # est construite à partir du référentiel global des compétences et
        # de sources publiques. La demande est refusée explicitement plutôt
        # que silencieusement réinterprétée.
        resultat.bloque = "CHARGE_INCOMPATIBLE"
        resultat.message = (
            "La veille métier porte un référentiel de compétences et des "
            "sources publiques : elle ne peut pas être déclarée porteuse de "
            "données réelles."
        )
        return resultat

    toutes = market.competences_veille(session, competences)
    if not toutes:
        resultat.message = (
            "Aucune compétence suivie ne dispose d'un registre public à "
            "consulter : la veille métier n'a rien à établir."
        )
        return resultat

    resultat.competences = len(toutes)
    lots = [toutes[index : index + TAILLE_LOT] for index in range(0, len(toutes), TAILLE_LOT)]
    for numero, tranche in enumerate(lots, start=1):
        requetes = [
            requete
            for competence in tranche
            for requete in competence.get("requetes") or []
        ]
        charge = preparer_charge(
            jour=moment,
            competences=tranche,
            requetes_web=requetes,
            variante=numero,
            donnees_reelles=False,
        )
        job = deposer(session, agent=AGENT, payload=charge, employee_id=None)
        resultat.lots += 1
        resultat.requetes += len(requetes)
        resultat.jobs.append(str(job.id))

    resultat.message = (
        f"{resultat.competences} compétence(s) suivie(s), "
        f"{resultat.requetes} requête(s) de registre, {resultat.lots} lot(s) : "
        "les exigences de marché sont en cours d'établissement."
    )
    return resultat


def _date_source(source: dict[str, Any]) -> datetime | None:
    """Date de publication d'une source, lue telle que le serveur l'a écrite.

    La date de consultation n'est **pas** utilisée ici : elle est enregistrée
    séparément, par le serveur, au moment de l'enregistrement.
    """
    brut = str(source.get("date_publication") or "").strip()
    if not brut:
        return None
    try:
        return datetime.fromisoformat(brut)
    except ValueError:
        return None


def applicateur(
    session: Session,
    job: Any,
    contenu: dict[str, Any],
    run_id: uuid.UUID,
) -> None:
    """Enregistre les exigences de marché produites.

    L'exigence est écrite **avec** sa source, sa date de publication, sa
    date de consultation et le modèle qui l'a formulée : une exigence sans
    provenance n'est pas enregistrée.

    Une exigence dont le texte n'a pas bougé **rafraîchit** la ligne
    existante au lieu d'en créer une nouvelle : la veille quotidienne ne
    fait pas grossir le référentiel.
    """
    payload = job.payload or {}
    sources = {
        str(source.get("url") or ""): source
        for source in (payload.get("sources") or [])
        if isinstance(source, dict) and source.get("url")
    }
    libelles = {
        str(competence.get("code") or ""): str(competence.get("libelle") or "")
        for competence in (payload.get("competences") or [])
        if isinstance(competence, dict)
    }
    modele = None
    from app.services import inference

    modele = inference.modele_de(session, run_id)

    for exigence in contenu.get("exigences") or []:
        if not isinstance(exigence, dict):
            continue
        code = str(exigence.get("competence") or "").strip()
        texte = str(exigence.get("exigence") or "").strip()
        if not code or not texte:
            continue
        cite = next(
            (
                source
                for source in (exigence.get("sources") or [])
                if isinstance(source, dict) and str(source.get("url") or "") in sources
            ),
            None,
        )
        if cite is None:
            # Aucune source connue : l'exigence n'est pas enregistrée.
            continue
        source = sources[str(cite.get("url") or "")]
        nature = str(exigence.get("nature") or "EXIGENCE").strip().upper()
        if nature not in market.NATURES:
            nature = "EXIGENCE"
        importance = str(exigence.get("importance") or "IMPORTANTE").strip().upper()
        if importance not in market.IMPORTANCES:
            importance = "IMPORTANTE"
        market.enregistrer(
            session,
            skill_code=code,
            competence_label=libelles.get(code, code),
            exigence=texte,
            nature=nature,
            importance=importance,
            explicite=str(exigence.get("explicite") or "").strip(),
            source_url=str(source.get("url") or ""),
            source_title=str(source.get("titre") or "")[:255],
            source_date=_date_source(source),
            retrieved_at=datetime.now(UTC),
            provider=str(source.get("fournisseur") or "REGISTRES"),
            model=modele,
            agent_run_id=run_id,
        )

    #: Les **outils nouveaux** que le marché attend sont conservés comme
    #: des exigences de nature `OUTIL` : c'est ce qui permet à l'analyse
    #: d'écart de les mentionner — et au serveur de vérifier que l'agent
    #: ne cite que ceux-là.
    for outil in contenu.get("nouveaux_outils") or []:
        if not isinstance(outil, dict):
            continue
        code = str(outil.get("competence") or "").strip()
        nom = str(outil.get("nom") or "").strip()
        if not code or not nom:
            continue
        cite = outil.get("source")
        if not isinstance(cite, dict):
            continue
        source = sources.get(str(cite.get("url") or ""))
        if source is None:
            continue
        market.enregistrer(
            session,
            skill_code=code,
            competence_label=libelles.get(code, code),
            exigence=nom,
            nature="OUTIL",
            importance="EMERGENTE",
            explicite=(
                f"Outil ou technologie que le marché attend pour « "
                f"{libelles.get(code, code)} » et qui n'a pas encore été "
                "rencontré sur les postes."
            ),
            source_url=str(source.get("url") or ""),
            source_title=str(source.get("titre") or "")[:255],
            source_date=_date_source(source),
            retrieved_at=datetime.now(UTC),
            provider=str(source.get("fournisseur") or "REGISTRES"),
            model=modele,
            agent_run_id=run_id,
        )

    #: Les signaux de veille technologique sont **projetés** sur les
    #: collaborateurs qui suivent les compétences concernées. La projection
    #: est idempotente : un signal déjà connu est rafraîchi, pas dupliqué,
    #: et l'état que le collaborateur lui a donné lui survit.
    _projeter_signaux(session, codes=set(libelles))


def _projeter_signaux(session: Session, *, codes: set[str]) -> None:
    """Projette les exigences fraiches sur les signaux des collaborateurs.

    Seuls les collaborateurs qui **suivent** une compétence concernée sont
    visés : un signal s'adresse à quelqu'un. Le travail est fait dans la
    transaction du job : il est donc **commité** avec les exigences, ou
    il n'est pas.
    """
    from app.services import tech_signals

    if not codes:
        return
    collaborateurs = session.scalars(
        select(SkillEstimate.employee_id)
        .join(Skill, Skill.id == SkillEstimate.skill_id)
        .where(Skill.code.in_(codes), SkillEstimate.employee_id.is_not(None))
        .distinct()
    ).all()
    for employee_id in collaborateurs:
        tech_signals.projeter(session, str(employee_id))


def incident(session: Session, job: Any, code: str) -> None:
    """Répond à l'absence de production : le référentiel reste inchangé.

    Une veille qui échoue ne laisse **aucune** exigence à moitié écrite :
    le référentiel conserve exactement les exigences qu'il portait.
    """
    audit.journaliser(
        session,
        actor="Agent veille métier",
        action="Veille métier",
        target=str(job.id),
        detail=(
            f"Aucune exigence de marché produite (motif : {code}). "
            "Le référentiel des exigences reste inchangé."
        ),
    )


#: L'applicateur et le gestionnaire d'incident sont enregistrés ici : le
#: worker ne connaît que le contrat, et le registre reste la source de
#: vérité.
applicateurs.enregistrer(AGENT, applicateur)
applicateurs.enregistrer_incident(AGENT, incident)


def statut(session: Session) -> ResultatAgent:
    """État de l'agent de veille métier, pour l'organisation."""
    travail = dernier_travail(session, agent=AGENT, kind=KIND)
    return resultat_de(session, travail)


def etat(session: Session) -> dict[str, Any]:
    """État complet de l'agent de veille métier, pour l'interface."""
    resultat = statut(session)
    return {
        "statut": resultat.statut.value,
        "message": statut_lisible(resultat),
        "code_erreur": resultat.code_erreur,
        "job_id": resultat.job_id,
        "termine_le": resultat.termine_le,
        "marche": market.etat(session),
        "competences": market.competences_veille(session),
    }


def statut_lisible(resultat: ResultatAgent) -> str:
    """Statut de l'agent, en clair, pour l'interface."""
    if resultat.statut == StatutAgent.NON_DEMANDE:
        return "Aucune veille métier n'a été demandée."
    if resultat.statut == StatutAgent.EN_ATTENTE:
        return "Veille métier en attente du worker."
    if resultat.statut == StatutAgent.EN_COURS:
        return "Veille métier en cours."
    if resultat.statut == StatutAgent.PRET:
        return "Veille métier établie : les exigences sont sourcées et datées."
    return "Veille métier indisponible : le référentiel des exigences reste inchangé."

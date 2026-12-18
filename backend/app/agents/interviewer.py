"""Agent « entretien » : relance contextuelle d'une réponse déclarative.

L'entretien de diagnostic repose sur un questionnaire **serveur**. Quand
une réponse reste déclarative, le serveur propose une **relance**. Cette
relance peut être produite par un agent, qui la formule à partir de la
réponse elle-même ; elle peut aussi être produite de façon déterministe,
par simple rappel des mots-clés du thème.

Quatre règles, non négociables :

1. **la relance ne modifie jamais la source** — elle est un **produit**,
   pas une correction. La réponse du collaborateur, son statut
   d'observation et le diagnostic restent ce que le serveur a calculé ;
2. **la relance ne bloque jamais** — au bout de deux relances, la
   réponse est retenue et marquée déclarative. L'entretien se termine
   toujours ;
3. **le repli est étiqueté** — une relance déterministe est présentée
   comme telle. Elle n'est jamais présentée comme une inférence ;
4. **pas de décision** — l'agent ne produit qu'une **question** à poser.
   Il ne note pas, il ne juge pas, il ne modifie aucun niveau.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import (
    ResultatAgent,
    StatutAgent,
    dernier_travail,
    resultat_de,
)
from app.models import EmployeeProfile
from app.models.enums import Domain
from app.services import interview, redaction
from app.worker import deposer

#: Nom de l'agent, tel que déclaré au registre.
AGENT = interview.AGENT_RELANCE

#: Nature de l'artefact produit.
KIND = "relance_entretien"

#: Nombre maximal de relances par thème, avant que la réponse soit
#: retenue. C'est le serveur qui l'impose.
MAX_RELANCES = interview.MAX_RELANCES

#: Libellé du repli déterministe. Il est affiché tel quel : une question
#: produite par une règle ne doit jamais ressembler à une analyse.
LIBELLE_DETERMINISTE = (
    "Question de relance du serveur (règles déterministes, aucune inférence automatique)."
)

#: Libellé de la question produite par l'agent.
LIBELLE_AGENT = "Question de relance formulée par l'agent."


def _themes_relances(session: Session, employee_id: str) -> dict[str, int]:
    """Nombre de relances déjà adressées, par thème.

    Le décompte vient de la **trace serveur** des relances demandées : il
    est calculé par l'interface, et non par le navigateur. Le navigateur
    ne peut pas annoncer « je n'ai relancé qu'une fois » si le serveur en a
    compté deux.
    """
    return interview.relances_par_theme(session, employee_id)


def _domaine(session: Session, employee_id: str) -> Domain | None:
    """Métier du collaborateur, tel que le serveur l'a enregistré.

    C'est lui qui détermine le questionnaire, les mots-clés et le contexte
    métier remis à l'agent. Un profil sans métier reste servi par le
    questionnaire par défaut : aucun métier n'est inventé.
    """
    profil = session.scalar(
        select(EmployeeProfile).where(EmployeeProfile.employee_id == employee_id).limit(1)
    )
    if profil is None:
        return None
    domaine = profil.domain
    if isinstance(domaine, Domain):
        return domaine
    try:
        return Domain(str(domaine))
    except ValueError:
        return None


def preparer_charge(
    employee_id: str,
    theme: str,
    reponse: str,
    relances_precedentes: int,
    *,
    donnees_reelles: bool = True,
    domaine: Domain | None = None,
    question_theme: str | None = None,
    mots_cles: tuple[str, ...] | list[str] = (),
) -> dict[str, Any]:
    """Charge utile de l'agent de relance.

    Elle contient la réponse du collaborateur, **pseudonymisée**, et le
    nombre de relances déjà adressées : l'agent doit savoir qu'il est la
    troisième relance pour ne pas la formuler comme une première.

    `donnees_reelles` vaut `True` par défaut : une charge utile est
    présumée contenir des données personnelles tant qu'elle ne déclare pas
    le contraire.
    """
    transforme, _table = redaction.pseudonymiser(reponse or "")
    return {
        "kind": KIND,
        "employee_id": employee_id,
        "theme": theme,
        "reponse": transforme,
        "relances_precedentes": relances_precedentes,
        "max_relances": MAX_RELANCES,
        "donnees_reelles": donnees_reelles,
        "domaine": domaine.value if isinstance(domaine, Domain) else "",
        "question_du_theme": question_theme or "",
        "mots_cles": [str(mot) for mot in mots_cles if str(mot).strip()],
    }


def deposer_relance(
    session: Session,
    employee_id: str,
    theme: str,
    reponse: str,
    *,
    donnees_reelles: bool = True,
) -> Any:
    """Dépose le travail de relance dans la file.

    Le travail est idempotent : relancer deux fois la même réponse pour
    le même thème ne déclenche qu'un appel. Le nombre de relances déjà
    adressées fait partie de la charge utile : deux relances du même
    thème sont donc toujours deux travaux distincts.
    """
    relances = _themes_relances(session, employee_id).get(theme, 0)
    domaine = _domaine(session, employee_id)
    etape = interview.etape_par_id(theme, domaine)
    charge = preparer_charge(
        employee_id,
        theme,
        reponse,
        relances,
        donnees_reelles=donnees_reelles,
        domaine=domaine,
        question_theme=str((etape or {}).get("prompt") or ""),
        mots_cles=tuple((etape or {}).get("keywords") or ()),
    )
    return deposer(
        session,
        agent=AGENT,
        payload=charge,
        employee_id=employee_id,
    )


def statut(session: Session, employee_id: str, theme: str) -> ResultatAgent:
    """État de l'agent de relance pour un thème donné."""
    travail = dernier_travail(
        session,
        agent=AGENT,
        employee_id=employee_id,
        kind=KIND,
        theme=theme,
    )
    return resultat_de(session, travail)


def relance_de(resultat: ResultatAgent) -> str | None:
    """Question produite par l'agent, si elle existe."""
    if resultat.contenu is None:
        return None
    question = str(resultat.contenu.get("question") or "").strip()
    return question or None


def relance_deterministe(
    theme: str, reponse: str, domaine: Domain | None = None
) -> str:
    """Relance déterministe, rappel des mots-clés du thème.

    C'est le **filet de sécurité** : quand l'agent est indisponible, la
    relance existe quand même. Elle est produite par le serveur à partir
    du questionnaire, sans aucun modèle, et elle est **étiquetée** comme
    telle à l'écran.
    """
    return interview.relance_deterministe(theme, reponse, domaine)


def peut_relancer(session: Session, employee_id: str, theme: str) -> bool:
    """Vrai si une relance est encore possible pour ce thème.

    Au bout de `MAX_RELANCES` relances, la réponse est retenue : une
    relance de plus n'aurait aucun effet et retarderait l'entretien.
    """
    relances = _themes_relances(session, employee_id).get(theme, 0)
    return relances < MAX_RELANCES


def _reponse(
    resultat: ResultatAgent,
    theme: str,
    reponse: str,
    relances: int,
    domaine: Domain | None = None,
) -> dict[str, Any]:
    """Réponse de l'interface, pour un état d'agent donné.

    Trois sources possibles, jamais mélangées :

    - la question de l'agent, si elle est prête ;
    - la question déterministe du serveur, **étiquetée** comme telle ;
    - l'indisponibilité, quand aucune question n'a pu être produite.
    """
    question_agent = relance_de(resultat)
    if question_agent:
        return {
            "theme": theme,
            "question": question_agent,
            "source": "agent",
            "libelle": LIBELLE_AGENT,
            "statut": resultat.statut.value,
            "relance": relances,
            "max_relances": MAX_RELANCES,
            "code_erreur": None,
            "message": None,
        }
    if resultat.statut in (StatutAgent.EN_ATTENTE, StatutAgent.EN_COURS):
        return {
            "theme": theme,
            "question": relance_deterministe(theme, reponse, domaine),
            "source": "deterministe",
            "libelle": LIBELLE_DETERMINISTE,
            "statut": resultat.statut.value,
            "relance": relances,
            "max_relances": MAX_RELANCES,
            "code_erreur": None,
            "message": "Relance formulée par l'agent en cours de préparation.",
        }
    return {
        "theme": theme,
        "question": relance_deterministe(theme, reponse, domaine),
        "source": "deterministe",
        "libelle": LIBELLE_DETERMINISTE,
        "statut": resultat.statut.value,
        "relance": relances,
        "max_relances": MAX_RELANCES,
        "code_erreur": resultat.code_erreur,
        "message": (
            "Relance indisponible : la question déterministe du serveur est proposée à la place."
        ),
    }


def demander_relance(
    session: Session,
    employee_id: str,
    theme: str,
    reponse: str,
    *,
    donnees_reelles: bool = True,
) -> dict[str, Any]:
    """Demande une relance pour un thème, et renvoie l'état de l'agent.

    Le serveur reste l'autorité : il compte les relances, refuse la
    troisième, et décide si un travail part dans la file. Le travail
    déposé est la **trace** de la relance : il compte, même s'il est
    annulé pour cause de consentement retiré.
    """
    relances = _themes_relances(session, employee_id).get(theme, 0)
    if relances >= MAX_RELANCES:
        return {
            "theme": theme,
            "question": None,
            "source": "deterministe",
            "libelle": LIBELLE_DETERMINISTE,
            "statut": StatutAgent.INDISPONIBLE.value,
            "relance": relances,
            "max_relances": MAX_RELANCES,
            "code_erreur": "TROP_DE_RELANCES",
            "message": (
                "Le nombre maximal de relances est atteint pour ce thème : "
                "la réponse est retenue telle quelle."
            ),
        }

    travail = deposer_relance(
        session,
        employee_id,
        theme,
        reponse,
        donnees_reelles=donnees_reelles,
    )
    resultat = resultat_de(session, travail)
    return _reponse(resultat, theme, reponse, relances + 1, _domaine(session, employee_id))


def etat_relance(
    session: Session,
    employee_id: str,
    theme: str,
    reponse: str,
) -> dict[str, Any]:
    """État courant de la relance d'un thème, sans rien déposer."""
    relances = _themes_relances(session, employee_id).get(theme, 0)
    resultat = statut(session, employee_id, theme)
    if resultat.statut == StatutAgent.NON_DEMANDE:
        return {
            "theme": theme,
            "question": None,
            "source": "deterministe",
            "libelle": LIBELLE_DETERMINISTE,
            "statut": resultat.statut.value,
            "relance": relances,
            "max_relances": MAX_RELANCES,
            "code_erreur": None,
            "message": "Aucune relance n'a été demandée pour ce thème.",
        }
    return _reponse(resultat, theme, reponse, relances, _domaine(session, employee_id))


def statut_lisible(resultat: ResultatAgent) -> str:
    """Statut de l'agent de relance, en clair, pour l'interface."""
    if resultat.statut == StatutAgent.NON_DEMANDE:
        return "Aucune relance n'a été demandée pour ce thème."
    if resultat.statut == StatutAgent.EN_ATTENTE:
        return "Relance en attente."
    if resultat.statut == StatutAgent.EN_COURS:
        return "Relance en cours."
    if resultat.statut == StatutAgent.PRET:
        return "Relance disponible."
    return "Relance indisponible : la question déterministe du serveur est proposée à la place."

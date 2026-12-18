"""Agent « question d'entretien » : question initiale, contextuelle.

L'entretien de diagnostic repose sur un questionnaire **serveur**. Les
questions de base sont donc connues et reproductibles. Ce module ajoute la
**contextualisation** : la question posée au collaborateur tient compte de
son métier, de son objectif déclaré, des éléments de son CV que le serveur
a lus et vérifiés, et des faits observés sur son poste.

Trois règles gouvernent cet agent :

1. **la question ne décide rien** — elle ne note pas, ne juge pas et ne
   modifie aucun niveau. C'est un *produit*, comme la relance ;
2. **la question n'invente rien** — toute référence au parcours du
   collaborateur doit s'ancrer sur une source reçue, et l'extrait cité doit
   être **verbatim**. Le serveur revérifie chaque ancre avant de servir la
   question : une ancre fausse fait retomber la question sur la
   formulation déterministe du serveur ;
3. **la question ne sort pas du serveur sans autorisation** — le chemin de
   transfert est choisi par le serveur (`chemin_transfert_ia`), et le
   fournisseur refuse tout envoi de données réelles tant que la rétention
   zéro n'est pas prouvée.

Le module ne dépose jamais de travail si le transfert n'est pas autorisé :
il renvoie alors la question déterministe du serveur, **explicitement
étiquetée**, et la cause du blocage.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, datetime, timedelta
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
from app.models.collection import CollectionEvent
from app.models.enums import Domain
from app.services import interview, knowledge, profile as service_profile, redaction
from app.worker import deposer

#: Nom de l'agent, tel que déclaré au registre.
AGENT = "interviewer_questions"

#: Nature de l'artefact produit.
KIND = "question_entretien"

#: Nombre maximal de sources transmises à l'agent. Le contexte est **borné** :
#: une question contextuelle n'a pas besoin de tout le parcours.
MAX_SOURCES = 12

#: Longueur maximale d'un extrait d'ancrage, en caractères.
MAX_EXTRAIT = 300

#: Libellé du repli déterministe, affiché tel quel.
LIBELLE_DETERMINISTE = (
    "Question du serveur (questionnaire métier, aucune inférence automatique)."
)

#: Libellé de la question produite par l'agent.
LIBELLE_AGENT = "Question contextuelle formulée par l'agent."

#: Messages d'indisponibilité, par cause.
MESSAGES_BLOCAGE = {
    "DONNEES_REELLES_BLOQUEES": (
        "Question contextuelle indisponible : le transfert de données vers le "
        "fournisseur IA (Groq, hors UE) reste bloqué tant que la rétention "
        "zéro du compte n'est pas prouvée. Le questionnaire du serveur reste "
        "applicable."
    ),
    "CONSENTEMENT_IA_RETIRE": (
        "Question contextuelle indisponible : le transfert de données vers le "
        "fournisseur IA (Groq, hors UE) n'est pas autorisé par le "
        "collaborateur. Le questionnaire du serveur reste applicable."
    ),
}


def _domaine(session: Session, employee_id: str) -> Domain | None:
    """Métier du collaborateur, tel que le serveur l'a enregistré."""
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


def _normaliser(texte: str) -> str:
    """Forme de comparaison : casse, accents et espaces normalisés.

    La comparaison se fait sur des formes normalisées : un extrait cité avec
    une ponctuation différente reste un extrait **présent**. Ce qui n'est
    pas présent — un mot inventé, un fait absent — ne passe pas.
    """
    sans_accents = unicodedata.normalize("NFKD", texte or "")
    sans_accents = "".join(c for c in sans_accents if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sans_accents).strip().lower()


def _sources_cv(session: Session, employee_id: str) -> list[dict[str, str]]:
    """Éléments du CV lus par l'agent, **pseudonymisés**.

    L'extraction du CV porte déjà des jetons à la place des personnes et des
    employeurs : c'est cette version qui part, jamais celle restaurée. La
    version restaurée ne sert qu'à la relecture par le collaborateur.
    """
    from app.agents import cv_reader

    extraction = cv_reader.extraction(session, employee_id, pseudonymiser=False)
    if not extraction:
        return []

    sources: list[dict[str, str]] = []
    for nom, liste in (
        ("cv_experience", extraction.get("experiences") or []),
        ("cv_projet", extraction.get("projects") or []),
        ("cv_certification", extraction.get("certifications") or []),
    ):
        for index, element in enumerate(liste, start=1):
            intitule = str(element.get("intitule") or "").strip()
            organisation = str(element.get("organisation") or "").strip()
            citation = str(element.get("citation") or "").strip()
            if not intitule and not citation:
                continue
            texte = " — ".join(part for part in (intitule, organisation) if part)
            sources.append(
                {
                    "source": f"{nom}_{index}",
                    "texte": texte[:MAX_EXTRAIT],
                    "citation": citation[:MAX_EXTRAIT],
                }
            )
    for index, element in enumerate(extraction.get("tools") or [], start=1):
        intitule = str(element.get("intitule") or "").strip()
        if not intitule:
            continue
        sources.append(
            {
                "source": f"cv_outil_{index}",
                "texte": intitule[:MAX_EXTRAIT],
                "citation": str(element.get("citation") or "").strip()[:MAX_EXTRAIT],
            }
        )
    return sources


def _sources_collecte(session: Session, employee_id: str) -> list[dict[str, str]]:
    """Faits observés sur le poste, si le consentement de collecte est accordé.

    Le collaborateur a le droit de savoir ce qui est dit de lui : seuls les
    événements les plus récents sont repris, et chacun est identifié par sa
    source et sa date. Sans consentement de collecte, la liste est vide.
    """
    consentement = session.scalar(
        select(service_profile.Consent).where(
            service_profile.Consent.employee_id == employee_id
        )
    )
    if consentement is None or not consentement.collect:
        return []

    debut = datetime.now(UTC) - timedelta(days=30)
    evenements = session.scalars(
        select(CollectionEvent)
        .where(
            CollectionEvent.employee_id == employee_id,
            CollectionEvent.occurred_at >= debut,
        )
        .order_by(CollectionEvent.occurred_at.desc())
        .limit(10)
    ).all()

    sources: list[dict[str, str]] = []
    for index, evenement in enumerate(evenements, start=1):
        libelle = str(evenement.label or "").strip()
        if not libelle:
            continue
        sources.append(
            {
                "source": f"collecte_{index}",
                "texte": f"{libelle} ({evenement.source.value}, {evenement.occurred_at.date().isoformat()})",
                "citation": libelle[:MAX_EXTRAIT],
            }
        )
    return sources


def _sources_objectif(profil: EmployeeProfile) -> list[dict[str, str]]:
    """Objectif déclaré par le collaborateur, s'il en a formulé un."""
    objectifs = str(profil.goals or "").strip()
    if not objectifs:
        return []
    return [{"source": "objectif", "texte": objectifs[:MAX_EXTRAIT], "citation": ""}]


def _contexte(
    session: Session, employee_id: str, theme: str
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Contexte remis à l'agent, et sources correspondantes.

    Le contexte est **borné** : il porte ce qui est nécessaire pour poser
    une question contextualisée, et rien de plus. Le CV reste pseudonymisé,
    la collecte ne livre que des faits récents, et l'objectif est celui que
    le collaborateur a lui-même déclaré.
    """
    profil = session.scalar(
        select(EmployeeProfile).where(EmployeeProfile.employee_id == employee_id).limit(1)
    )
    domaine = _domaine(session, employee_id)
    etape = interview.etape_par_id(theme, domaine)

    sources: list[dict[str, str]] = []
    if profil is not None:
        sources.extend(_sources_objectif(profil))
    sources.extend(_sources_cv(session, employee_id))
    sources.extend(_sources_collecte(session, employee_id))
    sources = sources[:MAX_SOURCES]

    charge: dict[str, Any] = {
        "kind": KIND,
        "employee_id": employee_id,
        "theme": theme,
        "question_du_theme": str((etape or {}).get("prompt") or ""),
        "domaine": domaine.value if isinstance(domaine, Domain) else "",
        "mots_cles": list((etape or {}).get("keywords") or [])[:12],
        "objectifs": str((profil.goals or "").strip()) if profil is not None else "",
        "sources": sources,
    }
    return charge, sources


def preparer_charge(
    employee_id: str,
    theme: str,
    charge: dict[str, Any],
    *,
    donnees_reelles: bool = True,
) -> dict[str, Any]:
    """Charge utile de l'agent, avec son marqueur de gouvernance."""
    return {**charge, "donnees_reelles": donnees_reelles}


def deposer_question(
    session: Session,
    employee_id: str,
    theme: str,
    *,
    donnees_reelles: bool = True,
) -> Any:
    """Dépose le travail de question contextuelle dans la file."""
    charge, _sources = _contexte(session, employee_id, theme)
    return deposer(
        session,
        agent=AGENT,
        payload=preparer_charge(
            employee_id,
            theme,
            charge,
            donnees_reelles=donnees_reelles,
        ),
        employee_id=employee_id,
    )


def statut(session: Session, employee_id: str, theme: str) -> ResultatAgent:
    """État de l'agent pour un thème donné."""
    travail = dernier_travail(
        session,
        agent=AGENT,
        employee_id=employee_id,
        kind=KIND,
        theme=theme,
    )
    return resultat_de(session, travail)


def _ancrages_valides(
    contenu: dict[str, Any], sources: list[dict[str, str]]
) -> bool:
    """Vrai si chaque ancre citée est **présente** dans sa source.

    C'est le garde-fou central de cet agent : une question qui évoque un
    élément absent du parcours reçu est **inventée**. Le serveur la refuse
    alors, et sert la question déterministe à la place.
    """
    index = {source["source"]: source for source in sources}
    ancrages = contenu.get("ancrages")
    if not isinstance(ancrages, list):
        return False
    for ancre in ancrages:
        if not isinstance(ancre, dict):
            return False
        source = index.get(str(ancre.get("source") or ""))
        if source is None:
            return False
        extrait = str(ancre.get("extrait") or "").strip()
        if not extrait:
            return False
        haystacks = [source.get("texte") or "", source.get("citation") or ""]
        needle = _normaliser(extrait)
        if not any(needle in _normaliser(haystack) for haystack in haystacks):
            return False
    return True


def question_de(
    session: Session, employee_id: str, theme: str
) -> dict[str, Any] | None:
    """Question produite par l'agent, si elle existe et si elle est vérifiable."""
    travail = dernier_travail(
        session,
        agent=AGENT,
        employee_id=employee_id,
        kind=KIND,
        theme=theme,
    )
    if travail is None or travail.run_id is None:
        return None
    resultat = resultat_de(session, travail)
    if resultat.contenu is None:
        return None
    contenu = dict(resultat.contenu)
    sources = list((travail.payload or {}).get("sources") or [])
    if not _ancrages_valides(contenu, sources):
        return None
    question = str(contenu.get("question") or "").strip()
    if not question or str(contenu.get("theme") or "") != theme:
        return None
    return {
        "theme": theme,
        "question": question,
        "elements_attendus": [str(item) for item in (contenu.get("elements_attendus") or [])],
        "ancrages": [
            {
                "source": str(ancre.get("source") or ""),
                "extrait": str(ancre.get("extrait") or ""),
            }
            for ancre in (contenu.get("ancrages") or [])
            if isinstance(ancre, dict)
        ],
    }


def etat_question(
    session: Session,
    employee_id: str,
    theme: str,
    *,
    demander: bool = False,
) -> dict[str, Any]:
    """État de la question contextuelle d'un thème.

    Le serveur reste l'autorité : il dépose le travail, compte, et sert la
    question déterministe du questionnaire tant que l'agent n'a rien
    produit de vérifiable. Le collaborateur voit toujours **quelque chose**,
    et il voit toujours d'où cela vient.
    """
    domaine = _domaine(session, employee_id)
    etape = interview.etape_par_id(theme, domaine)
    question_serveur = str((etape or {}).get("prompt") or "")

    if demander:
        autorise, reelles = service_profile.chemin_transfert_ia(session, employee_id)
        if autorise:
            deposer_question(session, employee_id, theme, donnees_reelles=reelles)
        else:
            # La cause est **distinguée** : un accord absent et une rétention
            # zéro non prouvée ne se ressemblent pas, et le collaborateur
            # doit savoir laquelle des deux l'arrête.
            if service_profile.consentement_ia(session, employee_id):
                code = "DONNEES_REELLES_BLOQUEES"
            else:
                code = "CONSENTEMENT_IA_RETIRE"
            return {
                "theme": theme,
                "question": question_serveur,
                "source": "deterministe",
                "libelle": LIBELLE_DETERMINISTE,
                "statut": StatutAgent.INDISPONIBLE.value,
                "code_erreur": code,
                "message": MESSAGES_BLOCAGE[code],
                "elements_attendus": [],
                "ancrages": [],
            }

    resultat = statut(session, employee_id, theme)
    question = question_de(session, employee_id, theme)
    if question is not None:
        return {
            "theme": theme,
            "question": question["question"],
            "source": "agent",
            "libelle": LIBELLE_AGENT,
            "statut": resultat.statut.value,
            "code_erreur": None,
            "message": None,
            "elements_attendus": question["elements_attendus"],
            "ancrages": question["ancrages"],
        }
    if resultat.statut == StatutAgent.NON_DEMANDE:
        return {
            "theme": theme,
            "question": question_serveur,
            "source": "deterministe",
            "libelle": LIBELLE_DETERMINISTE,
            "statut": resultat.statut.value,
            "code_erreur": None,
            "message": "Aucune question contextuelle n'a été demandée pour ce thème.",
            "elements_attendus": [],
            "ancrages": [],
        }
    return {
        "theme": theme,
        "question": question_serveur,
        "source": "deterministe",
        "libelle": LIBELLE_DETERMINISTE,
        "statut": resultat.statut.value,
        "code_erreur": resultat.code_erreur,
        "message": (
            "Question contextuelle en préparation : le questionnaire du serveur "
            "est appliqué entre-temps."
        ),
        "elements_attendus": [],
        "ancrages": [],
    }


def elements_du_domaine(domaine: Domain | None) -> tuple[str, ...]:
    """Vocabulaire professionnel du domaine, pour l'interface."""
    if domaine is None:
        return ()
    return knowledge.outils_professionnels(domaine)


def pseudonymiser_texte(texte: str) -> str:
    """Pseudonymisation d'un texte libre, pour un usage externe."""
    transforme, _table = redaction.pseudonymiser(texte or "")
    return transforme

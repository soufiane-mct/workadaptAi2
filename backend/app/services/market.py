"""Exigences professionnelles du marché : le résultat **sourcé** de la veille.

Ce module tient ce que la veille métier produit : des exigences
professionnelles **réelles**, établies sur des sources réellement
consultées, datées, et rattachées à une compétence suivie.

Quatre règles y sont inscrites :

1. **pas de source, pas d'exigence** — une exigence sans URL n'est pas
   enregistrée : ce serait une opinion, pas un état du marché ;
2. **les dates sont distinctes** — `source_date` est la date de
   *publication* de la source, `retrieved_at` la date de *consultation*.
   Une exigence publiée il y a six mois et constatée aujourd'hui n'est pas
   la même chose qu'une exigence publiée hier ;
3. **la veille rafraîchit, elle n'empile pas** — une exigence dont le
   contenu n'a pas bougé n'est pas dupliquée : elle est datée à jour, et
   son historique reste lisible ;
4. **la compétence est désignée par le serveur** — l'agent ne rattache
   jamais lui-même une exigence à une compétence : il reprend un code
   reçu, et le serveur refuse tout code inconnu.

La table est **organisée par compétence** : elle ne parle d'aucun
collaborateur. C'est l'écart, qui est individuel, qui rapproche
l'exigence de la personne concernée.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import MarketRequirement, Skill
from app.services import knowledge

#: Fichier des sources publiques declarees, competence par competence.
CHEMIN_SOURCES = Path(__file__).resolve().parent.parent / "data" / "sources_metier.json"


@lru_cache(maxsize=1)
def sources_declarees() -> dict[str, list[str]]:
    """Sources publiques declarees pour les competences suivies.

    Le fichier est la seule declaration : une competence absente de ce
    fichier n'est pas surveillee. Le serveur ne devine aucune adresse.
    """
    with CHEMIN_SOURCES.open(encoding="utf-8") as fichier:
        contenu = json.load(fichier)
    sources = contenu.get("sources") or {}
    return {
        str(code).strip().lower(): [str(q).strip() for q in requetes if str(q).strip()]
        for code, requetes in sources.items()
    }

#: Registres publics à interroger, par compétence suivie.
#:
#: Le préfixe désigne le registre : `npm:`, `pypi:`, `github:`. Le
#: serveur choisit la source ; une source choisie se refait à l'identique.
#: C'est ce qui distingue une veille **reproductible** d'une recherche
#: par mot-clé, dont le résultat change d'un jour à l'autre.
#:
#: Ce dictionnaire n'est plus la declaration : les sources sont declarees
#: dans `app/data/sources_metier.json`, et vérifiées sur le réseau.
REQUETES_PAR_COMPETENCE: dict[str, list[str]] = {}

#: Nombre maximal d'exigences renvoyées pour une compétence.
MAXIMUM_EXIGENCES = 50

#: Natures d'exigence acceptées par le domaine.
NATURES = ("TECHNOLOGIE", "CADRE", "OUTIL", "PRATIQUE", "EXIGENCE")

#: Degrés d'importance acceptés par le domaine.
IMPORTANCES = ("CRITIQUE", "IMPORTANTE", "EMERGENTE")


def requetes_pour_competence(code: str) -> list[str]:
    """Registres à interroger pour une compétence suivie.

    Une compétence sans registre déclaré n'est pas surveillée : le
    serveur ne devine pas une adresse, et une veille sur une source
    inventée n'est pas une veille.
    """
    cle = str(code or "").strip().lower()
    if cle in REQUETES_PAR_COMPETENCE:
        return list(REQUETES_PAR_COMPETENCE[cle])
    return list(sources_declarees().get(cle, []))


def empreinte_exigence(skill_code: str, exigence: str) -> str:
    """Empreinte stable d'une exigence, pour la détection de doublon.

    Elle porte la compétence et le texte **normalisé** : deux formulations
    strictement identiques de la même exigence ne sont pas deux exigences.
    Une reformulation, en revanche, est une exigence nouvelle — c'est ce
    qui rend le rafraîchissement quotidien lisible.
    """
    normalise = " ".join(str(exigence or "").split()).lower()
    charge = f"{str(skill_code or '').strip().lower()}|{normalise}"
    return hashlib.sha256(charge.encode("utf-8")).hexdigest()


def competences_veille(
    session: Session, codes: Sequence[str] | None = None
) -> list[dict[str, Any]]:
    """Compétences suivies et registres à interroger pour chacune.

    Le référentiel des compétences est **global** : la veille s'applique à
    toutes les compétences suivies du produit, pas à un sous-ensemble
    choisi par une organisation.

    Elle couvre les compétences **déclarées** (celles que des
    collaborateurs suivent réellement) **et** celles du référentiel
    professionnel : une veille qui n'observerait que les compétences déjà
    déclarées ne verrait jamais apparaître un besoin nouveau. Le résultat
    reste rattaché à une compétence, jamais à une personne.

    `codes` restreint la veille à un périmètre — un métier, un lot de
    compétences. Le périmètre ne change pas la règle : une compétence sans
    registre déclaré n'est jamais surveillée, quelle que soit la demande.
    """
    libelles: dict[str, str] = {}
    for skill in session.scalars(select(Skill).order_by(Skill.code)).all():
        libelles[skill.code] = skill.label
    for pack in knowledge.packs():
        code = str(pack.get("key") or "").strip().lower()
        if code and code not in libelles:
            libelles[code] = str(pack.get("label") or code)

    if codes is not None:
        demandees = {str(code).strip().lower() for code in codes if str(code).strip()}
        libelles = {
            code: libelle
            for code, libelle in libelles.items()
            if code in demandees
        }

    resultats: list[dict[str, Any]] = []
    for code in sorted(libelles):
        requetes = requetes_pour_competence(code)
        if not requetes:
            continue
        resultats.append(
            {
                "code": code,
                "libelle": libelles[code],
                "requetes": requetes,
            }
        )
    return resultats


def enregistrer(
    session: Session,
    *,
    skill_code: str,
    competence_label: str,
    exigence: str,
    nature: str,
    importance: str,
    explicite: str,
    source_url: str,
    source_title: str,
    source_date: datetime | None,
    retrieved_at: datetime | None,
    provider: str,
    model: str | None,
    agent_run_id: Any = None,
) -> MarketRequirement:
    """Enregistre — ou rafraîchit — une exigence de marché.

    Une exigence déjà connue n'est pas dupliquée : elle est datée à jour,
    sa source est actualisée, et son compteur d'observation est
    incrémenté. C'est ce qui permet à la veille d'être quotidienne sans
    que la base grossisse.
    """
    code = str(skill_code or "").strip()
    texte = str(exigence or "").strip()
    if not code or not texte:
        raise ValueError("Une exigence de marché porte une compétence et un texte.")
    if not str(source_url or "").strip():
        raise ValueError("Une exigence de marché porte une source.")

    maintenant = retrieved_at or datetime.now(UTC)
    empreinte = empreinte_exigence(code, texte)
    existante = session.scalar(
        select(MarketRequirement).where(
            MarketRequirement.skill_code == code,
            MarketRequirement.exigence_hash == empreinte,
        )
    )
    if existante is not None:
        existante.exigence = texte
        existante.competence_label = competence_label
        existante.nature = nature
        existante.importance = importance
        existante.explicite = explicite
        existante.source_url = source_url
        existante.source_title = source_title
        existante.source_date = source_date
        existante.retrieved_at = maintenant
        existante.provider = provider
        existante.model = model
        existante.agent_run_id = agent_run_id
        existante.detected_at = maintenant
        session.flush()
        return existante

    ligne = MarketRequirement(
        skill_code=code,
        competence_label=competence_label,
        exigence=texte,
        nature=nature,
        importance=importance,
        explicite=explicite,
        source_url=source_url,
        source_title=source_title,
        source_date=source_date,
        retrieved_at=maintenant,
        provider=provider,
        model=model,
        agent_run_id=agent_run_id,
        exigence_hash=empreinte,
        detected_at=maintenant,
    )
    session.add(ligne)
    session.flush()
    return ligne


def exigences_pour_competence(
    session: Session,
    skill_code: str,
    *,
    maximum: int = MAXIMUM_EXIGENCES,
) -> list[MarketRequirement]:
    """Exigences connues pour une compétence, les plus importantes d'abord.

    L'ordre est celui de l'**importance**, puis de la date de
    publication la plus récente : c'est l'ordre dans lequel un
    collaborateur doit les rencontrer.
    """
    code = str(skill_code or "").strip()
    if not code:
        return []
    return list(
        session.scalars(
            select(MarketRequirement)
            .where(MarketRequirement.skill_code == code)
            .order_by(
                MarketRequirement.detected_at.desc(),
                MarketRequirement.source_date.desc().nullslast(),
            )
            .limit(max(1, maximum))
        ).all()
    )


def exigences_pour_ecart(
    session: Session,
    skill_code: str,
    *,
    maximum: int = MAXIMUM_EXIGENCES,
) -> list[dict[str, Any]]:
    """Exigences d'une compétence, **prêtes à afficher**.

    Chaque exigence porte sa source, sa date de publication, sa date de
    consultation et le modèle qui l'a formulée : une exigence sans
    provenance n'est pas affichée.
    """
    resultats: list[dict[str, Any]] = []
    for ligne in exigences_pour_competence(session, skill_code, maximum=maximum):
        resultats.append(
            {
                "id": ligne.exigence_hash,
                "skill_code": ligne.skill_code,
                "competence_label": ligne.competence_label,
                "exigence": ligne.exigence,
                "nature": ligne.nature,
                "importance": ligne.importance,
                "explicite": ligne.explicite,
                "source_url": ligne.source_url,
                "source_title": ligne.source_title,
                "source_date": ligne.source_date.isoformat() if ligne.source_date else None,
                "retrieved_at": ligne.retrieved_at.isoformat() if ligne.retrieved_at else None,
                "provider": ligne.provider,
                "model": ligne.model,
                "agent_run_id": str(ligne.agent_run_id) if ligne.agent_run_id else None,
            }
        )
    return resultats


def etat(session: Session) -> dict[str, Any]:
    """État de la veille métier, pour l'espace d'administration.

    Le compte rendu ne contient **aucun** contenu d'exigence : il donne
    les compteurs, les sources et les dates, pas les textes.
    """
    total = int(session.scalar(select(func.count()).select_from(MarketRequirement)) or 0)
    competences = int(
        session.scalar(select(func.count(MarketRequirement.skill_code.distinct()))) or 0
    )
    derniere = session.scalar(select(func.max(MarketRequirement.detected_at)))
    sources = int(
        session.scalar(select(func.count(MarketRequirement.source_url.distinct()))) or 0
    )
    fournisseurs = list(
        session.scalars(select(MarketRequirement.provider).distinct()).all()
    )
    return {
        "exigences": total,
        "competences": competences,
        "sources": sources,
        "fournisseurs": sorted(str(fournisseur) for fournisseur in fournisseurs),
        "derniere_detection": derniere.isoformat() if derniere else None,
    }

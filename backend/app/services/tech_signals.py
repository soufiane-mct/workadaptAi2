"""Signaux de veille technologique : la projection sourcée du marché.

Un **signal** n'est pas une exigence de marché : c'est la **projection**
d'une exigence réelle — issue de la veille sourcée — sur les compétences
qu'un collaborateur suit. La provenance est donc conservée en entier :
l'URL de la source, sa date de publication, sa date de consultation, et le
lien vers l'exigence qui a produit le signal.

Cinq règles y sont inscrites, et elles ne se contredisent pas :

1. **rien n'est inventé** — un signal provient toujours d'une exigence de
   marché réellement consultée, dont la source est obligatoire. Le
   serveur ne rédige jamais un signal : il ne fait que **projeter** ce que
   la veille a établi ;
2. **la projection est idempotente** — l'empreinte du signal est stable :
   la veille quotidienne rafraîchit le signal au lieu de le dupliquer, et
   l'état que le collaborateur lui a donné lui survit ;
3. **la pertinence est une règle du serveur** — elle est calculée à partir
   de l'importance de marché et de la position **déjà mesurée** du
   collaborateur. Le collaborateur ne la saisit pas, et l'interface ne la
   recalcule pas ;
4. **un signal ne dit rien de la maîtrise** — il dit que le marché exige
   aujourd'hui telle technologie ou telle pratique. Le niveau reste mesuré
   par l'évaluation ;
5. **la décision reste au collaborateur** — écarter un signal, ou le
   transformer en écart, est un acte **du serveur** exécuté pour le
   collaborateur : la transformation produit un écart réel, sourcé, et
   daté — jamais une simple ligne de texte.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Evidence,
    MarketRequirement,
    Skill,
    SkillEstimate,
    SkillGap,
    TechSignal,
)
from app.models.enums import (
    CollectionSource,
    GapBasis,
    GapLifecycle,
    SkillSource,
)
from app.services import analysis

#: Natures d'exigence qui produisent un signal de veille technologique.
#:
#: Ce sont les deux natures qui décrivent **ce que le marché attend** :
#: une technologie, ou un outil. Une exigence de cadre ou de pratique ne
#: devient pas un signal de veille.
NATURES_SIGNAL = ("TECHNOLOGIE", "OUTIL")

#: Maximum de signaux servis à un collaborateur.
MAXIMUM_SIGNAUX = 50

#: Pertinence de base, par importance de marché.
#:
#: C'est une **règle du serveur**, documentée et testée : elle dit ce que
#: le marché attend, pas ce que le collaborateur maîtrise.
PERTINENCE_BASE: dict[str, float] = {
    "CRITIQUE": 0.8,
    "IMPORTANTE": 0.6,
    "EMERGENTE": 0.4,
}

#: Seuils de la pertinence, du plus haut au plus bas.
SEUILS_PERTINENCE: tuple[tuple[float, str], ...] = (
    (0.75, "HAUTE"),
    (0.5, "MOYENNE"),
)

#: Marge ajoutée à la pertinence de base lorsque la compétence concernée
#: n'est pas encore maîtrisée d'après le niveau **déjà enregistré**.
#:
#: La marge ne repose sur aucune mesure nouvelle : elle lit l'estimation
#: existante du collaborateur. Un collaborateur sans estimation n'en
#: bénéficie pas — on ne prétend pas qu'il maîtrise, ni qu'il ne maîtrise
#: pas.
MARGE_ECART = 0.1

#: Inférence affichée pour un écart ouvert par un signal de veille.
INFERENCE_SIGNAL = (
    "Règle serveur : le collaborateur a retenu cette exigence de marché "
    "comme prioritaire pour son poste. Le niveau retenu est celui déjà "
    "porté par son profil ; il ne vaut pas évaluation. Une formation puis "
    "une évaluation restent nécessaires."
)


class SignalInconnu(Exception):
    """Le signal demandé n'existe pas, ou n'appartient pas au collaborateur."""


class SignalDejaEcarte(Exception):
    """Le signal a déjà été écarté : l'acte est sans effet."""


class EcartDejaExistant(Exception):
    """Un écart existe déjà sur la compétence concernée."""


def _now() -> datetime:
    return datetime.now(UTC)


def empreinte_signal(exigence: MarketRequirement) -> str:
    """Empreinte stable d'une exigence, pour une projection idempotente.

    L'empreinte porte la **source** et le **texte** : une exigence dont la
    source change est une exigence nouvelle, et le signal doit le dire.
    """
    contenu = f"{exigence.source_url}|{exigence.exigence_hash}".encode()
    return hashlib.sha256(contenu).hexdigest()


def libelle_pertinence(valeur: float) -> str:
    """Libellé lisible de la pertinence, selon les seuils du serveur."""
    for seuil, libelle in SEUILS_PERTINENCE:
        if valeur >= seuil:
            return libelle
    return "FAIBLE"


def pertinence_de(importance: str, *, ecart_connu: bool) -> float:
    """Pertinence d'un signal, selon une règle du serveur.

    La base vient de l'importance de marché. La marge vient du fait que la
    compétence concernée n'est pas encore maîtrisée d'après le niveau déjà
    enregistré : elle ne s'ajoute que lorsque cet écart est **connu**.
    """
    base = PERTINENCE_BASE.get(str(importance or "").upper(), 0.4)
    if ecart_connu:
        base += MARGE_ECART
    return round(min(1.0, max(0.0, base)), 2)


def competences_suivies(session: Session, employee_id: str) -> list[tuple[str, str]]:
    """Compétences suivies par le collaborateur : (code, libellé).

    Ce sont les compétences **réellement suivies** : celles pour lesquelles
    le collaborateur porte une estimation. Un signal qui ne concernerait
    aucune compétence suivie n'aurait personne à qui s'adresser.
    """
    lignes = session.execute(
        select(Skill.code, Skill.label)
        .join(SkillEstimate, SkillEstimate.skill_id == Skill.id)
        .where(SkillEstimate.employee_id == employee_id)
        .order_by(Skill.label)
    ).all()
    return [(str(code), str(label)) for code, label in lignes]


def _estimation(session: Session, employee_id: str, skill_id: uuid.UUID) -> SkillEstimate | None:
    """Estimation du collaborateur sur une compétence."""
    return session.scalar(
        select(SkillEstimate).where(
            SkillEstimate.employee_id == employee_id,
            SkillEstimate.skill_id == skill_id,
        )
    )


def _exigences(session: Session, codes: list[str]) -> list[MarketRequirement]:
    """Exigences de marché des compétences suivies, technologies et outils.

    L'ordre est celui de l'importance, puis de la date de publication la
    plus récente : c'est l'ordre dans lequel le collaborateur doit les
    rencontrer.
    """
    if not codes:
        return []
    return list(
        session.scalars(
            select(MarketRequirement)
            .where(
                MarketRequirement.skill_code.in_(codes),
                MarketRequirement.nature.in_(NATURES_SIGNAL),
            )
            .order_by(
                MarketRequirement.detected_at.desc(),
                MarketRequirement.source_date.desc().nullslast(),
            )
        ).all()
    )


def _ecart_connu(session: Session, employee_id: str, code: str) -> bool:
    """Vrai si le collaborateur a déjà un écart chiffré sur la compétence.

    C'est ce fait **déjà enregistré** qui augmente la pertinence : le
    serveur ne le mesure pas à la volée, il lit ce qu'il sait.
    """
    skill = session.scalar(select(Skill).where(Skill.code == code))
    if skill is None:
        return False
    estimation = _estimation(session, employee_id, skill.id)
    if estimation is None:
        return False
    return estimation.level < estimation.target


def projeter(session: Session, employee_id: str) -> int:
    """Projette les exigences de marché réelles sur les signaux du collaborateur.

    Cette projection est **idempotente** : un signal déjà connu est
    rafraîchi — sa source, sa date de consultation et sa pertinence sont
    actualisées — mais il n'est pas dupliqué, et **l'état que le collaborateur
    lui a donné lui survit**.

    Elle porte sur les compétences **réellement suivies** par le
    collaborateur : un signal qui ne concernerait aucune compétence ne
    produirait aucun écart possible.

    Le nombre de signaux **créés** est rendu ; les rafraîchissements ne
    sont pas comptés.
    """
    codes = [code for code, _label in competences_suivies(session, employee_id)]
    if not codes:
        return 0

    exigences = _exigences(session, codes)
    if not exigences:
        return 0

    crees = 0
    for exigence in exigences:
        empreinte = empreinte_signal(exigence)
        existant = session.scalar(
            select(TechSignal).where(
                TechSignal.employee_id == employee_id,
                TechSignal.signal_hash == empreinte,
            )
        )
        pertinence = pertinence_de(
            exigence.importance,
            ecart_connu=_ecart_connu(session, employee_id, exigence.skill_code),
        )
        if existant is not None:
            existant.title = exigence.exigence[:255]
            existant.summary = exigence.explicite or exigence.exigence
            existant.source = exigence.source_title or exigence.provider
            existant.url = exigence.source_url
            existant.relevance = pertinence
            existant.nature = exigence.nature
            existant.importance = exigence.importance
            existant.explicite = exigence.explicite or ""
            existant.source_title = exigence.source_title or ""
            existant.source_date = exigence.source_date
            existant.retrieved_at = exigence.retrieved_at
            existant.detected_at = exigence.detected_at
            existant.competence_label = exigence.competence_label
            existant.market_requirement_id = exigence.id
            existant.suggested_formats = analysis.formats_recommandes(exigence.skill_code)
            continue

        session.add(
            TechSignal(
                employee_id=employee_id,
                title=exigence.exigence[:255],
                summary=exigence.explicite or exigence.exigence,
                source=exigence.source_title or exigence.provider,
                url=exigence.source_url,
                relevance=pertinence,
                detected_at=exigence.detected_at,
                skill_code=exigence.skill_code,
                competence_label=exigence.competence_label,
                nature=exigence.nature,
                importance=exigence.importance,
                explicite=exigence.explicite or "",
                source_title=exigence.source_title or "",
                source_date=exigence.source_date,
                retrieved_at=exigence.retrieved_at,
                market_requirement_id=exigence.id,
                signal_hash=empreinte,
                suggested_formats=analysis.formats_recommandes(exigence.skill_code),
                status="NOUVEAU",
            )
        )
        crees += 1
    session.flush()
    return crees


def signaux_pour_collaborateur(session: Session, employee_id: str) -> list[TechSignal]:
    """Signaux actifs d'un collaborateur, les plus pertinents d'abord.

    Un signal écarté n'est pas servi : le collaborateur l'a mis de côté, et
    le serveur respecte cette décision. Un signal **promu** reste visible :
    il a produit un écart, et l'écart doit rester traçable jusqu'à sa
    résolution.
    """
    return list(
        session.scalars(
            select(TechSignal)
            .where(
                TechSignal.employee_id == employee_id,
                TechSignal.status != "ECARTE",
            )
            .order_by(TechSignal.relevance.desc(), TechSignal.detected_at.desc())
            .limit(MAXIMUM_SIGNAUX)
        ).all()
    )


def signal_de(session: Session, signal_id: uuid.UUID, employee_id: str) -> TechSignal:
    """Signal visé, vérifié comme appartenant au collaborateur."""
    signal = session.get(TechSignal, signal_id)
    if signal is None or signal.employee_id != employee_id:
        raise SignalInconnu()
    return signal


def ecarter(session: Session, signal_id: uuid.UUID, employee_id: str) -> TechSignal:
    """Écarte un signal : il ne produira ni écart, ni formation.

    L'observation est **conservée** : le signal reste en base, avec sa
    source et ses dates. Seul son état change.
    """
    signal = signal_de(session, signal_id, employee_id)
    if signal.status == "ECARTE":
        raise SignalDejaEcarte()
    signal.status = "ECARTE"
    signal.dismissed_at = _now()
    session.flush()
    return signal


def promouvoir(session: Session, signal_id: uuid.UUID, employee_id: str) -> SkillGap:
    """Transforme un signal en écart actionnable, sourcé et daté.

    L'écart produit ne repose sur **aucune invention** :

    - le niveau courant est celui que le collaborateur porte **déjà** dans
      son profil — ou, à défaut, le niveau prudent conventionnel du
      serveur, qui est explicitement « ne vaut pas évaluation » ;
    - la cible est celle du référentiel de la compétence ;
    - la source est l'URL réellement consultée par la veille, avec sa date
      de publication et sa date de consultation ;
    - un écart déjà ouvert sur la compétence **n'est pas dupliqué** : le
      serveur refuse et le dit.
    """
    signal = signal_de(session, signal_id, employee_id)
    if signal.status == "ECARTE":
        raise SignalDejaEcarte()

    code = signal.skill_code
    if not code:
        raise SignalInconnu()

    skill = analysis.skill_suivie(session, code)
    if skill is None:
        raise SignalInconnu()

    existant = session.scalar(
        select(SkillGap).where(
            SkillGap.employee_id == employee_id,
            SkillGap.skill_id == skill.id,
        )
    )
    if existant is not None:
        raise EcartDejaExistant()

    estimation = _estimation(session, employee_id, skill.id)
    if estimation is None:
        estimation = SkillEstimate(
            employee_id=employee_id,
            skill_id=skill.id,
            level=analysis.NIVEAU_DECLARE,
            target=analysis.cible_de(code),
            confidence=analysis.CONFIANCE_DECLARATION,
            trend=0,
            source=SkillSource.DECLARED,
            last_assessed_at=_now(),
        )
        session.add(estimation)
        session.flush()

    niveau = int(estimation.level)
    cible = int(estimation.target or analysis.cible_de(code))
    instant = _now()

    ecart = SkillGap(
        employee_id=employee_id,
        skill_id=skill.id,
        current_level=niveau,
        target_level=cible,
        basis=GapBasis.VERIFIED,
        priority=analysis.priorite_de(max(0, cible - niveau)),
        priority_updated_at=instant,
        confidence=float(estimation.confidence),
        inference=INFERENCE_SIGNAL,
        sources=[signal.url or signal.source or ""],
        recommended_formats=analysis.formats_recommandes(code),
        status=GapLifecycle.NOUVEAU,
        detected_at=instant,
    )
    session.add(ecart)
    session.flush()

    #: La preuve porte la provenance complète : sans elle, l'écart ne
    #: dirait pas d'où il vient.
    session.add(
        Evidence(
            employee_id=employee_id,
            gap_id=ecart.id,
            source=CollectionSource.TECH_WATCH,
            label=f"Exigence de marché — {signal.title}"[:255],
            observed_at=instant,
            verified=False,
            weight=float(signal.relevance),
            payload={
                "skill": code,
                "url": signal.url,
                "source": signal.source,
                "source_date": signal.source_date.isoformat() if signal.source_date else None,
                "retrieved_at": signal.retrieved_at.isoformat() if signal.retrieved_at else None,
                "market_requirement_id": (
                    str(signal.market_requirement_id) if signal.market_requirement_id else None
                ),
                "nature": signal.nature,
                "importance": signal.importance,
            },
        )
    )
    session.flush()

    signal.status = "PROMU"
    session.flush()
    return ecart

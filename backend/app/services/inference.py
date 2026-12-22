"""Inférences d'écart : faits, divergence, cache, validation et application.

L'inférence affichée sur une fiche d'écart est un **contenu**. Elle ne
modifie jamais un niveau, une cible, une priorité ou un statut : elle
explique, elle s'appuie sur des faits, et elle porte sa provenance.

Cinq règles y sont inscrites :

1. **un fait traçable** — une infinence produite par un agent cite au moins
   un fait du fil permanent, et ce fait appartient à l'écart concerné ;
2. **la cible reste celle du serveur** — l'agent la **cite**, il ne la
   recalcule ni ne la modifie ;
3. **la divergence est détectée par le serveur** — l'agent peut la
   redécliner, il ne peut pas l'inventer ;
4. **le cache est par contenu** — à écart identique (mêmes niveau, cible,
   faits et divergence), l'inférence n'est pas régénérée ;
5. **un refus ne dégrade rien** — l'écart garde son inférence de règles du
   serveur, et le collaborateur en est informé.

Les faits viennent du **fil permanent** (`collection_events`) : c'est là que
se trouvent, avec leur source et leur date, ce que le collaborateur *dit*
(CV, entretien) et ce que son poste *montre* (collecteur, applications
connectées). C'est aussi ce qui permet au serveur de mesurer une divergence
entre les deux.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import AgentRun, CollectionEvent, Skill, SkillGap
from app.models.enums import CollectionSource, InferenceOrigin

#: Sources **déclaratives** : ce que le collaborateur dit de lui-même.
SOURCES_DECLARATIFS = (CollectionSource.CV, CollectionSource.INTERVIEW)

#: Sources **observées** : ce que son poste montre.
SOURCES_OBSERVES = (CollectionSource.COLLECTOR, CollectionSource.CONNECTED_APP)

#: Sources **vérifiées** par le serveur : formation et évaluation.
SOURCES_VERIFIEES = (
    CollectionSource.TRAINING_COMPLETION,
    CollectionSource.EVALUATION_RESULT,
    CollectionSource.TRAINING_STEP,
    CollectionSource.PAST_TRAINING,
)

#: Divergence « l'entretien déclare, le poste ne montre rien ».
DIVERGENCE_DECLARATION_SANS_OBSERVATION = "declaration_sans_observation"

#: Divergence « le poste montre, l'entretien n'en dit rien ».
DIVERGENCE_OBSERVATION_SANS_DECLARATION = "observation_sans_declaration"

#: Formulation serveur de chaque divergence.
#:
#: Le serveur la rédige : l'agent peut la **redécliner** dans son texte,
#: mais il ne peut ni la créer ni la supprimer.
TEXTE_DIVERGENCE: dict[str, str] = {
    DIVERGENCE_DECLARATION_SANS_OBSERVATION: (
        "Divergence entretien/poste : la compétence est déclarée, mais aucune "
        "activité correspondante n'a été observée sur le poste."
    ),
    DIVERGENCE_OBSERVATION_SANS_DECLARATION: (
        "Divergence entretien/poste : une activité a été observée sur le poste, "
        "sans déclaration correspondante dans l'entretien ou le CV."
    ),
}


class InferenceRefusee(Exception):
    """Le domaine refuse l'inférence produite par l'agent.

    L'inférence a passé le schéma strict, mais elle ne tient pas les
    invariants du domaine : fait cité inconnu, cible modifiée, divergence
    inventée.

    Le code est stable : il est journalisé et renvoyé à l'interface, sans
    aucun contenu. L'écart n'est **pas** modifié : il garde son inférence de
    règles du serveur.
    """

    #: Code stable de la cause du refus.
    code: str = "INFERENCE_REFUSEE"

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class FaitEcart:
    """Un fait du fil permanent, rattaché à un écart."""

    #: Identifiant du fait, cité tel quel par l'agent.
    id: str
    #: Source du fait : déclarative, observée ou vérifiée.
    source: str
    #: Libellé du fait, tel que le collaborateur le relit.
    label: str
    #: Date du fait.
    at: datetime
    #: Vrai si le fait est **déclaratif** (CV, entretien).
    declare: bool
    #: Vrai si le fait est **observé** sur le poste.
    observe: bool
    #: Vrai si le fait a été **vérifié** par le serveur.
    verifie: bool


def fenetre_faits_jours() -> int:
    """Fenêtre de consultation des faits, en jours."""
    return max(int(settings.analysis_window_days), 1)


def faits_du_gap(session: Session, gap: SkillGap, code: str) -> list[FaitEcart]:
    """Faits du fil permanent rattachés à un écart.

    Les faits sont pris dans la fenêtre d'analyse : au-delà, l'observation
    est périmée et ne fonde plus une inférence d'écart.
    """
    debut = datetime.now(UTC) - timedelta(days=fenetre_faits_jours())
    evenements = session.scalars(
        select(CollectionEvent)
        .where(
            CollectionEvent.employee_id == gap.employee_id,
            CollectionEvent.occurred_at >= debut,
        )
        .order_by(CollectionEvent.occurred_at.desc())
        .limit(200)
    ).all()

    faits: list[FaitEcart] = []
    for evenement in evenements:
        codes = [str(item) for item in (evenement.skill_codes or [])]
        if code not in codes:
            continue
        source = evenement.source
        faits.append(
            FaitEcart(
                id=str(evenement.id),
                source=source.value,
                label=evenement.label,
                at=evenement.occurred_at,
                declare=source in SOURCES_DECLARATIFS,
                observe=source in SOURCES_OBSERVES,
                verifie=source in SOURCES_VERIFIEES,
            )
        )
    return faits


def divergence_de(faits: list[FaitEcart]) -> str | None:
    """Divergence entre ce que le collaborateur dit et ce que son poste montre.

    La détection est **entièrement serveur** : elle compare les sources des
    faits, sans jamais demander son avis à un modèle. L'agent peut
    redécliner cette divergence dans son texte ; il ne peut pas en créer
    une.
    """
    declare = any(fait.declare for fait in faits)
    observe = any(fait.observe for fait in faits)
    if declare and not observe:
        return DIVERGENCE_DECLARATION_SANS_OBSERVATION
    if observe and not declare:
        return DIVERGENCE_OBSERVATION_SANS_DECLARATION
    return None


def hash_ecart(
    *,
    code: str,
    current_level: int,
    target_level: int,
    faits: list[FaitEcart],
    divergence: str | None,
    exigences: list[str] | None = None,
) -> str:
    """Empreinte du **contenu** d'un écart.

    C'est la clé de cache de l'analyse quotidienne : à contenu identique —
    même compétence, mêmes niveaux, mêmes faits, même divergence, mêmes
    exigences de marché — l'inférence n'est pas régénérée. À contenu
    modifié, elle l'est.

    L'empreinte porte les **identifiants** des faits, pas leur libellé : un
    libellé qui change ne doit pas faire régénérer une inférence. Elle
    porte de même les **identifiants** des exigences de marché : quand le
    marché change, l'analyse doit être refaite — c'est tout l'intérêt de la
    veille.
    """
    charge = {
        "competence": str(code),
        "niveau_actuel": int(current_level),
        "cible": int(target_level),
        "faits": sorted(f"{fait.source}:{fait.id}" for fait in faits),
        "divergence": divergence or "",
        "exigences": sorted(str(identifiant) for identifiant in (exigences or [])),
    }
    brut = json.dumps(charge, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(brut.encode("utf-8")).hexdigest()


def exigences_de_marche(session: Session, code: str) -> list[dict[str, Any]]:
    """Exigences de marché connues pour une compétence, prêtes pour l'agent.

    Chaque exigence porte son **identifiant**, son texte, sa nature, son
    importance et **sa source** : l'agent cite l'identifiant, et le
    serveur vérifie ensuite que cet identifiant fait bien partie de ce
    qu'il a proposé.
    """
    from app.services import market

    resultats: list[dict[str, Any]] = []
    for ligne in market.exigences_pour_competence(session, code):
        resultats.append(
            {
                "id": ligne.exigence_hash,
                "exigence": ligne.exigence,
                "nature": ligne.nature,
                "importance": ligne.importance,
                "source_url": ligne.source_url,
                "source_title": ligne.source_title,
                "source_date": ligne.source_date.isoformat() if ligne.source_date else None,
            }
        )
    return resultats


def cible_ecart(
    session: Session,
    gap: SkillGap,
) -> tuple[Skill, list[FaitEcart], str | None, str]:
    """Ce que le serveur sait d'un écart, avant toute production d'agent.

    Renvoie la compétence, les faits, la divergence détectée et l'empreinte
    du contenu : c'est le **catalogue** que l'agent reçoit, et la référence
    contre laquelle sa production est vérifiée.
    """
    skill = session.get(Skill, gap.skill_id)
    if skill is None:
        raise InferenceRefusee(
            "La compétence de l'écart est introuvable.",
            code="COMPETENCE_ABSENTE",
        )
    faits = faits_du_gap(session, gap, skill.code)
    divergence = divergence_de(faits)
    exigences = exigences_de_marche(session, skill.code)
    empreinte = hash_ecart(
        code=skill.code,
        current_level=gap.current_level,
        target_level=gap.target_level,
        faits=faits,
        divergence=divergence,
        exigences=[str(exigence["id"]) for exigence in exigences],
    )
    return skill, faits, divergence, empreinte


def catalogue_ecart(
    skill: Skill,
    gap: SkillGap,
    faits: list[FaitEcart],
    divergence: str | None,
    empreinte: str,
    exigences: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Entrée du catalogue transmise au modèle.

    Elle ne contient **rien** de personnel : ni matricule, ni nom, ni e-mail.
    Elle porte la compétence, les niveaux, les faits datés, la divergence
    que le serveur a détectée, et les **exigences du marché** connues pour
    cette compétence, avec leurs sources.

    Les exigences sont transmises pour que l'agent puisse **comparer** : il
    peut dire ce que le marché attend de cette compétence et ce que le
    collaborateur ne satisfait pas encore. Il ne peut pas en inventer : le
    serveur vérifie chaque identifiant cité.
    """
    return {
        "id": empreinte,
        "competence": skill.label,
        "competence_code": skill.code,
        "niveau_actuel": int(gap.current_level),
        "cible": int(gap.target_level),
        "ecart": max(0, int(gap.target_level) - int(gap.current_level)),
        "faits": [
            {
                "id": fait.id,
                "source": fait.source,
                "label": fait.label,
                "le": fait.at.date().isoformat(),
                "declare": fait.declare,
                "observe": fait.observe,
            }
            for fait in faits
        ],
        "divergence": divergence,
        "exigences_marche": list(exigences or []),
    }


def resoudre_exigence_marche(
    valeur: str,
    exigences_connues: dict[str, dict[str, Any]],
) -> str | None:
    """Résout une exigence citée vers l'identifiant du serveur.

    La citation attendue est l'identifiant `id` de l'exigence. Le modèle
    peut toutefois recopier le **texte exact** du champ `exigence` au lieu
    de son identifiant : dans ce cas, et seulement si ce texte désigne une
    seule exigence de la liste reçue, le serveur le résout vers son
    identifiant. Une reformulation, un texte ambigu ou une exigence
    inconnue reste refusé.
    """
    identifiant = str(valeur or "").strip()
    if identifiant in exigences_connues:
        return identifiant
    if not identifiant:
        return None
    correspondances = [
        cle
        for cle, exigence in exigences_connues.items()
        if str(exigence.get("exigence") or "").strip() == identifiant
    ]
    if len(correspondances) == 1:
        return correspondances[0]
    return None


def valider_inference(inference: dict[str, Any], cible: dict[str, Any]) -> dict[str, Any]:
    """Vérifie l'inférence produite par l'agent contre le catalogue du serveur.

    Les invariants, dans l'ordre :

    1. l'écart désigné est celui du catalogue ;
    2. la cible annoncée est **celle du serveur** ;
    3. au moins un fait est cité ;
    4. chaque fait cité appartient bien à cet écart ;
    5. la divergence annoncée n'est pas inventée ;
    6. chaque exigence de marché citée fait partie de celles que le
       serveur a proposées pour cet écart ;
    7. chaque nouvel outil cité est un outil que le marché a signalé ;
    8. une obsolescence n'est annoncée que si elle s'appuie sur une
       exigence sourcée.
    """
    ecart = str(inference.get("ecart") or "").strip()
    if ecart != str(cible.get("id") or ""):
        raise InferenceRefusee(
            "L'inférence ne désigne pas l'écart demandé.",
            code="ECART_INCONNU",
        )

    if int(inference.get("cible") or 0) != int(cible.get("cible") or 0):
        raise InferenceRefusee(
            "L'inférence annonce une cible différente de celle du serveur.",
            code="CIBLE_INCONNUE",
        )

    cites = inference.get("faits") or []
    if not isinstance(cites, list) or not cites:
        raise InferenceRefusee(
            "L'inférence ne cite aucun fait.",
            code="FAIT_MANQUANT",
        )

    connus = {str(fait.get("id")) for fait in cible.get("faits") or []}
    for cite in cites:
        identifiant = str((cite or {}).get("fait") or "").strip()
        if identifiant not in connus:
            raise InferenceRefusee(
                "L'inférence cite un fait qui n'appartient pas à cet écart.",
                code="FAIT_INCONNU",
            )

    divergence = inference.get("divergence")
    attendue = cible.get("divergence")
    if divergence and not attendue:
        raise InferenceRefusee(
            "L'inférence annonce une divergence que le serveur n'a pas détectée.",
            code="DIVERGENCE_INVENTEE",
        )

    #: Les exigences de marché sont **citées**, pas reformulées : le
    #: serveur ne connaît que celles qu'il a proposées.
    exigences_connues = {
        str(exigence.get("id")): exigence
        for exigence in (cible.get("exigences_marche") or [])
        if isinstance(exigence, dict)
    }
    exigences = inference.get("exigences_marche")
    cites_exigences: list[dict[str, str]] = []
    if exigences is not None:
        if not isinstance(exigences, list):
            raise InferenceRefusee(
                "Les exigences de marché citées ne sont pas une liste.",
                code="EXIGENCE_INCONNUE",
            )
        for cite in exigences:
            brut = str((cite or {}).get("exigence") or "").strip()
            identifiant = resoudre_exigence_marche(brut, exigences_connues)
            if identifiant is None:
                raise InferenceRefusee(
                    "L'inférence cite une exigence de marché que le serveur "
                    "n'a pas proposée.",
                    code="EXIGENCE_INCONNUE",
                )
            cites_exigences.append(
                {
                    "id": identifiant,
                    "portee": str((cite or {}).get("portee") or "").strip(),
                    "exigence": str(exigences_connues[identifiant].get("exigence") or ""),
                    "source_url": str(exigences_connues[identifiant].get("source_url") or ""),
                    "source_date": exigences_connues[identifiant].get("source_date"),
                    "importance": str(exigences_connues[identifiant].get("importance") or ""),
                }
            )

    #: Les nouveaux outils sont ceux que le marché a **signalés** : un
    #: outil que le serveur n'a pas vu dans ses sources n'existe pas.
    outils_connus = {
        str(exigence.get("exigence") or "").strip()
        for exigence in exigences_connues.values()
        if str(exigence.get("nature") or "") == "OUTIL"
    }
    nouveaux_outils: list[str] = []
    outils = inference.get("nouveaux_outils")
    if outils is not None:
        if not isinstance(outils, list):
            raise InferenceRefusee(
                "Les nouveaux outils annoncés ne sont pas une liste.",
                code="OUTIL_INCONNU",
            )
        for outil in outils:
            nom = str(outil or "").strip()
            if nom not in outils_connus:
                raise InferenceRefusee(
                    "L'inférence annonce un outil que le marché n'a pas signalé.",
                    code="OUTIL_INCONNU",
                )
            nouveaux_outils.append(nom)

    obsolescence = str(inference.get("obsolescence") or "").strip() or None
    if obsolescence and not cites_exigences:
        raise InferenceRefusee(
            "L'inférence annonce une obsolescence sans citer l'exigence qui "
            "l'établit.",
            code="OBSOLESCENCE_INVENTEE",
        )

    return {
        "texte": str(inference.get("texte") or "").strip(),
        "faits": [
            {
                "id": str((cite or {}).get("fait") or ""),
                "portee": str((cite or {}).get("portee") or "").strip(),
            }
            for cite in cites
        ],
        "divergence": str(divergence).strip() if divergence else None,
        "exigences_marche": cites_exigences,
        "nouveaux_outils": nouveaux_outils,
        "obsolescence": obsolescence,
    }


def verifier_unicite(textes: list[str]) -> None:
    """Refuse deux inférences identiques pour deux écarts différents.

    Une inférence est **spécifique** : elle porte sur son écart, avec ses
    propres faits. Deux écarts qui affichent le même texte affichent en
    réalité la même déduction — c'est donc une production refusée, et non
    un simple défaut de rédaction.
    """
    vus: dict[str, str] = {}
    for texte in textes:
        normalise = " ".join(str(texte or "").split()).lower()
        if not normalise:
            continue
        if normalise in vus:
            raise InferenceRefusee(
                "Deux écarts différents portent la même inférence.",
                code="INFERENCE_IDENTIQUE",
            )
        vus[normalise] = texte


def modele_de(session: Session, run_id: uuid.UUID | None) -> str | None:
    """Modèle **réellement** utilisé par l'exécution d'agent.

    C'est la base qui l'a produit qui le dit : l'interface ne recompose
    jamais un nom de modèle.
    """
    if run_id is None:
        return None
    run = session.get(AgentRun, run_id)
    return run.model if run is not None else None


def appliquer(
    session: Session,
    gap: SkillGap,
    *,
    inference: dict[str, Any],
    cible: dict[str, Any],
    divergence: str | None,
    run_id: uuid.UUID | None,
    model: str | None,
    instant: datetime | None = None,
) -> SkillGap:
    """Applique l'inférence validée à l'écart.

    **Rien d'autre n'est touché** : ni le niveau courant, ni la cible, ni le
    déficit, ni la priorité, ni le statut. L'agent produit un texte, pas une
    décision.
    """
    maintenant = instant or datetime.now(UTC)
    gap.inference = inference["texte"]
    gap.inference_origin = InferenceOrigin.AGENT
    gap.inference_model = model
    gap.inference_at = maintenant
    gap.inference_run_id = run_id
    gap.inference_hash = str(cible.get("id") or "")
    gap.inference_sources = [
        {
            "id": cite["id"],
            "portee": cite["portee"],
        }
        for cite in inference["faits"]
    ]
    gap.inference_market = [
        {
            "id": cite["id"],
            "portee": cite["portee"],
            "exigence": cite["exigence"],
            "source_url": cite["source_url"],
            "source_date": cite["source_date"],
            "importance": cite["importance"],
        }
        for cite in inference.get("exigences_marche") or []
    ]
    gap.inference_divergence = (
        {
            "nature": divergence,
            "texte": TEXTE_DIVERGENCE.get(divergence, divergence),
        }
        if divergence
        else None
    )
    session.flush()
    return gap


def produire(gap: SkillGap) -> str:
    """Inférence stockée d'un écart, pour l'affichage.

    Elle ne renvoie le texte de l'agent que s'il **vient** de l'agent : une
    inférence de règles du serveur laisse la place au repli, qui le dit
    explicitement.
    """
    if gap.inference_origin != InferenceOrigin.AGENT:
        return ""
    return str(gap.inference or "").strip()


def en_cache(gap: SkillGap, empreinte: str) -> bool:
    """Vrai si l'écart porte déjà l'inférence correspondant à son contenu.

    C'est le **cache** de l'analyse quotidienne : un écart dont le contenu
    n'a pas bougé n'est pas renvoyé au modèle.
    """
    return gap.inference_origin == InferenceOrigin.AGENT and str(gap.inference_hash or "") == str(
        empreinte
    )

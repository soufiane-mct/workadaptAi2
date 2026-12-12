"""Provenance des contenus : règle du serveur ou modèle.

Chaque contenu présenté à une personne doit dire **d'où il vient**. Ce
module réunit le calcul d'origine déjà fait par les routes d'origine, afin
qu'une page unique — « Comment sont produits vos résultats » — présente la
provenance de tout le parcours d'un collaborateur sans dupliquer la règle.

La règle est simple, et elle ne se discute pas :

- le **serveur** décide de l'origine ; elle n'est jamais recopiée depuis la
  sortie du modèle ;
- le modèle n'est nommé que s'il a **réellement** produit le contenu ;
- un contenu écrit par les règles du serveur reste étiqueté « règle
  serveur » : il n'est jamais présenté comme une production de modèle ;
- un agent ne décide rien : il rédige, et le serveur garde la main sur le
  barème, les seuils, la correction et l'attestation.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AgentRun, Evaluation, Program, Skill, SkillGap, TrainingRequest
from app.models.enums import EvaluationOrigin, InferenceOrigin, ProgramOrigin
from app.schemas.evaluation import EvaluationOriginOut
from app.schemas.training import ProgramOriginOut

#: Type de contenu dont la provenance est présentée.
PARCOURS = "PARCOURS"
EPREUVE = "EPREUVE"
ECART = "ECART"


@dataclass(frozen=True)
class OrigineContenu:
    """Provenance d'un contenu présenté à un collaborateur."""

    #: Nature du contenu : `PARCOURS`, `EPREUVE` ou `ECART`.
    type: str
    #: Identifiant du contenu.
    reference: uuid.UUID
    #: Titre affiché.
    titre: str
    #: Origine : `DETERMINISTE` (règle serveur) ou `AGENT` (modèle).
    origin: str
    #: Modèle **réellement** utilisé, si le contenu vient d'un agent.
    model: str | None
    #: Version du contenu, quand elle existe.
    version: int | None
    #: Date de production du contenu, quand elle existe.
    generated_at: datetime | None
    #: Libellé lisible, destiné à l'interface.
    libelle: str


def modele_de(session: Session, run_id: uuid.UUID | None) -> str | None:
    """Modèle réellement utilisé par une exécution d'agent.

    L'exécution peut avoir disparu : le contenu, lui, reste valable. Le
    modèle n'est donc nommé que si la trace existe encore — jamais deviné.
    """
    if run_id is None:
        return None
    run = session.get(AgentRun, run_id)
    return run.model if run is not None else None


def programme(session: Session, program: Program) -> ProgramOriginOut:
    """Origine d'un parcours, et modèle qui l'a composé.

    L'origine est une donnée du parcours, pas une promesse d'interface :
    elle vient de la base, et elle est décidée par le serveur.
    """
    model = modele_de(session, program.generator_run_id)
    if program.origin == ProgramOrigin.AGENT:
        libelle = (
            f"Curriculum composé par le modèle {model}"
            if model
            else "Curriculum composé par un agent, validé par le serveur"
        )
    else:
        libelle = "Curriculum écrit par les règles du serveur"
    return ProgramOriginOut(
        origin=program.origin,
        version=program.version,
        generator_run_id=program.generator_run_id,
        model=model,
        libelle=libelle,
    )


def epreuve(
    session: Session,
    item: Evaluation,
    etat: dict[str, Any] | None = None,
) -> EvaluationOriginOut:
    """Origine d'une épreuve, et modèle qui l'a composé.

    Le libellé et le modèle viennent du **serveur** : l'interface ne
    recompose jamais un nom de modèle, et ne peut pas annoncer un modèle
    que la base n'a pas enregistré.

    `etat` porte l'état du travail d'agent, quand la route d'origine en a
    un. Le service ne dépend pas du paquet `app.agents` : la dépendance
    resterait dans le sens des agents vers les services, et non l'inverse.
    """
    model = modele_de(session, item.generator_run_id)
    if item.origin == EvaluationOrigin.AGENT:
        libelle = (
            f"Épreuve composée par le modèle {model}" if model else "Épreuve composée par un agent"
        )
    else:
        libelle = "Épreuve construite par les règles du serveur"
    etat = etat or {}
    return EvaluationOriginOut(
        origin=item.origin,
        version=1,
        model=model,
        label=libelle,
        generated_at=(item.document or {}).get("generatedAt"),
        agent_status=str(etat.get("statut") or "NON_DEMANDE"),
        agent_message=str(etat.get("message") or ""),
    )


def _provenance_parcours(session: Session, employee_id: str) -> list[OrigineContenu]:
    """Provenance des parcours du collaborateur."""
    lignes = session.execute(
        select(Program, TrainingRequest)
        .join(TrainingRequest, TrainingRequest.id == Program.request_id)
        .where(TrainingRequest.employee_id == employee_id)
        .order_by(Program.created_at.desc())
    ).all()
    contenus: list[OrigineContenu] = []
    for program, _demande in lignes:
        origine = programme(session, program)
        contenus.append(
            OrigineContenu(
                type=PARCOURS,
                reference=program.id,
                titre=program.title,
                origin=origine.origin.value,
                model=origine.model,
                version=origine.version,
                generated_at=program.created_at,
                libelle=origine.libelle,
            )
        )
    return contenus


def _provenance_epreuves(session: Session, employee_id: str) -> list[OrigineContenu]:
    """Provenance des épreuves du collaborateur."""
    lignes = session.scalars(
        select(Evaluation)
        .where(Evaluation.employee_id == employee_id)
        .order_by(Evaluation.created_at.desc())
    ).all()
    contenus: list[OrigineContenu] = []
    for item in lignes:
        origine = epreuve(session, item)
        contenu = item.document or {}
        titre = str(contenu.get("title") or contenu.get("titre") or "Épreuve")
        contenus.append(
            OrigineContenu(
                type=EPREUVE,
                reference=item.id,
                titre=titre,
                origin=origine.origin.value,
                model=origine.model,
                version=origine.version,
                generated_at=item.created_at,
                libelle=origine.label,
            )
        )
    return contenus


def _provenance_ecarts(session: Session, employee_id: str) -> list[OrigineContenu]:
    """Provenance des explications d'écart du collaborateur.

    L'explication d'un écart est soit une **règle du serveur**, soit un
    texte rédigé par l'agent analyste à partir des faits fournis. Le
    modèle n'est nommé que dans le second cas, et seulement s'il a
    réellement produit le texte.
    """
    lignes = session.execute(
        select(SkillGap, Skill)
        .join(Skill, Skill.id == SkillGap.skill_id)
        .where(SkillGap.employee_id == employee_id)
        .order_by(SkillGap.detected_at.desc())
    ).all()
    contenus: list[OrigineContenu] = []
    for gap, skill in lignes:
        if gap.inference_origin == InferenceOrigin.AGENT:
            libelle = (
                f"Explication rédigée par le modèle {gap.inference_model}"
                if gap.inference_model
                else "Explication rédigée par un agent, validée par le serveur"
            )
        else:
            libelle = "Explication calculée par les règles du serveur"
        contenus.append(
            OrigineContenu(
                type=ECART,
                reference=gap.id,
                titre=skill.label,
                origin=gap.inference_origin.value,
                model=gap.inference_model,
                version=None,
                generated_at=gap.inference_at or gap.detected_at,
                libelle=libelle,
            )
        )
    return contenus


def contenus_du_collaborateur(session: Session, employee_id: str) -> list[OrigineContenu]:
    """Provenance de **tout** le parcours affiché d'un collaborateur.

    La page « Comment sont produits vos résultats » ne se contente pas
    d'afficher une étiquette : elle nomme le modèle, sa date et la
    version du contenu, pour que la personne puisse contester ce qu'elle
    lit.
    """
    contenus: list[OrigineContenu] = []
    contenus.extend(_provenance_ecarts(session, employee_id))
    contenus.extend(_provenance_parcours(session, employee_id))
    contenus.extend(_provenance_epreuves(session, employee_id))
    return contenus


def resume(contenus: list[OrigineContenu]) -> dict[str, Any]:
    """Répartition des contenus par origine.

    Elle est calculée **sur les données**, jamais conjecturée : c'est le
    décompte exact de ce que la personne a sous les yeux.
    """
    par_origine: dict[str, int] = {}
    for contenu in contenus:
        par_origine[contenu.origin] = par_origine.get(contenu.origin, 0) + 1
    return {
        "total": len(contenus),
        "par_origine": par_origine,
        "produits_par_un_modele": par_origine.get("AGENT", 0),
    }

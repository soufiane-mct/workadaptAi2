"""Contrats du domaine « veille technologique ».

Un signal de veille est une **projection sourcée** d'une exigence de
marché sur les compétences d'un collaborateur. Le contrat sert donc tout
ce qui permet de juger de sa qualité : la source, l'URL, les deux dates —
publication et consultation —, la nature, l'importance, et la pertinence
calculée par le serveur.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class TechSignalOut(BaseModel):
    """Signal de veille, tel que le collaborateur le consomme.

    `relevance` et `relevance_label` sont **décrits par le serveur** :
    l'interface ne recalcule pas la pertinence, elle ne fait que la nommer.
    """

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    employee_id: str
    #: Ce que le marché exige aujourd'hui, formulé par la veille.
    title: str
    #: Pourquoi cette exigence compte.
    summary: str
    #: Source consultée : titre du document, ou fournisseur du registre.
    source: str | None = None
    #: URL de la source — elle est obligatoire côté veille.
    url: str | None = None
    #: Pertinence calculée par le serveur, entre 0 et 1.
    relevance: float
    #: Libellé de la pertinence, selon les seuils du serveur.
    relevance_label: str
    #: Compétence concernée.
    skill_code: str
    skill_label: str
    #: Nature de l'exigence : technologie, cadre, outil, pratique, exigence.
    nature: str
    #: Importance selon le marché : critique, importante, émergente.
    importance: str
    #: Pourquoi cette exigence compte, telle que la veille l'a formulée.
    explicite: str = ""
    #: Titre de la source.
    source_title: str = ""
    #: Date de **publication** de la source.
    source_date: datetime | None = None
    #: Date de **consultation** de la source.
    retrieved_at: datetime | None = None
    #: Date à laquelle le signal a été constaté.
    detected_at: datetime
    #: État du signal : `NOUVEAU`, `ECARTE` ou `PROMU`.
    status: str
    #: Formats de formation recommandés par le serveur.
    suggested_formats: list[str] = Field(default_factory=list)
    #: Vrai si un écart existe déjà sur la compétence concernée.
    has_gap: bool = False
    #: Exigence de marché à l'origine du signal.
    market_requirement_id: UUID | None = None

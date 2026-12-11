"""Entreprise cliente : l'unité de cloisonnement des données.

Le produit est vendu **mono-entreprise** : une installation appartient à une
seule entreprise, et cette table n'en contient donc qu'une ligne. Elle
existe pour que le schéma soit prêt à en accueillir plusieurs sans que
chaque donnée métier ait à porter une référence en dur.

Cette table n'est **pas** cloisonnée : c'est le registre des entreprises,
pas la donnée d'une entreprise. Sans elle, on ne pourrait pas nommer
l'organisation courante — et une organisation est précisément ce qui
cloisonne.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPrimaryKeyMixin


class Organization(Base, UUIDPrimaryKeyMixin):
    """Entreprise cliente."""

    __tablename__ = "organizations"
    __table_args__ = (UniqueConstraint("slug", name="uq_organizations_slug"),)

    #: Identifiant court, stable et lisible : il figure dans les traces
    #: et dans la documentation d'exploitation.
    slug: Mapped[str] = mapped_column(String(64), nullable=False)
    #: Nom affiché de l'entreprise.
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<Organization {self.slug}>"

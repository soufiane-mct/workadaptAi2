"""Consentement IA distinct : transfert vers le fournisseur Groq (hors UE).

Le V1 emploie **trois** consentements séparés, et celui-ci est le
troisième : l'autorisation de transférer des données vers un fournisseur
de génération IA.

Pourquoi un consentement **distinct** :

- le consentement de collecte (`collect`) porte sur l'activité du poste ;
- le consentement de partage (`share_with_supervisor`) porte sur la
  visibilité par l'encadrant ;
- le consentement IA porte sur un **transfert vers un tiers**, Groq, situé
  hors Union européenne, avec une politique de conservation que l'on ne
  peut pas garantir tant que la rétention zéro n'est pas prouvée.

Les confondre reviendrait à faire dépendre le transfert IA d'un clic
destiné à autre chose. Le retrait de ce consentement est donc
**immédiat** : les travaux d'agents en attente sont annulés, et le worker
refuse tout appel sortant.

La migration est **additive et réversible** : elle ajoute une colonne,
sans rien effacer ni réécrire. La valeur par défaut est `False` : aucun
transfert n'est autorisé tant que le collaborateur ne l'a pas demandé.

Usage :

    python -m alembic upgrade head
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c4d5e6f70812"
down_revision = "b8c9d0e1f203"
branch_labels = None
depends_on = None

#: Colonnes porteuses du nouveau consentement.
COLONNES = ("consents", "consent_events")


def upgrade() -> None:
    """Ajoute la colonne `ai_transfer` aux deux tables de consentement.

    La colonne est **non nulle** et vaut `False` par défaut : une ligne
    créée sans mention explicite du consentement IA ne vaut donc pas
    autorisation de transférer.
    """
    for table in COLONNES:
        op.add_column(
            table,
            sa.Column(
                "ai_transfer",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
                comment="Transfert vers le fournisseur IA (Groq, hors UE) autorise",
            ),
        )


def downgrade() -> None:
    """Retire la colonne `ai_transfer`.

    Le retrait est destructif pour l'information qu'elle porte : les
    consentements IA accordés sont perdus. C'est le comportement attendu
    d'un retour arrière — le serveur redevient cohérent avec le schéma
    précédent.
    """
    for table in COLONNES:
        op.drop_column(table, "ai_transfer")

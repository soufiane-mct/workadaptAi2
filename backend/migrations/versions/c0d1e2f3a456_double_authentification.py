"""Double authentification : secret TOTP chiffré, activation et journal.

Le lot T9 ajoute quatre colonnes à `users` :

- `mfa_secret` — le secret TOTP, **chiffré** au repos. Une fuite de la base
  ne donne pas immédiatement les codes ;
- `mfa_enabled` — le second facteur est-il actif ? Vaut `False` par
  défaut : aucun compte n'est protégé sans action de sa part ;
- `mfa_enrolled_at` — date d'activation ;
- `mfa_last_verified_at` — dernière vérification réussie ;
- `mfa_last_code_hash` — empreinte du dernier code accepté. Elle empêche
  le rejeu d'un code déjà utilisé, y compris dans la fenêtre de tolérance.

La migration est **additive et réversible** : rien n'est effacé, rien
n'est réécrit. Les comptes existants ont un second facteur inactif : le
reste du produit n'est donc pas perturbé.

Usage :
    python -m alembic upgrade head
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c0d1e2f3a456"
down_revision = "b9c0d1e2f345"
branch_labels = None
depends_on = None

#: Colonnes ajoutées à la table `users`.
COLONNES = (
    "mfa_secret",
    "mfa_enabled",
    "mfa_enrolled_at",
    "mfa_last_verified_at",
    "mfa_last_code_hash",
)


def upgrade() -> None:
    """Ajoute les colonnes de double authentification aux comptes."""
    op.add_column(
        "users",
        sa.Column(
            "mfa_secret",
            sa.String(length=512),
            nullable=True,
            comment="Secret TOTP chiffre au repos",
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "mfa_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
            comment="Second facteur actif",
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "mfa_enrolled_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Activation du second facteur",
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "mfa_last_verified_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Derniere verification reussie",
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "mfa_last_code_hash",
            sa.String(length=64),
            nullable=True,
            comment="Empreinte du dernier code utilise",
        ),
    )


def downgrade() -> None:
    """Retire les colonnes de double authentification.

    Le retour arrière est destructif pour les enrollements : les comptes
    qui avaient activé leur second facteur redeviennent des comptes à un
    seul facteur. C'est le comportement attendu d'un retour arrière — le
    serveur redevient cohérent avec le schéma précédent.
    """
    for colonne in COLONNES:
        op.drop_column("users", colonne)

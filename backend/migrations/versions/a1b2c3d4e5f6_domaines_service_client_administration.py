"""Domaines professionnels supplementaires : service client et administration.

Cette migration elargit la **contrainte de domaine** du profil collaborateur
aux deux domaines manquants du catalogue professionnel :

- `CUSTOMER_SERVICE` — relation et service client ;
- `ADMINISTRATION` — gestion administrative.

Aucune ligne n'est modifiee, aucune colonne n'est supprimee : seule la
contrainte `CHECK` est recreee avec les deux valeurs supplementaires. La
migration est donc **additive et reversible** : la contrainte d'origine est
retablie a la downgrade.

Usage :
    python -m alembic upgrade head
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a1b2c3d4e5f6"
down_revision = "e2f3a4b567c8"
branch_labels = None
depends_on = None

#: Contrainte porteuse des valeurs de domaine du profil collaborateur.
#:
#: Alembic applique la convention de nommage `ck_%(table_name)s_%(constraint_name)s`
#: : le nom transmis est donc le suffixe, `employee_domain`.
CONTRAINTE = "employee_domain"

#: Domaines complets du catalogue professionnel.
DOMAINES = (
    "DEV",
    "DATA_AI",
    "ECOMMERCE",
    "AUDIT_QUALITY",
    "MARKETING",
    "RH",
    "FINANCE",
    "DESIGN",
    "CUSTOMER_SERVICE",
    "ADMINISTRATION",
    "OTHER",
)


def _contrainte(valeurs: tuple[str, ...]) -> str:
    """Contrainte CHECK de la liste des domaines autorisés."""
    liste = ", ".join(f"'{valeur}'" for valeur in valeurs)
    return f"{CONTRAINTE} CHECK (domain IN ({liste}))"
    """Elargit la liste des domaines professionnels acceptes."""
def upgrade() -> None:
    """Elargit la liste des domaines professionnels acceptes."""
    op.drop_constraint(CONTRAINTE, "employee_profiles", type_="check")
    op.create_check_constraint(
        CONTRAINTE,
        "employee_profiles",
        sa.text(f"domain IN ({', '.join(repr(valeur) for valeur in DOMAINES)})"),
    )


def downgrade() -> None:
    """Rétablit la liste de domaines précédente.

    Les profils qui portent déjà l'un des deux nouveaux domaines sont
    ramenés sur `OTHER` : la contrainte d'origine ne les accepte pas, et
    aucune donnée n'est perdue par ailleurs.
    """
    op.execute(
        sa.text(
            "UPDATE employee_profiles "
            "SET domain = 'OTHER' "
            "WHERE domain IN ('CUSTOMER_SERVICE', 'ADMINISTRATION')"
        )
    )
    op.drop_constraint(CONTRAINTE, "employee_profiles", type_="check")
    anciens = tuple(valeur for valeur in DOMAINES if valeur not in ("CUSTOMER_SERVICE", "ADMINISTRATION"))
    op.create_check_constraint(
        CONTRAINTE,
        "employee_profiles",
        sa.text(f"domain IN ({', '.join(repr(valeur) for valeur in anciens)})"),
    )

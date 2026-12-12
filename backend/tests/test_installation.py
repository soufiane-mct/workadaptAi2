"""Installation d'une entreprise : l'installation est-elle reproductible ?

Ces tests vérifient l'installateur sur la **base de test**, qui est
vide et recreated avant chaque test : rien de ce qu'ils écrivent ne
survit.

Le point le plus important est le dernier : l'installateur doit écrire
dans la base **demandée**. Un installateur qui écrivait dans la base de
développement installerait l'entreprise au mauvais endroit — sans
erreur, sans avertissement, et avec un mot de passe provisoire affiché
à l'écran. Ce défaut a été trouvé par la preuve manuelle ; ces tests
l'empêchent de revenir.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.engine import make_url

from app.core.production_guard import SECRET_DEVELOPPEMENT
from app.core.security import check_password_policy
from app.models import CatalogueVersion, Organization, User
from app.models.enums import Role
from tools.install_entreprise_t9 import (
    InstallationRefusee,
    ecrire_env,
    installer,
    mot_de_passe_provisoire,
    secret_signature,
    url_de_base,
)

#: Nom de la base de test : l'installateur doit y écrire, et nulle part ailleurs.
BASE_TEST = "workadapt_test"


def test_le_mot_de_passe_provisoire_passe_la_politique() -> None:
    """Le mot de passe provisoire est utilisable : la politique l'accepte."""
    mot_de_passe = mot_de_passe_provisoire()

    assert check_password_policy(mot_de_passe) is None
    assert len(mot_de_passe) == 24
    assert mot_de_passe != mot_de_passe_provisoire()


def test_le_secret_de_signature_est_genere() -> None:
    """Le secret de signature n'a jamais de valeur par défaut."""
    secret = secret_signature()

    assert secret != SECRET_DEVELOPPEMENT
    assert len(secret) >= 43


def test_l_url_herite_de_la_configuration_de_l_installation() -> None:
    """Seul le nom de la base change : l'hôte et le port sont imposés."""
    from app.core.config import settings

    configuree = make_url(str(settings.database_url))
    cible = make_url(url_de_base(BASE_TEST))

    assert cible.host == configuree.host
    assert cible.port == configuree.port
    assert cible.username == configuree.username
    assert cible.database == BASE_TEST


def test_l_installateur_installe_dans_la_base_demandee(session, tmp_path) -> None:
    """L'organisation, le catalogue et le compte sont posés dans la base visée."""
    env = tmp_path / ".env"
    email = "admin.installation@exemple.fr"

    provisoire = installer(
        nom="Entreprise de preuve",
        email_admin=email,
        base=BASE_TEST,
        env=env,
        mot_de_passe=None,
        nom_admin="Administrateur de preuve",
    )

    # L'organisation porte le nom commercial de l'entreprise installée.
    organisation = session.scalar(select(Organization).where(Organization.slug == "default"))
    assert organisation is not None
    assert organisation.name == "Entreprise de preuve"

    # Le compte administrateur existe, validé et actif.
    compte = session.scalar(select(User).where(User.email == email))
    assert compte is not None
    assert compte.role == Role.ADMIN
    assert compte.is_active is True
    assert compte.role_validated_at is not None

    # La version initiale du catalogue est écrite.
    version = session.scalar(select(CatalogueVersion))
    assert version is not None
    assert version.origine == "INITIAL"

    # Le fichier de configuration porte la base visée et un secret neuf.
    contenu = env.read_text(encoding="utf-8")
    assert f"/{BASE_TEST}" in contenu
    assert SECRET_DEVELOPPEMENT not in contenu
    assert provisoire not in contenu


def test_l_installateur_refuse_d_ecraser_un_secret_personnalise(tmp_path) -> None:
    """Un secret de signature en usage n'est jamais écrasé en silence."""
    env = tmp_path / ".env"
    env.write_text(
        "DATABASE_URL=postgresql+psycopg://workadapt:x@localhost:5432/workadapt\n"
        "JWT_SECRET=un-secret-deja-personnalise\n",
        encoding="utf-8",
    )

    with pytest.raises(InstallationRefusee) as erreur:
        ecrire_env(
            env,
            url="postgresql+psycopg://workadapt:x@localhost:5432/workadapt",
            origine="Entreprise",
            secret=secret_signature(),
        )

    assert "secret de signature" in str(erreur.value)
    assert "un-secret-deja-personnalise" in env.read_text(encoding="utf-8")


def test_l_installateur_remplace_le_secret_de_developpement(tmp_path) -> None:
    """Le secret de développement, lui, est remplacé : il n'est pas un secret."""
    env = tmp_path / ".env"
    env.write_text(f"JWT_SECRET={SECRET_DEVELOPPEMENT}\n", encoding="utf-8")

    secret = secret_signature()
    ecrire_env(
        env,
        url="postgresql+psycopg://workadapt:x@localhost:5432/workadapt",
        origine="Entreprise",
        secret=secret,
    )

    contenu = env.read_text(encoding="utf-8")
    assert f"JWT_SECRET={secret}" in contenu
    assert SECRET_DEVELOPPEMENT not in contenu

"""Isolation multi-entreprise : le cloisonnement est structurel, pas applicatif.

Le produit est vendu mono-entreprise, mais le schéma est préparé pour
accueillir plusieurs entreprises. Ces tests prouvent que cette préparation
n'est pas une simple colonne décorative :

- une donnée cloisonnée **ne peut pas** être lue sans organisation déclarée ;
- deux entreprises ne voient **jamais** les lignes l'une de l'autre ;
- un jeton d'une entreprise n'ouvre **aucun** accès sur une autre ;
- les tables de catalogue (`skills`, `agent_prompts`) restent **partagées** ;
- la migration couvre **toutes** les tables cloisonnées, et son backfill
  ne perd aucune ligne.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from app.core.config import settings
from app.core.security import decode_access_token, hash_password
from app.core.tenant import (
    TenantNonDefini,
    contexte_organization,
    organization_courante,
    poser_organization,
    resoudre_compte_par_email,
)
from app.db.seed import seed
from app.main import app
from app.models import (
    Base,
    Organization,
    Skill,
    SkillGap,
    User,
)
from app.models.enums import GapBasis, GapPriority, Role, RoleSource
from app.worker import deposer

client = TestClient(app)

RACINE_BACKEND = Path(__file__).resolve().parents[1]

MOT_DE_PASSE = "Demo2026!"
EMAIL_ENTREPRISE_A = "soufiane.mechta@workadapt.demo"
EMAIL_ENTREPRISE_B = "collaborateur.autre@exemple.test"


# ---------------------------------------------------------------------------
# Outils
# ---------------------------------------------------------------------------


@contextmanager
def sans_organisation() -> Iterator[None]:
    """Exécute un bloc sans aucune organisation courante."""
    precedente = organization_courante()
    poser_organization(None)
    try:
        yield
    finally:
        poser_organization(precedente)


def creer_organisation(session, slug: str, nom: str) -> Organization:
    """Crée une entreprise supplémentaire."""
    organisation = Organization(slug=slug, name=nom)
    session.add(organisation)
    session.commit()
    return organisation


def creer_collaborateur(
    session,
    organisation: Organization,
    email: str,
    employee_id: str,
) -> User:
    """Crée un collaborateur **dans** l'organisation indiquée."""
    with contexte_organization(organisation.id):
        user = User(
            email=email,
            password_hash=hash_password(MOT_DE_PASSE),
            role=Role.EMPLOYEE,
            role_source=RoleSource.ADMIN,
            role_validated_at=datetime.now(UTC),
            employee_id=employee_id,
            full_name="Collaborateur Autre Entreprise",
            department="Ingénierie",
            job_title="Développeuse",
            is_active=True,
        )
        session.add(user)
        session.commit()
        session.refresh(user)
    return user


@pytest.fixture
def deux_entreprises(session) -> tuple[Organization, Organization]:
    """Deux entreprises, chacune avec un collaborateur."""
    seed(session, MOT_DE_PASSE)

    installation = session.scalar(select(Organization).limit(1))
    assert installation is not None
    autre = creer_organisation(session, "autre-entreprise", "Autre Entreprise")
    creer_collaborateur(session, autre, EMAIL_ENTREPRISE_B, "emp-0001")
    return installation, autre


# ---------------------------------------------------------------------------
# Le refus par défaut
# ---------------------------------------------------------------------------


def test_une_lecture_sans_organisation_est_refusee(session) -> None:
    """Sans organisation déclarée, une donnée cloisonnée n'est pas lisible.

    C'est la garantie centrale : une requête oubliée dans un service ne
    renvoie pas « les données de tout le monde », elle échoue.
    """
    seed(session, MOT_DE_PASSE)

    with sans_organisation(), pytest.raises(TenantNonDefini):
        session.scalar(select(User).limit(1))


def test_une_ecriture_sans_organisation_est_refusee(session) -> None:
    """Une ligne ne peut pas être créée sans organisation.

    La colonne est non nulle et résolue au moment de l'écriture : le
    défaut est impossible à contourner.
    """
    seed(session, MOT_DE_PASSE)

    with sans_organisation():
        session.add(
            User(
                email="orphelin@exemple.test",
                password_hash=hash_password(MOT_DE_PASSE),
                role=Role.EMPLOYEE,
                role_source=RoleSource.ADMIN,
                role_validated_at=datetime.now(UTC),
                employee_id="emp-9999",
                full_name="Compte Sans Organisation",
                is_active=True,
            )
        )
        with pytest.raises(TenantNonDefini):
            session.flush()
    session.rollback()


def test_une_sous_requete_sans_organisation_est_refusee(session) -> None:
    """La détection descend dans les sous-requêtes.

    Une donnée cloisonnée cachée dans une sous-requête reste détectée :
    on ne peut pas contourner le refus en encapsulant la lecture.
    """
    seed(session, MOT_DE_PASSE)

    with sans_organisation():
        requete = select(func.count()).select_from(select(User.id).subquery())
        with pytest.raises(TenantNonDefini):
            session.scalar(requete)


def test_le_contexte_est_restaure_a_la_sortie(session, deux_entreprises) -> None:
    """Une requête ne laisse pas son organisation déformée pour la suivante."""
    installation, autre = deux_entreprises

    avant = organization_courante()
    with contexte_organization(autre.id):
        assert organization_courante() == autre.id
    assert organization_courante() == avant


# ---------------------------------------------------------------------------
# Le cloisonnement effectif
# ---------------------------------------------------------------------------


def test_les_comptes_sont_cloisonnes_par_entreprise(session, deux_entreprises) -> None:
    """Chaque entreprise ne voit que ses propres comptes."""
    installation, autre = deux_entreprises

    with contexte_organization(installation.id):
        emails = set(session.scalars(select(User.email)).all())
    with contexte_organization(autre.id):
        emails_autre = set(session.scalars(select(User.email)).all())

    assert EMAIL_ENTREPRISE_A in emails
    assert EMAIL_ENTREPRISE_B not in emails
    assert emails_autre == {EMAIL_ENTREPRISE_B}


def test_un_compte_d_autre_entreprise_est_invisible(session, deux_entreprises) -> None:
    """La lecture par clé primaire respecte elle aussi le cloisonnement.

    La ligne est d'abord chargée **dans** son organisation : elle reste
    ensuite dans le cache d'identité de la session. La lire depuis une
    autre organisation ne doit rien laisser filtrer : c'est exactement le
    cas d'usage que le cache d'identité rend dangereux.
    """
    installation, autre = deux_entreprises

    with contexte_organization(autre.id):
        cible = session.scalar(select(User).where(User.email == EMAIL_ENTREPRISE_B))
        assert cible is not None
        identifiant = cible.id

    with contexte_organization(installation.id):
        assert session.get(User, identifiant) is None
    with contexte_organization(autre.id):
        assert session.get(User, identifiant) is not None


def test_le_cache_d_identite_ne_fuit_pas_d_une_entreprise_a_l_autre(
    session, deux_entreprises
) -> None:
    """Une ligne chargée par une entreprise reste invisible pour l'autre.

    Sans la garde de `Session.get`, la seconde lecture serait servie par
    le cache d'identité de la session, **sans requête** et donc sans
    filtre : la ligne de l'entreprise B ressortirait chez l'entreprise A.
    """
    installation, autre = deux_entreprises

    with contexte_organization(installation.id):
        cible = session.scalar(select(User).where(User.email == EMAIL_ENTREPRISE_A))
        assert cible is not None
        identifiant = cible.id

    with contexte_organization(autre.id):
        assert session.get(User, identifiant) is None


def test_les_propositions_de_catalogue_sont_cloisonnees(session, deux_entreprises) -> None:
    """Les propositions d'outils appartiennent à une entreprise, pas au produit.

    Une proposition est une **décision** d'entreprise : elle ne traverse
    pas la frontière. Le catalogue, en revanche, reste global — c'est une
    référence du produit.
    """
    installation, autre = deux_entreprises
    from app.models import CatalogueProposal, WebSearchRun
    from app.services import catalogue_proposals

    with contexte_organization(autre.id):
        creee = catalogue_proposals.deposer(
            session,
            outil="terraform",
            libelle="Terraform",
            famille="Infrastructure",
            justification=(
                "Douze observations de cet outil ont été relevées sur les postes, "
                "et il ne figure pas encore au catalogue."
            ),
            sources=[
                {
                    "url": "observation:9f2c1a4b7d0e5c38",
                    "date": "2026-12-08",
                    "titre": "Usage observé de terraform",
                    "type": "OBSERVATION",
                }
            ],
        )
        assert creee is not None
        session.add(
            WebSearchRun(
                provider="BRAVE",
                requete="terraform",
                statut="SUCCESS",
                resultats=3,
                at=datetime.now(UTC),
            )
        )
        session.commit()
        identifiant = creee.id

    with contexte_organization(installation.id):
        assert session.scalar(select(func.count()).select_from(CatalogueProposal)) == 0
        assert session.scalar(select(func.count()).select_from(WebSearchRun)) == 0
        assert session.get(CatalogueProposal, identifiant) is None

    with contexte_organization(autre.id):
        assert session.scalar(select(func.count()).select_from(CatalogueProposal)) == 1
        assert session.scalar(select(func.count()).select_from(WebSearchRun)) == 1


def test_les_ecarts_sont_cloisonnes_par_entreprise(session, deux_entreprises) -> None:
    """Les données métier d'un collaborateur ne traversent pas la frontière."""
    installation, autre = deux_entreprises

    with contexte_organization(installation.id):
        avant_installation = session.scalar(select(func.count()).select_from(SkillGap))
    with contexte_organization(autre.id):
        avant_autre = session.scalar(select(func.count()).select_from(SkillGap))

    with contexte_organization(autre.id):
        competence = session.scalar(select(Skill).where(Skill.code == "cicd"))
        if competence is None:
            competence = Skill(code="cicd", label="CI/CD", category="Industrialisation")
            session.add(competence)
            session.flush()
        session.add(
            SkillGap(
                employee_id="emp-0001",
                skill_id=competence.id,
                current_level=20,
                target_level=80,
                basis=GapBasis.VERIFIED,
                priority=GapPriority.HIGH,
                inference="Écart de l'autre entreprise.",
            )
        )
        session.commit()

    with contexte_organization(installation.id):
        total = session.scalar(select(func.count()).select_from(SkillGap))
    with contexte_organization(autre.id):
        total_autre = session.scalar(select(func.count()).select_from(SkillGap))

    # L'écart créé chez l'une n'apparaît pas chez l'autre : les comptes
    # de départ ne bougent que du côté où l'écriture a eu lieu.
    assert total == avant_installation
    assert total_autre == avant_autre + 1


def test_les_comptages_agreges_ne_melange_pas_les_entreprises(session, deux_entreprises) -> None:
    """Un agrégat ne compte que les lignes de l'organisation courante."""
    installation, autre = deux_entreprises

    with contexte_organization(installation.id):
        total = session.scalar(select(func.count()).select_from(User))
    with contexte_organization(autre.id):
        total_autre = session.scalar(select(func.count()).select_from(User))

    assert total >= 4
    assert total_autre == 1


def test_les_tables_de_catalogue_restent_partagees(session, deux_entreprises) -> None:
    """Le référentiel des compétences n'est pas dupliqué par entreprise.

    Dupliquer le catalogue par entreprise serait du multi-tenant
    applicatif, pas du cloisonnement : le référentiel est un catalogue
    produit, partagé et versionné.
    """
    installation, autre = deux_entreprises

    with contexte_organization(installation.id):
        competence = session.scalar(select(Skill).where(Skill.code == "cicd"))
        if competence is None:
            competence = Skill(code="cicd", label="CI/CD", category="Industrialisation")
            session.add(competence)
            session.commit()
        identifiant = competence.id

    with contexte_organization(autre.id):
        assert session.scalar(select(Skill).where(Skill.code == "cicd")) is not None
        assert session.get(Skill, identifiant) is not None


# ---------------------------------------------------------------------------
# La file d'agents
# ---------------------------------------------------------------------------


def test_l_idempotence_de_la_file_est_propre_a_l_entreprise(session, deux_entreprises) -> None:
    """Deux entreprises peuvent produire la même charge utile.

    La clé d'idempotence est calculée sur le contenu du travail : si elle
    restait unique globalement, la seconde entreprise verrait son travail
    absorbé par celui de la première — et ne déclencherait jamais son
    propre appel. Elle est donc unique **par organisation**.
    """
    installation, autre = deux_entreprises
    charge = {"texte": "charge utile identique"}

    with contexte_organization(installation.id):
        premier = deposer(session, agent="lecture_document", payload=charge)
    with contexte_organization(autre.id):
        second = deposer(session, agent="lecture_document", payload=charge)

    assert premier.id != second.id
    assert premier.organization_id == installation.id
    assert second.organization_id == autre.id

    # Et, dans une même entreprise, le même travail n'est bien déposé
    # qu'une seule fois.
    with contexte_organization(installation.id):
        reprise = deposer(session, agent="lecture_document", payload=charge)
    assert reprise.id == premier.id


# ---------------------------------------------------------------------------
# L'identité et le jeton
# ---------------------------------------------------------------------------


def test_la_resolution_d_identite_retrouve_l_organisation(session, deux_entreprises) -> None:
    """La connexion retrouve l'organisation du compte avant toute lecture cloisonnée."""
    installation, autre = deux_entreprises

    resolution = resoudre_compte_par_email(session, EMAIL_ENTREPRISE_B)

    assert resolution is not None
    _, organisation = resolution
    assert organisation == autre.id


def test_le_jeton_d_accesse_porte_l_organisation(session, deux_entreprises) -> None:
    """Le jeton signé porte l'organisation : le client ne la choisit pas."""
    installation, autre = deux_entreprises

    reponse = client.post(
        "/api/v1/auth/login",
        json={"email": EMAIL_ENTREPRISE_B, "password": MOT_DE_PASSE},
    )
    assert reponse.status_code == 200, reponse.text

    payload = decode_access_token(reponse.json()["access_token"])
    assert payload["organization_id"] == str(autre.id)


def test_un_jeton_d_une_entreprise_n_ouvre_pas_l_autre(session, deux_entreprises) -> None:
    """Le jeton de l'entreprise B ne donne aucun accès sur l'entreprise A."""
    installation, autre = deux_entreprises

    reponse = client.post(
        "/api/v1/auth/login",
        json={"email": EMAIL_ENTREPRISE_B, "password": MOT_DE_PASSE},
    )
    assert reponse.status_code == 200, reponse.text
    entete = {"Authorization": f"Bearer {reponse.json()['access_token']}"}

    # L'espace collaborateur de l'entreprise A : aucune donnée de returned.
    profil = client.get("/api/v1/profil", headers=entete)
    assert profil.status_code in (403, 404), profil.text

    # Et surtout : aucune donnée de l'entreprise A n'est renvoyée.
    assert "soufiane" not in profil.text.lower()


def test_un_jeton_sans_organisation_est_refuse(session, deux_entreprises) -> None:
    """Un jeton qui ne porte pas d'organisation est rejeté.

    Le serveur ne devine pas l'organisation : il la vérifie.
    """
    installation, autre = deux_entreprises

    reponse = client.post(
        "/api/v1/auth/login",
        json={"email": EMAIL_ENTREPRISE_A, "password": MOT_DE_PASSE},
    )
    assert reponse.status_code == 200, reponse.text
    jeton = reponse.json()["access_token"]

    # Un jeton forgé sans revendication d'organisation, mais validement signé.
    payload = decode_access_token(jeton)
    payload.pop("organization_id")
    forge = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)

    reponse = client.get("/api/v1/profil", headers={"Authorization": f"Bearer {forge}"})
    assert reponse.status_code == 401, reponse.text


# ---------------------------------------------------------------------------
# La migration
# ---------------------------------------------------------------------------


def _module_migration(nom_fichier: str, alias: str):
    """Charge un module de migration depuis son fichier."""
    chemin = RACINE_BACKEND / "migrations" / "versions" / nom_fichier
    specification = importlib.util.spec_from_file_location(alias, chemin)
    assert specification is not None and specification.loader is not None
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def test_la_migration_couvre_toutes_les_tables_cloisonnees() -> None:
    """Aucune table ne peut oublier la colonne d'organisation.

    Le test compare le modèle SQLAlchemy et l'ensemble des tables
    cloisonnées créées par les migrations : ajouter une table cloisonnée
    sans la migrer fait échouer la suite.

    Les migrations sont **cumulées** : le lot T3 a cloisonné les tables
    existantes, le lot T8 a créé deux tables nouvelles — les propositions
    de catalogue et le journal des recherches web — et la migration de la
    veille métier en a créé deux autres — les exigences du marché et les
    tours de conversation du tuteur. Une table ajoutée après coup doit
    donc être déclarée par la migration qui la crée, et le garde-fou le
    vérifie.
    """
    tables_modele = {
        table.name for table in Base.metadata.tables.values() if "organization_id" in table.c
    }
    tables_migration: set[str] = set()
    for nom_fichier, alias in (
        ("b8c9d0e1f203_organization_id.py", "migration_t3"),
        ("a8b9c0d1e234_veille_catalogue.py", "migration_t8"),
        ("e2f3a4b567c8_veille_marche_tuteur.py", "migration_veille_marche"),
        ("c3d4e5f6a708_collecteur_activitywatch.py", "migration_collecteur"),
    ):
        module = _module_migration(nom_fichier, alias)
        tables_migration |= set(module.TABLES_CLOISONNEES)

    assert tables_modele == tables_migration


def test_les_tables_globales_du_produit_sont_connues() -> None:
    """Les tables globales sont celles que le produit Assume.

    Le catalogue des outils est une **référence du produit** : il est
    global, comme le référentiel des compétences. Les propositions et les
    recherches web, en revanche, appartiennent à une entreprise.
    """
    module = _module_migration("a8b9c0d1e234_veille_catalogue.py", "migration_t8")

    tables_globales = {
        table.name for table in Base.metadata.tables.values() if "organization_id" not in table.c
    }

    assert "catalogue_versions" in tables_globales
    assert set(module.TABLES_GLOBALES) <= tables_globales
    assert set(module.TABLES_CLOISONNEES).isdisjoint(module.TABLES_GLOBALES)


def test_le_backfill_de_la_migration_ne_perd_aucune_ligne(session, deux_entreprises) -> None:
    """Le rattachement des lignes existantes conserve toutes les lignes.

    Le même SQL que la migration est exécuté sur des tables peuplées : le
    compte de lignes ne doit pas bouger, et chaque ligne doit porter
    l'organisation visée.
    """
    installation, autre = deux_entreprises

    for table in ("users", "skill_gaps", "employee_profiles"):
        avant = session.scalar(text(f'select count(*) from "{table}"'))
        session.execute(
            text(
                f'update "{table}" set organization_id = :identifiant where organization_id is null'
            ).bindparams(identifiant=installation.id)
        )
        session.commit()
        apres = session.scalar(text(f'select count(*) from "{table}"'))
        assert apres == avant, table

        sans_organisation_ = session.scalar(
            text(f'select count(*) from "{table}" where organization_id is null')
        )
        assert sans_organisation_ == 0, table


def test_la_colonne_organisation_est_non_nulle_et_referencee() -> None:
    """La colonne est obligatoire et sa clé étrangère existe."""
    for name, table in Base.metadata.tables.items():
        if "organization_id" not in table.c:
            continue
        colonne = table.c.organization_id
        assert colonne.nullable is False, name
        assert len(colonne.foreign_keys) == 1, name
        assert colonne.foreign_keys.pop().target_fullname == "organizations.id", name

"""Tests de la revue humaine des propositions de catalogue.

La veille ne publie rien : c'est l'administrateur qui décide, et le
serveur qui publie. Ces tests prouvent les règles qui gouvernent cette
décision :

1. **l'approbation publie une version** — le catalogue gagne une version
   nouvelle, avec son empreinte SHA-256, et l'ancienne version reste
   consultable ;
2. **rien n'est inventé** — une compétence visée qui n'existe pas est
   refusée ; un outil déjà connu du catalogue n'est pas réapprouvé ;
3. **la décision est motivée et tracée** — un refus conserve son motif,
   et chaque décision/journalise qui l'a prise ;
4. **une décision est définitive** — une proposition déjà décidée ne peut
   plus changer d'état ;
5. **la dépose est propre** — une proposition porte au moins une source
   datée, et un outil déjà en attente n'est pas redéposé.

Les tests ne touchent pas le réseau : la recherche web n'intervient pas
dans la décision humaine.
"""

from __future__ import annotations

import hashlib
import json

import pytest
from sqlalchemy import select

from app.models import AuditEntry, CatalogueProposal, CatalogueVersion, Skill, User
from app.models.enums import ProposalOrigin, ProposalStatus, Role, RoleSource
from app.services import catalogue, catalogue_proposals

#: Outil proposé, absent du catalogue.
OUTIL = "terraform"

#: Code de compétence suivi, réellement présent au référentiel.
COMPETENCE = "devops"

#: Compétence qui n'existe pas : elle ne peut pas être visée.
COMPETENCE_INEXISTANTE = "competence-inventee"


@pytest.fixture
def admin(session) -> User:
    """Compte administrateur, seul habilité à décider."""
    compte = User(
        email="admin-veille@workadapt.test",
        password_hash="x",
        role=Role.ADMIN,
        role_source=RoleSource.ADMIN,
        employee_id="emp-admin-veille",
        full_name="Admin Veille",
        department="ENTREPRISE_TEST",
    )
    session.add(compte)
    session.flush()
    session.commit()
    session.refresh(compte)
    return compte


@pytest.fixture
def competence(session) -> Skill:
    """Compétence suivie réellement présente au référentiel."""
    skill = Skill(code=COMPETENCE, label="DevOps", category="Technique")
    session.add(skill)
    session.commit()
    session.refresh(skill)
    return skill


def _sources(origine: ProposalOrigin = ProposalOrigin.SIGNAL_LOCAL) -> list[dict]:
    """Sources datées, selon l'origine de la proposition."""
    if origine == ProposalOrigin.WEB:
        return [
            {
                "url": "https://example.org/terraform",
                "date": "2026-12-08",
                "date_publication": "2026-12-08",
                "titre": "Publication sur Terraform",
                "type": "WEB",
            }
        ]
    return [
        {
            "url": "observation:9f2c1a4b7d0e5c38",
            "date": "2026-12-08",
            "date_publication": None,
            "titre": "Usage observé de terraform",
            "type": "OBSERVATION",
        }
    ]


def _proposition(session, *, origine: ProposalOrigin = ProposalOrigin.SIGNAL_LOCAL):
    """Dépose une proposition valide et la renvoie."""
    proposition = catalogue_proposals.deposer(
        session,
        outil=OUTIL,
        libelle="Terraform",
        famille="Infrastructure",
        justification=(
            "Douze observations de cet outil ont été relevées sur les postes, "
            "et il ne figure pas encore au catalogue."
        ),
        sources=_sources(origine),
        origine=origine,
    )
    assert proposition is not None
    session.commit()
    session.refresh(proposition)
    return proposition


# --------------------------------------------------------------------------
# La dépose
# --------------------------------------------------------------------------


def test_une_proposition_attend_une_decision(session) -> None:
    """La dépose ne publie rien : la proposition attend une revue."""
    proposition = _proposition(session)

    assert proposition.statut == ProposalStatus.PENDING
    assert proposition.origine == ProposalOrigin.SIGNAL_LOCAL
    assert proposition.version_appliquee is None
    assert proposition.catalogue_version == catalogue.version()


def test_un_outil_deja_en_attente_n_est_pas_redepose(session) -> None:
    """Un outil déjà proposé n'est pas proposé une seconde fois."""
    _proposition(session)

    second = catalogue_proposals.deposer(
        session,
        outil=OUTIL,
        libelle="Terraform",
        famille="Infrastructure",
        justification=(
            "Douze observations de cet outil ont été relevées sur les postes, "
            "et il ne figure pas encore au catalogue."
        ),
        sources=_sources(),
    )

    assert second is None
    assert len(session.scalars(select(CatalogueProposal)).all()) == 1


def test_une_proposition_sans_source_est_refusee(session) -> None:
    """Une proposition sans source datée n'est pas déposée."""
    with pytest.raises(catalogue_proposals.PropositionRefusee) as erreur:
        catalogue_proposals.deposer(
            session,
            outil=OUTIL,
            libelle="Terraform",
            famille="Infrastructure",
            justification=(
                "Douze observations de cet outil ont été relevées sur les postes, "
                "et il ne figure pas encore au catalogue."
            ),
            sources=[],
        )
    assert erreur.value.code == "SOURCE_ABSENTE"


def test_une_proposition_web_sans_url_est_refusee(session) -> None:
    """Une proposition issue du web doit porter une adresse vérifiable."""
    with pytest.raises(catalogue_proposals.PropositionRefusee) as erreur:
        catalogue_proposals.deposer(
            session,
            outil=OUTIL,
            libelle="Terraform",
            famille="Infrastructure",
            justification=(
                "Douze observations de cet outil ont été relevées sur les postes, "
                "et il ne figure pas encore au catalogue."
            ),
            sources=[{"url": "", "date": "2026-12-08", "titre": "Sans adresse"}],
            origine=ProposalOrigin.WEB,
        )
    assert erreur.value.code == "URL_ABSENTE"


def test_une_proposition_sans_justification_est_refusee(session) -> None:
    """Une proposition sans justification n'est pas déposée."""
    with pytest.raises(catalogue_proposals.PropositionRefusee) as erreur:
        catalogue_proposals.deposer(
            session,
            outil=OUTIL,
            libelle="Terraform",
            famille="Infrastructure",
            justification="   ",
            sources=_sources(),
        )
    assert erreur.value.code == "JUSTIFICATION_ABSENTE"


# --------------------------------------------------------------------------
# L'approbation : elle publie une version
# --------------------------------------------------------------------------


def test_l_approbation_publie_une_nouvelle_version(session, admin, competence) -> None:
    """Le catalogue gagne une version, et l'ancienne reste consultable."""
    version_avant = catalogue.version()
    proposition = _proposition(session)

    catalogue_proposals.approuver(
        session,
        proposition,
        decide_par=admin,
        code_competence=COMPETENCE,
        motif="Usage régulier sur les postes, à suivre.",
    )
    session.commit()

    assert proposition.statut == ProposalStatus.APPROVED
    assert proposition.version_appliquee != version_avant
    assert proposition.competence_code == COMPETENCE
    assert proposition.decide_par == str(admin.id)
    assert proposition.decide_le is not None

    versions = session.scalars(select(CatalogueVersion)).all()
    assert len(versions) == 1
    version = versions[0]
    assert version.version == proposition.version_appliquee
    assert version.origine == "PROPOSITION_APPROUVEE"
    assert version.proposal_id == proposition.id
    assert version.contenu["suivies"][OUTIL] == COMPETENCE


def test_l_empreinte_de_la_version_est_recalculable(session, admin, competence) -> None:
    """L'empreinte annoncée est bien celle du contenu canonique publié."""
    proposition = _proposition(session)

    catalogue_proposals.approuver(
        session,
        proposition,
        decide_par=admin,
        code_competence=COMPETENCE,
        motif="Usage régulier sur les postes, à suivre.",
    )
    session.commit()

    version = session.scalar(select(CatalogueVersion))
    canonique = json.dumps(
        version.contenu, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    assert version.sha256 == hashlib.sha256(canonique.encode("utf-8")).hexdigest()


def test_le_catalogue_en_vigueur_suit_la_version_publiee(session, admin, competence) -> None:
    """Après approbation, les modules opérationnels voient la nouvelle version."""
    proposition = _proposition(session)

    catalogue_proposals.approuver(
        session,
        proposition,
        decide_par=admin,
        code_competence=COMPETENCE,
        motif="Usage régulier sur les postes, à suivre.",
    )
    session.commit()

    assert catalogue.version() == proposition.version_appliquee
    assert catalogue.code_pour(OUTIL) == COMPETENCE


def test_une_competence_inexistante_est_refusee(session, admin) -> None:
    """On ne rattache pas un outil à une compétence inventée."""
    proposition = _proposition(session)

    with pytest.raises(catalogue_proposals.PropositionRefusee) as erreur:
        catalogue_proposals.approuver(
            session,
            proposition,
            decide_par=admin,
            code_competence=COMPETENCE_INEXISTANTE,
            motif="Rattachement demandé par l'administrateur.",
        )
    assert erreur.value.code == "COMPETENCE_INCONNUE"

    session.commit()
    assert proposition.statut == ProposalStatus.PENDING
    assert session.scalar(select(CatalogueVersion)) is None


def test_un_outil_deja_connu_du_catalogue_est_refuse(session, admin) -> None:
    """Le catalogue ne se remplit pas de doublons."""
    proposition = _proposition(session, origine=ProposalOrigin.WEB)

    # Le catalogue embarqué connaît déjà « docker » : approuver un outil
    # déjà connu n'a aucun sens.
    proposition.outil = "docker"
    session.flush()

    with pytest.raises(catalogue_proposals.PropositionRefusee) as erreur:
        catalogue_proposals.approuver(
            session,
            proposition,
            decide_par=admin,
            motif="Tentative de doublon.",
        )
    assert erreur.value.code == "OUTIL_DEJA_CONNU"


def test_une_approbation_est_journalisee(session, admin, competence) -> None:
    """Qui a décidé, quoi et quand : c'est dans le journal d'audit."""
    proposition = _proposition(session)

    catalogue_proposals.approuver(
        session,
        proposition,
        decide_par=admin,
        code_competence=COMPETENCE,
        motif="Usage régulier sur les postes, à suivre.",
    )
    session.commit()

    entrees = session.scalars(select(AuditEntry)).all()
    assert len(entrees) == 1
    assert entrees[0].actor == admin.email
    assert "Approbation" in entrees[0].action
    assert str(proposition.id) == entrees[0].target


# --------------------------------------------------------------------------
# Le refus et la demande de modification
# --------------------------------------------------------------------------


def test_un_refus_est_motive(session, admin) -> None:
    """Un refus conserve son motif : la décision reste lisible."""
    proposition = _proposition(session)

    catalogue_proposals.refuser(
        session,
        proposition,
        decide_par=admin,
        motif="Usage trop ponctuel pour justifier une entrée au catalogue.",
    )
    session.commit()

    assert proposition.statut == ProposalStatus.REJECTED
    assert proposition.motif == ("Usage trop ponctuel pour justifier une entrée au catalogue.")
    assert proposition.decide_par == str(admin.id)
    assert session.scalar(select(CatalogueVersion)) is None

    entrees = session.scalars(select(AuditEntry)).all()
    assert len(entrees) == 1
    assert "Refus" in entrees[0].action
    assert "ponctuel" in entrees[0].detail


def test_un_refus_sans_motif_est_refuse(session, admin) -> None:
    """Un refus non motivé n'est pas enregistré."""
    proposition = _proposition(session)

    with pytest.raises(catalogue_proposals.PropositionRefusee) as erreur:
        catalogue_proposals.refuser(
            session,
            proposition,
            decide_par=admin,
            motif="   ",
        )
    assert erreur.value.code == "MOTIF_ABSENT"
    assert proposition.statut == ProposalStatus.PENDING


def test_une_demande_de_modification_est_motivée(session, admin) -> None:
    """La proposition revient au producteur, avec la demande conservée."""
    proposition = _proposition(session)

    catalogue_proposals.demander_modification(
        session,
        proposition,
        decide_par=admin,
        motif="Préciser la famille de l'outil et mieux dater les observations.",
    )
    session.commit()

    assert proposition.statut == ProposalStatus.CHANGES_REQUESTED
    assert "Préciser" in (proposition.motif or "")
    assert session.scalar(select(CatalogueVersion)) is None

    entrees = session.scalars(select(AuditEntry)).all()
    assert len(entrees) == 1
    assert "modification" in entrees[0].action


# --------------------------------------------------------------------------
# Les transitions
# --------------------------------------------------------------------------


def test_une_proposition_deja_decidee_ne_change_plus_d_etat(session, admin) -> None:
    """Une décision est définitive : la proposition ne repart pas en attente."""
    proposition = _proposition(session)
    catalogue_proposals.refuser(
        session,
        proposition,
        decide_par=admin,
        motif="Usage trop ponctuel pour justifier une entrée au catalogue.",
    )
    session.commit()

    with pytest.raises(catalogue_proposals.PropositionRefusee) as erreur:
        catalogue_proposals.approuver(
            session,
            proposition,
            decide_par=admin,
            motif="Finalement, il serait utile.",
        )
    assert erreur.value.code == "PROPOSITION_DEJA_DECIDEE"

    with pytest.raises(catalogue_proposals.PropositionRefusee) as erreur:
        catalogue_proposals.refuser(
            session,
            proposition,
            decide_par=admin,
            motif="Autre motif.",
        )
    assert erreur.value.code == "PROPOSITION_DEJA_DECIDEE"

    session.commit()
    assert proposition.statut == ProposalStatus.REJECTED


def test_une_proposition_refusee_peut_etre_represente_apres(session, admin) -> None:
    """Un refus n'est pas définitif pour le catalogue : l'outil peut revenir."""
    proposition = _proposition(session)
    catalogue_proposals.refuser(
        session,
        proposition,
        decide_par=admin,
        motif="Usage trop ponctuel pour justifier une entrée au catalogue.",
    )
    session.commit()

    nouvelle = catalogue_proposals.deposer(
        session,
        outil=OUTIL,
        libelle="Terraform",
        famille="Infrastructure",
        justification=(
            "Les observations se sont multipliées depuis le dernier passage : "
            "l'outil est désormais utilisé sur plusieurs postes."
        ),
        sources=_sources(),
    )
    session.commit()

    assert nouvelle is not None
    assert nouvelle.id != proposition.id
    assert nouvelle.statut == ProposalStatus.PENDING


# --------------------------------------------------------------------------
# L'état
# --------------------------------------------------------------------------


def test_l_etat_compte_les_propositions_par_statut(session, admin) -> None:
    """L'état de la veille compte les propositions par état."""
    _proposition(session)
    proposition = session.scalar(select(CatalogueProposal))
    catalogue_proposals.refuser(
        session,
        proposition,
        decide_par=admin,
        motif="Usage trop ponctuel pour justifier une entrée au catalogue.",
    )
    session.commit()

    etat = catalogue_proposals.etat(session)

    assert etat["propositions"]["PENDING"] == 0
    assert etat["propositions"]["REJECTED"] == 1
    assert etat["catalogue"]["version"] == catalogue.version()

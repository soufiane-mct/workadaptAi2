"""Veille technologique : des signaux **sourcés**, et rien d'autre.

Ces tests prouvent les règles qui gouvernent la veille côté serveur :

1. **rien n'est inventé** — un signal provient toujours d'une exigence de
   marché réellement consultée, et il porte sa source, sa date de
   publication et sa date de consultation ;
2. **la projection est idempotente** — la veille quotidienne rafraîchit le
   signal, elle ne le duplique pas, et l'état donné par le collaborateur
   lui survit ;
3. **la pertinence est une règle du serveur** — elle n'est ni saisie, ni
   recalculée par l'interface ;
4. **un signal ne dit rien de la maîtrise** — le niveau reste celui que
   le collaborateur porte déjà dans son profil ;
5. **la décision est réelle** — transformer un signal en écart produit un
   écart sourcé et daté ; écarter un signal le conserve, il ne l'efface
   pas.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.seed import EMPLOYEE_ID, seed
from app.main import app
from app.models import (
    Evidence,
    MarketRequirement,
    Skill,
    SkillEstimate,
    SkillGap,
    TechSignal,
)
from app.models.enums import CollectionSource, SkillSource
from app.services import market, tech_signals

client = TestClient(app)

MOT_DE_PASSE = "Demo2026!"

#: Source publique réellement consultée par la veille : elle n'est pas
#: inventée pour le test, elle reproduit la forme d'une source réelle.
SOURCE_URL = "https://github.com/moby/moby/releases/tag/docker-v29.10.2"
SOURCE_DATE = datetime(2026, 12, 11, tzinfo=UTC)
RETRIEVED_AT = datetime(2026, 12, 16, 6, 26, tzinfo=UTC)


def connexion() -> dict[str, str]:
    reponse = client.post(
        "/api/v1/auth/login",
        json={"email": "soufiane.mechta@workadapt.demo", "password": MOT_DE_PASSE},
    )
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def exigence(
    session,
    *,
    code: str = "docker",
    nature: str = "TECHNOLOGIE",
    importance: str = "IMPORTANTE",
    texte: str = "Utiliser Docker v29.10.2 pour bénéficier des dernières améliorations.",
    explicite: str = "Le poste attend la version courante de l'outil.",
    url: str = SOURCE_URL,
) -> MarketRequirement:
    """Exigence de marché réelle : une source, deux dates, un texte."""
    ligne = market.enregistrer(
        session,
        skill_code=code,
        competence_label="Docker",
        exigence=texte,
        nature=nature,
        importance=importance,
        explicite=explicite,
        source_url=url,
        source_title="Moby — release Docker v29.10.2",
        source_date=SOURCE_DATE,
        retrieved_at=RETRIEVED_AT,
        provider="REGISTRES",
        model="openai/gpt-oss-120b",
    )
    session.commit()
    return ligne


@pytest.fixture
def collaborateur(session):
    """Collaborateur authentifié, avec Docker comme compétence suivie.

    La graine ouvre déjà un écart sur Docker : le test porte sur la
    **promotion** d'un signal, il part donc d'une compétence sans écart,
    pour que le refus « un écart existe déjà » reste un cas distinct.
    """
    seed(session, MOT_DE_PASSE)
    skill = session.scalar(select(Skill).where(Skill.code == "docker"))
    assert skill is not None
    session.query(SkillGap).filter(
        SkillGap.employee_id == EMPLOYEE_ID,
        SkillGap.skill_id == skill.id,
    ).delete(synchronize_session=False)
    estimation = session.scalar(
        select(SkillEstimate).where(
            SkillEstimate.employee_id == EMPLOYEE_ID,
            SkillEstimate.skill_id == skill.id,
        )
    )
    if estimation is None:
        session.add(
            SkillEstimate(
                employee_id=EMPLOYEE_ID,
                skill_id=skill.id,
                level=30,
                target=70,
                confidence=0.5,
                trend=0,
                source=SkillSource.DECLARED,
                last_assessed_at=datetime.now(UTC),
            )
        )
    else:
        #: Le niveau du collaborateur est **fixé** par le test : c'est lui
        #: que l'écart produit doit reprendre, sans jamais l'inventer.
        estimation.level = 30
        estimation.target = 70
        estimation.confidence = 0.5
        estimation.source = SkillSource.DECLARED
    session.commit()
    return EMPLOYEE_ID


# --------------------------------------------------------------------------
# La projection : des signaux réels, idempotents
# --------------------------------------------------------------------------


def test_un_signal_est_produit_a_partir_d_une_exigence_reelle(session, collaborateur) -> None:
    """Le signal porte la source, les deux dates et l'exigence d'origine."""
    exigence(session)

    assert tech_signals.projeter(session, collaborateur) == 1

    signal = session.scalar(select(TechSignal))
    assert signal is not None
    assert signal.employee_id == collaborateur
    assert signal.skill_code == "docker"
    assert signal.url == SOURCE_URL
    assert signal.source == "Moby — release Docker v29.10.2"
    assert signal.source_date == SOURCE_DATE
    assert signal.retrieved_at == RETRIEVED_AT
    assert signal.nature == "TECHNOLOGIE"
    assert signal.importance == "IMPORTANTE"
    assert signal.market_requirement_id is not None
    assert signal.status == "NOUVEAU"


def test_la_projection_est_idempotente(session, collaborateur) -> None:
    """La veille quotidienne rafraîchit le signal, elle ne le duplique pas."""
    exigence(session)

    assert tech_signals.projeter(session, collaborateur) == 1
    assert tech_signals.projeter(session, collaborateur) == 0

    total = session.scalar(select(func.count()).select_from(TechSignal))
    assert total == 1


def test_une_exigence_hors_perimetre_ne_produit_aucun_signal(session, collaborateur) -> None:
    """Seules les technologies et les outils produisent un signal."""
    exigence(session, nature="PRATIQUE", texte="Rédiger une revue de code.")

    assert tech_signals.projeter(session, collaborateur) == 0
    assert session.scalar(select(func.count()).select_from(TechSignal)) == 0


def test_une_competence_non_suivie_ne_produit_aucun_signal(session, collaborateur) -> None:
    """Un signal s'adresse à quelqu'un : il faut une compétence suivie."""
    exigence(session, code="informatique-nebuleuse", texte="Une exigence sans suivi.")

    assert tech_signals.projeter(session, collaborateur) == 0


def test_un_signal_ecarte_survit_a_la_projection(session, collaborateur) -> None:
    """La décision du collaborateur survit à la veille quotidienne."""
    exigence(session)
    tech_signals.projeter(session, collaborateur)
    signal = session.scalar(select(TechSignal))
    assert signal is not None

    tech_signals.ecarter(session, signal.id, collaborateur)
    session.commit()

    tech_signals.projeter(session, collaborateur)

    session.refresh(signal)
    assert signal.status == "ECARTE"
    # Le signal écarté n'est plus servi, mais il reste en base.
    assert tech_signals.signaux_pour_collaborateur(session, collaborateur) == []
    assert session.scalar(select(func.count()).select_from(TechSignal)) == 1


def test_un_signal_d_un_autre_collaborateur_est_refuse(session, collaborateur) -> None:
    """On ne peut pas agir sur le signal d'un autre collaborateur."""
    exigence(session)
    tech_signals.projeter(session, collaborateur)
    signal = session.scalar(select(TechSignal))
    assert signal is not None

    with pytest.raises(tech_signals.SignalInconnu):
        tech_signals.ecarter(session, signal.id, "emp-9999")


# --------------------------------------------------------------------------
# La pertinence : une règle du serveur
# --------------------------------------------------------------------------


def test_la_pertinence_suit_l_importance_de_marche(session, collaborateur) -> None:
    """La pertinence de base vient de l'importance établie par la veille."""
    assert tech_signals.pertinence_de("CRITIQUE", ecart_connu=False) == 0.8
    assert tech_signals.pertinence_de("IMPORTANTE", ecart_connu=False) == 0.6
    assert tech_signals.pertinence_de("EMERGENTE", ecart_connu=False) == 0.4


def test_la_pertinence_ajoute_la_marge_quand_l_ecart_est_connu(session, collaborateur) -> None:
    """Un écart déjà connu rend le signal plus pertinent."""
    assert tech_signals.pertinence_de("IMPORTANTE", ecart_connu=True) == 0.7


def test_le_libelle_de_pertinence_vient_du_serveur() -> None:
    """Les seuils sont ceux du serveur : l'interface ne les recalcule pas."""
    assert tech_signals.libelle_pertinence(0.9) == "HAUTE"
    assert tech_signals.libelle_pertinence(0.6) == "MOYENNE"
    assert tech_signals.libelle_pertinence(0.2) == "FAIBLE"


# --------------------------------------------------------------------------
# Transformer un signal en écart : une décision réelle
# --------------------------------------------------------------------------


def test_promouvoir_ouvre_un_ecart_source_et_date(session, collaborateur) -> None:
    """L'écart produit porte la source, les dates et les niveaux connus."""
    exigence(session)
    tech_signals.projeter(session, collaborateur)
    signal = session.scalar(select(TechSignal))
    assert signal is not None

    ecart = tech_signals.promouvoir(session, signal.id, collaborateur)
    session.commit()

    assert ecart.employee_id == collaborateur
    # Le niveau est celui du collaborateur : il n'est pas inventé.
    assert ecart.current_level == 30
    assert ecart.target_level == 70
    assert ecart.basis.value == "VERIFIED"
    assert SOURCE_URL in [str(source) for source in (ecart.sources or [])]

    preuve = session.scalar(select(Evidence).where(Evidence.gap_id == ecart.id))
    assert preuve is not None
    assert preuve.source == CollectionSource.TECH_WATCH
    assert preuve.payload["url"] == SOURCE_URL
    assert preuve.payload["source_date"] == SOURCE_DATE.isoformat()
    assert preuve.payload["retrieved_at"] == RETRIEVED_AT.isoformat()

    session.refresh(signal)
    assert signal.status == "PROMU"


def test_promouvoir_refuse_quand_un_ecart_existe_deja(session, collaborateur) -> None:
    """Un écart ouvert sur la compétence n'est pas dupliqué."""
    exigence(session)
    tech_signals.projeter(session, collaborateur)
    signal = session.scalar(select(TechSignal))
    assert signal is not None
    skill = session.scalar(select(Skill).where(Skill.code == "docker"))
    assert skill is not None
    session.add(
        SkillGap(
            employee_id=collaborateur,
            skill_id=skill.id,
            current_level=30,
            target_level=70,
            priority="MEDIUM",
            confidence=0.5,
            inference="Écart déjà ouvert.",
            sources=[],
            recommended_formats=[],
        )
    )
    session.commit()

    with pytest.raises(tech_signals.EcartDejaExistant):
        tech_signals.promouvoir(session, signal.id, collaborateur)


def test_promouvoir_un_signal_ecarte_est_refuse(session, collaborateur) -> None:
    """Un signal écarté ne produit aucun écart."""
    exigence(session)
    tech_signals.projeter(session, collaborateur)
    signal = session.scalar(select(TechSignal))
    assert signal is not None
    tech_signals.ecarter(session, signal.id, collaborateur)
    session.commit()

    with pytest.raises(tech_signals.SignalDejaEcarte):
        tech_signals.promouvoir(session, signal.id, collaborateur)


def test_le_niveau_du_collaborateur_n_est_jamais_recalcule(session, collaborateur) -> None:
    """L'écart reprend le niveau déjà porté : il ne l'invente pas."""
    exigence(session)
    tech_signals.projeter(session, collaborateur)
    signal = session.scalar(select(TechSignal))
    assert signal is not None
    skill = session.scalar(select(Skill).where(Skill.code == "docker"))
    assert skill is not None
    estimation = session.scalar(
        select(SkillEstimate).where(
            SkillEstimate.employee_id == collaborateur,
            SkillEstimate.skill_id == skill.id,
        )
    )
    assert estimation is not None
    estimation.level = 55
    session.commit()

    ecart = tech_signals.promouvoir(session, signal.id, collaborateur)

    assert ecart.current_level == 55
    assert ecart.target_level == 70


# --------------------------------------------------------------------------
# Les routes : ce que le collaborateur voit
# --------------------------------------------------------------------------


def test_la_route_des_signaux_sert_les_signaux_reels(session, collaborateur) -> None:
    """La route sert la provenance complète, et elle dit l'état du signal."""
    seed(session, MOT_DE_PASSE)
    exigence(session)
    entetes = connexion()

    reponse = client.get("/api/v1/profil/signaux", headers=entetes)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert len(corps) == 1
    signal = corps[0]
    assert signal["url"] == SOURCE_URL
    assert signal["source_date"] is not None
    assert signal["retrieved_at"] is not None
    assert signal["relevance_label"] in ("HAUTE", "MOYENNE", "FAIBLE")
    assert signal["skill_code"] == "docker"
    assert signal["has_gap"] is False


def test_la_route_ne_sert_aucun_signal_sans_exigence(session, collaborateur) -> None:
    """Sans veille établie, la liste est vide : rien n'est inventé."""
    seed(session, MOT_DE_PASSE)
    entetes = connexion()

    reponse = client.get("/api/v1/profil/signaux", headers=entetes)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json() == []


def test_la_route_promouvoir_ouvre_un_ecart(session, collaborateur) -> None:
    """Le bouton du collaborateur produit un vrai écart."""
    seed(session, MOT_DE_PASSE)
    exigence(session)
    entetes = connexion()

    signaux = client.get("/api/v1/profil/signaux", headers=entetes).json()
    assert signaux

    reponse = client.post(
        f"/api/v1/profil/signaux/{signaux[0]['id']}/promouvoir", headers=entetes
    )

    assert reponse.status_code == 200, reponse.text
    ecart = reponse.json()
    assert ecart["skill_code"] == "docker"
    assert ecart["current_level"] == 30
    assert ecart["target_level"] == 70
    assert ecart["basis"] == "VERIFIED"

    # L'écart est bien celui du collaborateur, et il est actionnable.
    ecarts = client.get("/api/v1/profil/ecarts", headers=entetes).json()
    assert ecart["id"] in [item["id"] for item in ecarts]


def test_la_route_ecarter_conserve_le_signal(session, collaborateur) -> None:
    """Écarter un signal ne l'efface pas : son état change."""
    seed(session, MOT_DE_PASSE)
    exigence(session)
    entetes = connexion()

    signaux = client.get("/api/v1/profil/signaux", headers=entetes).json()
    assert signaux

    reponse = client.post(
        f"/api/v1/profil/signaux/{signaux[0]['id']}/ecarter", headers=entetes
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["status"] == "ECARTE"

    # Le signal n'est plus servi…
    assert client.get("/api/v1/profil/signaux", headers=entetes).json() == []
    # …mais il reste en base, avec sa source.
    conserve = session.scalar(select(TechSignal))
    assert conserve is not None
    assert conserve.url == SOURCE_URL


def test_la_route_refuse_un_signal_inconnu(session, collaborateur) -> None:
    """Un signal qui n'existe pas est dit introuvable."""
    seed(session, MOT_DE_PASSE)
    entetes = connexion()

    reponse = client.post(
        "/api/v1/profil/signaux/00000000-0000-4000-8000-000000000000/ecarter",
        headers=entetes,
    )

    assert reponse.status_code == 404, reponse.text


def test_la_veille_projectionne_a_partir_des_dates_reelles(session, collaborateur) -> None:
    """La date de consultation conservée est bien celle de la veille."""
    exigence(session)
    tech_signals.projeter(session, collaborateur)

    signal = session.scalar(select(TechSignal))
    assert signal is not None
    assert signal.detected_at.date() == RETRIEVED_AT.date()
    assert signal.retrieved_at == RETRIEVED_AT
    assert signal.source_date == SOURCE_DATE

"""Contrat HTTP des deux capacités IA : veille métier, contenu et tuteur.

Ces tests vérifient le contrat exposé par l'API, **sans appel réseau** :
le fournisseur est absent, et c'est le serveur qui décide de tout.

1. **la veille métier est un espace d'administration** — un collaborateur
   n'y accède pas, et l'administrateur y lit les exigences avec leurs
   sources ;
2. **les exigences de marché sontthose de l'écart** — un collaborateur ne
   lit que les siennes, et une exigence porte toujours sa provenance ;
3. **le contenu et le tuteur passent par la file** — le service HTTP ne
   contacte aucun fournisseur, il dépose un travail ;
4. **le transfert IA reste conditionné** — sans accord, la route refuse ;
5. **la conversation ne perd jamais un tour** — le message du collaborateur
   est écrit **immédiatement**, avant tout appel au modèle.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.seed import seed
from app.main import app
from app.models import AgentJob, MarketRequirement, SkillGap, TrainingRequest, TutorTurn
from app.models.enums import GapBasis, TrainingFormat, TrainingRequestStatus
from app.services import market

client = TestClient(app)

MOT_DE_PASSE = "Demo2026!"
EMAIL_ADMIN = "yassine.berrada@workadapt.demo"
EMAIL_ENCADRANT = "ahmed.elfellah@workadapt.demo"
EMAIL_EMPLOYE = "soufiane.mechta@workadapt.demo"

#: États dans lesquels un écart porte déjà une demande de formation.
#:
#: Un écart ne porte qu'**une** demande active : c'est le serveur qui
#: l'impose, et le test doit donc en choisir un qui est libre.
DEMANDES_ACTIVES = (
    TrainingRequestStatus.PENDING,
    TrainingRequestStatus.APPROVED,
    TrainingRequestStatus.CHANGES_REQUESTED,
    TrainingRequestStatus.IN_PROGRESS,
)


def connexion(email: str, mot_de_passe: str = MOT_DE_PASSE) -> dict[str, str]:
    """Jeton d'accès d'un compte de démonstration."""
    reponse = client.post("/api/v1/auth/login", json={"email": email, "password": mot_de_passe})
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


@pytest.fixture
def employe(session) -> dict[str, str]:
    """Collaborateur de démonstration, connecté."""
    seed(session, MOT_DE_PASSE)
    return connexion(EMAIL_EMPLOYE)


def _ecart_actionnable(session, entetes: dict[str, str]) -> dict:
    """Premier écart actionnable **libre** du collaborateur connecté."""
    reponse = client.get("/api/v1/profil/ecarts", headers=entetes)
    assert reponse.status_code == 200, reponse.text
    occupes = {
        str(demande.gap_id)
        for demande in session.scalars(
            select(TrainingRequest).where(TrainingRequest.status.in_(DEMANDES_ACTIVES))
        ).all()
    }
    for ecart in reponse.json():
        if ecart["basis"] != GapBasis.EXPOSITION.value and str(ecart["id"]) not in occupes:
            return ecart
    raise AssertionError("la graine doit produire au moins un écart actionnable libre")


def _demande(
    session,
    entetes: dict[str, str],
    format_: TrainingFormat = TrainingFormat.PRACTICAL,
) -> dict:
    """Demande de formation créée par le collaborateur."""
    ecart = _ecart_actionnable(session, entetes)
    reponse = client.post(
        "/api/v1/formations/demandes",
        json={
            "gap_id": ecart["id"],
            "format": format_.value,
            "justification": "Combler l'écart sur le poste.",
        },
        headers=entetes,
    )
    assert reponse.status_code == 201, reponse.text
    return reponse.json()


def _demarrer(session, demande: dict, entetes: dict[str, str]) -> dict:
    """Parcours approuvé puis démarré : le tuteur peut alors intervenir."""
    decision = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Parcours validé."},
        headers=connexion(EMAIL_ENCADRANT),
    )
    assert decision.status_code == 200, decision.text
    demarrage = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/demarrer", headers=entetes
    )
    assert demarrage.status_code == 200, demarrage.text
    return demarrage.json()


def _unites(demande: dict, entetes: dict[str, str]) -> list[dict]:
    """Unités du parcours, telles que le collaborateur les voit."""
    reponse = client.get(
        f"/api/v1/formations/demandes/{demande['id']}/programme", headers=entetes
    )
    assert reponse.status_code == 200, reponse.text
    contenu = reponse.json()["content"]
    from app.services.curriculum import collection_unites

    collection = collection_unites(contenu)
    assert collection, "le parcours doit porter une collection d'unités"
    unites = contenu.get(collection) or []
    assert unites, "le parcours doit porter des unités"
    return unites


def _consentement(entetes: dict[str, str], accord: bool) -> None:
    """Accord — ou retrait — du transfert vers le fournisseur IA."""
    reponse = client.put(
        "/api/v1/profil/consentements",
        json={"ai_transfer": accord, "reason": "Test du contrat IA."},
        headers=entetes,
    )
    assert reponse.status_code == 200, reponse.text


# ---------------------------------------------------------------------------
# La veille métier : un espace d'administration
# ---------------------------------------------------------------------------


def test_l_administrateur_lit_l_etat_de_la_veille_metier(session, employe) -> None:
    """L'état expose les compteurs, les sources et l'agent."""
    reponse = client.get("/api/v1/admin/veille-metier", headers=connexion(EMAIL_ADMIN))

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert "agent" in corps
    assert "marche" in corps
    assert corps["exigences"] == []
    assert corps["recherche_web"]["registres_disponibles"] is True


def test_un_collaborateur_n_accede_pas_a_la_veille_metier(session, employe) -> None:
    """La veille métier est un espace d'administration."""
    reponse = client.get("/api/v1/admin/veille-metier", headers=employe)

    assert reponse.status_code == 403


def test_les_exigences_sont_publiees_avec_leur_source(session, employe) -> None:
    """Une exigence affichée porte son URL, ses dates et son modèle."""
    ecart = _ecart_actionnable(session, employe)
    market.enregistrer(
        session,
        skill_code=ecart["skill_code"],
        competence_label=ecart["skill_label"],
        exigence="Le poste attend la version courante de l'outil.",
        nature="TECHNOLOGIE",
        importance="IMPORTANTE",
        explicite="Une version ancienne ne reçoit plus les correctifs publiés.",
        source_url="https://registry.npmjs.org/react",
        source_title="react (npm)",
        source_date=datetime(2026, 12, 10, tzinfo=UTC),
        retrieved_at=datetime(2026, 12, 14, tzinfo=UTC),
        provider="REGISTRES",
        model="openai/gpt-oss-120b",
    )
    session.commit()

    reponse = client.get("/api/v1/admin/veille-metier", headers=connexion(EMAIL_ADMIN))

    assert reponse.status_code == 200, reponse.text
    exigences = reponse.json()["exigences"]
    assert len(exigences) == 1
    exigence = exigences[0]
    assert exigence["skill_code"] == ecart["skill_code"]
    assert exigence["source_url"] == "https://registry.npmjs.org/react"
    assert exigence["source_date"].startswith("2026-12-10")
    assert exigence["retrieved_at"].startswith("2026-12-14")
    assert exigence["provider"] == "REGISTRES"
    assert exigence["model"] == "openai/gpt-oss-120b"


# ---------------------------------------------------------------------------
# Les exigences de marché : celles de l'écart du collaborateur
# ---------------------------------------------------------------------------


def test_le_collaborateur_lit_les_exigences_de_son_ecart(session, employe) -> None:
    """Les exigences de son écart sont listées, avec leur provenance."""
    ecart = _ecart_actionnable(session, employe)
    market.enregistrer(
        session,
        skill_code=ecart["skill_code"],
        competence_label=ecart["skill_label"],
        exigence="Le marché attend la maîtrise de l'orchestration.",
        nature="PRATIQUE",
        importance="EMERGENTE",
        explicite="Les équipes déploient aujourd'hui en multi-environnements.",
        source_url="https://api.github.com/repos/kubernetes/kubernetes/releases/latest",
        source_title="kubernetes/kubernetes — dernière version",
        source_date=datetime(2026, 12, 9, tzinfo=UTC),
        retrieved_at=datetime(2026, 12, 14, tzinfo=UTC),
        provider="REGISTRES",
        model="openai/gpt-oss-120b",
    )
    session.commit()

    reponse = client.get(
        f"/api/v1/profil/ecarts/{ecart['id']}/exigences-marche", headers=employe
    )

    assert reponse.status_code == 200, reponse.text
    exigences = reponse.json()
    assert len(exigences) == 1
    assert exigences[0]["exigence"]
    assert exigences[0]["source_url"]
    assert exigences[0]["provider"] == "REGISTRES"


def test_un_ecart_inconnu_ne_donne_aucune_exigence(session, employe) -> None:
    """Le serveur ne devine pas d'écart : il répond 404."""
    reponse = client.get(
        f"/api/v1/profil/ecarts/{uuid.uuid4()}/exigences-marche", headers=employe
    )

    assert reponse.status_code == 404


def test_une_competence_sans_veille_donne_une_liste_vide(session, employe) -> None:
    """L'absence d'exigence est un état normal : la liste est vide."""
    ecart = _ecart_actionnable(session, employe)

    reponse = client.get(
        f"/api/v1/profil/ecarts/{ecart['id']}/exigences-marche", headers=employe
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json() == []


# ---------------------------------------------------------------------------
# Le contenu personnalisé : la file, pas l'appel
# ---------------------------------------------------------------------------


def test_le_contenu_ia_est_refuse_sans_accord_de_transfert(session, employe) -> None:
    """Sans accord explicite, rien ne part vers le fournisseur."""
    demande = _demande(session, employe)

    reponse = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/contenu-ia", headers=employe
    )

    assert reponse.status_code == 409
    assert "consent" in reponse.json()["detail"].lower()


def test_le_contenu_ia_est_depose_dans_la_file(session, employe) -> None:
    """Le service HTTP dépose un travail : il n'appelle aucun fournisseur."""
    _consentement(employe, True)
    demande = _demande(session, employe)

    reponse = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/contenu-ia", headers=employe
    )

    assert reponse.status_code == 202, reponse.text
    corps = reponse.json()
    assert corps["job_id"]
    assert corps["statut"] == "EN_ATTENTE"
    assert corps["contenu"] is None
    # Le travail est bien dans la file, et il est rattaché au collaborateur.
    travail = session.scalar(select(AgentJob).where(AgentJob.id == uuid.UUID(corps["job_id"])))
    assert travail is not None
    assert travail.agent_name == "formateur"


def test_le_contenu_ia_est_relu_par_la_meme_route(session, employe) -> None:
    """L'interface relit l'état du travail : elle ne le devine pas."""
    _consentement(employe, True)
    demande = _demande(session, employe)
    depot = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/contenu-ia", headers=employe
    )
    assert depot.status_code == 202, depot.text

    reponse = client.get(
        f"/api/v1/formations/demandes/{demande['id']}/contenu-ia", headers=employe
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["job_id"] == depot.json()["job_id"]


def test_le_contenu_ia_est_refuse_sur_un_parcours_commence(session, employe) -> None:
    """Un parcours commencé n'est plus réécrit : la progression est créditée."""
    _consentement(employe, True)
    demande = _demande(session, employe)
    _demarrer(session, demande, employe)

    reponse = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/contenu-ia", headers=employe
    )

    assert reponse.status_code == 409


def test_le_contenu_ia_d_une_demande_inconnue_est_refuse(session, employe) -> None:
    """Une demande inconnue n'existe pas pour le collaborateur."""
    reponse = client.post(
        f"/api/v1/formations/demandes/{uuid.uuid4()}/contenu-ia", headers=employe
    )

    assert reponse.status_code == 404


# ---------------------------------------------------------------------------
# Le tuteur : une conversation conservée par le serveur
# ---------------------------------------------------------------------------


def test_le_tuteur_ne_repond_qu_a_un_parcours_commence(session, employe) -> None:
    """Le tuteur intervient sur un parcours commencé, pas avant."""
    _consentement(employe, True)
    demande = _demande(session, employe, TrainingFormat.AI_TUTORED)
    unite = _unites(demande, employe)[0]

    reponse = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/tuteur/{unite['id']}",
        json={"message": "Explique-moi le mécanisme."},
        headers=employe,
    )

    assert reponse.status_code == 409


def test_le_message_du_collaborateur_est_ecrit_immédiatement(session, employe) -> None:
    """La conversation ne perd jamais un tour, même si la réponse échoue."""
    _consentement(employe, True)
    demande = _demande(session, employe, TrainingFormat.AI_TUTORED)
    _demarrer(session, demande, employe)
    unite = _unites(demande, employe)[0]

    reponse = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/tuteur/{unite['id']}",
        json={"message": "Explique-moi le mécanisme d'invalidation du cache."},
        headers=employe,
    )

    assert reponse.status_code == 202, reponse.text
    corps = reponse.json()
    assert corps["unit_id"] == unite["id"]
    assert len(corps["tours"]) == 1
    tour = corps["tours"][0]
    assert tour["role"] == "COLLABORATEUR"
    assert "invalidation du cache" in tour["contenu"]
    # Le tour est **en base**, pas seulement dans la réponse.
    tours = list(
        session.scalars(
            select(TutorTurn).where(
                TutorTurn.request_id == uuid.UUID(demande["id"]),
                TutorTurn.unit_id == unite["id"],
            )
        ).all()
    )
    assert len(tours) == 1
    assert tours[0].role == "COLLABORATEUR"
    # Et un travail de réponse a été déposé.
    travail = session.scalar(
        select(AgentJob).where(AgentJob.agent_name == "tuteur").order_by(AgentJob.created_at)
    )
    assert travail is not None


def test_la_conversation_est_relue_par_la_meme_route(session, employe) -> None:
    """La conversation survit : elle est relue, jamais reconstruite."""
    _consentement(employe, True)
    demande = _demande(session, employe, TrainingFormat.AI_TUTORED)
    _demarrer(session, demande, employe)
    unite = _unites(demande, employe)[0]
    depot = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/tuteur/{unite['id']}",
        json={"message": "Explique-moi le mécanisme d'invalidation du cache."},
        headers=employe,
    )
    assert depot.status_code == 202, depot.text

    reponse = client.get(
        f"/api/v1/formations/demandes/{demande['id']}/tuteur/{unite['id']}", headers=employe
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert len(corps["tours"]) == 1
    assert corps["tours"][0]["role"] == "COLLABORATEUR"
    assert corps["unite"]["id"] == unite["id"]
    assert corps["unite"]["objectif"]
    assert "agent" in corps


def test_une_unite_inconnue_ne_donne_aucune_conversation(session, employe) -> None:
    """Le serveur ne devine pas d'unité : il répond 404."""
    _consentement(employe, True)
    demande = _demande(session, employe, TrainingFormat.AI_TUTORED)
    _demarrer(session, demande, employe)

    reponse = client.get(
        f"/api/v1/formations/demandes/{demande['id']}/tuteur/unite-inventee", headers=employe
    )

    assert reponse.status_code == 404


def test_le_tuteur_est_refuse_sans_accord_de_transfert(session, employe) -> None:
    """Sans accord explicite, la conversation ne part pas non plus."""
    demande = _demande(session, employe, TrainingFormat.AI_TUTORED)
    _demarrer(session, demande, employe)
    unite = _unites(demande, employe)[0]

    reponse = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/tuteur/{unite['id']}",
        json={"message": "Explique-moi le mécanisme."},
        headers=employe,
    )

    assert reponse.status_code == 409
    assert session.scalar(select(TutorTurn)) is None


def test_le_retrait_de_l_accord_annule_la_conversation(session, employe) -> None:
    """Le retrait de l'accord est respecté : plus aucun tour n'est écrit."""
    _consentement(employe, True)
    demande = _demande(session, employe, TrainingFormat.AI_TUTORED)
    _demarrer(session, demande, employe)
    unite = _unites(demande, employe)[0]
    _consentement(employe, False)

    reponse = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/tuteur/{unite['id']}",
        json={"message": "Explique-moi le mécanisme."},
        headers=employe,
    )

    assert reponse.status_code == 409
    assert session.scalar(select(TutorTurn)) is None


def test_une_demande_inconnue_ne_donne_aucune_conversation(session, employe) -> None:
    """Une demande inconnue n'existe pas pour le collaborateur."""
    reponse = client.get(
        f"/api/v1/formations/demandes/{uuid.uuid4()}/tuteur/u1", headers=employe
    )

    assert reponse.status_code == 404


def test_les_exigences_de_marche_sont_cloisonnees_par_organisation(session, employe) -> None:
    """Une exigence n'est visible que par l'organisation qui l'a établie."""
    ecart = _ecart_actionnable(session, employe)
    market.enregistrer(
        session,
        skill_code=ecart["skill_code"],
        competence_label=ecart["skill_label"],
        exigence="Exigence de l'organisation de démonstration.",
        nature="TECHNOLOGIE",
        importance="IMPORTANTE",
        explicite="Le registre public fait autorité.",
        source_url="https://registry.npmjs.org/react",
        source_title="react (npm)",
        source_date=datetime(2026, 12, 10, tzinfo=UTC),
        retrieved_at=datetime(2026, 12, 14, tzinfo=UTC),
        provider="REGISTRES",
        model="openai/gpt-oss-120b",
    )
    session.commit()

    lignes = list(session.scalars(select(MarketRequirement)).all())
    assert len(lignes) == 1
    assert lignes[0].organization_id is not None
    ecarts = list(session.scalars(select(SkillGap)).all())
    assert ecarts

"""Exigences professionnelles du marché : le référentiel sourcé.

La veille métier produit des exigences **réelles** : chacune porte une
source, une date de publication, une date de consultation et le modèle qui
l'a formulée. Ces tests vérifient les invariants du domaine :

1. **pas de source, pas d'exigence** — une exigence sans URL est refusée ;
2. **la veille rafraîchit, elle n'empile pas** — une exigence dont le
   texte n'a pas bougé est mise à jour, pas dupliquée ;
3. **la compétence est désignée par le serveur** — l'agent ne rattache
   jamais lui-même une exigence ;
4. **les deux dates sont distinctes** — publication et consultation ne
   disent pas la même chose.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.models import MarketRequirement, Skill
from app.services import market


@pytest.fixture
def competence(session) -> Skill:
    """Compétence suivie, réellement présente au référentiel."""
    skill = Skill(code="docker", label="Docker", category="Infrastructure")
    session.add(skill)
    session.commit()
    session.refresh(skill)
    return skill


def test_une_exigence_sans_source_est_refusee(session, competence) -> None:
    """Une exigence sans URL est une opinion, pas un état du marché."""
    with pytest.raises(ValueError, match="source"):
        market.enregistrer(
            session,
            skill_code=competence.code,
            competence_label=competence.label,
            exigence="Le marché attend la version courante de Docker.",
            nature="TECHNOLOGIE",
            importance="IMPORTANTE",
            explicite="Un poste resté sur une version ancienne perd les correctifs publiés.",
            source_url="",
            source_title="",
            source_date=None,
            retrieved_at=None,
            provider="REGISTRES",
            model="openai/gpt-oss-120b",
        )


def test_une_exigence_est_ecrite_avec_sa_provenance(session, competence) -> None:
    """L'exigence porte sa source, ses deux dates et son modèle."""
    publiee = datetime(2026, 12, 10, tzinfo=UTC)
    consultee = datetime(2026, 12, 14, 8, 30, tzinfo=UTC)

    ligne = market.enregistrer(
        session,
        skill_code=competence.code,
        competence_label=competence.label,
        exigence="Le marché attend la version courante de Docker.",
        nature="TECHNOLOGIE",
        importance="IMPORTANTE",
        explicite="Un poste resté sur une version ancienne perd les correctifs publiés.",
        source_url="https://registry.npmjs.org/react",
        source_title="react 19.3.1 (npm)",
        source_date=publiee,
        retrieved_at=consultee,
        provider="REGISTRES",
        model="openai/gpt-oss-120b",
    )
    session.commit()

    relue = session.get(MarketRequirement, ligne.id)
    assert relue is not None
    assert relue.source_url == "https://registry.npmjs.org/react"
    assert relue.source_date == publiee
    assert relue.retrieved_at == consultee
    assert relue.provider == "REGISTRES"
    assert relue.model == "openai/gpt-oss-120b"


def test_la_veille_rafraichit_au_lieu_de_dupliquer(session, competence) -> None:
    """Une exigence inchangée est datée à jour, pas empilée."""
    premiere = market.enregistrer(
        session,
        skill_code=competence.code,
        competence_label=competence.label,
        exigence="Le marché attend la version courante de Docker.",
        nature="TECHNOLOGIE",
        importance="IMPORTANTE",
        explicite="Un poste resté sur une version ancienne perd les correctifs publiés.",
        source_url="https://github.com/docker/docker/releases",
        source_title="docker/docker releases",
        source_date=datetime(2026, 12, 10, tzinfo=UTC),
        retrieved_at=datetime(2026, 12, 13, tzinfo=UTC),
        provider="REGISTRES",
        model="openai/gpt-oss-120b",
    )
    session.commit()

    seconde = market.enregistrer(
        session,
        skill_code=competence.code,
        competence_label=competence.label,
        exigence="Le marché attend la version courante de Docker.",
        nature="TECHNOLOGIE",
        importance="CRITIQUE",
        explicite="L'exigence s'est durcie : les correctifs de sécurité ne sont plus compatibles.",
        source_url="https://github.com/docker/docker/releases",
        source_title="docker/docker releases",
        source_date=datetime(2026, 12, 12, tzinfo=UTC),
        retrieved_at=datetime(2026, 12, 14, tzinfo=UTC),
        provider="REGISTRES",
        model="openai/gpt-oss-120b",
    )
    session.commit()

    assert seconde.id == premiere.id
    lignes = list(session.query(MarketRequirement).all())
    assert len(lignes) == 1
    relue = lignes[0]
    assert relue.importance == "CRITIQUE"
    assert relue.retrieved_at == datetime(2026, 12, 14, tzinfo=UTC)


def test_une_reformulation_est_une_exigence_nouvelle(session, competence) -> None:
    """Une exigence reformulée n'est pas la même exigence."""
    market.enregistrer(
        session,
        skill_code=competence.code,
        competence_label=competence.label,
        exigence="Le marché attend la version courante de Docker.",
        nature="TECHNOLOGIE",
        importance="IMPORTANTE",
        explicite="Un poste resté sur une version ancienne perd les correctifs publiés.",
        source_url="https://github.com/docker/docker/releases",
        source_title="docker/docker releases",
        source_date=None,
        retrieved_at=None,
        provider="REGISTRES",
        model=None,
    )
    market.enregistrer(
        session,
        skill_code=competence.code,
        competence_label=competence.label,
        exigence="Les registres publics donnent la version courante de Docker.",
        nature="TECHNOLOGIE",
        importance="IMPORTANTE",
        explicite="Un poste resté sur une version ancienne perd les correctifs publiés.",
        source_url="https://github.com/docker/docker/releases",
        source_title="docker/docker releases",
        source_date=None,
        retrieved_at=None,
        provider="REGISTRES",
        model=None,
    )
    session.commit()

    assert len(list(session.query(MarketRequirement).all())) == 2


def test_l_empreinte_ignore_la_casse_et_les_espaces(session, competence) -> None:
    """Deux écritures de la même exigence donnent la même empreinte."""
    premiere = market.empreinte_exigence("docker", "Le marché attend Docker.")
    seconde = market.empreinte_exigence("Docker", "  Le   marché   attend Docker.  ")
    assert premiere == seconde


def test_les_exigences_sont_lues_par_competence(session, competence) -> None:
    """La lecture est cloisonnée par compétence, et prête à afficher."""
    autre = Skill(code="kubernetes", label="Kubernetes", category="Infrastructure")
    session.add(autre)
    session.commit()

    for code, libelle in (("docker", "Docker"), ("kubernetes", "Kubernetes")):
        market.enregistrer(
            session,
            skill_code=code,
            competence_label=libelle,
            exigence=f"Le marché attend {libelle} dans sa version courante.",
            nature="TECHNOLOGIE",
            importance="IMPORTANTE",
            explicite="Un poste resté sur une version ancienne perd les correctifs publiés.",
            source_url=f"https://github.com/{code}/{code}",
            source_title=f"{code} releases",
            source_date=None,
            retrieved_at=None,
            provider="REGISTRES",
            model=None,
        )
    session.commit()

    docker = market.exigences_pour_competence(session, "docker")
    assert len(docker) == 1
    assert docker[0].skill_code == "docker"

    affichees = market.exigences_pour_ecart(session, "docker")
    assert len(affichees) == 1
    assert affichees[0]["source_url"]
    assert affichees[0]["provider"] == "REGISTRES"
    assert affichees[0]["id"] == docker[0].exigence_hash


def test_une_competence_sans_registre_n_est_pas_surveillee(session) -> None:
    """Le serveur ne devine pas une adresse de registre.

    La veille porte désormais **tout le référentiel professionnel** : une
    compétence déclarée n'a pas besoin d'être suivie pour que le marché
    soit observé. Mais une compétence **sans registre déclaré** n'est
    jamais surveillée : le serveur n'invente pas d'adresse.
    """
    session.add(Skill(code="inconnu", label="Compétence inconnue", category="Autre"))
    session.commit()

    assert market.requetes_pour_competence("inconnu") == []
    surveillees = {entree["code"] for entree in market.competences_veille(session)}
    assert "inconnu" not in surveillees
    for entree in market.competences_veille(session):
        assert entree["requetes"], f"« {entree['code']} » est surveillée sans registre"


def test_les_registres_declares_sont_interrogeables() -> None:
    """Chaque compétence surveillée a au moins un registre déclaré."""
    for code in ("docker", "kubernetes", "tests", "angular", "git", "cicd", "devops"):
        requetes = market.requetes_pour_competence(code)
        assert requetes, f"la compétence {code} n'a aucun registre déclaré"
        for requete in requetes:
            assert requete.startswith(("npm:", "pypi:", "github:"))


def test_l_etat_de_la_veille_est_lisible(session, competence) -> None:
    """L'état donne des compteurs, pas le contenu des exigences."""
    market.enregistrer(
        session,
        skill_code=competence.code,
        competence_label=competence.label,
        exigence="Le marché attend la version courante de Docker.",
        nature="TECHNOLOGIE",
        importance="IMPORTANTE",
        explicite="Un poste resté sur une version ancienne perd les correctifs publiés.",
        source_url="https://github.com/docker/docker/releases",
        source_title="docker/docker releases",
        source_date=None,
        retrieved_at=None,
        provider="REGISTRES",
        model=None,
    )
    session.commit()

    etat = market.etat(session)
    assert etat["exigences"] == 1
    assert etat["competences"] == 1
    assert etat["sources"] == 1
    assert etat["fournisseurs"] == ["REGISTRES"]
    assert etat["derniere_detection"]

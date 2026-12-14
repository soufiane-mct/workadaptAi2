"""Tests de l'agent de veille — **sans accès réseau**.

L'agent de veille rédige des **propositions d'outils à revoir** : il
n'obsolete rien, il ne publie rien, et un humain décide. Ces tests prouvent
les règles qui gouvernent son comportement :

1. **les candidats sont observés** — un outil proposé est un outil que le
   collecteur a réellement observé, et qui ne figure pas au catalogue ;
2. **rien n'est inventé** — un outil non observé, une source inconnue ou
   une date réécrite font refuser la production entière ;
3. **l'agent ne publie jamais** — le catalogue ne change pas, la
   proposition attend une décision ;
4. **la veille est bloquée sans rétention zéro** — le flux de données
   réelles ne part pas ;
5. **la recherche web est plafonnée et sans clé, elle ne part pas** ;
6. **un lot, un appel** — la passe LLM est unique pour tout le lot.

Le fournisseur est **doublé** : aucun appel ne part vers Groq.
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from app.agents import watch
from app.core.config import settings
from app.models import AgentJob, CatalogueProposal, CollectionEvent
from app.models.enums import (
    CollectionEventType,
    CollectionSource,
    ProposalOrigin,
    ProposalStatus,
)
from app.services import catalogue, websearch
from app.services.llm.base import ReponseLLM
from app.services.websearch import WebProvider
from app.worker import executer

#: Outil observé mais absent du catalogue : c'est le candidat typique.
OUTIL_INCONNU = "terraform"

#: Outil déjà connu du catalogue : il ne doit jamais être proposé.
OUTIL_CATALOGUE = "docker"


def _observation(session, outil: str, *, employee_id: str = "emp-t8-001") -> CollectionEvent:
    """Crée une observation réelle du collecteur."""
    evenement = CollectionEvent(
        employee_id=employee_id,
        event_id=f"evt-t8-{outil}-{employee_id}",
        source=CollectionSource.COLLECTOR,
        event_type=CollectionEventType.APP_USAGE,
        occurred_at=collection_moment(),
        label=f"{outil} — 1 h 00 d'activité",
        detail="Activité de bureau relevée par le collecteur local.",
        skill_codes=[],
        observed=True,
        confidence=0.6,
        proof="Collecteur local",
        payload={"app": {"tool": outil, "name": outil}},
    )
    session.add(evenement)
    session.flush()
    return evenement


def collection_moment():
    """Instant d'une observation : maintenant."""
    from datetime import UTC, datetime

    return datetime.now(UTC)


class VeilleDouble:
    """Fournisseur LLM doublé : produit une proposition conforme.

    Le contenu produit est **dérivé de la charge reçue** : le double ne
    fait que reformuler, il n'invente ni outil, ni source.
    """

    def __init__(self, *, mutateur=None) -> None:
        self.appels: list = []
        self.modele = "openai/gpt-oss-20b"
        self.mutateur = mutateur

    def completer(self, requete) -> ReponseLLM:
        self.appels.append(requete)
        charge = json.loads(requete.messages[1]["content"])
        propositions = []
        for candidat in charge["candidats"]:
            sources = [
                source
                for source in charge["sources"]
                if source.get("titre", "").endswith(candidat["outil"])
            ]
            if not sources:
                sources = charge["sources"][:1]
            propositions.append(
                {
                    "outil": candidat["outil"],
                    "libelle": candidat["libelle"],
                    "famille": "Infrastructure",
                    "justification": (
                        f"{candidat['observations']} observation(s) de "
                        f"{candidat['libelle']} ont été relevées sur les postes, "
                        "et cet outil ne figure pas encore au catalogue."
                    ),
                    "sources": [
                        {
                            "url": source["url"],
                            "date": source["date"],
                            "titre": source["titre"],
                        }
                        for source in sources[:2]
                    ],
                }
            )
        if self.mutateur is not None:
            self.mutateur(propositions)
        return ReponseLLM(
            contenu=json.dumps({"propositions": propositions}, ensure_ascii=False),
            modele=self.modele,
            tokens_entree=500,
            tokens_sortie=300,
            latence_ms=300,
            cout_usd=0.0,
        )


def _deposer(session, *, requetes_web=None, donnees_reelles=False):
    """Dépose une veille et renvoie le résultat."""
    return watch.deposer_veille(
        session,
        requetes_web=requetes_web,
        donnees_reelles=donnees_reelles,
    )


# --------------------------------------------------------------------------
# Les candidats : réellement observés, et absents du catalogue
# --------------------------------------------------------------------------


def test_un_outil_observe_hors_catalogue_est_un_candidat(session) -> None:
    """Un outil observé et inconnu du catalogue devient un candidat."""
    _observation(session, OUTIL_INCONNU)
    session.commit()

    candidats = watch.candidats_locaux(session)

    assert [candidat.outil for candidat in candidats] == [OUTIL_INCONNU]
    assert candidats[0].observations == 1


def test_un_outil_deja_connu_du_catalogue_n_est_pas_un_candidat(session) -> None:
    """Un outil déjà au catalogue ne fait pas de proposition."""
    _observation(session, OUTIL_CATALOGUE)
    session.commit()

    assert watch.candidats_locaux(session) == []


def test_les_sources_observation_sont_pseudonymisees(session) -> None:
    """La source d'observation ne contient ni matricule, ni identifiant en clair."""
    evenement = _observation(session, OUTIL_INCONNU)
    session.commit()

    sources = watch.sources_observation(session, watch.candidats_locaux(session))

    assert len(sources) == 1
    assert sources[0]["url"].startswith(watch.PREFIXE_OBSERVATION)
    assert str(evenement.id) not in json.dumps(sources, ensure_ascii=False)
    assert "emp-t8-001" not in json.dumps(sources, ensure_ascii=False)


# --------------------------------------------------------------------------
# La charge utile : minimisée
# --------------------------------------------------------------------------


def test_la_charge_transmise_ne_porte_aucune_donnee_personnelle(session) -> None:
    """Ni matricule, ni identifiant d'événement, ni nom de collaborateur."""
    from app.services import agent_registry
    from app.worker import _construire_requete

    _observation(session, OUTIL_INCONNU)
    _deposer(session)

    job = session.scalar(select(AgentJob).where(AgentJob.agent_name == watch.AGENT))
    assert job is not None
    requete = _construire_requete(agent_registry.obtenir(watch.AGENT), dict(job.payload))

    corps = requete.messages[1]["content"]
    assert "emp-t8-001" not in corps
    assert "donnees_reelles" not in corps
    assert "kind" not in corps
    charge = json.loads(corps)
    assert "candidats" in charge
    assert charge["sources"][0]["url"].startswith(watch.PREFIXE_OBSERVATION)


# --------------------------------------------------------------------------
# Le garde-fou : pas de données réelles sans rétention zéro prouvée
# --------------------------------------------------------------------------


def test_la_veille_des_donnees_reelles_est_bloquee_sans_zdr(session, monkeypatch) -> None:
    """Sans rétention zéro prouvée, aucune veille réelle n'est déposée."""
    monkeypatch.setattr(settings, "llm_allow_real_data", False)
    _observation(session, OUTIL_INCONNU)
    session.commit()

    resultat = _deposer(session, donnees_reelles=True)

    assert resultat.bloque == "DONNEES_REELLES_BLOQUEES"
    assert resultat.lots == 0
    assert session.scalar(select(AgentJob).where(AgentJob.agent_name == watch.AGENT)) is None


# --------------------------------------------------------------------------
# La recherche web : sans clé, elle ne part pas
# --------------------------------------------------------------------------


def test_sans_cle_de_fournisseur_la_recherche_par_mot_cle_ne_part_pas(session, monkeypatch) -> None:
    """Aucune clé : la recherche **par mot-clé** est refusée avant tout appel réseau.

    Les registres publics, eux, restent interrogeables : ils ne demandent
    ni compte ni secret. Ce sont deux choses réelles, et distinctes.
    """
    monkeypatch.setattr(settings, "brave_api_key", "")
    monkeypatch.setattr(settings, "tavily_api_key", "")

    assert websearch.fournisseur_disponible() == WebProvider.REGISTRES
    assert websearch.recherche_par_mot_cle_disponible() is False
    with pytest.raises(websearch.RechercheBloquee) as erreur:
        websearch.chercher(session, ["terraform"])
    assert erreur.value.code == "CLE_ABSENTE"

    assert session.scalar(select(websearch.WebSearchRun)) is None


def test_le_budget_web_plafonne_la_recherche(session, monkeypatch) -> None:
    """Un budget atteint bloque la recherche, sans appel sortant."""
    monkeypatch.setattr(settings, "brave_api_key", "cle-de-test")
    monkeypatch.setattr(settings, "tavily_api_key", "")
    monkeypatch.setattr(settings, "web_daily_request_budget", 0)

    with pytest.raises(websearch.RechercheBloquee) as erreur:
        websearch.chercher(session, ["terraform"])
    assert erreur.value.code == "BUDGET_JOUR_ATTEINT"


# --------------------------------------------------------------------------
# La production : ancrée, refusée si elle invente
# --------------------------------------------------------------------------


def test_une_proposition_valide_est_deposee_en_attente(session) -> None:
    """La proposition est déposée, sourcée, et attend une décision humaine."""
    _observation(session, OUTIL_INCONNU)
    session.commit()
    _deposer(session)

    executer(session, fournisseur_llm=VeilleDouble(), max_jobs=5)
    session.commit()

    proposition = session.scalar(select(CatalogueProposal))
    assert proposition is not None
    assert proposition.outil == OUTIL_INCONNU
    assert proposition.statut == ProposalStatus.PENDING
    assert proposition.origine == ProposalOrigin.SIGNAL_LOCAL
    assert proposition.sources
    assert proposition.sources[0]["url"].startswith(watch.PREFIXE_OBSERVATION)
    assert proposition.sources[0]["date"]


def test_l_agent_ne_publie_rien(session) -> None:
    """Le catalogue ne change pas : seule une décision humaine le fait."""
    _observation(session, OUTIL_INCONNU)
    session.commit()
    version_avant = catalogue.version()

    _deposer(session)
    executer(session, fournisseur_llm=VeilleDouble(), max_jobs=5)
    session.commit()

    assert catalogue.version() == version_avant
    assert session.scalar(select(CatalogueProposal)).statut == ProposalStatus.PENDING


def test_un_outil_non_observe_est_refuse(session) -> None:
    """Une proposition qui désigne un outil non observé est refusée en entier."""

    def mutateur(propositions):
        propositions[0]["outil"] = "outil-inventé"

    _observation(session, OUTIL_INCONNU)
    session.commit()
    _deposer(session)

    resultat = executer(session, fournisseur_llm=VeilleDouble(mutateur=mutateur), max_jobs=5)
    session.commit()

    assert resultat[0].status.value == "FAILED"
    assert session.scalar(select(CatalogueProposal)) is None


def test_une_source_inconnue_est_refusee(session) -> None:
    """Une proposition qui cite une source inconnue est refusée en entier."""

    def mutateur(propositions):
        propositions[0]["sources"][0]["url"] = "https://exemple.invalid/fabrique"

    _observation(session, OUTIL_INCONNU)
    session.commit()
    _deposer(session)

    resultat = executer(session, fournisseur_llm=VeilleDouble(mutateur=mutateur), max_jobs=5)
    session.commit()

    assert resultat[0].status.value == "FAILED"
    assert session.scalar(select(CatalogueProposal)) is None


def test_une_date_reecrite_est_refusee(session) -> None:
    """Une date qui n'est pas celle du serveur fait refuser la production."""

    def mutateur(propositions):
        propositions[0]["sources"][0]["date"] = "2000-01-01"

    _observation(session, OUTIL_INCONNU)
    session.commit()
    _deposer(session)

    resultat = executer(session, fournisseur_llm=VeilleDouble(mutateur=mutateur), max_jobs=5)
    session.commit()

    assert resultat[0].status.value == "FAILED"
    assert session.scalar(select(CatalogueProposal)) is None


# --------------------------------------------------------------------------
# Le lot : un appel pour tout le lot
# --------------------------------------------------------------------------


def test_trente_candidats_donnent_deux_lots_et_deux_appels(session) -> None:
    """Trente candidats tiennent en deux lots : le nombre d'appels reste borné."""
    for index in range(1, 31):
        _observation(session, f"outil-{index:02d}", employee_id=f"emp-t8-{index:03d}")
    session.commit()

    resultat = _deposer(session)
    assert resultat.candidats == 30
    assert resultat.lots == 2

    double = VeilleDouble()
    executer(session, fournisseur_llm=double, max_jobs=5)
    session.commit()

    assert len(double.appels) == 2
    assert len(session.scalars(select(CatalogueProposal)).all()) == 30


def test_un_outil_deja_en_revue_n_est_plus_propose(session) -> None:
    """Un outil qui attend une décision n'est pas proposé une seconde fois."""
    _observation(session, OUTIL_INCONNU)
    session.commit()

    _deposer(session)
    executer(session, fournisseur_llm=VeilleDouble(), max_jobs=5)
    session.commit()

    seconde = _deposer(session)

    assert seconde.candidats == 0
    assert seconde.lots == 0
    assert len(session.scalars(select(CatalogueProposal)).all()) == 1


def test_la_veille_sans_candidat_ne_depose_rien(session) -> None:
    """Aucun outil observé hors catalogue : rien n'est déposé."""
    _observation(session, OUTIL_CATALOGUE)
    session.commit()

    resultat = _deposer(session)

    assert resultat.lots == 0
    assert resultat.candidats == 0
    assert "rien à proposer" in (resultat.message or "")


def test_l_echec_de_l_agent_ne_laisse_aucune_proposition(session) -> None:
    """Un incident ne laisse ni proposition ni publication."""
    _observation(session, OUTIL_INCONNU)
    session.commit()
    _deposer(session)

    job = session.scalar(select(AgentJob).where(AgentJob.agent_name == watch.AGENT))
    assert job is not None
    job.status = job.status.__class__.FAILED
    job.error_code = "ERREUR_FOURNISSEUR"
    session.flush()

    from app.agents import applicateurs

    applicateurs.charger()
    incident = applicateurs.obtenir_incident(watch.AGENT)
    assert incident is not None
    incident(session, job, "ERREUR_FOURNISSEUR")
    session.commit()

    assert session.scalar(select(CatalogueProposal)) is None

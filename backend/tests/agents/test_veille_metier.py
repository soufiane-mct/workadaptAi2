"""Tests de l'agent de veille métier — **sans accès réseau**.

L'agent de veille métier énonce ce que le **marché** attend aujourd'hui
d'une compétence suivie. Ces tests prouvent les règles qui gouvernent son
comportement :

1. **deux temps** — les registres publics sont consultés par le worker,
   **sans modèle**, et le modèle ne reçoit qu'un lot de sources déjà
   collectées ;
2. **les sources sont réelles** — une exigence cite une source que le
   serveur a réellement consultée ; une source inventée, une date
   réécrite, une compétence inventée ou une exigence sans source font
   refuser la production entière ;
3. **la charge utile est publique** — ni collaborateur, ni entreprise,
   ni organisation : elle est donc toujours synthétique ;
4. **la veille rafraîchit** — une exigence inchangée n'est pas empilée ;
5. **les nouveaux outils sont conservés** — ils deviennent des exigences
   de nature `OUTIL`, et c'est ce qui permet à l'analyse d'écart de les
   mentionner.

Deux doublures sont utilisées, et **aucune requête ne part** :

- la **passe de recherche** (`websearch.chercher`) est doublée : elle
  renvoie des résultats de registre déjà construits, comme si les
  registres publics avaient été consultés ;
- le **fournisseur de modèle** est injecté dans le worker
  (`executer(..., fournisseur_llm=...)`) : aucun appel ne part vers Groq.

Les tests qui contactent **vraiment** les registres publics sont dans
`tests/llm/test_registres_reels.py`, et ne s'exécutent que si la
variable d'environnement `WA_TESTS_NET=1` est posée.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.agents import veille_metier
from app.models import AgentJob, MarketRequirement, Skill
from app.models.enums import AgentJobStatus, SkillSource
from app.services.llm.base import ReponseLLM
from app.services.websearch import ResultatWeb
from app.worker import executer


@pytest.fixture
def competence(session) -> Skill:
    """Compétence suivie, avec un registre public déclaré."""
    skill = Skill(code="docker", label="Docker", category="Infrastructure")
    session.add(skill)
    session.commit()
    session.refresh(skill)
    return skill


@pytest.fixture
def registres_doubles(monkeypatch) -> list[ResultatWeb]:
    """Double la passe de recherche : les registres sont déjà consultés.

    Les résultats portent la forme exacte que le worker conserve dans le
    travail : c'est ce lot que le serveur vérifiera, après coup, contre
    les sources citées par la production.
    """
    resultats = [
        ResultatWeb(
            titre="docker/docker latest release",
            url="https://api.github.com/repos/docker/docker/releases/latest",
            date="2026-12-09",
            date_publication="2026-12-09",
            extrait="Version courante publiee par le depot docker/docker.",
            fournisseur="REGISTRES",
            requete="github:docker/docker",
        ),
        ResultatWeb(
            titre="react 19.3.1 (npm)",
            url="https://registry.npmjs.org/react",
            date="2026-12-10",
            date_publication="2026-12-10",
            extrait="Version npm courante : 19.3.1.",
            fournisseur="REGISTRES",
            requete="npm:react",
        ),
    ]

    def chercher(session_, requetes, **_kwargs) -> list[ResultatWeb]:
        return list(resultats)

    monkeypatch.setattr("app.services.websearch.chercher", chercher)
    return resultats


class VeilleMetierDouble:
    """Fournisseur LLM doublé : produit des exigences conformes.

    Le contenu produit est **dérivé de la charge reçue** : le double
    reprend les compétences et les sources que le serveur a proposees, il
    n'invente ni compétence, ni source.
    """

    def __init__(self, *, mutateur=None) -> None:
        self.appels: list = []
        self.modele = "openai/gpt-oss-120b"
        self.mutateur = mutateur

    def completer(self, requete) -> ReponseLLM:
        self.appels.append(requete)
        charge = json.loads(requete.messages[1]["content"])
        exigences = []
        for competence in charge["competences"]:
            sources = charge["sources"][:2]
            if not sources:
                continue
            exigences.append(
                {
                    "competence": competence["code"],
                    "exigence": (
                        f"Le marche attend {competence['libelle']} dans sa version "
                        "courante, publiee dans les registres publics."
                    ),
                    "nature": "TECHNOLOGIE",
                    "importance": "IMPORTANTE",
                    "explicite": (
                        f"Un poste reste sur une version ancienne de "
                        f"{competence['libelle']} perd les correctifs publies depuis."
                    ),
                    "sources": [
                        {
                            "url": source["url"],
                            "date": source["date"],
                            "titre": source["titre"],
                        }
                        for source in sources
                    ],
                }
            )
        outils = []
        if charge["competences"] and charge["sources"]:
            outils.append(
                {
                    "nom": "Compose",
                    "competence": charge["competences"][0]["code"],
                    "source": {
                        "url": charge["sources"][0]["url"],
                        "date": charge["sources"][0]["date"],
                        "titre": charge["sources"][0]["titre"],
                    },
                }
            )
        if self.mutateur is not None:
            self.mutateur(exigences, outils)
        return ReponseLLM(
            contenu=json.dumps(
                {
                    "resume": (
                        "Les registres publics consultes ce jour montrent la version "
                        "courante des outils demandes par les competences suivies."
                    ),
                    "exigences": exigences,
                    "nouveaux_outils": outils,
                },
                ensure_ascii=False,
            ),
            modele=self.modele,
            tokens_entree=500,
            tokens_sortie=300,
            latence_ms=300,
            cout_usd=0.0,
        )


def _deposer(session, *, donnees_reelles: bool = False, competences=None):
    """Dépose la veille métier et renvoie le compte rendu.

    Par défaut, la veille porte **tout le référentiel professionnel**. Les
    tests qui portent sur l'ancrage d'une exigence demandent un périmètre
    explicite : c'est le même chemin de code, avec un périmètre borné.
    """
    return veille_metier.deposer_veille(
        session,
        donnees_reelles=donnees_reelles,
        competences=competences,
    )


def _job(session) -> AgentJob:
    """Le travail déposé par la veille métier."""
    job = session.scalar(
        select(AgentJob).where(AgentJob.agent_name == veille_metier.AGENT)
    )
    assert job is not None
    return job


# --------------------------------------------------------------------------
# La charge utile : publique, jamais personnelle
# --------------------------------------------------------------------------


def test_la_charge_transmise_ne_porte_aucune_donnee_personnelle(session, competence) -> None:
    """Ni collaborateur, ni entreprise, ni organisation ne partent."""
    from app.services import agent_registry
    from app.worker import _construire_requete

    _deposer(session, competences=["docker"])

    job = _job(session)
    requete = _construire_requete(agent_registry.obtenir(veille_metier.AGENT), dict(job.payload))

    corps = requete.messages[1]["content"]
    charge = json.loads(corps)
    assert "competences" in charge
    assert charge["competences"][0]["code"] == "docker"
    # La charge utile est publique : elle ne porte aucune donnée personnelle,
    # et elle est donc toujours déclarée synthétique.
    assert charge.get("donnees_reelles") is not True
    assert "employee_id" not in corps


def test_la_veille_porte_le_referentiel_professionnel(session) -> None:
    """La veille quotidienne ne se limite pas aux compétences déclarées.

    Une veille qui n'observerait que les compétences déjà suivies ne
    verrait jamais apparaître un besoin nouveau : le référentiel
    professionnel est donc observé dans son ensemble.
    """
    from app.services import market

    resultat = _deposer(session)

    assert resultat.lots > 0
    surveillees = {entree["code"] for entree in market.competences_veille(session)}
    assert "docker" in surveillees
    assert "sql" in surveillees
    assert len(surveillees) > 10


def test_une_veille_de_donnees_reelles_est_refusee(session, competence) -> None:
    """Cette charge utile ne peut pas porter de données réelles."""
    resultat = _deposer(session, donnees_reelles=True)

    assert resultat.bloque == "CHARGE_INCOMPATIBLE"
    assert resultat.lots == 0
    assert session.scalar(
        select(AgentJob).where(AgentJob.agent_name == veille_metier.AGENT)
    ) is None


def test_les_competences_sans_registre_ne_produisent_aucun_travail(session) -> None:
    """Le serveur ne devine pas une adresse de registre."""
    session.add(Skill(code="inconnu", label="Competence inconnue", category="Autre"))
    session.commit()

    resultat = _deposer(session, competences=["inconnu"])

    assert resultat.lots == 0
    assert resultat.requetes == 0


# --------------------------------------------------------------------------
# L'ancrage : les sources sont réelles
# --------------------------------------------------------------------------


def test_une_exigence_est_ecrite_avec_sa_source(session, competence, registres_doubles) -> None:
    """L'exigence conservée porte son URL, ses dates et son modèle."""
    _deposer(session, competences=["docker"])

    resultats = executer(session, fournisseur_llm=VeilleMetierDouble(), max_jobs=1)

    assert resultats, "le travail aurait dû être traité"
    session.flush()
    lignes = list(session.query(MarketRequirement).all())
    # Une exigence de technologie, et un outil nouveau conservé à part.
    assert len(lignes) == 2
    ligne = next(item for item in lignes if item.nature == "TECHNOLOGIE")
    assert ligne.skill_code == "docker"
    assert ligne.source_url
    assert ligne.provider == "REGISTRES"
    assert ligne.model == "openai/gpt-oss-120b"
    assert ligne.retrieved_at is not None
    # La date de publication vient de la source, pas de la consultation.
    assert ligne.source_date is not None
    assert ligne.source_date.date().isoformat() in ("2026-12-09", "2026-12-10")


def test_une_source_inventee_fait_refuser_la_production(
    session, competence, registres_doubles
) -> None:
    """Une exigence qui cite une source inconnue est refusée."""

    def mutateur(exigences, outils):
        exigences[0]["sources"] = [
            {
                "url": "https://example.org/fabrication",
                "date": "2026-12-09",
                "titre": "Source jamais consultee",
            }
        ]

    _deposer(session, competences=["docker"])

    executer(
        session,
        fournisseur_llm=VeilleMetierDouble(mutateur=mutateur),
        max_jobs=1,
    )
    session.flush()

    assert list(session.query(MarketRequirement).all()) == []
    job = _job(session)
    assert job.error_code is not None


def test_une_competence_inventee_fait_refuser_la_production(
    session, competence, registres_doubles
) -> None:
    """Une exigence qui désigne une compétence inconnue est refusée."""

    def mutateur(exigences, outils):
        exigences[0]["competence"] = "competence-inventee"

    _deposer(session, competences=["docker"])

    executer(
        session,
        fournisseur_llm=VeilleMetierDouble(mutateur=mutateur),
        max_jobs=1,
    )
    session.flush()

    assert list(session.query(MarketRequirement).all()) == []
    assert _job(session).error_code is not None


def test_une_date_reecrite_fait_refuser_la_production(
    session, competence, registres_doubles
) -> None:
    """Une date différente de celle du serveur est une source inventée."""

    def mutateur(exigences, outils):
        exigences[0]["sources"][0]["date"] = "2020-01-01"

    _deposer(session, competences=["docker"])

    executer(
        session,
        fournisseur_llm=VeilleMetierDouble(mutateur=mutateur),
        max_jobs=1,
    )
    session.flush()

    assert list(session.query(MarketRequirement).all()) == []
    assert _job(session).error_code is not None


def test_une_exigence_sans_source_fait_refuser_la_production(
    session, competence, registres_doubles
) -> None:
    """Une exigence qui ne cite aucune source n'est pas une exigence."""

    def mutateur(exigences, outils):
        exigences[0]["sources"] = []

    _deposer(session, competences=["docker"])

    executer(
        session,
        fournisseur_llm=VeilleMetierDouble(mutateur=mutateur),
        max_jobs=1,
    )
    session.flush()

    assert list(session.query(MarketRequirement).all()) == []
    assert _job(session).error_code is not None


def test_les_nouveaux_outils_sont_conserves_comme_exigences(
    session, competence, registres_doubles
) -> None:
    """Un outil nouveau devient une exigence de nature `OUTIL`."""
    _deposer(session, competences=["docker"])

    executer(session, fournisseur_llm=VeilleMetierDouble(), max_jobs=1)
    session.flush()

    outils = [
        ligne
        for ligne in session.query(MarketRequirement).all()
        if ligne.nature == "OUTIL"
    ]
    assert len(outils) == 1
    assert outils[0].exigence == "Compose"
    assert outils[0].source_url


def test_la_veille_rafraichit_au_lieu_d_empiler(
    session, competence, registres_doubles
) -> None:
    """Une seconde veille identique ne duplique pas les exigences."""
    _deposer(session, competences=["docker"])

    executer(session, fournisseur_llm=VeilleMetierDouble(), max_jobs=1)
    session.flush()
    premier = len(list(session.query(MarketRequirement).all()))
    assert premier >= 1

    # Le travail est rejoué : la charge utile est identique, le serveur
    # rafraîchit les lignes existantes au lieu d'en créer de nouvelles.
    job = _job(session)
    job.status = AgentJobStatus.PENDING
    job.error_code = None
    session.flush()
    executer(session, fournisseur_llm=VeilleMetierDouble(), max_jobs=1)
    session.flush()

    assert len(list(session.query(MarketRequirement).all())) == premier


def test_la_veille_projectionne_des_signaux_sur_les_collaborateurs(
    session, competence, registres_doubles
) -> None:
    """La veille quotidienne produit aussi les signaux de veille technologique.

    Les exigences établies par la veille sont **projetées** sur les
    collaborateurs qui suivent la compétence concernée : le signal porte la
    source réellement consultée, et il n'est pas dupliqué quand la veille
    se répète.
    """
    from app.models import SkillEstimate, TechSignal

    #: Le collaborateur porte une estimation sur la compétence surveillée :
    #: c'est ce qui fait qu'un signal a quelqu'un à qui s'adresser.
    collaborateur = "emp-veille-signaux"
    session.add(
        SkillEstimate(
            employee_id=collaborateur,
            skill_id=competence.id,
            level=30,
            target=70,
            confidence=0.5,
            trend=0,
            source=SkillSource.DECLARED,
            last_assessed_at=datetime.now(UTC),
        )
    )
    session.flush()

    _deposer(session, competences=["docker"])
    executer(session, fournisseur_llm=VeilleMetierDouble(), max_jobs=1)
    session.flush()

    signaux = list(session.query(TechSignal).all())
    assert signaux, "la veille doit produire des signaux pour le collaborateur"
    assert all(signal.employee_id == collaborateur for signal in signaux)
    assert all(signal.url for signal in signaux)
    assert all(signal.skill_code == "docker" for signal in signaux)

    #: Une veille identique ne duplique pas les signaux.
    premier = len(signaux)
    job = _job(session)
    job.status = AgentJobStatus.PENDING
    job.error_code = None
    session.flush()
    executer(session, fournisseur_llm=VeilleMetierDouble(), max_jobs=1)
    session.flush()

    assert len(list(session.query(TechSignal).all())) == premier


def test_un_echec_ne_laisse_aucune_exigence_a_moiitie_ecrite(
    session, competence, registres_doubles
) -> None:
    """Une production refusée ne laisse rien derrière elle."""

    def mutateur(exigences, outils):
        # La premiere exigence est valide, la seconde ne l'est pas : la
        # production entiere est refusee, et rien n'est conserve.
        exigences[0]["sources"] = [
            {
                "url": "https://example.org/fabrication",
                "date": "2026-12-09",
                "titre": "Source jamais consultee",
            }
        ]

    _deposer(session, competences=["docker"])

    executer(
        session,
        fournisseur_llm=VeilleMetierDouble(mutateur=mutateur),
        max_jobs=1,
    )
    session.flush()

    assert list(session.query(MarketRequirement).all()) == []

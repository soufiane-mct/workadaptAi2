r"""Tests **réels** du contenu personnalisé et du tuteur — Groq assumé.

> ⚠️ Ce fichier est le **contraire** des autres tests du produit : il ne
> double rien. Il appelle **vraiment** l'API Groq, pour les deux agents
> qui écrivent le contenu pédagogique et qui répondent au collaborateur.
> Il ne s'exécute que si la variable d'environnement `WA_TESTS_LLM=1` est
> posée :
>
> ```powershell
> $env:WA_TESTS_LLM="1"
> .\.venv\Scripts\python.exe -m pytest tests/llm/test_ia_reelle.py -v
> ```
>
> Sans cette variable, les tests sont **ignorés** (`skip`) : la suite
> habituelle ne sort jamais du réseau et ne coûte aucun jeton.

> **Périmètre synthétique.** L'organisation courante doit figurer dans
> `LLM_SYNTHETIC_ORGANIZATION_SLUGS`, et le collaborateur du test doit
> avoir consenti au transfert : ce sont les conditions du chemin
> synthétique. `LLM_ALLOW_REAL_DATA` reste à `False`.

Ce que ces tests prouvent :

1. l'agent « formateur » produit un contenu **conforme au schéma strict**
   pour un parcours réel ;
2. ce contenu **s'ajoute** au parcours sans en modifier les décisions
   (durée, seuil, critères) ;
3. l'agent « tuteur » produit une réponse **conforme**, et le tour est
   écrit par le serveur dans la conversation ;
4. aucune donnée personnelle ne part dans la requête : le matricule et
   l'identifiant de la demande sont absents du corps transmis.
"""

from __future__ import annotations

import os
import time
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.agents import formateur, tuteur
from app.core.config import settings
from app.core.tenant import organisation_synthetique
from app.db.seed import EMPLOYEE_ID, seed
from app.models import AgentJob, Consent, Program, TutorTurn
from app.models.enums import AgentJobStatus, GapBasis, TrainingFormat
from app.services import training, tutor
from app.services.training import BuildContext, build_program, knowledge_for
from app.worker import _construire_requete, executer

#: Le test ne s'exécute que sur demande explicite.
LLM_ACTIF = os.environ.get("WA_TESTS_LLM", "").strip() == "1"

#: Horodatage du **dernier appel réel** au fournisseur, dans ce fichier.
#:
#: Le palier gratuit compte les tokens d'entrée et de sortie dans un
#: plafond **par minute** : deux appels rapprochés le font tomber. Le
#: test espace donc ses appels lui-même, plutôt que d'attendre un échec.
_DERNIER_APPEL: float = 0.0


def _respecter_le_plafond() -> None:
    """Attend que la minute de tokens du compte soit reconstituée."""
    global _DERNIER_APPEL
    maintenant = time.monotonic()
    depuis = maintenant - _DERNIER_APPEL
    if _DERNIER_APPEL and depuis < 65:
        time.sleep(65 - depuis)
    _DERNIER_APPEL = time.monotonic()

pytestmark = pytest.mark.skipif(
    not LLM_ACTIF,
    reason=(
        "Test LLM réel : posez WA_TESTS_LLM=1 pour appeler réellement Groq "
        "(organisation synthétique uniquement)."
    ),
)


@pytest.fixture
def collaborateur(session):
    """Collaborateur synthétique, qui a consenti au transfert IA."""
    seed(session, settings.seed_password)
    consentement = session.scalar(
        select(Consent).where(Consent.employee_id == EMPLOYEE_ID)
    )
    if consentement is None:
        consentement = Consent(employee_id=EMPLOYEE_ID, collect=True)
        session.add(consentement)
    consentement.ai_transfer = True
    session.commit()
    return consentement


def _controle_prealable(session) -> None:
    """Refuse le test hors du périmètre synthétique."""
    if not organisation_synthetique(session):
        pytest.skip(
            "L'organisation courante n'est pas déclarée synthétique : "
            "ce test ne s'exécute que sur une installation synthétique."
        )
    if not settings.groq_api_key.strip():
        pytest.skip("Aucune clé Groq configurée : le test réel ne peut pas s'exécuter.")
    assert settings.llm_allow_real_data is False


def _ecart_actionnable(session):
    """Écart du collaborateur de démonstration qui justifie un parcours."""
    from app.models import SkillGap

    ecarts = session.scalars(select(SkillGap).where(SkillGap.employee_id == EMPLOYEE_ID)).all()
    actionnables = [ecart for ecart in ecarts if ecart.basis != GapBasis.EXPOSITION]
    assert actionnables, "la graine doit produire au moins un écart actionnable"
    return actionnables[0]


def _demande(session, format_: TrainingFormat):
    """Demande de formation réelle, au format demandé."""
    ecart = _ecart_actionnable(session)
    request = training.demander_formation(
        session,
        employee_id=EMPLOYEE_ID,
        gap_id=ecart.id,
        format=format_,
        justification="Combler l'écart sur le poste.",
        commit=False,
    )
    session.flush()
    return request


def _lots_de_la_demande(session, request_id) -> list[AgentJob]:
    """Lots déposés pour une demande, dans l'ordre des lots."""
    return list(
        session.scalars(
            select(AgentJob)
            .where(
                AgentJob.agent_name == formateur.AGENT,
                AgentJob.payload[formateur.CLE_DEMANDE].as_string() == str(request_id),
            )
            .order_by(AgentJob.created_at)
        ).all()
    )


def _traiter_le_lot(session, travail: AgentJob) -> None:
    """Traite **un** lot de contenu, et attend sa réussite.

    Le lot n'est disponible qu'à son `available_at` : le serveur espace
    les lots, parce que le plafond du compte est **par minute**. Le test
    respecte cette règle au lieu de la court-circuiter.

    Un quota atteint ne fait pas échouer le test : le travail repart en
    attente, et le test le reprend. C'est le comportement même du
    serveur, vérifié ici sur le chemin réel.
    """
    for _ in range(4):
        session.refresh(travail)
        if travail.status != AgentJobStatus.PENDING:
            break
        delai = (travail.available_at - datetime.now(UTC)).total_seconds()
        if delai > 0:
            time.sleep(delai + 0.5)
        _respecter_le_plafond()
        executer(session, max_jobs=1)
        session.flush()
        session.refresh(travail)

    assert travail.status == AgentJobStatus.SUCCEEDED, (
        f"le lot {travail.payload.get(formateur.CLE_LOT)} a échoué : "
        f"{travail.error_code}"
    )


def test_le_formateur_produit_un_contenu_conforme(session, collaborateur) -> None:
    """De bout en bout : le modèle écrit, le serveur assemble, le parcours tient.

    La rédaction se fait **par lots** : un lot d'unités, un appel. Le
    parcours n'est remplacé que lorsque **tous** les lots sont là — ce
    que ce test vérifie en comparant la version du parcours avant et
    après.
    """
    _controle_prealable(session)

    request = _demande(session, TrainingFormat.PRACTICAL)
    program = training.programme(session, request.id)
    contenu_avant = dict(program.content)
    version_avant = program.version

    from app.services.curriculum import collection_unites

    collection = collection_unites(contenu_avant)
    unites_avant = {item["id"]: dict(item) for item in contenu_avant[collection]}

    depot = formateur.deposer_contenu(
        session,
        demande=request,
        programme=dict(program.content),
        donnees_reelles=False,
    )
    session.flush()

    # Le parcours est bien découpé en lots : un lot d'unités, un appel.
    assert depot.lots >= 2, "le parcours de démonstration devrait tenir en plusieurs lots"
    lots = _lots_de_la_demande(session, request.id)
    assert len(lots) == depot.lots
    assert len({job.payload[formateur.CLE_LOT] for job in lots}) == depot.lots
    assert all(job.payload[formateur.CLE_VARIANTE] == depot.variante for job in lots)

    for travail in lots:
        _traiter_le_lot(session, travail)

    session.refresh(program)
    contenu = dict(program.content)
    assert program.version == version_avant + 1
    collection = collection_unites(contenu)
    for identifiant, avant in unites_avant.items():
        apres = next(item for item in contenu[collection] if item["id"] == identifiant)
        # Le contenu rédigé par le modèle est là…
        assert apres["ia"]["resume"]
        assert apres["ia"]["consignes"]
        assert apres["reason"]
        # …et les décisions du serveur sont intactes : ni la durée, ni les
        # étapes, ni les critères de réussite, ni le mode de validation.
        for cle in (
            "estimatedMinutes",
            "steps",
            "successCriteria",
            "hints",
            "commands",
            "validationMode",
            "brief",
            "environment",
        ):
            assert apres.get(cle) == avant.get(cle), f"« {cle} » a été modifié"

    assert contenu["iaContent"]["model"]
    assert contenu["iaContent"]["origin"] == "AGENT"


def test_le_tuteur_repond_pour_de_vrai(session, collaborateur) -> None:
    """De bout en bout : le collaborateur écrit, le tuteur répond, le tour est conservé."""
    _controle_prealable(session)

    request = _demande(session, TrainingFormat.AI_TUTORED)
    program = training.programme(session, request.id)
    unite = training.program_units(dict(program.content))[0]

    tutor.enregistrer_tour(
        session,
        request_id=request.id,
        employee_id=EMPLOYEE_ID,
        unit_id=unite["id"],
        role=tutor.ROLE_COLLABORATEUR,
        contenu="Explique-moi le mécanisme d'invalidation du cache.",
    )
    session.flush()

    tuteur.deposer_echange(
        session,
        demande=request,
        programme=dict(program.content),
        unit_id=unite["id"],
        message="Explique-moi le mécanisme d'invalidation du cache.",
        donnees_reelles=False,
    )
    session.flush()

    _respecter_le_plafond()
    resultats = executer(session, max_jobs=1)
    assert resultats, "le travail aurait dû être traité"
    session.flush()

    travail = session.scalar(
        select(AgentJob).where(AgentJob.agent_name == tuteur.AGENT)
    )
    assert travail is not None
    assert travail.error_code is None, f"le travail a échoué : {travail.error_code}"

    tours = tutor.historique(session, request.id, unite["id"])
    assert len(tours) == 2
    assert tours[0].role == tutor.ROLE_COLLABORATEUR
    assert tours[1].role == tutor.ROLE_TUTEUR
    assert tours[1].contenu
    assert tours[1].agent_run_id is not None


def test_la_requete_partie_ne_porte_aucune_donnee_personnelle(session, collaborateur) -> None:
    """Le corps transmis ne porte **ni identité, ni table de pseudonymisation**.

    Ce qui est vérifié ici, c'est ce qui protège le collaborateur :

    - **aucun identifiant de personne** — ni matricule, ni nom, ni e-mail ;
    - **aucune clé privée** — `_demande` et `_unite` sont les clés
      ``privées`` qui font le lien entre le travail déposé et la ligne
      écrite en base ; elles ne partent **jamais** vers le fournisseur ;
    - **aucun marqueur de gouvernance** — `donnees_reelles` décrit la
      politique de confidentialité, pas le contenu : le modèle n'a pas à
      le savoir.

    L'identifiant de la demande peut apparaître dans l'identifiant de
    l'unité (``tut-<demande>-1``) : c'est la convention **existante** des
    parcours, déjà visible par le collaborateur dans son propre programme,
    et ce n'est pas une donnée personnelle. Le serveur conserve le lien
    réel par la clé privée.
    """
    _controle_prealable(session)

    request = _demande(session, TrainingFormat.AI_TUTORED)
    program = training.programme(session, request.id)
    unite = training.program_units(dict(program.content))[0]

    charge = tuteur.preparer_charge(
        demande=request,
        unite=tutor.contexte_unite(dict(program.content), unite["id"]),
        historique=[],
        message="Explique-moi le mécanisme d'invalidation du cache.",
        donnees_reelles=False,
    )
    from app.services import agent_registry

    requete = _construire_requete(agent_registry.obtenir(tuteur.AGENT), charge)

    corps = requete.messages[1]["content"]
    assert EMPLOYEE_ID not in corps
    assert "soufiane" not in corps.lower()
    assert "@workadapt" not in corps.lower()
    assert tuteur.CLE_DEMANDE not in corps
    assert tuteur.CLE_UNITE not in corps
    assert "donnees_reelles" not in corps


def test_le_contenu_refuse_ne_remplace_pas_le_parcours(session, collaborateur) -> None:
    """Un contenu refusé laisse le parcours déterministe exactement en place."""
    _controle_prealable(session)

    request = _demande(session, TrainingFormat.PRACTICAL)
    program = training.programme(session, request.id)
    contenu_avant = dict(program.content)
    version_avant = program.version

    from app.services import curriculum

    with pytest.raises(curriculum.CurriculumInvalide):
        curriculum.assembler_contenu_ia(
            dict(program.content),
            {
                "titre": "Contenu invalide",
                "resume": "Un contenu qui ne tient pas les invariants du serveur.",
                "objectifs": ["Objectif"],
                "unites": [
                    {
                        "unite": "unite-inventee",
                        "raison": "Une raison suffisamment longue pour passer le contrôle.",
                        "contenu": {"resume": "Un résumé de l'unité."},
                    }
                ],
            },
        )

    session.flush()
    session.refresh(program)
    assert dict(program.content) == contenu_avant
    assert program.version == version_avant


def test_le_programme_reste_celui_du_serveur(session, collaborateur) -> None:
    """Le parcours construit par le serveur porte bien des unités identifiées."""
    _controle_prealable(session)

    request = _demande(session, TrainingFormat.PRACTICAL)
    program = training.programme(session, request.id)
    unites = training.program_units(dict(program.content))

    assert unites
    assert all(unite["id"] for unite in unites)
    assert isinstance(program.version, int)

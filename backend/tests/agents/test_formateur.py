"""Tests de l'agent « formateur » (contenu) — **sans accès réseau**.

Le formateur du plan (`trainer`) **compose** un parcours : il choisit des
unités déjà rédigées par le serveur. Le formateur du contenu (`formateur`)
**écrit** ce que le collaborateur va lire et faire dans chaque unité.

Ces tests prouvent les règles qui gouvernent son comportement :

1. **les sept formats, un seul schéma** — le format est une donnée du
   serveur, et le contenu produit s'applique à l'unité demandée ;
2. **rien n'est inventé** — l'agent ne produit qu'une entrée par unité
   **reçue** : une unité inconnue, une unité répétée ou une unité absente
   font refuser la production entière ;
3. **le serveur garde la main** — durée, seuil de maîtrise, critères de
   validation, volume, questions et corrections restent **exactement**
   ceux du serveur : l'agent n'y touche pas ;
4. **une raison par unité** — c'est elle qui dit au collaborateur pourquoi
   cette unité est là ;
5. **un refus ne dégrade rien** — le parcours déterministe reste en place.

Le fournisseur est **doublé** : aucun appel ne part vers Groq.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import Integer, cast, select

from app.agents import formateur
from app.core.config import settings
from app.db.seed import EMPLOYEE_ID, seed
from app.models import AgentArtifact, AgentJob, AgentRun, Program, Skill, SkillGap
from app.models.enums import (
    AgentJobStatus,
    AgentRunStatus,
    Domain,
    GapBasis,
    ProgramOrigin,
    TrainingFormat,
)
from app.services import curriculum, market, training
from app.services.llm.base import estimer_tokens_entree
from app.services.training import BuildContext, build_program, knowledge_for
from app.worker import _construire_requete

#: Mot de passe du compte de démonstration de la graine.
#:
#: Il vient de la **configuration**, et non d'une constante écrite ici : le
#: test ne doit pas réintroduire dans Git une valeur de mot de passe.
MOT_DE_PASSE = settings.seed_password


def _ecart_actionnable(session) -> SkillGap:
    """Écart du collaborateur de démonstration qui justifie un parcours."""
    ecarts = session.scalars(select(SkillGap).where(SkillGap.employee_id == EMPLOYEE_ID)).all()
    actionnables = [ecart for ecart in ecarts if ecart.basis != GapBasis.EXPOSITION]
    assert actionnables, "la graine doit produire au moins un écart actionnable"
    return actionnables[0]


@pytest.fixture
def parcours(session) -> tuple[BuildContext, dict]:
    """Parcours déterministe du collaborateur de démonstration.

    Il est construit par le **code du produit** : c'est le même chemin que
    celui de `demander_formation`, et le même contenu que celui que le
    collaborateur lit.
    """
    return _parcours(session, TrainingFormat.PRACTICAL)


@pytest.fixture
def parcours_interactif(session) -> tuple[BuildContext, dict]:
    """Parcours déterministe au format interactif.

    Ce format porte un **seuil de maîtrise** par unité : c'est la preuve
    que le contenu de l'agent n'y touche pas.
    """
    return _parcours(session, TrainingFormat.INTERACTIVE)


def _parcours(session, format_formation: TrainingFormat) -> tuple[BuildContext, dict]:
    """Parcours déterministe, dans le format demandé."""
    seed(session, MOT_DE_PASSE)
    ecart = _ecart_actionnable(session)
    competence = session.get(Skill, ecart.skill_id)
    assert competence is not None
    contexte = BuildContext(
        request_id=str(uuid.uuid4()),
        format=format_formation,
        skill_code=competence.code,
        skill_label=competence.label,
        subject=training.SUBJETS.get(competence.code, f"{competence.label} appliqué au poste"),
        domain=Domain.DEV,
        level_from=ecart.current_level,
        level_to=ecart.target_level,
        weekly_hours=training.HEURES_HEBDOMADAIRES,
    )
    pack = knowledge_for(
        competence.code,
        competence.label,
        contexte.subject,
        contexte.domain,
    )
    return contexte, build_program(contexte, pack)


def _contenu_valide(programme: dict) -> dict:
    """Contenu conforme : une entrée par unité, avec une raison chacune."""
    unites = training.program_units(programme)
    return {
        "titre": "Parcours personnalisé pour ce collaborateur",
        "resume": (
            "Un parcours dont le contenu a été rédigé pour ce collaborateur, "
            "à partir de son écart de niveau et des exigences du marché."
        ),
        "objectifs": [
            "Réussir les gestes du quotidien sans aide",
            "Expliquer les choix à un collègue",
        ],
        "unites": [
            {
                "unite": unite["id"],
                "raison": (
                    "Cette unité correspond directement à l'écart de niveau "
                    "observé sur ce poste."
                ),
                "contenu": {
                    "resume": f"Vous allez ici {unite['title']} sur votre poste.",
                    "notions": ["Notion reformulée pour ce collaborateur"],
                    "consignes": ["Observez, puis expliquez votre choix."],
                    "exemples": ["Un exemple tiré du quotidien de l'équipe."],
                    "questions": ["Que feriez-vous si le service était indisponible ?"],
                    "indices": ["Commencez par le mécanisme."],
                    "criteres": ["Le mécanisme est expliqué, pas seulement nommé."],
                    "signaux": ["Une latence qui monte sans demande."],
                    "prompts": ["Quel est le mécanisme derrière ce choix ?"],
                    "niveaux_explication": ["Une phrase.", "Trois phrases."],
                    "exercice": "Décrivez la procédure que vous suivriez.",
                    "attentes_exercice": ["Le mécanisme est nommé."],
                    "objectif_equipe": None,
                    "tache_individuelle": None,
                    "livrable": None,
                },
            }
            for unite in unites
        ],
    }


def _code_erreur(programme: dict, contenu: dict) -> str:
    """Code d'erreur du refus, pour un contenu invalide."""
    with pytest.raises(curriculum.CurriculumInvalide) as erreur:
        curriculum.assembler_contenu_ia(programme, contenu)
    return erreur.value.code


# --------------------------------------------------------------------------
# L'assemblage : le serveur garde la main
# --------------------------------------------------------------------------


def test_le_contenu_est_ajoute_au_parcours_sans_le_remplacer(parcours) -> None:
    """Le parcours conserve ses décisions : seul le texte change."""
    _, programme = parcours
    avant = dict(programme["labs"][0])

    nouveau = curriculum.assembler_contenu_ia(
        programme,
        _contenu_valide(programme),
        model="openai/gpt-oss-120b",
        run_id=str(uuid.uuid4()),
    )

    assert nouveau["completion"] == programme["completion"]
    assert nouveau["estimatedHours"] == programme["estimatedHours"]
    assert nouveau["studyPlan"] == programme["studyPlan"]
    for ancienne, nouvelle in zip(programme["labs"], nouveau["labs"], strict=True):
        # Les éléments de décision du serveur sont intacts, au caractère près.
        assert nouvelle["steps"] == ancienne["steps"]
        assert nouvelle["successCriteria"] == ancienne["successCriteria"]
        assert nouvelle["environment"] == ancienne["environment"]
        assert nouvelle["estimatedMinutes"] == ancienne["estimatedMinutes"]
        # Et le contenu rédigé par l'agent est là.
        assert nouvelle["ia"]["resume"]
        assert nouvelle["ia"]["consignes"]
        assert nouvelle["reason"]
        assert nouvelle["generatedBy"] == "agent"
    assert avant != nouveau["labs"][0]


def test_le_seuil_de_maitrise_reste_celui_du_serveur(parcours_interactif) -> None:
    """Le seuil de maîtrise n'appartient pas à l'agent."""
    _, programme = parcours_interactif

    nouveau = curriculum.assembler_contenu_ia(
        programme,
        _contenu_valide(programme),
        model="openai/gpt-oss-120b",
        run_id=str(uuid.uuid4()),
    )

    for ancienne, nouvelle in zip(programme["drillSets"], nouveau["drillSets"], strict=True):
        assert nouvelle["masteryThreshold"] == ancienne["masteryThreshold"]
        assert nouvelle["drills"] == ancienne["drills"]
        assert nouvelle["spacedReview"] == ancienne["spacedReview"]
        assert nouvelle["ia"]["resume"]
        assert nouvelle["reason"]


def test_le_contenu_est_versionne_et_attribue_a_un_agent(parcours) -> None:
    """La provenance du contenu est écrite : modèle, exécution, date."""
    _, programme = parcours
    nouveau = curriculum.assembler_contenu_ia(
        programme,
        _contenu_valide(programme),
        model="openai/gpt-oss-120b",
        run_id="11111111-2222-3333-4444-555555555555",
    )

    assert nouveau["iaContent"]["model"] == "openai/gpt-oss-120b"
    assert nouveau["iaContent"]["runId"] == "11111111-2222-3333-4444-555555555555"
    assert nouveau["iaContent"]["origin"] == "AGENT"
    assert nouveau["iaContent"]["at"]


def test_une_unite_inconnue_est_refusee(parcours) -> None:
    """Une unité absente du parcours fait rejeter le contenu entier."""
    _, programme = parcours
    contenu = _contenu_valide(programme)
    contenu["unites"][0]["unite"] = "unite-inventee"

    assert _code_erreur(programme, contenu) == "UNITE_INCONNUE"


def test_une_unite_repetee_est_refusee(parcours) -> None:
    """La même unité ne peut pas figurer deux fois dans le contenu."""
    _, programme = parcours
    contenu = _contenu_valide(programme)
    contenu["unites"][1]["unite"] = contenu["unites"][0]["unite"]

    assert _code_erreur(programme, contenu) == "UNITE_DOUBLONNEE"


def test_une_unite_non_couverte_est_refusee(parcours) -> None:
    """Un contenu partiel est refusé dans son intégralité."""
    _, programme = parcours
    contenu = _contenu_valide(programme)
    contenu["unites"] = contenu["unites"][:-1]

    assert _code_erreur(programme, contenu) == "UNITE_MANQUANTE"


def test_une_raison_manquante_est_refusee(parcours) -> None:
    """Une unité sans raison n'est pas acceptée : c'est ce qui personalise."""
    _, programme = parcours
    contenu = _contenu_valide(programme)
    contenu["unites"][0]["raison"] = "  "

    assert _code_erreur(programme, contenu) == "RAISON_MANQUANTE"


def test_un_contenu_vide_est_refuse(parcours) -> None:
    """Un contenu sans unité ne remplace rien."""
    _, programme = parcours
    contenu = _contenu_valide(programme)
    contenu["unites"] = []

    assert _code_erreur(programme, contenu) == "CONTENU_VIDE"


def test_un_format_inconnu_est_refuse(parcours) -> None:
    """Un parcours qui ne porte aucune collection d'unités est refusé."""
    _, programme = parcours
    programme = {**programme, "format": "FORMAT_INVENTE"}

    assert _code_erreur(programme, _contenu_valide(programme)) == "FORMAT_INCONNU"


# --------------------------------------------------------------------------
# La charge utile : minimisée, et publique
# --------------------------------------------------------------------------


def _demande_de_test() -> object:
    """Demande minimale, pour préparer une charge utile."""
    Demande = type(
        "Demande",
        (),
        {
            "id": uuid.UUID("11111111-2222-3333-4444-555555555555"),
            "employee_id": EMPLOYEE_ID,
            "format": TrainingFormat.PRACTICAL,
        },
    )
    return Demande()


def _execution_de_test(session) -> AgentRun:
    """Exécution d'agent de test, pour tracer l'origine du contenu.

    Le parcours pointe vers une exécution **réelle** en base : c'est cette
    liaison qui permet de relire le modèle qui a rédigé le contenu.
    """
    job = AgentJob(
        agent_name=formateur.AGENT,
        employee_id=EMPLOYEE_ID,
        dedup_key=uuid.uuid4().hex,
        payload={"kind": formateur.KIND},
        status=AgentJobStatus.SUCCEEDED,
    )
    session.add(job)
    session.flush()
    run = AgentRun(
        job_id=job.id,
        agent_name=formateur.AGENT,
        model="openai/gpt-oss-120b",
        prompt_version=1,
        prompt_sha256="0" * 64,
        input_sha256="1" * 64,
        tokens_in=1200,
        tokens_out=640,
        cost_usd=0.0012,
        latency_ms=1850,
        status=AgentRunStatus.SUCCEEDED,
    )
    session.add(run)
    session.flush()
    return run


def test_la_demande_ne_part_pas_vers_le_fournisseur(parcours) -> None:
    """La clé privée de la demande est retirée avant l'appel."""
    from app.services import agent_registry

    _, programme = parcours
    charge = formateur.preparer_charge(
        demande=_demande_de_test(),
        programme=programme,
        donnees_reelles=False,
    )
    requete = _construire_requete(agent_registry.obtenir(formateur.AGENT), charge)

    contenu = requete.messages[1]["content"]
    assert formateur.CLE_DEMANDE not in contenu
    assert "11111111-2222-3333-4444-555555555555" not in contenu
    assert EMPLOYEE_ID not in contenu
    assert "donnees_reelles" not in contenu
    # Le catalogue d'unités est bien là : c'est lui que l'agent personnalise.
    assert "unites" in contenu


def test_le_catalogue_d_unites_vient_du_parcours(parcours) -> None:
    """Les unités transmises sont celles du parcours, identifiées par leur id."""
    _, programme = parcours
    charge = formateur.preparer_charge(
        demande=_demande_de_test(),
        programme=programme,
        donnees_reelles=False,
    )

    catalogue = {unite["id"]: unite for unite in charge["unites"]}
    for unite in training.program_units(programme):
        assert unite["id"] in catalogue
        assert catalogue[unite["id"]]["minutes"] == unite["minutes"]
        assert catalogue[unite["id"]]["titre"]
        assert catalogue[unite["id"]]["notions"]


def test_une_charge_reelle_est_presumee_reelle(parcours) -> None:
    """Une charge utile est présumée contenir des données personnelles."""
    _, programme = parcours
    charge = formateur.preparer_charge(
        demande=_demande_de_test(),
        programme=programme,
    )
    assert charge["donnees_reelles"] is True


# --------------------------------------------------------------------------
# L'application : le parcours déterministe reste le filet de sécurité
# --------------------------------------------------------------------------


def test_un_contenu_refuse_ne_remplace_pas_le_parcours(session, parcours) -> None:
    """Un contenu invalide laisse le parcours exactement tel quel."""
    seed(session, MOT_DE_PASSE)
    ecart = _ecart_actionnable(session)
    request = training.demander_formation(
        session,
        employee_id=EMPLOYEE_ID,
        gap_id=ecart.id,
        format=TrainingFormat.PRACTICAL,
        justification="Combler l'écart.",
        commit=False,
    )
    session.flush()
    programme_avant = session.scalar(select(Program).where(Program.request_id == request.id))
    assert programme_avant is not None
    contenu_avant = dict(programme_avant.content)
    version_avant = programme_avant.version

    with pytest.raises(curriculum.CurriculumInvalide):
        training.appliquer_contenu(
            session,
            request_id=request.id,
            contenu={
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
            run_id=uuid.uuid4(),
        )

    session.flush()
    session.refresh(programme_avant)
    assert dict(programme_avant.content) == contenu_avant
    assert programme_avant.version == version_avant
    assert programme_avant.origin == ProgramOrigin.DETERMINISTE


def test_un_contenu_valide_est_applique_au_parcours(session, parcours) -> None:
    """Le contenu rédigé est ajouté, versionné, et attribué à un agent."""
    _, programme = parcours
    seed(session, MOT_DE_PASSE)
    ecart = _ecart_actionnable(session)
    request = training.demander_formation(
        session,
        employee_id=EMPLOYEE_ID,
        gap_id=ecart.id,
        format=TrainingFormat.PRACTICAL,
        justification="Combler l'écart.",
        commit=False,
    )
    session.flush()

    programme_ecrit = session.scalar(select(Program).where(Program.request_id == request.id))
    assert programme_ecrit is not None
    version_avant = programme_ecrit.version
    contenu_avant = dict(programme_ecrit.content)
    labs_avant = [dict(lab) for lab in contenu_avant["labs"]]

    training.appliquer_contenu(
        session,
        request_id=request.id,
        contenu=_contenu_valide(dict(programme_ecrit.content)),
        run_id=_execution_de_test(session).id,
    )
    session.flush()
    session.refresh(programme_ecrit)

    assert programme_ecrit.version == version_avant + 1
    assert programme_ecrit.origin == ProgramOrigin.AGENT
    contenu = dict(programme_ecrit.content)
    for ancienne, trouvee in zip(labs_avant, contenu["labs"], strict=True):
        assert trouvee["ia"]["resume"]
        assert trouvee["reason"]
        # Le barème et les étapes du serveur sont intacts.
        assert trouvee["steps"] == ancienne["steps"]
        assert trouvee["successCriteria"] == ancienne["successCriteria"]
        assert trouvee["estimatedMinutes"] == ancienne["estimatedMinutes"]


def test_le_travail_de_contenu_est_depose_dans_la_file(session, parcours) -> None:
    """La demande de contenu passe par la file : l'appel se fait au worker."""
    _, programme = parcours
    seed(session, MOT_DE_PASSE)
    ecart = _ecart_actionnable(session)
    request = training.demander_formation(
        session,
        employee_id=EMPLOYEE_ID,
        gap_id=ecart.id,
        format=TrainingFormat.PRACTICAL,
        justification="Combler l'écart.",
        commit=False,
    )
    session.flush()

    formateur.deposer_contenu(
        session,
        demande=request,
        programme=dict(programme),
        donnees_reelles=False,
    )
    session.flush()

    job = session.scalar(
        select(AgentJob).where(AgentJob.agent_name == formateur.AGENT)
    )
    assert job is not None
    assert job.employee_id == EMPLOYEE_ID
    assert job.payload[formateur.CLE_DEMANDE] == str(request.id)
    # Le contenu est demandé **pour ce parcours** : les unités du parcours
    # y sont désignées par leur identifiant.
    assert job.payload["unites"]


def test_les_exigences_marche_sont_transmises_en_dicts(session, parcours) -> None:
    """Une exigence de marché existante ne fait pas échouer le dépôt.

    Régression : `exigences_pour_competence` renvoie des lignes ORM, que le
    dépôt lisait comme des dictionnaires dès qu'une exigence existait.
    """
    _, programme = parcours
    seed(session, MOT_DE_PASSE)
    code = str(programme.get("skillCode") or "")
    assert code
    from app.services import market

    market.enregistrer(
        session,
        skill_code=code,
        competence_label=str(programme.get("skillLabel") or code),
        exigence="Le marché attend la version courante de l'outil.",
        nature="TECHNOLOGIE",
        importance="IMPORTANTE",
        explicite="Le poste doit rester à jour.",
        source_url="https://exemple.invalid/source",
        source_title="Source de test",
        source_date=datetime(2026, 12, 10, tzinfo=UTC),
        retrieved_at=datetime(2026, 12, 14, tzinfo=UTC),
        provider="REGISTRES",
        model="openai/gpt-oss-120b",
    )
    session.flush()
    ecart = _ecart_actionnable(session)
    request = training.demander_formation(
        session,
        employee_id=EMPLOYEE_ID,
        gap_id=ecart.id,
        format=TrainingFormat.PRACTICAL,
        justification="Combler l'écart.",
        commit=False,
    )
    session.flush()

    depot = formateur.deposer_contenu(
        session,
        demande=request,
        programme=dict(programme),
        donnees_reelles=False,
    )
    session.flush()

    assert depot.lots >= 1
    job = session.scalar(select(AgentJob).where(AgentJob.agent_name == formateur.AGENT))
    assert job is not None
    exigences = job.payload["exigences_marche"]
    assert len(exigences) == 1
    assert exigences[0]["exigence"].startswith("Le marché attend")
    assert exigences[0]["importance"] == "IMPORTANTE"
    assert exigences[0]["source_url"] == "https://exemple.invalid/source"
    assert exigences[0]["source_date"] == "2026-12-10T00:00:00+00:00"


# --------------------------------------------------------------------------
# Les lots : une rédaction, plusieurs appels
#
# Le palier gratuit du fournisseur compte les tokens d'entrée et de sortie
# dans un plafond **par minute**. Le serveur découpe donc le parcours en
# lots : un lot d'unités, un appel. Le parcours n'est remplacé que lorsque
# **tous** les lots sont là — jamais avec un contenu partiel.
# --------------------------------------------------------------------------


def _demande_avec_parcours(session, parcours) -> tuple[object, Program]:
    """Demande de formation réelle, avec le parcours déterministe écrit."""
    _, programme = parcours
    seed(session, MOT_DE_PASSE)
    ecart = _ecart_actionnable(session)
    request = training.demander_formation(
        session,
        employee_id=EMPLOYEE_ID,
        gap_id=ecart.id,
        format=TrainingFormat.PRACTICAL,
        justification="Combler l'écart.",
        commit=False,
    )
    session.flush()
    ecrit = session.scalar(select(Program).where(Program.request_id == request.id))
    assert ecrit is not None
    return request, ecrit


def _lots(session, request_id) -> list[AgentJob]:
    """Lots déposés pour une demande, dans l'ordre des lots.

    L'ordre est celui du **numéro de lot** : les travaux sont déposés dans
    la même transaction, et leur horodatage de création est donc le même.
    """
    return list(
        session.scalars(
            select(AgentJob)
            .where(
                AgentJob.agent_name == formateur.AGENT,
                AgentJob.payload[formateur.CLE_DEMANDE].as_string() == str(request_id),
            )
            .order_by(
                cast(AgentJob.payload[formateur.CLE_LOT].as_string(), Integer),
                AgentJob.created_at,
            )
        ).all()
    )


def _contenu_du_lot(programme: dict, identifiants: list[str]) -> dict:
    """Sortie conforme du modèle pour les unités d'un lot."""
    titres = {unite["id"]: unite["title"] for unite in training.program_units(programme)}
    return {
        "unites": [
            {
                "unite": identifiant,
                "raison": (
                    "Cette unité correspond directement à l'écart de niveau "
                    "observé sur ce poste."
                ),
                "contenu": {
                    "resume": f"Vous allez ici {titres[identifiant]} sur votre poste.",
                    "notions": ["Notion reformulée pour ce collaborateur"],
                    "consignes": ["Observez, puis expliquez votre choix."],
                    "exemples": ["Un exemple tiré du quotidien de l'équipe."],
                    "questions": None,
                    "indices": ["Commencez par le mécanisme."],
                    "criteres": ["Le mécanisme est expliqué, pas seulement nommé."],
                    "signaux": None,
                    "prompts": None,
                    "niveaux_explication": None,
                    "exercice": None,
                    "attentes_exercice": None,
                    "objectif_equipe": None,
                    "tache_individuelle": None,
                    "livrable": None,
                },
            }
            for identifiant in identifiants
        ]
    }


def _produire_le_lot(session, job: AgentJob, contenu: dict) -> AgentRun:
    """Simule la production d'un lot : exécution et artefact écrits."""
    run = AgentRun(
        job_id=job.id,
        agent_name=formateur.AGENT,
        model="openai/gpt-oss-120b",
        prompt_version=1,
        prompt_sha256="0" * 64,
        input_sha256="1" * 64,
        tokens_in=1200,
        tokens_out=640,
        cost_usd=0.0012,
        latency_ms=1850,
        status=AgentRunStatus.SUCCEEDED,
    )
    session.add(run)
    session.flush()
    session.add(
        AgentArtifact(
            run_id=run.id,
            agent_name=formateur.AGENT,
            employee_id=job.employee_id,
            kind=formateur.KIND,
            content=contenu,
            sha256="2" * 64,
        )
    )
    session.flush()
    return run


def _cloturer_le_lot(session, job: AgentJob, run: AgentRun) -> None:
    """Clôture le travail : le lot est produit et réussi."""
    job.status = AgentJobStatus.SUCCEEDED
    job.run_id = run.id
    job.error_code = None
    session.flush()


def _lot_tient_dans_le_budget(job: AgentJob) -> bool:
    """Vrai si la requête du lot passe la vérification de taille du fournisseur."""
    from app.services import agent_registry

    requete = _construire_requete(
        agent_registry.obtenir(formateur.AGENT), dict(job.payload)
    )
    return (
        estimer_tokens_entree(requete.messages, requete.schema)
        + requete.max_tokens
        <= settings.llm_minute_token_budget
    )


def test_un_lot_est_reduit_pour_tenir_sous_le_budget(session, parcours) -> None:
    """Des exigences de marché longues réduisent le lot au lieu de le faire refuser.

    Régression : un parcours de six unités et deux exigences longues ne tient
    pas dans un lot de `TAILLE_LOT` unités. Le lot est réduit au dépôt, sinon
    le fournisseur refuse la requête et le parcours reste définitivement
    déterministe.
    """
    request, ecrit = _demande_avec_parcours(session, parcours)
    code = str(ecrit.content.get("skillCode") or "")
    assert code
    for index in range(2):
        market.enregistrer(
            session,
            skill_code=code,
            competence_label="Compétence de test",
            exigence=("Exigence de marché longue numéro %d. " % index) + "x" * 540,
            nature="TECHNOLOGIE",
            importance="IMPORTANTE",
            explicite="Le poste doit rester à jour.",
            source_url=f"https://exemple.invalid/{index}",
            source_title="Source de test",
            source_date=datetime(2026, 12, 10, tzinfo=UTC),
            retrieved_at=datetime(2026, 12, 14, tzinfo=UTC),
            provider="REGISTRES",
            model="openai/gpt-oss-120b",
        )
    session.flush()

    depot = formateur.deposer_contenu(
        session,
        demande=request,
        programme=dict(ecrit.content),
        donnees_reelles=False,
    )
    session.flush()

    unites = training.program_units(dict(ecrit.content))
    lots = _lots(session, request.id)
    assert depot.lots == len(lots)
    assert depot.lots > -(-len(unites) // formateur.TAILLE_LOT)
    assert all(len(job.payload["unites"]) <= formateur.TAILLE_LOT for job in lots)
    assert all(_lot_tient_dans_le_budget(job) for job in lots), (
        "chaque lot doit tenir sous le plafond de tokens par minute"
    )
    vus = [unite["id"] for job in lots for unite in job.payload["unites"]]
    assert vus == [unite["id"] for unite in unites]


def test_le_parcours_est_decoupe_en_lots_espaces(session, parcours) -> None:
    """Le parcours est découpé, et les lots sont espacés dans le temps."""
    request, ecrit = _demande_avec_parcours(session, parcours)

    depot = formateur.deposer_contenu(
        session,
        demande=request,
        programme=dict(ecrit.content),
        donnees_reelles=False,
    )
    session.flush()

    unites = training.program_units(dict(ecrit.content))
    assert len(unites) > formateur.TAILLE_LOT, "le parcours doit tenir en plusieurs lots"
    assert depot.lots == -(-len(unites) // formateur.TAILLE_LOT)
    assert depot.unites == len(unites)

    lots = _lots(session, request.id)
    assert len(lots) == depot.lots

    # Chaque lot porte son numéro, et tous les lots de la même rédaction
    # portent la **même** variante.
    assert [job.payload[formateur.CLE_LOT] for job in lots] == list(range(1, depot.lots + 1))
    assert all(job.payload[formateur.CLE_VARIANTE] == depot.variante for job in lots)

    # Les lots sont espacés : le plafond du compte est **par minute**.
    for precedent, suivant in zip(lots, lots[1:], strict=False):
        ecart = (suivant.available_at - precedent.available_at).total_seconds()
        assert ecart >= formateur.INTERVALLE_LOT_S - 1

    # Les lots se partagent le parcours, sans doublon et sans oubli.
    vus = [unite["id"] for job in lots for unite in job.payload["unites"]]
    assert len(vus) == len(unites)
    assert set(vus) == {unite["id"] for unite in unites}
    assert all(len(job.payload["unites"]) <= formateur.TAILLE_LOT for job in lots)


def test_un_lot_manquant_laisse_le_parcours_intact(session, parcours) -> None:
    """Un lot isolé ne remplace rien : le parcours reste déterministe."""
    request, ecrit = _demande_avec_parcours(session, parcours)
    contenu_avant = dict(ecrit.content)
    version_avant = ecrit.version

    formateur.deposer_contenu(
        session,
        demande=request,
        programme=dict(ecrit.content),
        donnees_reelles=False,
    )
    session.flush()

    lots = _lots(session, request.id)
    assert len(lots) >= 2

    # Premier lot produit, comme le ferait le worker.
    premier = lots[0]
    contenu_premier = _contenu_du_lot(
        dict(ecrit.content), [unite["id"] for unite in premier.payload["unites"]]
    )
    run = _produire_le_lot(session, premier, contenu_premier)
    formateur.applicateur(session, premier, contenu_premier, run.id)
    _cloturer_le_lot(session, premier, run)
    session.flush()

    # Le parcours n'a pas bougé : il manque des lots.
    session.refresh(ecrit)
    assert ecrit.version == version_avant
    assert dict(ecrit.content) == contenu_avant
    assert ecrit.origin == ProgramOrigin.DETERMINISTE


def test_le_parcours_est_publie_qu_avec_tous_les_lots(session, parcours) -> None:
    """Le parcours n'est remplacé que lorsque tous les lots sont réunis."""
    request, ecrit = _demande_avec_parcours(session, parcours)
    version_avant = ecrit.version

    formateur.deposer_contenu(
        session,
        demande=request,
        programme=dict(ecrit.content),
        donnees_reelles=False,
    )
    session.flush()

    lots = _lots(session, request.id)
    assert len(lots) >= 2

    # Tous les lots sont produits ; le dernier déclenche la publication.
    for job in lots[:-1]:
        contenu = _contenu_du_lot(
            dict(ecrit.content), [unite["id"] for unite in job.payload["unites"]]
        )
        run = _produire_le_lot(session, job, contenu)
        _cloturer_le_lot(session, job, run)

    dernier = lots[-1]
    contenu = _contenu_du_lot(
        dict(ecrit.content), [unite["id"] for unite in dernier.payload["unites"]]
    )
    run = _produire_le_lot(session, dernier, contenu)
    formateur.applicateur(session, dernier, contenu, run.id)
    _cloturer_le_lot(session, dernier, run)
    session.flush()

    session.refresh(ecrit)
    assert ecrit.version == version_avant + 1
    assert ecrit.origin == ProgramOrigin.AGENT
    contenu = dict(ecrit.content)
    for unite in contenu["labs"]:
        assert unite.get("ia", {}).get("resume"), (
            f"l'unité {unite['id']} n'a pas de contenu"
        )


def test_le_statut_agregue_les_lots(session, parcours) -> None:
    """L'état présenté au collaborateur est celui de la rédaction entière."""
    request, ecrit = _demande_avec_parcours(session, parcours)

    formateur.deposer_contenu(
        session,
        demande=request,
        programme=dict(ecrit.content),
        donnees_reelles=False,
    )
    session.flush()

    # Tant que les lots sont en file, la rédaction est « en attente ».
    etat = formateur.etat(session, request.id)
    assert etat["statut"] == "EN_ATTENTE"
    assert etat["contenu"] is None
    assert "en préparation" in etat["message"].lower()

    # Un lot en échec rend l'ensemble indisponible — et le parcours reste
    # déterministe.
    lots = _lots(session, request.id)
    lots[0].status = AgentJobStatus.FAILED
    lots[0].error_code = "SORTIE_INVALIDE"
    session.flush()

    etat = formateur.etat(session, request.id)
    assert etat["statut"] == "INDISPONIBLE"
    assert etat["code_erreur"] == "SORTIE_INVALIDE"
    assert etat["contenu"] is None


def test_une_nouvelle_redaction_ouvre_une_variante(session, parcours) -> None:
    """Redemander du contenu ouvre une nouvelle variante, sans mélange."""
    request, ecrit = _demande_avec_parcours(session, parcours)

    premier = formateur.deposer_contenu(
        session,
        demande=request,
        programme=dict(ecrit.content),
        donnees_reelles=False,
    )
    session.flush()
    second = formateur.deposer_contenu(
        session,
        demande=request,
        programme=dict(ecrit.content),
        donnees_reelles=False,
    )
    session.flush()

    assert premier.variante == 1
    assert second.variante == 2
    lots = _lots(session, request.id)
    assert len(lots) == premier.lots + second.lots
    variantes = {job.payload[formateur.CLE_VARIANTE] for job in lots}
    assert variantes == {1, 2}


# --------------------------------------------------------------------------
# Les bornes : le serveur les applique, pas le modèle
#
# Le décodage contraint du fournisseur n'applique pas les bornes de
# longueur : le serveur les applique seul, quand il valide la sortie. Une
# liste trop longue ne doit donc pas faire perdre les trois autres unités
# du lot : elle est ramenée à sa borne, et le reste est conservé.
# --------------------------------------------------------------------------


def _sortie_minimale(**champs) -> dict:
    """Sortie conforme du modèle, avec les champs remplis à la demande."""
    contenu = {
        "resume": "Vous allez ici faire l'unité, sur votre poste de travail.",
        "notions": None,
        "consignes": None,
        "exemples": None,
        "questions": None,
        "indices": None,
        "criteres": None,
        "signaux": None,
        "prompts": None,
        "niveaux_explication": None,
        "exercice": None,
        "attentes_exercice": None,
        "objectif_equipe": None,
        "tache_individuelle": None,
        "livrable": None,
    }
    contenu.update(champs)
    return {
        "unites": [
            {
                "unite": "lab-1",
                "raison": "Une raison suffisamment longue pour passer le contrôle.",
                "contenu": contenu,
            }
        ]
    }


def test_une_liste_trop_longue_est_ramenee_a_sa_borne() -> None:
    """Une liste trop longue est tronquée, pas refusée."""
    from app.services.agent_registry import FormateurOut

    contenu = _sortie_minimale(
        notions=[f"Notion {index}" for index in range(12)],
        consignes=[f"Consigne {index}" for index in range(11)],
    )

    instance = FormateurOut.model_validate(contenu)
    bloc = instance.unites[0].contenu

    assert bloc.notions is not None and len(bloc.notions) == 8
    assert bloc.consignes is not None and len(bloc.consignes) == 8


def test_un_texte_trop_long_est_coupe_sur_un_mot() -> None:
    """Un texte trop long est coupé sur un mot, pas au milieu d'un mot."""
    from app.services.agent_registry import FormateurOut

    resume = "Vous allez apprendre " + ("une notion importante " * 40)
    contenu = _sortie_minimale(resume=resume)

    instance = FormateurOut.model_validate(contenu)
    coupe = instance.unites[0].contenu.resume

    assert len(coupe) <= 301
    assert coupe.endswith("…")
    assert "notion importanter" not in coupe


def test_l_identifiant_de_l_unite_n_est_jamais_coupe() -> None:
    """L'identifiant désigne l'unité : il n'est jamais tronqué.

    Une unité tronquée désignerait une unité **inconnue**, et le serveur
    refuserait la production. Le refus est donc la seule issue
    possible — et c'est le bon comportement.
    """
    from app.services.agent_registry import FormateurOut

    contenu = _sortie_minimale()
    contenu["unites"][0]["unite"] = "lab-" + "x" * 80

    with pytest.raises(Exception):
        FormateurOut.model_validate(contenu)

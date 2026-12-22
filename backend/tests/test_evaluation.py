"""Évaluation et certification côté serveur : cinq méthodes, seuil, certificat.

Le serveur est l'autorité : le score est une moyenne pondérée sur 100
comparée au seuil du programme, un certificat n'existe qu'après une réussite,
et un échec ouvre une remédiation non bloquante qui laisse la relecture
possible avec une autre méthode.
"""

from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.seed import EMPLOYEE_ID, seed
from app.main import app
from app.models import (
    AgentJob,
    Certificate,
    CollectionEvent,
    Evaluation,
    EvaluationRecord,
    Notification,
    Remediation,
    Skill,
    SkillEstimate,
    SkillGap,
    TrainingRequest,
)
from app.models.enums import (
    CollectionSource,
    GapLifecycle,
    RemediationStatus,
    TrainingRequestStatus,
)

client = TestClient(app)

MOT_DE_PASSE = "Demo2026!"
MOT_DE_PASSE_INSCRIPTION = "MotDePasse2026!"
METHODES = [
    "KNOWLEDGE_TEST",
    "TECHNICAL_CHALLENGE",
    "CASE_ANALYSIS",
    "PROFESSIONAL_DOSSIER",
    "DEFENSE_INTERVIEW",
]


def connexion(
    email: str = "soufiane.mechta@workadapt.demo",
    mot_de_passe: str = MOT_DE_PASSE,
) -> dict[str, str]:
    reponse = client.post(
        "/api/v1/auth/login", json={"email": email, "password": mot_de_passe}
    )
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def entetes_employe() -> dict[str, str]:
    return connexion()


def entetes_manager() -> dict[str, str]:
    return connexion("ahmed.elfellah@workadapt.demo")


def ecart(entetes: dict[str, str], code: str = "docker") -> str:
    reponse = client.get("/api/v1/profil/ecarts", headers=entetes)
    assert reponse.status_code == 200, reponse.text
    for item in reponse.json():
        if item["skill_code"] == code:
            return str(item["id"])
    raise AssertionError(f"écart {code} introuvable")


def parcours_termine(entetes: dict[str, str], format: str = "PRACTICAL") -> dict:
    """Parcours complet : demande, validation, démarrage, preuves, clôture."""
    demande = client.post(
        "/api/v1/formations/demandes",
        json={
            "gap_id": ecart(entetes),
            "format": format,
            "justification": "Combler l’écart Docker sur les gestes du poste.",
        },
        headers=entetes,
    )
    assert demande.status_code == 201, demande.text
    request = demande.json()

    client.post(
        f"/api/v1/formations/demandes/{request['id']}/decision",
        json={"decision": "APPROVE", "note": "Curriculum validé."},
        headers=entetes_manager(),
    )
    client.post(f"/api/v1/formations/demandes/{request['id']}/demarrer", headers=entetes)

    programme = client.get(
        f"/api/v1/formations/demandes/{request['id']}/programme", headers=entetes
    ).json()
    unites = programme["content"]["labs"]
    for unite in unites:
        client.post(
            f"/api/v1/formations/demandes/{request['id']}/preuves",
            json={
                "unit_id": unite["id"],
                "narrative": (
                    "J’ai réalisé l’objectif du lab : la preuve est produite, les "
                    "décisions sont justifiées et chaque étape a été documentée."
                ),
                "duration_minutes": unite["estimatedMinutes"],
                "kind": "COMMANDES",
                "steps": [
                    {"label": s, "done": True, "detail": "Étape réalisée et documentée."}
                    for s in unite["steps"][:3]
                ],
                "criteria": [
                    {
                        "label": c,
                        "done": True,
                        "detail": "Critère observé sur le résultat obtenu.",
                    }
                    for c in unite["successCriteria"][:3]
                ],
                "commands": ["docker build -t demo .", "docker run --rm demo"],
                "outputs": [
                    "Successfully built 4f2a1b0c9d8e",
                    "conteneur démarré et_ctrl vérifié",
                ],
            },
            headers=entetes,
        )
        client.post(
            f"/api/v1/formations/demandes/{request['id']}/unites/{unite['id']}/terminer",
            headers=entetes,
        )

    client.post(
        f"/api/v1/formations/demandes/{request['id']}/preuve-fin",
        json={
            "proof": (
                "Résultat d’exécution produit, journal des commandes et décisions joint au dossier."
            )
        },
        headers=entetes,
    )
    cloture = client.post(f"/api/v1/formations/demandes/{request['id']}/cloturer", headers=entetes)
    assert cloture.status_code == 200, cloture.text
    return request


def ouvrir_epreuve(entetes: dict[str, str], request: dict, method: str) -> dict:
    reponse = client.post(
        f"/api/v1/evaluations/demandes/{request['id']}/epreuves",
        json={"method": method},
        headers=entetes,
    )
    assert reponse.status_code == 201, reponse.text
    return reponse.json()


def texte_couvrant(texte: str, prefixe: str = "Attendu") -> str:
    """Réponse qui cite réellement les notions attendues.

    Le correcteur mesure la couverture des thèmes : une réponse générique,
    même longue, ne démontre rien. Les thèmes sont donc repris tels quels,
    pour que le correcteur retrouve les expressions courtes comme « CI/CD ».
    """
    corps = " ".join(texte.split())
    return (
        f"{prefixe} : {corps}. Cette justification est complète, elle cite les "
        "notions attendues et s'appuie sur un exemple concret tiré du poste."
    )


def bareme(session, epreuve: dict) -> dict:
    """Document d'épreuve conservé en base : il porte le barème.

    La copie publique servie par l'API ne contient plus les bonnes réponses :
    c'est délibéré. Les tests de correction lisent donc la source, comme le
    correcteur du serveur.
    """
    item = session.get(Evaluation, UUID(epreuve["id"]))
    assert item is not None
    return dict(item.document or {})


def reponses_solides(document: dict, method: str) -> dict:
    """Réponses parfaites pour l'épreuve : le collaborateur maîtrise le sujet."""
    if method == "KNOWLEDGE_TEST":
        answers = {}
        for section in document["sections"]:
            for question in section["questions"]:
                if question["type"] in ("QCM", "TRUE_FALSE", "SCENARIO", "MULTI"):
                    answers[question["id"]] = list(question["correctIndexes"])
                else:
                    answers[question["id"]] = texte_couvrant(question.get("explanation", ""))
        return answers
    if method == "TECHNICAL_CHALLENGE":
        answers = {}
        for task in document["tasks"]:
            answers[task["id"]] = list(range(len(task["successCriteria"])))
            answers[f"{task['id']}::note"] = texte_couvrant(
                " ".join(task["successCriteria"]), "Résultat"
            )
            answers[f"{task['id']}::log"] = (
                "docker build -t demo .\ndocker run --rm demo\nsortie observée"
            )
        return answers
    if method == "CASE_ANALYSIS":
        return {
            question["id"]: texte_couvrant(" ".join(question["expectedThemes"]), "Raisonnement")
            for question in document["questions"]
        }
    if method == "PROFESSIONAL_DOSSIER":
        answers = {
            requirement["id"]: texte_couvrant(
                f"{requirement['label']} {requirement['description']}", "Dossier"
            )
            for requirement in document["requirements"]
        }
        answers.update(
            {
                question["id"]: texte_couvrant(" ".join(question["expectedThemes"]), "Entretien")
                for question in document["defenseQuestions"]
            }
        )
        return answers
    return {
        question["id"]: texte_couvrant(" ".join(question["expectedThemes"]), "Réponse")
        for question in document["questions"]
    }


def reponses_faibles(document: dict, method: str) -> dict:
    """Réponses qui ne démontrent pas la maîtrise."""
    if method == "KNOWLEDGE_TEST":
        return {
            question["id"]: []
            for section in document["sections"]
            for question in section["questions"]
        }
    if method == "TECHNICAL_CHALLENGE":
        return {task["id"]: [] for task in document["tasks"]}
    if method == "CASE_ANALYSIS":
        return {question["id"]: "Réponse trop courte." for question in document["questions"]}
    if method == "PROFESSIONAL_DOSSIER":
        return {requirement["id"]: "Trop court." for requirement in document["requirements"]}
    return {question["id"]: "Je ne sais pas." for question in document["questions"]}


def remettre(entetes: dict[str, str], epreuve: dict, answers: dict) -> dict:
    reponse = client.post(
        f"/api/v1/evaluations/epreuves/{epreuve['id']}/remettre",
        json={"answers": answers},
        headers=entetes,
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def finaliser(entetes: dict[str, str], epreuve: dict) -> dict:
    reponse = client.post(
        f"/api/v1/evaluations/epreuves/{epreuve['id']}/finaliser", headers=entetes
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


# --- Ouverture des épreuves ------------------------------------------------


def test_les_cinq_methodes_produisent_des_epreuves_distinctes(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)

    titres: set[str] = set()
    identifiants: set[str] = set()
    for method in METHODES:
        epreuve = ouvrir_epreuve(entetes, request, method)
        assert epreuve["method"] == method
        assert epreuve["document"]["method"] == method
        assert epreuve["document"]["instructions"]
        assert epreuve["duration_minutes"] > 0
        titres.add(epreuve["document"]["title"])
        identifiants.add(epreuve["id"])

    assert len(titres) == 5
    assert len(identifiants) == 5


def test_la_liste_des_epreuves_numerote_chaque_tentative(session) -> None:
    """Chaque épreuve de la liste porte son rang de tentative.

    L'interface choisit la dernière tentative pour afficher le résultat et
    sa relecture. Quand toutes les épreuves portaient le nombre total de
    tentatives, la plus ancienne était choisie à la place de la plus récente.
    """
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)

    ouvertes = [ouvrir_epreuve(entetes, request, METHODES[0]) for _ in range(3)]

    liste = client.get(
        f"/api/v1/evaluations/demandes/{request['id']}/epreuves",
        headers=entetes,
    )
    assert liste.status_code == 200, liste.text
    epreuves = liste.json()
    assert [epreuve["id"] for epreuve in epreuves] == [item["id"] for item in ouvertes]
    assert [epreuve["attempt"] for epreuve in epreuves] == [1, 2, 3]


def test_le_bareme_ne_quitte_pas_le_serveur(session) -> None:
    """Le document d'épreuve ne doit pas contenir les bonnes réponses.

    Envoyé au navigateur, le barème se lit dans les outils de développement :
    l'épreuve ne prouve alors plus rien. Le serveur corrige avec le document
    conservé en base, la copie publique n'en porte pas le barème.
    """
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)

    for method in METHODES:
        epreuve = ouvrir_epreuve(entetes, request, method)
        document = epreuve["document"]
        questions = [
            question
            for section in document.get("sections", [])
            for question in section.get("questions", [])
        ]
        questions.extend(document.get("questions", []))
        for question in questions:
            assert "correctIndexes" not in question
            assert "explanation" not in question

    # La correction, elle, reste complète : le serveur garde le barème.
    epreuve = ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")
    rapport = remettre(
        entetes, epreuve, reponses_solides(bareme(session, epreuve), "KNOWLEDGE_TEST")
    )
    assert rapport["score"] > 0


def test_epreuve_refusee_avant_la_fin_de_la_formation(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = client.post(
        "/api/v1/formations/demandes",
        json={"gap_id": ecart(entetes), "format": "PRACTICAL"},
        headers=entetes,
    ).json()

    reponse = client.post(
        f"/api/v1/evaluations/demandes/{demande['id']}/epreuves",
        json={"method": "KNOWLEDGE_TEST"},
        headers=entetes,
    )

    assert reponse.status_code == 409
    assert "formation" in reponse.json()["detail"].lower()


def test_epreuve_refusee_a_un_autre_collaborateur(session, valider) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")

    inscription = client.post(
        "/api/v1/auth/register",
        json={
            "email": "yanis.benali@workadapt.demo",
            "password": MOT_DE_PASSE_INSCRIPTION,
            "first_name": "Yanis",
            "last_name": "Benali",
            "role": "EMPLOYEE",
        },
    )
    valider("yanis.benali@workadapt.demo")
    entetes_autre = {"Authorization": f"Bearer {inscription.json()['access_token']}"}

    reponse = client.post(
        f"/api/v1/evaluations/demandes/{request['id']}/epreuves",
        json={"method": "CASE_ANALYSIS"},
        headers=entetes_autre,
    )

    assert reponse.status_code == 403


def test_le_brouillon_est_conserve_pendant_la_passation(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "CASE_ANALYSIS")
    reponses = reponses_solides(bareme(session, epreuve), "CASE_ANALYSIS")

    brouillon = client.post(
        f"/api/v1/evaluations/epreuves/{epreuve['id']}/brouillon",
        json={"answers": reponses},
        headers=entetes,
    )
    assert brouillon.status_code == 200
    assert brouillon.json()["answers"] == reponses
    assert brouillon.json()["status"] == "EN_COURS"

    relu = client.get(f"/api/v1/evaluations/epreuves/{epreuve['id']}", headers=entetes)
    assert relu.json()["answers"] == reponses


def test_le_niveau_de_reussite_vient_du_programme(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")

    rapport = remettre(
        entetes, epreuve, reponses_solides(bareme(session, epreuve), "KNOWLEDGE_TEST")
    )

    assert rapport["pass_score"] == 75
    assert rapport["report"]["passScore"] == 75


# --- Composition par un agent -----------------------------------------------


def _accorder_transfert_ia(entetes: dict[str, str]) -> None:
    """Accorde l'accord distinct de transfert vers le fournisseur IA."""
    reponse = client.put(
        "/api/v1/profil/consentements",
        json={"ai_transfer": True},
        headers=entetes,
    )
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["ai_transfer"] is True


def test_sans_accord_ia_l_epreuve_est_prete_immediatement(session) -> None:
    """Pas d'accord de transfert : l'épreuve est celle des règles du serveur.

    C'est une évaluation **valide**, pas une dégradation : le collaborateur
    peut passer son épreuve normalement.
    """
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)

    epreuve = ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")

    assert epreuve["status"] == "PRETE"
    assert epreuve["origin"] == "DETERMINISTE"

    travaux = session.scalars(select(AgentJob).where(AgentJob.agent_name == "examiner")).all()
    assert travaux == []


def test_avec_accord_ia_l_ouverture_depose_un_travail(session, monkeypatch) -> None:
    """Avec l'accord, le travail de composition part dans la file.

    Le service HTTP ne fait **jamais** d'appel au fournisseur : il dépose
    un travail, et c'est le worker qui le traitera.

    Le transfert de données réelles est autorisé pour ce test : la preuve
    que la rétention zéro est acquise est faite **ailleurs** (console
    Groq), et l'absence de cette preuve bloque le flux réel — c'est
    vérifié par le test suivant.
    """
    from app.core.config import settings

    monkeypatch.setattr(settings, "llm_allow_real_data", True)
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    _accorder_transfert_ia(entetes)
    request = parcours_termine(entetes)

    epreuve = ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")

    assert epreuve["status"] == "GENERATION"
    assert epreuve["origin"] == "DETERMINISTE"

    session.expire_all()
    travaux = session.scalars(select(AgentJob).where(AgentJob.agent_name == "examiner")).all()
    assert len(travaux) == 1
    assert travaux[0].status == "PENDING"
    assert travaux[0].payload["_evaluation"] == epreuve["id"]


def test_en_organisation_synthetique_l_ouverture_depose_une_charge_synthetique(
    session,
) -> None:
    """Organisation déclarée synthétique : le travail part sans exiger la ZDR."""
    from app.core.config import settings

    assert settings.llm_allow_real_data is False
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    _accorder_transfert_ia(entetes)
    request = parcours_termine(entetes)

    epreuve = ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")

    assert epreuve["status"] == "GENERATION"
    session.expire_all()
    travaux = session.scalars(select(AgentJob).where(AgentJob.agent_name == "examiner")).all()
    assert len(travaux) == 1
    assert travaux[0].payload["donnees_reelles"] is False


def test_en_organisation_reelle_l_ouverture_avec_zdr_depose_une_charge_reelle(
    session, monkeypatch
) -> None:
    """Organisation réelle avec ZDR et accord : la charge est marquée réelle."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "llm_synthetic_organization_slugs", "")
    monkeypatch.setattr(settings, "llm_allow_real_data", True)
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    _accorder_transfert_ia(entetes)
    request = parcours_termine(entetes)

    epreuve = ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")

    assert epreuve["status"] == "GENERATION"
    session.expire_all()
    travaux = session.scalars(select(AgentJob).where(AgentJob.agent_name == "examiner")).all()
    assert len(travaux) == 1
    assert travaux[0].payload["donnees_reelles"] is True


def test_le_transfert_bloque_sert_l_epreuve_des_regles_du_serveur(session, monkeypatch) -> None:
    """Sans rétention zéro prouvée, l'épreuve est servie quand même.

    On ne dépose pas un travail qui ne peut pas aboutir : le collaborateur
    obtient une épreuve valide, et il est **dit** que la composition par
    l'agent n'a pas été engagée.
    """
    from app.core.config import settings

    assert settings.llm_allow_real_data is False, "le garde-fou doit rester actif"
    # Organisation réelle : le chemin synthétique n'est pas ouvert.
    monkeypatch.setattr(settings, "llm_synthetic_organization_slugs", "")
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    _accorder_transfert_ia(entetes)
    request = parcours_termine(entetes)

    epreuve = ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")

    assert epreuve["status"] == "PRETE"
    assert epreuve["origin"] == "DETERMINISTE"

    session.expire_all()
    travaux = session.scalars(select(AgentJob).where(AgentJob.agent_name == "examiner")).all()
    assert travaux == []

    notifications = session.scalars(
        select(Notification).where(Notification.employee_id == EMPLOYEE_ID)
    ).all()
    messages = " ".join(str(notification.message) for notification in notifications)
    assert "transfert de données vers le fournisseur IA" in messages
    assert "barème et correction inchangés" in messages


def test_l_origine_de_l_epreuve_vient_du_serveur(session) -> None:
    """L'endpoint d'origine renvoie le libellé et le modèle du serveur.

    L'interface ne recompose jamais un nom de modèle : elle ne peut pas
    annoncer un modèle que la base n'a pas enregistré.
    """
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")

    reponse = client.get(f"/api/v1/evaluations/epreuves/{epreuve['id']}/origine", headers=entetes)

    assert reponse.status_code == 200, reponse.text
    origine = reponse.json()
    assert origine["origin"] == "DETERMINISTE"
    assert origine["model"] is None
    assert "règles du serveur" in origine["label"]


def test_le_corrige_ne_quitte_le_serveur_qu_apres_la_correction(session) -> None:
    """Le corrigé n'est pas dans l'épreuve, mais il est dans le rapport.

    Le corrigé est un retour pédagogique : il se lit une fois l'épreuve
    corrigée. Avant cela, il ne quitterait pas le serveur — il rendrait
    l'épreuve sans valeur.
    """
    from app.services import examination

    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")

    # Sans composition d'agent, il n'y a pas de corrigé : rien à divulguer.
    assert examination.corriges_du_document(bareme(session, epreuve)) == []

    # L'agent compose : l'épreuve conserve désormais un corrigé par item
    # ouvert, **conservé en base**.
    _composer(session, epreuve)

    # La copie publique ne le porte pas.
    public = client.get(f"/api/v1/evaluations/epreuves/{epreuve['id']}", headers=entetes).json()
    for section in public["document"].get("sections", []):
        for question in section.get("questions", []):
            assert "corrige" not in question

    # Le rapport, lui, le publie : c'est le moment où il a du sens.
    rapport = remettre(
        entetes, epreuve, reponses_solides(bareme(session, epreuve), "KNOWLEDGE_TEST")
    )

    corriges = rapport["report"]["corriges"]
    assert corriges
    for corrige in corriges:
        assert corrige["reponseAttendue"]
        assert corrige["justification"]
        # Aucun élément de barème ne se glisse dans le corrigé.
        assert "correctIndexes" not in corrige
        assert "points" not in corrige


def _composer(session, epreuve: dict) -> None:
    """Applique une composition d'agent valide, comme le ferait le worker.

    Le worker n'est pas démarré dans les tests : c'est le **domaine** qui
    décide, et c'est donc lui qu'on met en œuvre ici.
    """
    from app.models import AgentJob, AgentRun
    from app.models.enums import AgentJobStatus, AgentRunStatus
    from app.services import evaluation, examination

    item = session.get(Evaluation, UUID(epreuve["id"]))
    assert item is not None
    catalogue = examination.catalogue_composable(dict(item.document or {}))
    composition = {
        "items": [
            {
                "element": item_examen.id,
                "situation": (
                    "Vous reprenez un service en production après une mise en "
                    "production ratée, et l'équipe attend un diagnostic."
                ),
                "reponse_attendue": (
                    "La réponse distingue les faits observés, le mécanisme en "
                    "jeu et la décision prise, avec les commandes exécutées."
                ),
                "justification": (
                    "Une réponse maîtrisée s'appuie sur des faits vérifiables et "
                    "explicite le mécanisme avant de conclure."
                ),
            }
            for item_examen in catalogue
        ]
    }
    job = AgentJob(
        agent_name="examiner",
        employee_id=item.employee_id,
        dedup_key=str(item.id),
        payload={"kind": "epreuve"},
        status=AgentJobStatus.SUCCEEDED,
    )
    session.add(job)
    session.flush()
    run = AgentRun(
        job_id=job.id,
        agent_name="examiner",
        model="openai/gpt-oss-20b",
        prompt_version=1,
        prompt_sha256="0" * 64,
        input_sha256="1" * 64,
        tokens_in=900,
        tokens_out=520,
        cost_usd=0.0009,
        latency_ms=1600,
        status=AgentRunStatus.SUCCEEDED,
    )
    session.add(run)
    session.flush()
    evaluation.appliquer_composition(
        session,
        evaluation_id=item.id,
        composition=composition,
        run_id=run.id,
    )
    # La transaction est **close** : les appels API qui suivent ouvrent leur
    # propre session, et verrouilleraient la ligne si elle restait ouverte.
    session.commit()


# --- Correction ------------------------------------------------------------


def test_une_reponse_solide_reussit_et_donne_un_certificat(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")

    rapport = remettre(
        entetes, epreuve, reponses_solides(bareme(session, epreuve), "KNOWLEDGE_TEST")
    )
    assert rapport["passed"] is True
    assert rapport["decision"] == "REUSSI"
    assert rapport["score"] >= 75

    issue = finaliser(entetes, epreuve)
    assert issue["outcome"] == "CERTIFIED"
    assert issue["certificate_id"]
    assert issue["serial"].startswith("WA-")

    session.expire_all()
    certificat = session.get(Certificate, UUID(issue["certificate_id"]))
    assert certificat is not None
    assert certificat.score == rapport["score"]
    assert certificat.level_before == 45
    assert certificat.level_after > 45
    assert certificat.criteria


def test_le_certificat_delivre_porte_toujours_un_dossier(session) -> None:
    """Un certificat délivré porte **toujours** un dossier.

    Le dossier est d'abord rédigé par les règles du serveur : même sans
    agent, même sans transfert autorisé, le certificat décrit ce qui a été
    attesté. C'est le dossier de l'agent, s'il arrive, qui le remplace.
    """
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")

    rapport = remettre(
        entetes, epreuve, reponses_solides(bareme(session, epreuve), "KNOWLEDGE_TEST")
    )
    issue = finaliser(entetes, epreuve)

    session.expire_all()
    certificat = session.get(Certificate, UUID(issue["certificate_id"]))
    assert certificat is not None
    dossier = certificat.dossier or {}
    assert dossier
    assert dossier["resume"]
    assert dossier["perimetre"]
    assert dossier["niveau"]
    assert dossier["limites"]
    assert dossier["preuves"]
    # Le dossier ne décrit que des faits mesurés par le serveur.
    assert str(int(rapport["score"])) in dossier["resume"]
    assert dossier["origin"] in ("DETERMINISTE", "AGENT")


def test_le_dossier_du_serveur_ne_depend_d_aucun_agent(session) -> None:
    """Le dossier des règles du serveur se construit sans l'agent.

    C'est ce qui garantit qu'un certificat n'est jamais délivré « sans
    dossier » : le dossier existe avant que l'agent ne soit sollicité.
    """
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")
    remettre(entetes, epreuve, reponses_solides(bareme(session, epreuve), "KNOWLEDGE_TEST"))
    issue = finaliser(entetes, epreuve)

    session.expire_all()
    certificat = session.get(Certificate, UUID(issue["certificate_id"]))
    assert certificat is not None
    dossier = certificat.dossier or {}
    assert dossier["origin"] == "DETERMINISTE"
    # Aucun travail de l'agent n'est nécessaire pour que le dossier existe.
    preuve = dossier["preuves"][0]
    assert preuve["preuve"]
    assert preuve["portee"]


def test_la_relecture_qualitative_est_exposee_par_le_serveur(session) -> None:
    """La route de relecture est explicite, même quand rien n'a été produit.

    Le collaborateur doit savoir **ce qui** l'arrête : rien n'est présenté
    comme une analyse qui n'a pas eu lieu.
    """
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "CASE_ANALYSIS")
    remettre(entetes, epreuve, reponses_solides(bareme(session, epreuve), "CASE_ANALYSIS"))

    reponse = client.get(
        f"/api/v1/evaluations/epreuves/{epreuve['id']}/relecture", headers=entetes
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["status"] in (
        "NON_DEMANDE",
        "EN_ATTENTE",
        "EN_COURS",
        "PRET",
        "INDISPONIBLE",
    )
    assert corps["message"]
    # Le rapport porte la note du serveur : la relecture ne la remplace pas.
    rapport = client.get(
        f"/api/v1/evaluations/epreuves/{epreuve['id']}/rapport", headers=entetes
    ).json()
    assert rapport["score"] >= 0
    assert rapport["decision"] in ("REUSSI", "ECHOUE")


def test_le_score_est_une_moyenne_ponderee_sur_cent(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "DEFENSE_INTERVIEW")

    rapport = remettre(
        entetes, epreuve, reponses_solides(bareme(session, epreuve), "DEFENSE_INTERVIEW")
    )

    assert 0 <= rapport["score"] <= 100
    assert rapport["score"] == 100
    critere = rapport["report"]["criteria"][-1]
    assert critere["id"] == "defense-global"
    assert critere["weight"] == 100
    assert critere["max"] == 100


def test_une_exigence_eliminatoire_invalide_malgre_un_bon_score(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "PROFESSIONAL_DOSSIER")
    document = bareme(session, epreuve)

    # Toutes les exigences sont remplies, sauf une exigence obligatoire.
    reponses = reponses_solides(document, "PROFESSIONAL_DOSSIER")
    obligatoire = next(item for item in document["requirements"] if item["mandatory"])
    reponses[obligatoire["id"]] = "Trop court."

    rapport = remettre(entetes, epreuve, reponses)

    assert rapport["passed"] is False
    assert rapport["decision"] == "ECHOUE"
    assert rapport["blocking_failures"]
    assert obligatoire["label"] in rapport["blocking_failures"][0]


def test_le_critere_eliminatoire_est_declare_et_non_deduit(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "TECHNICAL_CHALLENGE")
    document = bareme(session, epreuve)

    for task in document["tasks"]:
        assert task["blockingCriteria"] == [0]

    # Le premier critère n'est pas satisfait : la tâche est invalidée.
    reponses = reponses_solides(document, "TECHNICAL_CHALLENGE")
    reponses[document["tasks"][0]["id"]] = []

    rapport = remettre(entetes, epreuve, reponses)

    assert rapport["passed"] is False
    assert rapport["blocking_failures"]
    assert "éliminatoire" in rapport["blocking_failures"][0]


def test_une_reponse_longue_hors_sujet_ne_demontre_pas_la_maitrise(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "DEFENSE_INTERVIEW")
    document = bareme(session, epreuve)

    reponses = reponses_solides(document, "DEFENSE_INTERVIEW")
    fondamentale = next(item for item in document["questions"] if item["blocking"])
    reponses[fondamentale["id"]] = (
        "Le sujet est vaste et complexe, il comporte de nombreux aspects que "
        "chaque professionnel devrait explorer avec attention et méthode."
    )

    rapport = remettre(entetes, epreuve, reponses)

    assert rapport["passed"] is False
    assert rapport["blocking_failures"]
    assert "Maîtrise non démontrée" in rapport["blocking_failures"][0]


def test_une_evaluation_echouee_ne_delivre_aucun_certificat(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    avant = session.scalar(select(func.count()).select_from(Certificate))
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "CASE_ANALYSIS")

    rapport = remettre(
        entetes, epreuve, reponses_faibles(bareme(session, epreuve), "CASE_ANALYSIS")
    )
    assert rapport["passed"] is False

    issue = finaliser(entetes, epreuve)
    assert issue["outcome"] == "REMEDIATION"
    assert issue["certificate_id"] is None

    session.expire_all()
    # Aucun certificat n'est ajouté, et cette demande n'en porte aucun.
    assert session.scalar(select(func.count()).select_from(Certificate)) == (avant or 0)
    certificats = session.scalars(
        select(Certificate).where(Certificate.request_id == UUID(request["id"]))
    ).all()
    assert certificats == []


# --- Remédiation et relecture ----------------------------------------------


def test_un_echec_ouvre_une_remediation_non_bloquante(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "CASE_ANALYSIS")
    remettre(entetes, epreuve, reponses_faibles(bareme(session, epreuve), "CASE_ANALYSIS"))

    issue = finaliser(entetes, epreuve)
    assert issue["outcome"] == "REMEDIATION"

    session.expire_all()
    remediation = session.get(Remediation, UUID(issue["remediation_id"]))
    assert remediation is not None
    assert remediation.status == RemediationStatus.OPEN
    assert remediation.reason

    # La remédiation ne bloque pas la relecture : une autre méthode reste
    # ouvrable sur la demande d'origine.
    seconde = ouvrir_epreuve(entetes, request, "DEFENSE_INTERVIEW")
    assert seconde["method"] == "DEFENSE_INTERVIEW"

    # La demande d'origine n'est jamais close par un échec.
    originelle = session.get(TrainingRequest, UUID(request["id"]))
    assert originelle is not None
    assert originelle.status == TrainingRequestStatus.COMPLETED
    assert originelle.certificate_id is None


def test_la_remediation_genere_un_parcours_soumis_au_superviseur(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "CASE_ANALYSIS")
    remettre(entetes, epreuve, reponses_faibles(bareme(session, epreuve), "CASE_ANALYSIS"))
    issue = finaliser(entetes, epreuve)

    session.expire_all()
    remediation = session.get(Remediation, UUID(issue["remediation_id"]))
    assert remediation is not None
    nouvelle = session.get(TrainingRequest, remediation.request_id)
    assert nouvelle is not None
    assert nouvelle.status == TrainingRequestStatus.PENDING
    assert nouvelle.gap_id == UUID(request["gap_id"])
    assert remediation.program
    assert remediation.program["completion"]["passScore"] == 75


def test_une_relecture_avec_une_autre_methode_peut_reussir(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    premiere = ouvrir_epreuve(entetes, request, "CASE_ANALYSIS")
    remettre(entetes, premiere, reponses_faibles(bareme(session, premiere), "CASE_ANALYSIS"))
    finaliser(entetes, premiere)

    seconde = ouvrir_epreuve(entetes, request, "DEFENSE_INTERVIEW")
    rapport = remettre(
        entetes, seconde, reponses_solides(bareme(session, seconde), "DEFENSE_INTERVIEW")
    )
    assert rapport["passed"] is True

    issue = finaliser(entetes, seconde)
    assert issue["outcome"] == "CERTIFIED"


def test_la_reussite_ferme_les_remediations_en_cours(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    premiere = ouvrir_epreuve(entetes, request, "CASE_ANALYSIS")
    remettre(entetes, premiere, reponses_faibles(bareme(session, premiere), "CASE_ANALYSIS"))
    finaliser(entetes, premiere)

    seconde = ouvrir_epreuve(entetes, request, "DEFENSE_INTERVIEW")
    remettre(entetes, seconde, reponses_solides(bareme(session, seconde), "DEFENSE_INTERVIEW"))
    finaliser(entetes, seconde)

    session.expire_all()
    remediations = session.scalars(select(Remediation)).all()
    assert remediations
    assert all(item.status == RemediationStatus.CLOSED for item in remediations)
    assert all(item.closed_at is not None for item in remediations)


def test_apres_un_certificat_aucune_nouvelle_evaluation(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")
    remettre(entetes, epreuve, reponses_solides(bareme(session, epreuve), "KNOWLEDGE_TEST"))
    finaliser(entetes, epreuve)

    reponse = client.post(
        f"/api/v1/evaluations/demandes/{request['id']}/epreuves",
        json={"method": "CASE_ANALYSIS"},
        headers=entetes,
    )

    assert reponse.status_code == 409
    assert "certificat" in reponse.json()["detail"].lower()


# --- Conséquences de l'évaluation ------------------------------------------


def test_le_resultat_est_reinjecte_dans_la_collecte(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")
    remettre(entetes, epreuve, reponses_solides(bareme(session, epreuve), "KNOWLEDGE_TEST"))
    finaliser(entetes, epreuve)

    session.expire_all()
    evenement = session.scalar(
        select(CollectionEvent).where(CollectionEvent.event_id == f"er-{epreuve['id']}")
    )
    assert evenement is not None
    assert evenement.source == CollectionSource.EVALUATION_RESULT
    assert evenement.event_type == "ASSESSMENT_DONE"
    assert evenement.skill_codes == ["docker"]
    assert evenement.observed is True

    fil = client.get("/api/v1/collecte/evenements", headers=entetes).json()
    assert any(item["source"] == "EVALUATION_RESULT" for item in fil)


def test_le_niveau_estime_progresse_apres_reussite(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")
    rapport = remettre(
        entetes, epreuve, reponses_solides(bareme(session, epreuve), "KNOWLEDGE_TEST")
    )
    finaliser(entetes, epreuve)

    session.expire_all()
    skill = session.scalar(select(Skill).where(Skill.code == "docker"))
    estimation = session.scalar(
        select(SkillEstimate).where(
            SkillEstimate.employee_id == EMPLOYEE_ID,
            SkillEstimate.skill_id == skill.id,
        )
    )
    assert estimation is not None
    assert estimation.level == rapport["report"]["levelAfter"]
    assert estimation.source == "CERTIFIED"
    assert estimation.confidence == 0.95


def test_l_ecart_reflete_la_base_reelle_du_niveau(session) -> None:
    """Après une évaluation, l'écart ne peut plus se présenter comme déclaré.

    L'interface affichait « confiance 50 % » et une inférence de déclaration
    alors que le niveau reposait sur une épreuve réussie (0,95). Le compteur
    affiché doit correspondre à la base réelle du niveau.
    """
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")
    remettre(entetes, epreuve, reponses_solides(bareme(session, epreuve), "KNOWLEDGE_TEST"))
    finaliser(entetes, epreuve)

    session.expire_all()
    gap = session.get(SkillGap, UUID(request["gap_id"]))
    assert gap is not None
    assert gap.confidence == 0.95
    assert "Niveau vérifié par l'évaluation" in gap.inference

    # L'API renvoie la même valeur : l'affichage ne peut pas diverger.
    ecarts = client.get("/api/v1/profil/ecarts", headers=entetes).json()
    docker = next(item for item in ecarts if item["skill_code"] == "docker")
    assert docker["confidence"] == 0.95
    assert "Niveau vérifié par l'évaluation" in docker["inference"]


def test_l_ecart_reste_ouvert_apres_un_echec(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "CASE_ANALYSIS")
    remettre(entetes, epreuve, reponses_faibles(bareme(session, epreuve), "CASE_ANALYSIS"))
    finaliser(entetes, epreuve)

    session.expire_all()
    gap = session.get(SkillGap, UUID(request["gap_id"]))
    assert gap is not None
    assert gap.status == GapLifecycle.TOUJOURS_OUVERT
    assert gap.resolved_at is None


def test_la_notification_de_certificat_est_adressee(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")
    remettre(entetes, epreuve, reponses_solides(bareme(session, epreuve), "KNOWLEDGE_TEST"))
    finaliser(entetes, epreuve)

    session.expire_all()
    notification = session.scalar(
        select(Notification).where(Notification.type == "CERTIFICATE_ISSUED")
    )
    assert notification is not None
    assert notification.employee_id == EMPLOYEE_ID
    assert "RH" in notification.audience


def test_le_certificat_est_lisible_par_le_superviseur(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")
    remettre(entetes, epreuve, reponses_solides(bareme(session, epreuve), "KNOWLEDGE_TEST"))
    finaliser(entetes, epreuve)

    certificats = client.get("/api/v1/evaluations/certificats", headers=entetes_manager())
    assert certificats.status_code == 200
    serials = [item["serial"] for item in certificats.json()]
    assert serials, "le superviseur doit lire le certificat délivré"
    assert all(serial.startswith("WA-") for serial in serials)


def test_les_reponses_ne_sont_visibles_que_par_leur_auteur(session, valider) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "CASE_ANALYSIS")
    remettre(entetes, epreuve, reponses_solides(bareme(session, epreuve), "CASE_ANALYSIS"))

    inscription = client.post(
        "/api/v1/auth/register",
        json={
            "email": "yanis.benali@workadapt.demo",
            "password": MOT_DE_PASSE_INSCRIPTION,
            "first_name": "Yanis",
            "last_name": "Benali",
            "role": "EMPLOYEE",
        },
    )
    valider("yanis.benali@workadapt.demo")
    entetes_autre = {"Authorization": f"Bearer {inscription.json()['access_token']}"}

    lecture = client.get(f"/api/v1/evaluations/epreuves/{epreuve['id']}", headers=entetes_autre)
    rapport = client.get(
        f"/api/v1/evaluations/epreuves/{epreuve['id']}/rapport", headers=entetes_autre
    )

    assert lecture.status_code == 403
    assert rapport.status_code == 403


def test_la_correction_est_conservee_en_base(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")
    remettre(entetes, epreuve, reponses_solides(bareme(session, epreuve), "KNOWLEDGE_TEST"))

    session.expire_all()
    record = session.scalar(
        select(EvaluationRecord).where(EvaluationRecord.evaluation_id == UUID(epreuve["id"]))
    )
    assert record is not None
    assert record.passed is True
    assert record.criterion_results
    assert record.report["decision"] == "REUSSI"
    # Une seule épreuve porte sur cette demande.
    epreuves = session.scalars(
        select(Evaluation).where(Evaluation.request_id == UUID(request["id"]))
    ).all()
    assert len(epreuves) == 1


# --- Cycle de vie du certificat : PDF, vérification, révocation ------------


def entetes_admin() -> dict[str, str]:
    return connexion("yassine.berrada@workadapt.demo")


def certificat_delivre(session, entetes: dict[str, str]) -> dict:
    """Parcourt le chemin réel jusqu'au certificat, et le renvoie."""
    request = parcours_termine(entetes)
    epreuve = ouvrir_epreuve(entetes, request, "KNOWLEDGE_TEST")
    rapport = remettre(
        entetes, epreuve, reponses_solides(bareme(session, epreuve), "KNOWLEDGE_TEST")
    )
    assert rapport["passed"] is True
    issue = finaliser(entetes, epreuve)
    assert issue["outcome"] == "CERTIFIED"
    assert issue["certificate_id"] and issue["serial"]
    return issue


def test_le_certificat_se_telecharge_en_pdf(session) -> None:
    """Le document téléchargé est un vrai PDF, et porte son numéro de série."""
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    issue = certificat_delivre(session, entetes)

    reponse = client.get(
        f"/api/v1/evaluations/certificats/{issue['certificate_id']}/pdf",
        headers=entetes,
    )
    assert reponse.status_code == 200, reponse.text
    assert reponse.headers["content-type"] == "application/pdf"
    assert reponse.content[:5] == b"%PDF-"
    # Le numéro de série imprimé est la clé de vérification.
    assert issue["serial"].encode() in reponse.content


def test_le_pdf_est_refuse_a_un_autre_collaborateur(session, valider) -> None:
    """Un certificat ne franchit pas la frontière de son titulaire."""
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    issue = certificat_delivre(session, entetes)

    # Un second compte collaborateur, validé, ne voit pas ce certificat.
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "intrus.cert@workadapt.demo",
            "password": MOT_DE_PASSE_INSCRIPTION,
            "first_name": "Intrus",
            "last_name": "Certificat",
            "role": "EMPLOYEE",
        },
    )
    valider("intrus.cert@workadapt.demo")
    intrus = connexion("intrus.cert@workadapt.demo", MOT_DE_PASSE_INSCRIPTION)

    reponse = client.get(
        f"/api/v1/evaluations/certificats/{issue['certificate_id']}/pdf",
        headers=intrus,
    )
    assert reponse.status_code == 403


def test_la_verification_distingue_valide_revoque_et_inconnu(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    issue = certificat_delivre(session, entetes)

    valide = client.post(
        "/api/v1/evaluations/certificats/verifier",
        json={"serial": issue["serial"]},
        headers=entetes,
    )
    assert valide.status_code == 200, valide.text
    corps = valide.json()
    assert corps["status"] == "VALIDE"
    assert corps["skill_label"]
    # La vérification est minimale : aucun nom de titulaire.
    assert "employee_name" not in corps

    inconnu = client.post(
        "/api/v1/evaluations/certificats/verifier",
        json={"serial": "WA-0000-000000"},
        headers=entetes,
    )
    assert inconnu.status_code == 200
    assert inconnu.json()["status"] == "INCONNU"

    revocation = client.post(
        f"/api/v1/evaluations/certificats/{issue['certificate_id']}/revoquer",
        json={"reason": "Erreur matérielle sur le dossier d'évaluation."},
        headers=entetes_admin(),
    )
    assert revocation.status_code == 200, revocation.text
    assert revocation.json()["revoked_at"]

    apres = client.post(
        "/api/v1/evaluations/certificats/verifier",
        json={"serial": issue["serial"]},
        headers=entetes,
    )
    assert apres.json()["status"] == "REVOQUE"

    # Une seconde révocation est refusée : la date de la première fait foi.
    encore = client.post(
        f"/api/v1/evaluations/certificats/{issue['certificate_id']}/revoquer",
        json={"reason": "Nouvelle tentative de révocation."},
        headers=entetes_admin(),
    )
    assert encore.status_code == 409


def test_seul_l_administrateur_revoque(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    issue = certificat_delivre(session, entetes)

    for entetes_refuses in (entetes, entetes_manager()):
        reponse = client.post(
            f"/api/v1/evaluations/certificats/{issue['certificate_id']}/revoquer",
            json={"reason": "Tentative non autorisée."},
            headers=entetes_refuses,
        )
        assert reponse.status_code == 403


def test_la_revocation_est_journalisee(session) -> None:
    """La révocation laisse une trace d'audit nominative."""
    from app.models import AuditEntry

    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    issue = certificat_delivre(session, entetes)
    client.post(
        f"/api/v1/evaluations/certificats/{issue['certificate_id']}/revoquer",
        json={"reason": "Motif de test journalisé."},
        headers=entetes_admin(),
    )

    session.expire_all()
    entree = session.scalar(
        select(AuditEntry).where(AuditEntry.action == "Révocation de certificat")
    )
    assert entree is not None
    assert str(issue["certificate_id"]) == entree.target
    assert "Motif de test journalisé" in entree.detail

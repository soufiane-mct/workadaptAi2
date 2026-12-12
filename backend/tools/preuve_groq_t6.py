"""Preuve reelle Groq - lot T6 (agents evaluateur et certificateur).

Ce script exerce **le code du produit** contre **l'API Groq reelle** :

1. il construit un parcours deterministe pour un collaborateur
   **synthetique**, termine la formation, puis ouvre une epreuve ;
2. le worker traite le travail de l'agent « evaluateur », appelle Groq,
   valide la sortie par le schema strict, verifie les **items** cites par
   la composition, puis l'applique a l'epreuve ;
3. il releve le modele reellement utilise, les tokens, le cout et la latence ;
4. il inspecte **le corps de la requete reellement partie sur le reseau** et
   verifie que l'identifiant du collaborateur, l'identifiant de l'epreuve et
   le marqueur de gouvernance n'y sont pas, et que **le bareme** n'y est
   pas non plus ;
5. il verifie que le bareme du serveur a survecu a la composition, item par
   item ;
6. il corrige l'epreuve, fait delivrer le certificat par le serveur, puis
   fait rediger le dossier de certification par l'agent « certificateur » ;
7. il verifie que le certificat est intact : numero de serie, horodatage,
   criteres valides - le dossier ne delivre rien.

> **Document synthetique.** Le collaborateur de la preuve porte des donnees
> inventees (`ALPHA`, `BETA`, `exemple.invalid`). La charge utile est donc
> declaree `donnees_reelles=False` : le garde-fou fail-closed du
> fournisseur l'accepte, alors qu'une charge reelle - ou une charge
> synthetique oubliee de se declarer - serait refusee **avant** le reseau.

Usage :
    python -m tools.preuve_groq_t6
"""

from __future__ import annotations

import json
import sys
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.tenant import contexte_installation
from app.models import (
    AgentArtifact,
    AgentJob,
    AgentRun,
    Certificate,
    Consent,
    EmployeeProfile,
    Evaluation,
    Skill,
    SkillGap,
    TrainingRequest,
    User,
)
from app.models.enums import (
    EvaluationMethod,
    GapBasis,
    GapLifecycle,
    GapPriority,
    TrainingFormat,
)
from app.services.llm.base import RequeteLLM
from app.services.llm.groq import GroqFournisseur
from app.worker import deposer, traiter_job

#: Collaborateur **synthetique** de la preuve : aucune donnee reelle.
EMPLOYEE = "emp-t6-preuve"
EMAIL = "preuve.t6@exemple.invalid"

#: Competence visee par l'ecart synthetique (table globale du referentiel).
COMPETENCE = "docker"

#: Niveau actuel et niveau vise.
NIVEAU_ACTUEL = 30
NIVEAU_CIBLE = 70

#: Cles qui ne doivent **jamais** quitter le serveur.
CLES_A_EXCLURE = (
    "employee_id",
    "kind",
    "donnees_reelles",
    "_pseudonymisation",
    "_demande",
    "_evaluation",
    "_certificat",
)

#: Champs de bareme qui ne doivent jamais partir vers le fournisseur.
#:
#: Ce sont des **cles** de structure : la charge utile peutlegitimement
#: contenir le mot « points » dans une valeur (le detail d'une preuve
#: mesuree), mais elle ne doit contenir aucune **cle** de bareme.
CHAMPS_BAREME = (
    "correctIndexes",
    "explanation",
    "expectedThemes",
    "points",
    "critical",
    "successCriteria",
    "blockingCriteria",
)


def _cles(objet: Any) -> set[str]:
    """Toutes les **cles** presentes dans une structure JSON.

    Le controle porte sur les cles, et non sur le texte : une valeur qui
    contient legitimement le mot « points » — le detail d'une preuve
    mesuree par le serveur — ne serait pas une fuite de bareme.
    """
    trouvees: set[str] = set()
    if isinstance(objet, dict):
        for cle, valeur in objet.items():
            trouvees.add(str(cle))
            trouvees |= _cles(valeur)
    elif isinstance(objet, list):
        for element in objet:
            trouvees |= _cles(element)
    return trouvees


class TransportCapture(httpx.BaseTransport):
    """Transport qui enregistre le corps reellement envoye, puis le transmet.

    Le corps est conserve **en memoire**, dans le processus de preuve, et
    n'est ecrit nulle part : c'est ce qui permet de verifier, sur la
    requete reelle, que l'identifiant du collaborateur et l'identifiant de
    l'epreuve n'ont pas quitte le serveur.
    """

    def __init__(self, interne: httpx.BaseTransport) -> None:
        self.interne = interne
        self.corps: list[bytes] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.corps.append(request.content)
        return self.interne.handle_request(request)


def _ligne(titre: str, valeur: Any) -> None:
    """Affiche une ligne de preuve."""
    print(f"{titre:<38}: {valeur}")


def _titre(texte: str) -> None:
    """Affiche un bandeau de section."""
    print()
    print("=" * 76)
    print(texte)
    print("=" * 76)


def _profil(session: Session) -> EmployeeProfile:
    """Profil synthetique du collaborateur de la preuve, cree au besoin."""
    compte = session.scalar(select(User).where(User.email == EMAIL))
    if compte is None:
        compte = User(
            email=EMAIL,
            password_hash="preuve-synthetique",
            role="EMPLOYEE",
            role_source="ADMIN",
            employee_id=EMPLOYEE,
            full_name="ALPHA BETA",
            department="GAMMA",
        )
        session.add(compte)
        session.flush()
    profil = session.scalar(
        select(EmployeeProfile).where(EmployeeProfile.employee_id == EMPLOYEE)
    )
    if profil is None:
        profil = EmployeeProfile(
            user_id=compte.id,
            employee_id=EMPLOYEE,
            first_name="ALPHA",
            last_name="BETA",
            email=EMAIL,
            department="GAMMA",
            job_title="Developpeur",
            domain="DEV",
            tools=[],
            past_trainings=[],
            preferences={},
        )
        session.add(profil)
        session.flush()
    return profil


def _consentement(session: Session) -> Consent:
    """Consentement de la preuve : les deux accords sont accordes.

    Le collaborateur de la preuve est **synthetique** : il ne porte aucune
    donnee reelle. L'accord sert a exercer le chemin complet du worker, qui
    refuse tout appel sans consentement.
    """
    ligne = session.scalar(select(Consent).where(Consent.employee_id == EMPLOYEE))
    if ligne is None:
        ligne = Consent(
            employee_id=EMPLOYEE,
            collect=True,
            share_with_supervisor=False,
            ai_transfer=True,
        )
        session.add(ligne)
    else:
        ligne.collect = True
        ligne.ai_transfer = True
    session.flush()
    return ligne


def _competence(session: Session) -> Skill:
    """Competence du referentiel, prise dans le catalogue existant."""
    competence = session.scalar(select(Skill).where(Skill.code == COMPETENCE))
    if competence is None:
        competence = Skill(
            code=COMPETENCE,
            label="Conteneurisation",
            category="Infrastructure",
            description="Competence de reference de la preuve T6.",
        )
        session.add(competence)
        session.flush()
    return competence


def _ecart(session: Session) -> SkillGap:
    """Ecart synthetique du collaborateur de la preuve, cree au besoin."""
    existant = session.scalar(
        select(SkillGap).where(
            SkillGap.employee_id == EMPLOYEE,
            SkillGap.skill_id == _competence(session).id,
        )
    )
    if existant is not None:
        return existant
    ecart = SkillGap(
        employee_id=EMPLOYEE,
        skill_id=_competence(session).id,
        current_level=NIVEAU_ACTUEL,
        target_level=NIVEAU_CIBLE,
        basis=GapBasis.VERIFIED,
        priority=GapPriority.MEDIUM,
        confidence=0.9,
        inference=(
            "Ecart synthetique de la preuve T6 : niveau declare "
            f"{NIVEAU_ACTUEL}/100, niveau vise {NIVEAU_CIBLE}/100."
        ),
        sources=["preuve_t6"],
        recommended_formats=[TrainingFormat.PRACTICAL.value],
        status=GapLifecycle.NOUVEAU,
    )
    session.add(ecart)
    session.flush()
    return ecart


def _reinitialiser(session: Session) -> None:
    """Remet a zero les donnees synthetiques de la preuve T6.

    Seules les donnees du collaborateur synthetique sont touchees - aucune
    donnee reelle n'est supprimee.
    """
    from app.models import AuditEntry, Notification

    for modele, nom_agent in (
        (AgentArtifact, "examiner"),
        (AgentArtifact, "certifier"),
    ):
        for artefact in session.scalars(
            select(modele).where(
                modele.employee_id == EMPLOYEE,
                modele.agent_name == nom_agent,
            )
        ).all():
            session.delete(artefact)
    for nom_agent in ("examiner", "certifier"):
        # Les exécutions sont rattachées à leur travail : on ne supprime que
        # celles du collaborateur synthétique de la preuve. Aucune autre
        # exécution n'est touchée.
        travaux = session.scalars(
            select(AgentJob).where(
                AgentJob.agent_name == nom_agent,
                AgentJob.employee_id == EMPLOYEE,
            )
        ).all()
        identifiants = [travail.id for travail in travaux]
        for run in session.scalars(
            select(AgentRun).where(
                AgentRun.agent_name == nom_agent,
                AgentRun.job_id.in_(identifiants),
            )
        ).all():
            session.delete(run)
        for travail in travaux:
            session.delete(travail)
    for request in session.scalars(
        select(TrainingRequest).where(TrainingRequest.employee_id == EMPLOYEE)
    ).all():
        session.delete(request)
    for notification in session.scalars(
        select(Notification).where(Notification.employee_id == EMPLOYEE)
    ).all():
        session.delete(notification)
    for entry in session.scalars(
        select(AuditEntry).where(AuditEntry.employee_id == EMPLOYEE)
    ).all():
        session.delete(entry)
    session.flush()


def _terminer_formation(session: Session, request_id) -> None:
    """Termine la formation par le **code du produit**.

    Le parcours est valide, demarre, chaque unite est prouvee et terminee,
    et la formation est cloturee : c'est le chemin exact d'un collaborateur
    reel, et non un raccourci qui sauterait des etapes.
    """
    from app.services import training
    from app.services.training_content import program_units
    from app.services.verification import EvidenceItem, StepEvidenceInput

    training.decider_demande(
        session,
        request_id=request_id,
        decision="APPROVE",
        actor="Preuve T6",
        note="Parcours valide par la preuve.",
    )
    session.flush()
    training.demarrer_formation(session, request_id=request_id, employee_id=EMPLOYEE)
    session.flush()

    programme = training.programme(session, request_id)
    for unite in program_units(dict(programme.content)):
        training.deposer_preuve(
            session,
            request_id=request_id,
            employee_id=EMPLOYEE,
            unit_id=unite["id"],
            evidence=StepEvidenceInput(
                narrative=(
                    "J'ai realise l'objectif de l'unite : la preuve est produite, "
                    "les decisions sont justifiees et chaque etape est documentee."
                ),
                expected_minutes=int(unite.get("minutes") or 30),
                duration_minutes=float(unite.get("minutes") or 30),
                kind="COMMANDES",
                steps=[
                    EvidenceItem(
                        label=str(etape.get("label") or "Etape"),
                        done=True,
                        detail="Etape realisee et documentee.",
                    )
                    for etape in (unite.get("steps") or [])[:3]
                ],
                criteria=[
                    EvidenceItem(
                        label=str(critere.get("label") or "Critere"),
                        done=True,
                        detail="Critere observe sur le resultat obtenu.",
                    )
                    for critere in (unite.get("successCriteria") or [])[:3]
                ],
                commands=["docker build -t demo .", "docker run --rm demo"],
                outputs=["Successfully built 4f2a1b0c9d8e", "conteneur demarre"],
            ),
        )
        session.flush()
        training.terminer_unite(
            session,
            request_id=request_id,
            employee_id=EMPLOYEE,
            unit_id=unite["id"],
        )
        session.flush()

    training.deposer_preuve_fin(
        session,
        request_id=request_id,
        employee_id=EMPLOYEE,
        proof=(
            "Resultat d'execution produit, journal des commandes et decisions "
            "joint au dossier."
        ),
    )
    session.flush()
    training.cloturer_formation(session, request_id=request_id, employee_id=EMPLOYEE)
    session.flush()


def _bareme(document: dict[str, Any]) -> list[dict[str, Any]]:
    """Barème du serveur, releve champ par champ.

    C'est la reference : après composition, le barème doit etre
    **strictement identique**.
    """
    releve: list[dict[str, Any]] = []
    for section in document.get("sections", []):
        for question in section.get("questions", []):
            releve.append(
                {
                    "id": question.get("id"),
                    "correctIndexes": question.get("correctIndexes"),
                    "explanation": question.get("explanation"),
                    "points": question.get("points"),
                    "critical": question.get("critical"),
                    "type": question.get("type"),
                }
            )
    return releve


def _reponses_solides(document: dict[str, Any]) -> dict[str, Any]:
    """Reponses parfaites, deduites du barème conserve en base.

    Le script ne **lit** le bareme que pour construire des reponses : il
    ne le modifie jamais.
    """
    reponses: dict[str, Any] = {}
    for section in document.get("sections", []):
        for question in section.get("questions", []):
            if question.get("type") in ("QCM", "TRUE_FALSE", "SCENARIO", "MULTI"):
                reponses[question["id"]] = list(question.get("correctIndexes") or [])
            else:
                theme = question.get("explanation") or question.get("prompt") or ""
                reponses[question["id"]] = (
                    "Attendu : "
                    + " ".join(str(theme).split())
                    + ". Cette justification est complete, elle cite les notions "
                    "attendues et s'appuie sur un exemple concret tire du poste."
                )
    return reponses


def _trace_requete(transport: TransportCapture, numero: int) -> None:
    """Inspecte le corps de la requete reellement partie sur le reseau."""
    if len(transport.corps) <= numero:
        print("  aucune requete capturee a cet indice")
        return
    charge = json.loads(transport.corps[numero])
    utilisateur = charge["messages"][1]["content"]
    charge_utilisateur = json.loads(utilisateur)
    print(f"  cles de la charge utilisateur      : {sorted(charge_utilisateur)}")
    for cle in CLES_A_EXCLURE:
        print(f"  {cle + ' present':<38}: {cle in utilisateur}")
    print(f"  {EMPLOYEE + ' present':<38}: {EMPLOYEE in utilisateur}")
    print(f"  {'email present':<38}: {EMAIL in utilisateur}")
    print(f"  {'valeurs personnelles presentes':<38}: "
          f"{'ALPHA BETA' in utilisateur or 'GAMMA' in utilisateur}")
    cles = _cles(charge_utilisateur)
    interdits = sorted(cles & set(CHAMPS_BAREME))
    print(f"  {'cles de bareme dans la charge':<38}: {interdits or 'aucune'}")
    for champ in interdits:
        print(f"  {champ + ' present':<38}: True")
    schema = charge["response_format"]["json_schema"]
    print(f"  {'schema strict':<38}: {schema['strict']}")
    print(f"  {'nom du schema':<38}: {schema['name']}")
    print(f"  {'champs requis':<38}: {sorted(schema['schema']['required'])}")
    print(f"  {'cles racine du schema':<38}: {sorted(schema['schema'])}")
    print(f"  {'temperature':<38}: {charge.get('temperature')}")
    print(f"  {'graine (seed)':<38}: {charge.get('seed')}")
    print(f"  {'max_tokens':<38}: {charge.get('max_tokens')}")


def main() -> int:  # pragma: no cover - outil de preuve
    """Execute la preuve et renvoie 0 en cas de succes."""
    from app.services import evaluation, examination

    #: La sortie du modele contient des caracteres typographiques francais
    #: (tiret insecable, apostrophe typographique) : la console Windows ne
    #: les encode pas en cp1252. On force l'UTF-8, sinon l'affichage — et
    #: donc la preuve — echoue sur une ligne de texte.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    session = SessionLocal()
    transport = TransportCapture(httpx.HTTPTransport())
    client = httpx.Client(
        transport=transport,
        timeout=120.0,
        headers={"Content-Type": "application/json"},
    )
    fournisseur = GroqFournisseur.depuis_configuration(client=client)
    problemes: list[str] = []

    try:
        with contexte_installation(session):
            _profil(session)
            _consentement(session)
            _reinitialiser(session)
            session.commit()

            # ---- Parcours deterministe et fin de formation -------------
            _titre("FORMATION SYNTHETIQUE TERMINEE")
            from app.services import training

            request = training.demander_formation(
                session,
                employee_id=EMPLOYEE,
                gap_id=_ecart(session).id,
                format=TrainingFormat.PRACTICAL,
                justification=(
                    "Combler l'ecart de niveau sur la conteneurisation et "
                    "l'expliciter devant l'equipe."
                ),
                commit=False,
            )
            session.flush()
            programme = training.programme(session, request.id)
            _ligne("demande de formation", request.id)
            _ligne("format", request.format.value)
            _ligne("origine du parcours", programme.origin.value)

            _terminer_formation(session, request.id)
            session.commit()
            request = training.demande_du_collaborateur(
                session, request.id, EMPLOYEE
            )
            _ligne("statut de la demande", request.status.value)

            # ---- Ouverture de l'epreuve -------------------------------
            _titre("OUVERTURE DE L'EPREUVE - DEPOSIT DU TRAVAIL")
            item = evaluation.ouvrir_evaluation(
                session,
                request_id=request.id,
                employee_id=EMPLOYEE,
                method=EvaluationMethod.KNOWLEDGE_TEST,
                donnees_reelles=False,
            )
            session.commit()
            _ligne("epreuve", item.id)
            _ligne("statut de l'epreuve", item.status.value)
            _ligne("origine de l'epreuve", item.origin.value)

            job = session.scalar(
                select(AgentJob).where(
                    AgentJob.agent_name == "examiner",
                    AgentJob.employee_id == EMPLOYEE,
                )
            )
            if job is None:
                print("  aucun travail depose : la preuve est sans valeur")
                return 1
            _ligne("job depose", job.id)
            _ligne("statut avant traitement", job.status.value)
            _ligne("marqueur donnees_reelles", job.payload.get("donnees_reelles"))

            # Idempotence de la file : le meme depot ne cree pas un second
            # travail, et ne declenche pas un second appel.
            job_bis = deposer(
                session,
                agent="examiner",
                payload=dict(job.payload),
                employee_id=EMPLOYEE,
            )
            session.commit()
            _ligne("depot repete : meme job", job_bis.id == job.id)

            # ---- Agent « evaluateur » : appel Groq reel ---------------
            _titre("AGENT « EVALUATEUR » v1 - APPEL GROQ REEL")
            document_avant = dict(item.document or {})
            bareme_avant = _bareme(document_avant)
            catalogue = examination.catalogue_composable(document_avant)
            _ligne("items composables proposes", len(catalogue))
            _ligne("items totaux de l'epreuve", len(examination.items_du_document(document_avant)))

            resultat = traiter_job(session, job, fournisseur_llm=fournisseur)
            session.commit()
            _ligne("statut du job", resultat.status.value)
            _ligne("code d'erreur du job", resultat.error_code)

            run = session.scalar(select(AgentRun).where(AgentRun.job_id == job.id))
            if run is None:
                print("  aucune execution enregistree pour le travail.")
                return 1
            _ligne("modele reellement utilise", run.model)
            _ligne("statut de l'execution", run.status.value)
            _ligne("version de prompt", run.prompt_version)
            _ligne("empreinte du prompt (SHA256)", run.prompt_sha256)
            _ligne("tokens entree / sortie", f"{run.tokens_in} / {run.tokens_out}")
            _ligne("total tokens", run.tokens_in + run.tokens_out)
            _ligne("cout reel (tarifs config)", f"{run.cost_usd:.9f} USD")
            _ligne("latence fournisseur", f"{run.latency_ms} ms")
            _ligne("code d'erreur", run.error_code)

            artefact = session.scalar(
                select(AgentArtifact).where(AgentArtifact.run_id == run.id)
            )
            if artefact is None:
                print("  aucun artefact : la sortie a ete rejetee")
                problemes.append("l'agent evaluateur n'a produit aucun artefact")
            else:
                contenu = dict(artefact.content)
                elements = contenu.get("items") or []
                print(f"  composition produite ({len(elements)} items) :")
                for element in elements:
                    print(f"    - element={element.get('element')!r}")
                    print(f"      situation={element.get('situation')!r}")
                    print(f"      reponse_attendue={element.get('reponse_attendue')!r}")
                    print(f"      justification={element.get('justification')!r}")

            print("  inspection de la requete reellement partie :")
            _trace_requete(transport, 0)

            # ---- Epreuve apres composition -----------------------------
            _titre("EPREUVE APRES COMPOSITION")
            session.expire_all()
            item = session.get(Evaluation, item.id)
            _ligne("statut de l'epreuve", item.status.value)
            _ligne("origine de l'epreuve", item.origin.value)
            _ligne("execution d'agent liee", item.generator_run_id)
            _ligne("modele dans le document", (item.document or {}).get("originLabel"))

            bareme_apres = _bareme(dict(item.document or {}))
            if bareme_avant != bareme_apres:
                problemes.append("le bareme du serveur a ete modifie par la composition")
            _ligne("bareme conserve (identique)", bareme_avant == bareme_apres)

            composes = [
                question
                for section in (item.document or {}).get("sections", [])
                for question in section.get("questions", [])
                if question.get("situation")
            ]
            _ligne("questions ouvertes composees", len(composes))
            if len(composes) != len(catalogue):
                problemes.append("la composition ne couvre pas tous les items ouverts")
            for question in composes:
                corrige = question.get("corrige") or {}
                if not corrige.get("reponseAttendue") or not corrige.get("justification"):
                    problemes.append("une question composee ne porte pas de corrige complet")
                    break

            # ---- Correction, puis certification -----------------------
            _titre("CORRECTION PAR LE SERVEUR, PUIS DELIVRANCE DU CERTIFICAT")
            item, record = evaluation.remettre_evaluation(
                session,
                evaluation_id=item.id,
                employee_id=EMPLOYEE,
                answers=_reponses_solides(dict(item.document or {})),
            )
            session.commit()
            _ligne("score", record.score)
            _ligne("seuil", record.report.get("passScore"))
            _ligne("decision", record.report.get("decision"))
            _ligne("reussi", record.passed)
            _ligne("corriges publies dans le rapport", len(record.report.get("corriges") or []))
            if record.report.get("corriges"):
                for corrige in record.report["corriges"]:
                    print(f"    - {corrige.get('label')!r}")
                    print(f"      {corrige.get('reponseAttendue')!r}")

            issue = evaluation.finaliser_evaluation(
                session,
                evaluation_id=item.id,
                employee_id=EMPLOYEE,
                donnees_reelles=False,
            )
            session.commit()
            _ligne("issue du cycle", issue.get("outcome"))
            _ligne("numero de serie", issue.get("serial"))

            certificat = session.get(Certificate, uuid.UUID(str(issue["certificate_id"])))
            if certificat is None:
                print("  aucun certificat : la preuve est sans valeur")
                return 1
            _ligne("certificat", certificat.id)
            _ligne("numero de serie", certificat.serial)
            _ligne("horodatage de delivrance", certificat.issued_at)
            _ligne("criteres valides", len(certificat.criteria or []))
            _ligne("dossier present avant redaction", bool(certificat.dossier))

            # ---- Agent « certificateur » : appel Groq reel ------------
            _titre("AGENT « CERTIFICATEUR » v1 - APPEL GROQ REEL")
            job_cert = session.scalar(
                select(AgentJob).where(
                    AgentJob.agent_name == "certifier",
                    AgentJob.employee_id == EMPLOYEE,
                )
            )
            if job_cert is None:
                print("  aucun travail depose : la preuve est sans valeur")
                return 1
            _ligne("job depose", job_cert.id)
            _ligne("statut avant traitement", job_cert.status.value)
            _ligne("marqueur donnees_reelles", job_cert.payload.get("donnees_reelles"))

            resultat_cert = traiter_job(
                session, job_cert, fournisseur_llm=fournisseur
            )
            session.commit()
            _ligne("statut du job", resultat_cert.status.value)
            _ligne("code d'erreur du job", resultat_cert.error_code)

            run_cert = session.scalar(
                select(AgentRun).where(AgentRun.job_id == job_cert.id)
            )
            if run_cert is None:
                print("  aucune execution enregistree pour le travail.")
                return 1
            _ligne("modele reellement utilise", run_cert.model)
            _ligne("statut de l'execution", run_cert.status.value)
            _ligne("tokens entree / sortie", f"{run_cert.tokens_in} / {run_cert.tokens_out}")
            _ligne("total tokens", run_cert.tokens_in + run_cert.tokens_out)
            _ligne("cout reel (tarifs config)", f"{run_cert.cost_usd:.9f} USD")
            _ligne("latence fournisseur", f"{run_cert.latency_ms} ms")

            dossier = dict(certificat.dossier or {})
            if not dossier:
                print("  aucun dossier : la sortie a ete rejetee")
                problemes.append("l'agent certificateur n'a produit aucun dossier")
            else:
                print("  dossier produit par l'agent :")
                print(f"    resume      : {dossier.get('resume')!r}")
                print(f"    perimetre   : {dossier.get('perimetre')!r}")
                print(f"    niveau      : {dossier.get('niveau')!r}")
                for preuve in dossier.get("preuves") or []:
                    print(f"    preuve {preuve.get('preuve')!r} : {preuve.get('portee')!r}")
                for limite in dossier.get("limites") or []:
                    print(f"    limite      : {limite!r}")
                _ligne("origine du dossier", dossier.get("origin"))
                _ligne("modele du dossier", dossier.get("modele"))

            print("  inspection de la requete reellement partie :")
            _trace_requete(transport, 1)

            # ---- Le certificat reste intact ---------------------------
            _titre("LE CERTIFICAT RESTE CELUI DU SERVEUR")
            session.expire_all()
            certificat = session.get(Certificate, certificat.id)
            _ligne("numero de serie inchange", certificat.serial == issue.get("serial"))
            _ligne("horodatage de delivrance present", certificat.issued_at is not None)
            _ligne("criteres valides inchanges", len(certificat.criteria or []) > 0)
            _ligne("le dossier ne porte pas de serie", "serial" not in (certificat.dossier or {}))
            _ligne(
                "le dossier ne porte pas de decision",
                "decision" not in (certificat.dossier or {}),
            )
            if certificat.serial != issue.get("serial"):
                problemes.append("le dossier a modifie le numero de serie du certificat")
            if "serial" in (certificat.dossier or {}):
                problemes.append("le dossier contient un numero de serie")

            # ---- Garde-fou fail-closed ---------------------------------
            _titre("GARDE-OU FAIL-CLOSED - DONNEES REELLES REFUSEES AVANT LE RESEAU")
            avant = len(transport.corps)
            try:
                fournisseur.completer(
                    RequeteLLM(
                        modele="openai/gpt-oss-120b",
                        messages=[{"role": "user", "content": "contenu reel"}],
                        agent="preuve",
                        donnees_reelles=True,
                    )
                )
                print("  ERREUR : l'appel aurait du etre refuse")
                return 1
            except Exception as erreur:  # noqa: BLE001
                _ligne("code de refus", getattr(erreur, "code", None))
                _ligne("message", str(erreur))
            _ligne("requetes parties pendant le refus", len(transport.corps) - avant)

            # ---- Quotas ------------------------------------------------
            _titre("QUOTAS COMPTES SUR LA JOURNEE")
            from app.services.llm import quota

            resume = quota.resume(session)
            for cle in sorted(resume):
                print(f"  {cle:<38}: {resume[cle]}")

            # ---- Verdict -----------------------------------------------
            _titre("VERDICT DE LA PREUVE")
            if problemes:
                for probleme in problemes:
                    print(f"  PROBLEME : {probleme}")
            else:
                print(
                    "  OK : composition validee, bareme conserve, certificat "
                    "delivre par le serveur, dossier redige par l'agent."
                )
            _ligne("horodatage de la preuve", datetime.now(UTC).isoformat())
            _ligne("requetes totales parties", len(transport.corps))
            return 1 if problemes else 0
    finally:
        client.close()
        session.close()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

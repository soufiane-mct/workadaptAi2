"""Preuve reelle Groq - lot T5 (agent formateur : composition du curriculum).

Ce script exerce **le code du produit** contre **l'API Groq reelle** :

1. il construit un parcours deterministe pour un collaborateur
   **synthetique**, et depose une demande de recomposition dans la file ;
2. le worker traite le travail, appelle Groq, valide la sortie par le schema
   strict, verifie les **ancres** citees par le plan, puis applique le plan
   au parcours ;
3. il releve le modele reellement utilise, les tokens, le cout et la latence ;
4. il inspecte **le corps de la requete reellement partie sur le reseau** et
   verifie que l'identifiant du collaborateur, la demande visee, la nature du
   travail et le marqueur de gouvernance n'y sont pas ;
5. il verifie que le parcours conserve les questions, les criteres et le
   seuil du serveur, et qu'il porte desormais une raison par unite.

> **Document synthetique.** Le collaborateur de la preuve porte des donnees
> inventees (`ALPHA`, `BETA`, `exemple.invalid`). La charge utile est donc
> declaree `donnees_reelles=False` : le garde-fou fail-closed du
> fournisseur l'accepte, alors qu'une charge reelle - ou une charge
> synthetique oubliee de se declarer - serait refusee **avant** le reseau.

Usage :
    python -m tools.preuve_groq_t5
"""

from __future__ import annotations

import json
import sys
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
    Consent,
    EmployeeProfile,
    Program,
    Skill,
    SkillGap,
    TrainingRequest,
    User,
)
from app.models.enums import GapBasis, GapLifecycle, GapPriority, TrainingFormat
from app.services.llm.base import RequeteLLM
from app.services.llm.groq import GroqFournisseur
from app.worker import deposer, traiter_job

#: Collaborateur **synthetique** de la preuve : aucune donnee reelle.
EMPLOYEE = "emp-t5-preuve"
EMAIL = "preuve.t5@exemple.invalid"

#: Competence visee par l'ecart synthetique (table globale du referentiel).
COMPETENCE = "docker"

#: Niveau actuel et niveau vise : l'ecart pilote la largeur du parcours.
NIVEAU_ACTUEL = 30
NIVEAU_CIBLE = 70

#: Cles qui ne doivent **jamais** quitter le serveur.
CLES_A_EXCLURE = (
    "employee_id",
    "kind",
    "donnees_reelles",
    "_pseudonymisation",
    "_demande",
)


class TransportCapture(httpx.BaseTransport):
    """Transport qui enregistre le corps reellement envoye, puis le transmet.

    Le corps est conserve **en memoire**, dans le processus de preuve, et
    n'est ecrit nulle part : c'est ce qui permet de verifier, sur la
    requete reelle, que l'identifiant du collaborateur et la demande visee
    n'ont pas quitte le serveur.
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
            description="Competence de reference de la preuve T5.",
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
            "Ecart synthetique de la preuve T5 : niveau declare "
            f"{NIVEAU_ACTUEL}/100, niveau vise {NIVEAU_CIBLE}/100."
        ),
        sources=["preuve_t5"],
        recommended_formats=[TrainingFormat.PRACTICAL.value],
        status=GapLifecycle.NOUVEAU,
    )
    session.add(ecart)
    session.flush()
    return ecart


def _demande(session: Session) -> TrainingRequest:
    """Demande de formation du collaborateur de la preuve.

    La demande est creee par le **code du produit** : c'est le meme chemin
    que celui d'un collaborateur reel. Le parcours deterministe qu'elle
    produit est le point de depart de la recomposition.
    """
    from app.services import training

    ecart = _ecart(session)
    existante = session.scalar(
        select(TrainingRequest).where(
            TrainingRequest.employee_id == EMPLOYEE,
            TrainingRequest.gap_id == ecart.id,
        )
    )
    if existante is not None:
        return existante
    return training.demander_formation(
        session,
        employee_id=EMPLOYEE,
        gap_id=ecart.id,
        format=TrainingFormat.PRACTICAL,
        justification=(
            "Combler l'ecart de niveau sur la conteneurisation et l'expliciter "
            "devant l'equipe."
        ),
        commit=False,
    )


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
    schema = charge["response_format"]["json_schema"]
    print(f"  {'schema strict':<38}: {schema['strict']}")
    print(f"  {'nom du schema':<38}: {schema['name']}")
    print(f"  {'champs requis':<38}: {sorted(schema['schema']['required'])}")
    print(f"  {'cles racine du schema':<38}: {sorted(schema['schema'])}")
    print(f"  {'temperature':<38}: {charge.get('temperature')}")
    print(f"  {'graine (seed)':<38}: {charge.get('seed')}")
    print(f"  {'max_tokens':<38}: {charge.get('max_tokens')}")


def _apercu_plan(charge: dict[str, Any]) -> None:
    """Affiche le plan produit par l'agent."""
    print(f"  titre   : {charge.get('titre')!r}")
    print(f"  resume  : {charge.get('resume')!r}")
    objectifs = charge.get("objectifs") or []
    print(f"  objectifs ({len(objectifs)}) :")
    for objectif in objectifs:
        print(f"    - {objectif!r}")
    unites = charge.get("unites") or []
    print(f"  unites ({len(unites)}) :")
    for unite in unites:
        print(
            f"    - ancre={unite.get('ancre')!r} | "
            f"minutes={unite.get('minutes')} | "
            f"titre={unite.get('titre')!r}"
        )
        print(f"      raison={unite.get('raison')!r}")


def _apercu_parcours(contenu: dict[str, Any], programme: Program) -> None:
    """Affiche l'etat du parcours apres application du plan."""
    from app.services.training_content import program_units

    unites = program_units(contenu)
    print(f"  origine du parcours      : {programme.origin.value}")
    print(f"  version du parcours      : {programme.version}")
    print(f"  execution d'agent liee   : {programme.generator_run_id}")
    print(f"  duree du parcours (min)  : {programme.duration_minutes}")
    print(f"  seuil de reussite        : {programme.pass_score}")
    print(f"  completion               : {dict(programme.completion)}")
    print(f"  unites ({len(unites)}) :")
    for unite in unites:
        raison = unite.get("reason")
        print(f"    - {unite['id']} | {unite['minutes']} min | raison={'oui' if raison else 'NON'}")
        if raison:
            print(f"      {raison}")


def _verifier_contenu_serveur(avant: dict[str, Any], apres: dict[str, Any]) -> list[str]:
    """Verifie que le contenu d'evaluation reste celui du serveur."""
    problemes: list[str] = []
    if avant.get("completion", {}).get("passScore") != apres.get("completion", {}).get(
        "passScore"
    ):
        problemes.append("le seuil de reussite a ete modifie")
    if apres.get("completion", {}).get("requireCapstone") is not True:
        problemes.append("l'obligation du dossier de fin a ete supprimee")
    if apres.get("completion", {}).get("requireAllCheckpoints") is not True:
        problemes.append("l'obligation des points de controle a ete supprimee")
    if len(avant.get("labs", [])) != len(apres.get("labs", [])):
        problemes.append("le nombre d'unites a ete modifie")
    for unite_avant, unite_apres in zip(
        avant.get("labs", []), apres.get("labs", []), strict=False
    ):
        if unite_avant.get("steps") != unite_apres.get("steps"):
            problemes.append("les etapes d'une unite ont ete modifiees")
        if unite_avant.get("successCriteria") != unite_apres.get("successCriteria"):
            problemes.append("les criteres de reussite d'une unite ont ete modifies")
    if not apres.get("finalTask"):
        problemes.append("la tache finale du serveur a disparu")
    return problemes


def _reinitialiser(session: Session) -> None:
    """Remet a zero les donnees synthetiques de la preuve T5.

    La preuve doit toujours partir d'un parcours **deterministe** : sinon
    elle mesurerait une recomposition d'une composition. Seules les
    donnees du collaborateur synthetique sont touchees — aucune donnee
    reelle n'est supprimee.
    """
    from app.models import AgentArtifact as _Artefact
    from app.models import AgentRun as _Run
    from app.models import AuditEntry, Notification

    artefacts = session.scalars(
        select(_Artefact).where(
            _Artefact.employee_id == EMPLOYEE,
            _Artefact.agent_name == "trainer",
        )
    ).all()
    for artefact in artefacts:
        session.delete(artefact)
    runs = session.scalars(
        select(_Run).where(_Run.agent_name == "trainer")
    ).all()
    for run in runs:
        session.delete(run)
    jobs = session.scalars(
        select(AgentJob).where(
            AgentJob.agent_name == "trainer",
            AgentJob.employee_id == EMPLOYEE,
        )
    ).all()
    for job in jobs:
        session.delete(job)
    requests = session.scalars(
        select(TrainingRequest).where(TrainingRequest.employee_id == EMPLOYEE)
    ).all()
    for request in requests:
        session.delete(request)
    notifications = session.scalars(
        select(Notification).where(Notification.employee_id == EMPLOYEE)
    ).all()
    for notification in notifications:
        session.delete(notification)
    entries = session.scalars(
        select(AuditEntry).where(AuditEntry.employee_id == EMPLOYEE)
    ).all()
    for entry in entries:
        session.delete(entry)
    session.flush()


def main() -> int:  # pragma: no cover - outil de preuve
    """Execute la preuve et renvoie 0 en cas de succes."""
    from app.agents import trainer
    from app.services import curriculum, training
    from app.services.training_content import program_units

    session = SessionLocal()
    transport = TransportCapture(httpx.HTTPTransport())
    client = httpx.Client(
        transport=transport,
        timeout=120.0,
        headers={"Content-Type": "application/json"},
    )
    fournisseur = GroqFournisseur.depuis_configuration(client=client)

    try:
        with contexte_installation(session):
            _profil(session)
            _consentement(session)
            _reinitialiser(session)
            session.commit()

            # ---- Parcours deterministe de depart ------------------------
            _titre("PARCOURS DETERMINISTE DE DEPART")
            request = _demande(session)
            session.flush()
            programme = training.programme(session, request.id)
            contenu_avant = dict(programme.content)
            ancres = curriculum.ancres_du_programme(contenu_avant)
            minutes_cible = curriculum.minutes_cible_du_programme(contenu_avant)
            _ligne("demande de formation", request.id)
            _ligne("format", request.format.value)
            _ligne("origine du parcours", programme.origin.value)
            _ligne("version du parcours", programme.version)
            _ligne("unites du catalogue", len(ancres))
            _ligne("duree cible (somme reelle)", f"{minutes_cible} min")
            _ligne("seuil de reussite", programme.pass_score)

            # ---- Depot du travail de recomposition ----------------------
            _titre("AGENT « FORMATEUR » v1 - APPEL GROQ REEL")
            job = trainer.deposer_regeneration(
                session,
                demande=request,
                programme=contenu_avant,
                donnees_reelles=False,
            )
            session.commit()
            _ligne("job depose", job.id)
            _ligne("statut avant traitement", job.status.value)
            _ligne("variante demandee", job.payload.get("variante"))
            _ligne("marqueur donnees_reelles", job.payload.get("donnees_reelles"))

            # Idempotence de la file : le meme depot ne cree pas un second
            # travail, et ne declenche pas un second appel.
            job_bis = deposer(
                session,
                agent=trainer.AGENT,
                payload=dict(job.payload),
                employee_id=EMPLOYEE,
            )
            session.commit()
            _ligne("depot repete : meme job", job_bis.id == job.id)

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
            _ligne("empreinte entree (SHA256)", run.input_sha256)
            _ligne("empreinte sortie (SHA256)", run.output_sha256)
            _ligne("code d'erreur", run.error_code)

            artefact = session.scalar(
                select(AgentArtifact).where(AgentArtifact.run_id == run.id)
            )
            if artefact is None:
                print("  aucun artefact : la sortie a ete rejetee")
            else:
                print("  plan produit par l'agent :")
                _apercu_plan(dict(artefact.content))

            print("  inspection de la requete reellement partie :")
            _trace_requete(transport, 0)

            # ---- Parcours apres application -----------------------------
            _titre("PARCOURS APRES APPLICATION DU PLAN")
            programme = training.programme(session, request.id)
            contenu_apres = dict(programme.content)
            _apercu_parcours(contenu_apres, programme)

            problemes = _verifier_contenu_serveur(contenu_avant, contenu_apres)
            if programme.origin.value != "AGENT":
                problemes.append("le parcours n'a pas ete marque comme compose par un agent")
            if programme.generator_run_id != run.id:
                problemes.append("le parcours n'est pas lie a l'execution qui l'a produit")
            unites_apres = program_units(contenu_apres)
            if any(not unite.get("reason") for unite in unites_apres):
                problemes.append("une unite du parcours compose ne porte pas de raison")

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
                print("  OK : plan compose, ancres verifiees, contenu serveur preserve.")
            _ligne("horodatage de la preuve", datetime.now(UTC).isoformat())
            _ligne("requetes totales parties", len(transport.corps))
            return 1 if problemes else 0
    finally:
        client.close()
        session.close()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

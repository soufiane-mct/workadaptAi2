"""Preuve reelle Groq - lot T4 (agents cables : lecture de document, entretien).

Ce script exerce **le code du produit** contre **l'API Groq reelle** :

1. il depose un travail dans la file, hors requete HTTP ;
2. le worker le traite, appelle Groq, valide la sortie par le schema strict
   et verifie les citations dans le document source ;
3. il releve le modele reellement utilise, les tokens, le cout et la latence ;
4. il inspecte **le corps de la requete reellement partie sur le reseau** et
   verifie que le matricule du collaborateur, la table de pseudonymisation,
   la nature du travail et le marqueur de gouvernance n'y sont pas.

> **Document synthetique.** Le collaborateur de la preuve porte des donnees
> inventees (`ALPHA`, `BETA`, `exemple.invalid`). La charge utile est donc
> declaree `donnees_reelles=False` : le garde-fou fail-closed du
> fournisseur l'accepte, alors qu'une charge reelle - ou une charge
> synthetique oubliee de se declarer - serait refusee **avant** le reseau.

Usage :
    python -m tools.preuve_groq_t4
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
from app.models import AgentArtifact, AgentJob, AgentRun, Consent, EmployeeProfile, User
from app.services.llm.base import RequeteLLM
from app.services.llm.groq import GroqFournisseur
from app.worker import deposer, traiter_job

#: Collaborateur **synthetique** de la preuve : aucune donnee reelle.
EMPLOYEE = "emp-t4-preuve"
EMAIL = "preuve.t4@exemple.invalid"

#: Document **synthetique**. Il contient volontairement :
#:
#: - des lignes qui portent un terme du referentiel (elles sont retenues) ;
#: - une ligne qui n'en porte aucun (elle est ecartee par la minimisation) ;
#: - les valeurs personnelles du collaborateur (`ALPHA BETA`, `GAMMA`), qui
#:   doivent etre pseudonymisees avant tout envoi.
DOCUMENT = """Ligne 1 : Docker, Kubernetes et PostgreSQL.
Ligne 2 : Mise en place des pipelines CI/CD chez GAMMA.
Ligne 3 : Migration du pipeline de deploiement vers GitLab CI.
Ligne 4 : Centres d'interet : lecture et cuisine.
Ligne 5 : Developpeur backend ALPHA BETA de 2021 a 2024 chez GAMMA, en charge des images Docker.
"""

#: Reponse synthetique d'entretien, sans mot-cle du theme : elle declenche
#: une relance.
REPONSE = "Je fais beaucoup de choses, ca depend des jours et des activites de l'equipe."

#: Theme du questionnaire utilise par l'agent d'entretien.
THEME = "daily"

#: Cles qui ne doivent **jamais** quitter le serveur.
CLES_A_EXCLURE = ("employee_id", "kind", "donnees_reelles", "_pseudonymisation")


class TransportCapture(httpx.BaseTransport):
    """Transport qui enregistre le corps reellement envoye, puis le transmet.

    Le corps est conserve **en memoire**, dans le processus de preuve, et
    n'est ecrit nulle part : c'est ce qui permet de verifier, sur la
    requete reelle, que le matricule et la table de pseudonymisation n'ont
    pas quitte le serveur.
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
    print("  pseudonymisation des valeurs declarees :")
    for reel, jeton in (("GAMMA", "[ENTREPRISE_1]"), ("ALPHA BETA", "[PERSONNE_1]")):
        print(f"    {reel + ' present':<36}: {reel in utilisateur}")
        print(f"    {jeton + ' present':<36}: {jeton in utilisateur}")
    schema = charge["response_format"]["json_schema"]
    print(f"  {'schema strict':<38}: {schema['strict']}")
    print(f"  {'nom du schema':<38}: {schema['name']}")
    print(f"  {'champs requis':<38}: {sorted(schema['schema']['required'])}")
    print(f"  {'cles racine du schema':<38}: {sorted(schema['schema'])}")


def _apercu(charge: dict[str, Any]) -> None:
    """Affiche le contenu produit, avec ses citations et ses lignes."""
    for liste in ("experiences", "certifications", "projects", "tools"):
        elements = charge.get(liste) or []
        print(f"  {liste} : {len(elements)} element(s)")
        for element in elements:
            print(
                f"    - intitule={element.get('intitule')!r} | "
                f"organisation={element.get('organisation')!r} | "
                f"ligne={element.get('ligne')} | "
                f"citation={element.get('citation')!r} | "
                f"code={element.get('competence_code')!r} | "
                f"statut={element.get('statut_catalogue')!r}"
            )


def _run_de(session: Session, job: AgentJob) -> AgentRun | None:
    """Trace d'execution d'un travail."""
    return session.scalar(select(AgentRun).where(AgentRun.job_id == job.id))


def _executer(
    session: Session,
    job: AgentJob,
    *,
    fournisseur: GroqFournisseur,
) -> tuple[AgentRun, bool]:
    """Traite le travail, ou reutilise sa trace si elle existe deja.

    La file est **idempotente** : un travail deja traite ne doit pas
    declencher un second appel au fournisseur. La preuve le montre
    explicitement : rejouer le script ne consomme pas de quota.
    """
    run = _run_de(session, job)
    if job.status.value == "SUCCEEDED" and run is not None:
        print("  travail deja traite : trace reutilisee, aucun nouvel appel")
        return run, False
    resultat = traiter_job(session, job, fournisseur_llm=fournisseur)
    session.commit()
    _ligne("statut du job", resultat.status.value)
    _ligne("code d'erreur du job", resultat.error_code)
    run = _run_de(session, job)
    if run is None:
        raise RuntimeError("Aucune execution enregistree pour le travail.")
    return run, True


def _afficher_run(run: AgentRun) -> None:
    """Affiche la trace d'une execution reelle."""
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


def main() -> int:  # pragma: no cover - outil de preuve
    """Execute la preuve et renvoie 0 en cas de succes."""
    from app.agents import cv_reader, interviewer

    session = SessionLocal()
    transport = TransportCapture(httpx.HTTPTransport())
    client = httpx.Client(
        transport=transport,
        timeout=60.0,
        headers={"Content-Type": "application/json"},
    )
    fournisseur = GroqFournisseur.depuis_configuration(client=client)

    try:
        with contexte_installation(session):
            _profil(session)
            _consentement(session)
            session.commit()

            # ---- Agent « lecture de document » v3 ----------------------
            _titre("AGENT « LECTURE DE DOCUMENT » v3 - APPEL GROQ REEL")
            profil = session.scalar(
                select(EmployeeProfile).where(EmployeeProfile.employee_id == EMPLOYEE)
            )
            assert profil is not None
            charge = cv_reader.preparer_charge(
                session, profil, DOCUMENT, donnees_reelles=False
            )
            _ligne("lignes du document d'origine", charge["document"]["nombre_lignes"])
            _ligne("lignes retenues (minimisation)", len(charge["document"]["lignes"]))
            _ligne("marqueur donnees_reelles", charge["donnees_reelles"])

            job = deposer(
                session,
                agent=cv_reader.AGENT,
                payload=charge,
                employee_id=EMPLOYEE,
            )
            session.commit()
            _ligne("job depose", job.id)
            _ligne("statut avant traitement", job.status.value)

            # Idempotence : le meme depot ne cree pas un second travail.
            job_bis = deposer(
                session,
                agent=cv_reader.AGENT,
                payload=charge,
                employee_id=EMPLOYEE,
            )
            session.commit()
            _ligne("depot repete : meme job", job_bis.id == job.id)

            run, appel = _executer(session, job, fournisseur=fournisseur)
            _afficher_run(run)
            artefact = session.scalar(
                select(AgentArtifact).where(AgentArtifact.run_id == run.id)
            )
            if artefact is None:
                print("  aucun artefact : la sortie a ete rejetee")
            else:
                print("  contenu produit (pseudonymise, cotes serveur) :")
                _apercu(dict(artefact.content))

            if appel:
                print("  inspection de la requete reellement partie :")
                _trace_requete(transport, 0)
            else:
                print("  aucune nouvelle requete : trace historique")

            # La restitution est une operation **serveur** : les valeurs
            # reelles sont remises, et le rattachement catalogue des outils
            # est recalcule. Le modele n'a jamais fourni ces codes.
            print("  restitution cote serveur (codage catalogue recalcule) :")
            extraction = cv_reader.extraction(session, EMPLOYEE)
            if extraction is None:
                print("    aucune extraction")
            else:
                _apercu(extraction)

            # ---- Agent « entretien » v1 ---------------------------------
            _titre("AGENT « ENTRETIEN » v1 - APPEL GROQ REEL")
            charge_relance = interviewer.preparer_charge(
                EMPLOYEE,
                THEME,
                REPONSE,
                0,
                donnees_reelles=False,
            )
            job_relance = deposer(
                session,
                agent=interviewer.AGENT,
                payload=charge_relance,
                employee_id=EMPLOYEE,
            )
            session.commit()
            _ligne("job depose", job_relance.id)
            _ligne("statut avant traitement", job_relance.status.value)

            run_relance, appel = _executer(
                session, job_relance, fournisseur=fournisseur
            )
            _afficher_run(run_relance)

            artefact_relance = session.scalar(
                select(AgentArtifact).where(AgentArtifact.run_id == run_relance.id)
            )
            if artefact_relance is None:
                print("  aucun artefact : la sortie a ete rejetee")
            else:
                contenu = dict(artefact_relance.content)
                print(f"  question produite   : {contenu.get('question')!r}")
                print(f"  theme               : {contenu.get('theme')!r}")
                print(f"  elements attendus   : {contenu.get('elements_attendus')!r}")

            if appel:
                print("  inspection de la requete reellement partie :")
                _trace_requete(transport, 1)
            else:
                print("  aucune nouvelle requete : trace historique")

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

            print()
            _ligne("horodatage de la preuve", datetime.now(UTC).isoformat())
            _ligne("requetes totales parties", len(transport.corps))
            return 0
    finally:
        client.close()
        session.close()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

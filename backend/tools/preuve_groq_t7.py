"""Preuve reelle Groq - lot T7 (agent « analyste » et inference d'ecart).

Ce script exerce **le code du produit** contre **l'API Groq reelle** :

1. il fabrique une **organisation synthetique** dediee, avec un fil
   permanent de donnees inventees (une declaration, des activites
   observees) ;
2. il depose l'analyse quotidienne, qui regroupe les ecarts de
   l'organisation en **lots** ;
3. le worker traite le lot, appelle Groq, valide la sortie par le schema
   strict, verifie les **faits cites** et la **cible citee**, puis
   l'applique a l'ecart ;
4. il releve le modele reellement utilise, les tokens, le cout et la latence ;
5. il inspecte **le corps de la requete reellement partie sur le reseau** et
   verifie que le matricule, la table de correspondance des ecarts et le
   marqueur de gouvernance n'y sont pas ;
6. il verifie que **rien d'autre** que le texte de l'inference n'a ete
   modifie : ni niveau, ni cible, ni deficit, ni priorite, ni statut ;
7. il verifie le **cache par contenu** : un second depot ne produit aucun
   appel ;
8. il verifie la propriete de **lot** : trente collaborateurs tiennent en
   deux lots, donc deux appels au plus ;
9. il verifie le garde-fou fail-closed : une charge de donnees reelles est
   refusee **avant** le reseau.

> **Perimetre synthetique.** La preuve s'execute dans une organisation
> **dediee**, declaree synthetique dans la configuration
> (`LLM_SYNTHETIC_ORGANIZATION_SLUGS`). Cette declaration est la seule
> porte d'entrée du chemin « charge utile synthetique » : aucune donnee
> d'une autre organisation — et notamment aucune donnee de demonstration —
> ne peut y entrer. Le collaborateur de la preuve porte des donnees
> inventees (`ALPHA`, `BETA`, `exemple.invalid`).

> **Preuve de lot.** La propriete « trente collaborateurs, deux appels »
> porte sur **notre** code : elle est verifiee avec un fournisseur
> double, qui compte les appels sans consommer de quota. L'appel Groq
> reel, lui, est exerce sur le lot de la preuve.

Usage :
    python -m tools.preuve_groq_t7
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.tenant import contexte_organization
from app.models import (
    AgentArtifact,
    AgentJob,
    AgentRun,
    CollectionEvent,
    Consent,
    EmployeeProfile,
    Organization,
    Skill,
    SkillGap,
    User,
)
from app.models.enums import (
    CollectionEventType,
    CollectionSource,
    GapBasis,
    GapLifecycle,
    GapPriority,
    InferenceOrigin,
    TrainingFormat,
)
from app.services.llm.base import RequeteLLM
from app.services.llm.groq import GroqFournisseur
from app.worker import traiter_job

#: Slug de l'organisation **synthetique** de la preuve.
ORGANISATION = "preuve-t7"

#: Slug de l'organisation **synthetique** de la mesure de lot : elle est
#: dediee, pour que la mesure ne compte que les trente collaborateurs de
#: la mesure.
ORGANISATION_LOT = "preuve-t7-lot"

#: Collaborateur **synthetique** de la preuve : aucune donnee reelle.
EMPLOYEE = "emp-t7-preuve"

#: Collaborateur **synthetique** du cas de divergence : il declare une
#: competence sans que le poste montre quoi que ce soit.
EMPLOYEE_DIVERGENCE = "emp-t7-divergence"

#: Competence du cas de divergence.
COMPETENCE_DIVERGENCE = "kubernetes"

EMAIL = "preuve.t7@exemple.invalid"

#: Competences visees : deux competences distinctes, pour que les
#: inferences du lot ne puissent pas se confondre.
COMPETENCES = ("docker", "angular")

#: Niveau actuel et niveau vise.
NIVEAU_ACTUEL = 30
NIVEAU_CIBLE = 70

#: Cles qui ne doivent **jamais** quitter le serveur.
CLES_A_EXCLURE = (
    "employee_id",
    "kind",
    "donnees_reelles",
    "_cibles",
    "_lot",
    "_pseudonymisation",
    "_demande",
)


def _ligne(titre: str, valeur: Any) -> None:
    """Affiche une ligne de preuve."""
    print(f"{titre:<38}: {valeur}")


def _titre(texte: str) -> None:
    """Affiche un bandeau de section."""
    print()
    print("=" * 76)
    print(texte)
    print("=" * 76)


class TransportCapture(httpx.BaseTransport):
    """Transport qui enregistre le corps reellement envoye, puis le transmet.

    Le corps est conserve **en memoire**, dans le processus de preuve, et
    n'est ecrit nulle part : c'est ce qui permet de verifier, sur la
    requete reelle, que le matricule du collaborateur n'a pas quitte le
    serveur.
    """

    def __init__(self, interne: httpx.BaseTransport) -> None:
        self.interne = interne
        self.corps: list[bytes] = []
        #: Réponses refusées : (statut, corps).
        self.refus: list[tuple[int, bytes]] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.corps.append(request.content)
        reponse = self.interne.handle_request(request)
        if reponse.status_code != 200:
            self.refus.append((reponse.status_code, reponse.content))
        return reponse


def _afficher_refus(transport: TransportCapture) -> None:
    """Relit les réponses refusées par le fournisseur.

    Une preuve qui échoue doit dire **pourquoi** : un refus du fournisseur
    est une information, pas un silence.
    """
    if not transport.refus:
        return
    for statut, corps in transport.refus:
        print(f"  reponse refusee par le fournisseur - statut {statut} :")
        try:
            print(f"    {json.loads(corps).get('error', {}).get('message', corps)!r}")
        except Exception:  # pragma: no cover - corps illisible
            print(f"    {corps!r}")


def _organisation(session: Session, slug: str, nom: str) -> Organization:
    """Organisation synthetique de la preuve, creee au besoin.

    Elle est **dediee** : la preuve n'y melange jamais la donnee de
    l'organisation de l'installation, qui porte les comptes de
    demonstration.
    """
    organisation = session.scalar(
        select(Organization).where(Organization.slug == slug)
    )
    if organisation is None:
        organisation = Organization(slug=slug, name=nom)
        session.add(organisation)
        session.flush()
    return organisation


def _profil(session: Session, employee_id: str = EMPLOYEE) -> EmployeeProfile:
    """Profil synthetique du collaborateur de la preuve, cree au besoin."""
    compte = session.scalar(select(User).where(User.email == EMAIL))
    if compte is None:
        compte = User(
            email=EMAIL,
            password_hash="preuve-synthetique",
            role="EMPLOYEE",
            role_source="ADMIN",
            employee_id=employee_id,
            full_name="ALPHA BETA",
            department="GAMMA",
        )
        session.add(compte)
        session.flush()
    profil = session.scalar(
        select(EmployeeProfile).where(EmployeeProfile.employee_id == employee_id)
    )
    if profil is None:
        profil = EmployeeProfile(
            user_id=compte.id,
            employee_id=employee_id,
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


def _consentement(session: Session, employee_id: str = EMPLOYEE) -> Consent:
    """Consentement de la preuve : les deux accords sont accordes.

    Le collaborateur de la preuve est **synthetique** : il ne porte aucune
    donnee reelle. L'accord sert a exercer le chemin complet du worker, qui
    refuse tout appel sans consentement.
    """
    ligne = session.scalar(select(Consent).where(Consent.employee_id == employee_id))
    if ligne is None:
        ligne = Consent(
            employee_id=employee_id,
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


def _competence(session: Session, code: str) -> Skill:
    """Competence du referentiel, prise dans le catalogue existant."""
    competence = session.scalar(select(Skill).where(Skill.code == code))
    if competence is None:
        competence = Skill(
            code=code,
            label=code.capitalize(),
            category="Infrastructure",
            description="Competence de reference de la preuve T7.",
        )
        session.add(competence)
        session.flush()
    return competence


def _ecart(
    session: Session,
    employee_id: str,
    code: str,
    *,
    niveau: int = NIVEAU_ACTUEL,
    cible: int = NIVEAU_CIBLE,
) -> SkillGap:
    """Ecart synthetique du collaborateur de la preuve, cree au besoin."""
    existant = session.scalar(
        select(SkillGap).where(
            SkillGap.employee_id == employee_id,
            SkillGap.skill_id == _competence(session, code).id,
        )
    )
    if existant is not None:
        return existant
    ecart = SkillGap(
        employee_id=employee_id,
        skill_id=_competence(session, code).id,
        current_level=niveau,
        target_level=cible,
        basis=GapBasis.VERIFIED,
        priority=GapPriority.MEDIUM,
        confidence=0.9,
        inference=(
            "Ecart synthetique de la preuve T7 : niveau declare "
            f"{niveau}/100, niveau vise {cible}/100."
        ),
        sources=["preuve_t7"],
        recommended_formats=[TrainingFormat.PRACTICAL.value],
        status=GapLifecycle.NOUVEAU,
    )
    session.add(ecart)
    session.flush()
    return ecart


def _fait(
    session: Session,
    employee_id: str,
    code: str,
    *,
    source: CollectionSource,
    titre: str,
    detail: str,
    confiance: float = 0.6,
) -> CollectionEvent:
    """Ecrit un fait dans le **fil permanent** du collaborateur.

    Le fil permanent est ce que l'agent « analyste » lit : il porte les
    declarations (CV, entretien) et les activites observees (collecteur),
    avec leur source et leur date. C'est lui qui permet au serveur de
    mesurer une divergence.
    """
    from app.services import collection

    evenement = collection.enregistrer_source_documentaire(
        session,
        employee_id,
        code=source,
        label="Entretien" if source == CollectionSource.INTERVIEW else "Collecteur local",
        description="Source synthetique de la preuve T7.",
        event_type=(
            CollectionEventType.APP_USAGE
            if source == CollectionSource.COLLECTOR
            else CollectionEventType.PROFILE_UPDATE
        ),
        titre=titre,
        detail=detail,
        preuve="Preuve synthetique T7",
        skill_codes=[code],
        confiance=confiance,
        payload={},
    )
    session.flush()
    return evenement


def _reinitialiser(session: Session) -> None:
    """Remet a zero les donnees synthetiques de la preuve T7.

    Seules les donnees de l'organisation synthetique sont touchees - aucune
    donnee reelle n'est supprimee.

    Les **executions** ne sont pas supprimees : elles sont la trace des
    appels reellement faits, et le compteur de quota doit les voir. Le
    travail qui les porte disparait, et son lien se rompt proprement.
    """
    from app.models import AuditEntry, Notification

    employes = [
        row
        for row in session.scalars(select(SkillGap.employee_id).distinct()).all()
    ]
    for artefact in session.scalars(
        select(AgentArtifact).where(AgentArtifact.agent_name == "analyst")
    ).all():
        session.delete(artefact)
    for travail in session.scalars(
        select(AgentJob).where(AgentJob.agent_name == "analyst")
    ).all():
        session.delete(travail)
    for employe in employes:
        for notification in session.scalars(
            select(Notification).where(Notification.employee_id == employe)
        ).all():
            session.delete(notification)
        for entry in session.scalars(
            select(AuditEntry).where(AuditEntry.employee_id == employe)
        ).all():
            session.delete(entry)
        for evenement in session.scalars(
            select(CollectionEvent).where(CollectionEvent.employee_id == employe)
        ).all():
            session.delete(evenement)
        for ecart in session.scalars(
            select(SkillGap).where(SkillGap.employee_id == employe)
        ).all():
            session.delete(ecart)
    session.flush()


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
    print(f"  {'nombre d ecarts dans la charge':<38}: "
          f"{len(charge_utilisateur.get('ecarts') or [])}")
    for ecart in charge_utilisateur.get("ecarts") or []:
        print(f"    ecart {ecart.get('id')[:12]} : competence={ecart.get('competence')!r} "
              f"cible={ecart.get('cible')} faits={len(ecart.get('faits') or [])} "
              f"divergence={ecart.get('divergence')!r}")
    schema = charge["response_format"]["json_schema"]
    print(f"  {'schema strict':<38}: {schema['strict']}")
    print(f"  {'nom du schema':<38}: {schema['name']}")
    print(f"  {'champs requis':<38}: {sorted(schema['schema']['required'])}")
    print(f"  {'temperature':<38}: {charge.get('temperature')}")
    print(f"  {'graine (seed)':<38}: {charge.get('seed')}")
    print(f"  {'max_tokens':<38}: {charge.get('max_tokens')}")


class FournisseurDouble:
    """Fournisseur double : produit une inference conforme par ecart.

    Il sert a mesurer le **nombre d'appels** du lot sans consommer de
    quota. La production derive de la charge recue : elle n'invente ni
    ecart, ni fait, ni cible.
    """

    def __init__(self) -> None:
        self.appels: list[Any] = []
        self.modele = "openai/gpt-oss-20b"

    def completer(self, requete) -> Any:
        from app.services.llm.base import ReponseLLM

        self.appels.append(requete)
        charge = json.loads(requete.messages[1]["content"])
        inferences = []
        for ecart in charge["ecarts"]:
            inferences.append(
                {
                    "ecart": ecart["id"],
                    "texte": (
                        f"Inference double pour {ecart['competence']} "
                        f"({ecart['id'][:8]}) : {len(ecart['faits'])} fait(s) "
                        f"releve(s), cible {ecart['cible']} sur 100."
                    ),
                    "cible": ecart["cible"],
                    "faits": [
                        {
                            "fait": ecart["faits"][0]["id"],
                            "portee": "Ce fait etablit l'exposition, jamais la maitrise.",
                        }
                    ],
                    "divergence": None,
                }
            )
        return ReponseLLM(
            contenu=json.dumps({"inferences": inferences}, ensure_ascii=False),
            modele=self.modele,
            tokens_entree=500,
            tokens_sortie=300,
            latence_ms=300,
            cout_usd=0.0002,
        )


def main() -> int:  # pragma: no cover - outil de preuve
    """Execute la preuve et renvoie 0 en cas de succes."""
    from app.agents import analyst
    from app.services import inference as service_inference

    #: La sortie du modele contient des caracteres typographiques francais
    #: (tiret insecable, apostrophe typographique) : la console Windows ne
    #: les encode pas en cp1252. On force l'UTF-8, sinon l'affichage - et
    #: donc la preuve - echoue sur une ligne de texte.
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
        # ---- Organisations synthetiques dediees --------------------
        organisation = _organisation(session, ORGANISATION, "Preuve T7")
        organisation_lot = _organisation(session, ORGANISATION_LOT, "Preuve T7 - lot")
        session.commit()
        slugs = list(settings.llm_synthetic_organization_list)
        for slug in (ORGANISATION, ORGANISATION_LOT):
            if slug not in slugs:
                slugs.append(slug)
        settings.llm_synthetic_organization_slugs = ",".join(slugs)

        # L'organisation de la mesure de lot est remise à zéro **dans son
        # propre périmètre** : la mesure ne compte que ses trente
        # collaborateurs, jamais ceux de l'analyse principale.
        with contexte_organization(organisation_lot.id):
            _reinitialiser(session)
            session.commit()

        with contexte_organization(organisation.id):
            _titre("PERIMETRE DE LA PREUVE")
            _ligne("organisation synthetique", organisation.slug)
            _ligne("identifiant", organisation.id)
            _ligne("collaborateur synthetique", EMPLOYEE)
            _ligne("donnees reelles autorisees", settings.llm_allow_real_data)

            _profil(session)
            _consentement(session)
            _reinitialiser(session)
            session.commit()

            # ---- Fil permanent synthetique ---------------------------
            _titre("FIL PERMANENT SYNTHETIQUE")
            ecarts_prevus: dict[str, SkillGap] = {}
            for code in COMPETENCES:
                ecart = _ecart(session, EMPLOYEE, code)
                ecarts_prevus[code] = ecart
                _fait(
                    session,
                    EMPLOYEE,
                    code,
                    source=CollectionSource.INTERVIEW,
                    titre=f"Entretien - {code} mentionne par le collaborateur",
                    detail="Reponse du diagnostic conversationnel (preuve synthetique).",
                    confiance=0.5,
                )
                _fait(
                    session,
                    EMPLOYEE,
                    code,
                    source=CollectionSource.COLLECTOR,
                    titre=f"Activite observee - {code} utilise sur le poste",
                    detail="Session de travail relevee par le collecteur (preuve synthetique).",
                    confiance=0.6,
                )
            session.commit()

            # ---- Cas de divergence : declaration sans observation ---
            ecart_divergence = _ecart(session, EMPLOYEE_DIVERGENCE, COMPETENCE_DIVERGENCE)
            _consentement(session, EMPLOYEE_DIVERGENCE)
            _fait(
                session,
                EMPLOYEE_DIVERGENCE,
                COMPETENCE_DIVERGENCE,
                source=CollectionSource.INTERVIEW,
                titre=f"Entretien - {COMPETENCE_DIVERGENCE} mentionne par le collaborateur",
                detail="Reponse du diagnostic conversationnel (preuve synthetique).",
                confiance=0.5,
            )
            session.commit()
            for code, ecart in ecarts_prevus.items():
                _ligne(f"ecart {code}", ecart.id)
                _ligne("  niveau / cible", f"{ecart.current_level} / {ecart.target_level}")
                _ligne("  origine avant analyse", ecart.inference_origin.value)
            _ligne(f"ecart {COMPETENCE_DIVERGENCE} (divergence)", ecart_divergence.id)
            _ligne("  origine avant analyse", ecart_divergence.inference_origin.value)

            # ---- Depot de l'analyse quotidienne -----------------------
            _titre("DEPOT DE L'ANALYSE QUOTIDIENNE")
            resultat = analyst.deposer_analyse_quotidienne(
                session,
                donnees_reelles=False,
            )
            session.commit()
            _ligne("ecarts examines", resultat.ecarts_examines)
            _ligne("ecarts a analyser", resultat.ecarts_a_analyser)
            _ligne("lots deposes", resultat.lots)
            _ligne("message", resultat.message)

            job = session.scalar(
                select(AgentJob)
                .where(AgentJob.agent_name == "analyst")
                .order_by(AgentJob.created_at.desc())
            )
            if job is None:
                print("  aucun travail depose : la preuve est sans valeur")
                return 1
            _ligne("job depose", job.id)
            _ligne("statut avant traitement", job.status.value)
            _ligne("marqueur donnees_reelles", job.payload.get("donnees_reelles"))
            _ligne("ecarts dans le lot", len(job.payload.get("ecarts") or []))

            # ---- Agent « analyste » : appel Groq reel ------------------
            _titre("AGENT « ANALYSTE » v1 - APPEL GROQ REEL")
            avant = {
                code: (
                    ecart.current_level,
                    ecart.target_level,
                    ecart.gap,
                    ecart.priority,
                    ecart.confidence,
                    ecart.status,
                )
                for code, ecart in ecarts_prevus.items()
            }

            resultat_job = traiter_job(session, job, fournisseur_llm=fournisseur)
            session.commit()
            _ligne("statut du job", resultat_job.status.value)
            _ligne("code d'erreur du job", resultat_job.error_code)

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
            _afficher_refus(transport)

            artefact = session.scalar(
                select(AgentArtifact).where(AgentArtifact.run_id == run.id)
            )
            if artefact is None:
                print("  aucun artefact : la sortie a ete rejetee")
                problemes.append("l'agent analyste n'a produit aucun artefact")
            else:
                contenu = dict(artefact.content)
                productions = contenu.get("inferences") or []
                print(f"  inferences produites ({len(productions)}) :")
                for production in productions:
                    print(f"    - ecart={str(production.get('ecart'))[:12]!r}")
                    print(f"      texte={production.get('texte')!r}")
                    print(f"      cible={production.get('cible')}")
                    for cite in production.get("faits") or []:
                        print(f"      fait={cite.get('fait')!r} : {cite.get('portee')!r}")
                    print(f"      divergence={production.get('divergence')!r}")

            print("  inspection de la requete reellement partie :")
            _trace_requete(transport, 0)

            # ---- L'ecart apres application ----------------------------
            _titre("L'ECART APRES APPLICATION - RIEN D'AUTRE N'A CHANGE")
            session.expire_all()
            for code, ecart_id in [(code, ecart.id) for code, ecart in ecarts_prevus.items()]:
                ecart = session.get(SkillGap, ecart_id)
                _ligne(f"ecart {code} - origine", ecart.inference_origin.value)
                _ligne("  modele reellement utilise", ecart.inference_model)
                _ligne("  date de production", ecart.inference_at)
                _ligne("  execution liee", ecart.inference_run_id)
                _ligne("  empreinte du contenu", ecart.inference_hash)
                _ligne("  faits cites", len(ecart.inference_sources or []))
                _ligne("  divergence", (ecart.inference_divergence or {}).get("nature"))
                _ligne("  texte affiche", ecart.inference)
                if ecart.inference_origin != InferenceOrigin.AGENT:
                    problemes.append(
                        f"l'ecart {code} n'a pas ete marque comme produit par un agent"
                    )
                if ecart.inference_model != run.model:
                    problemes.append(
                        f"l'ecart {code} ne porte pas le modele reellement utilise"
                    )
                if not ecart.inference_hash:
                    problemes.append(f"l'ecart {code} ne porte pas l'empreinte de son contenu")
                if not ecart.inference_sources:
                    problemes.append(f"l'ecart {code} ne cite aucun fait")
                apres = (
                    ecart.current_level,
                    ecart.target_level,
                    ecart.gap,
                    ecart.priority,
                    ecart.confidence,
                    ecart.status,
                )
                _ligne("  niveau/cible/deficit/priorite/statut inchanges", apres == avant[code])
                if apres != avant[code]:
                    problemes.append(
                        f"l'agent a modifie le niveau, la cible, la priorite ou le statut "
                        f"de l'ecart {code}"
                    )

            # ---- La divergence est celle du serveur --------------------
            _titre("LA DIVERGENCE EST DETECTEE PAR LE SERVEUR")
            ecart = session.get(SkillGap, ecart_divergence.id)
            _, faits, divergence, _ = service_inference.cible_ecart(session, ecart)
            _ligne(f"ecart {COMPETENCE_DIVERGENCE} - faits dans la fenetre", len(faits))
            _ligne("  divergence detectee par le serveur", divergence)
            _ligne("  divergence stockee", (ecart.inference_divergence or {}).get("nature"))
            _ligne("  texte de la divergence", (ecart.inference_divergence or {}).get("texte"))
            if divergence != service_inference.DIVERGENCE_DECLARATION_SANS_OBSERVATION:
                problemes.append(
                    "la divergence attendue (declaration sans observation) n'a pas "
                    "ete detectee par le serveur"
                )
            if divergence != (ecart.inference_divergence or {}).get("nature"):
                problemes.append(
                    "la divergence stockee n'est pas celle du serveur"
                )
            for code in COMPETENCES:
                ecart = session.get(SkillGap, ecarts_prevus[code].id)
                _, _, divergence, _ = service_inference.cible_ecart(session, ecart)
                _ligne(f"ecart {code} - divergence (declaration ET observation)", divergence)
                if divergence is not None:
                    problemes.append(
                        f"une divergence a ete detectee sur {code} alors que le "
                        f"collaborateur declare et que le poste montre"
                    )

            # ---- Cache par contenu -------------------------------------
            _titre("CACHE PAR CONTENU - AUCUN APPEL INUTILE")
            second = analyst.deposer_analyse_quotidienne(
                session,
                donnees_reelles=False,
            )
            session.commit()
            _ligne("ecarts en cache", second.ecarts_en_cache)
            _ligne("ecarts a analyser", second.ecarts_a_analyser)
            _ligne("lots deposes", second.lots)
            _ligne("message", second.message)
            if second.lots != 0 or second.ecarts_a_analyser != 0:
                problemes.append("le cache par contenu n'a pas evite le second depot")

            # ---- Propriete de lot --------------------------------------
            # La mesure se fait dans son **propre** périmètre : trente
            # collaborateurs, rien d'autre. C'est ce qui rend le résultat
            # lisible : « deux lots » veut dire deux lots, pas « deux lots
            # après les trois écarts de l'analyse principale ».
            _titre("PROPRIETE DE LOT - TRENTE COLLABORATEURS, DEUX APPELS")
            with contexte_organization(organisation_lot.id):
                for index in range(1, 31):
                    employe = f"emp-t7-lot-{index:03d}"
                    _ecart(session, employe, "docker")
                    _consentement(session, employe)
                    _fait(
                        session,
                        employe,
                        "docker",
                        source=CollectionSource.COLLECTOR,
                        titre=f"Activite observee - atelier {index}",
                        detail=f"Session de travail relevee par le collecteur (atelier {index}).",
                        confiance=0.6,
                    )
                session.commit()

                avant_appels = len(transport.corps)
                resultat_lot = analyst.deposer_analyse_quotidienne(
                    session,
                    donnees_reelles=False,
                )
                session.commit()
                _ligne("ecarts examines", resultat_lot.ecarts_examines)
                _ligne("ecarts a analyser", resultat_lot.ecarts_a_analyser)
                _ligne("lots deposes", resultat_lot.lots)
                _ligne("taille maximale d'un lot", analyst.TAILLE_LOT)
                if resultat_lot.lots != 2:
                    problemes.append(
                        f"trente collaborateurs n'ont pas ete regroupes en deux lots "
                        f"({resultat_lot.lots} lot(s))"
                    )

                double = FournisseurDouble()
                from app.worker import executer

                executer(session, fournisseur_llm=double, max_jobs=5)
                session.commit()
                _ligne("appels du fournisseur double", len(double.appels))
                _ligne(
                    "requetes parties vers Groq pendant le lot",
                    len(transport.corps) - avant_appels,
                )
                if len(double.appels) != 2:
                    problemes.append(
                        f"le lot n'a pas donne lieu a deux appels ({len(double.appels)})"
                    )
                if len(transport.corps) - avant_appels != 0:
                    problemes.append(
                        "la mesure de lot a consommé du quota Groq : elle ne devait pas"
                    )

            # ---- Garde-fou fail-closed ---------------------------------
            _titre("GARDE-OU FAIL-CLOSED - DONNEES REELLES REFUSEES AVANT LE RESEAU")
            avant = len(transport.corps)
            try:
                fournisseur.completer(
                    RequeteLLM(
                        modele="openai/gpt-oss-20b",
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
                    "  OK : inference produite et validee par le serveur, "
                    "faits cites, cible du serveur, divergence detectee par le "
                    "serveur, aucun niveau modifie, cache et lot verifies."
                )
            _ligne("horodatage de la preuve", datetime.now(UTC).isoformat())
            _ligne("requetes totales parties", len(transport.corps))
            return 1 if problemes else 0
    finally:
        client.close()
        session.close()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

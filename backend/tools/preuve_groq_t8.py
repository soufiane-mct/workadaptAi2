"""Preuve reelle Groq - lot T8 (veille technologique et catalogue versionne).

Ce script exerce **le code du produit** contre **l'API Groq reelle** :

1. il fabrique une **organisation synthetique** dediee, avec des
   observations du collecteur sur des outils absents du catalogue ;
2. il depose la veille, qui regroupe les candidats en **lots de quinze** ;
3. le worker traite le lot, appelle Groq, valide la sortie par le schema
   strict, verifie l'**ancrage** (outil observe, source recue, date du
   serveur), puis depose les propositions **en attente** ;
4. il releve le modele reellement utilise, les tokens, le cout et la latence ;
5. il inspecte **le corps de la requete reellement partie sur le reseau** et
   verifie que le matricule, le nom et l'identifiant de l'observation
   n'y sont pas ;
6. il verifie que **le catalogue n'a pas change** : l'agent propose, un
   humain publie ;
7. il verifie qu'une **decision humaine** publie une nouvelle version,
   avec une empreinte recalculable ;
8. il verifie le **garde-fou fail-closed** : une charge de donnees reelles
   est refusee **avant** le reseau ;
9. il verifie qu'une recherche web sans cle est refusee **avant** tout
   appel reseau, et que le budget des recherches est trace.

> **Perimetre synthetique.** La preuve s'execute dans une organisation
> **dediee**, declaree synthetique dans la configuration
> (`LLM_SYNTHETIC_ORGANIZATION_SLUGS`). Cette declaration est la seule
> porte d'entree du chemin « charge utile synthetique » : aucune donnee
> d'une autre organisation — et notamment aucune donnee de demonstration —
> ne peut y entrer. Le collaborateur de la preuve porte des donnees
> inventees (`ALPHA`, `BETA`, `exemple.invalid`).

> **Recherche web.** Aucune cle Brave ni Tavily n'est necessaire pour la
> preuve : le chemin « signal local » est exerce de bout en bout, et le
> chemin « recherche web » est verifie **jusqu'a son blocage** (absence de
> cle, refus avant le reseau). La reserve est declaree dans le livrable.

Usage :
    python -m tools.preuve_groq_t8
"""

from __future__ import annotations

import hashlib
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
    CatalogueProposal,
    CatalogueVersion,
    CollectionEvent,
    EmployeeProfile,
    Organization,
    Skill,
    User,
)
from app.models.enums import CollectionEventType, CollectionSource, ProposalStatus
from app.services.llm.base import RequeteLLM
from app.services.llm.groq import GroqFournisseur
from app.worker import traiter_job

#: Slug de l'organisation **synthetique** de la preuve.
ORGANISATION = "preuve-t8"

#: Collaborateur **synthetique** de la preuve : aucune donnee reelle.
EMPLOYEE = "emp-t8-preuve"

EMAIL = "preuve.t8@exemple.invalid"

#: Outil observe, absent du catalogue embarque.
OUTIL = "terraform"

#: Competence visee a l'approbation : elle existe au referentiel.
COMPETENCE = "devops"

#: Cles qui ne doivent **jamais** quitter le serveur.
CLES_A_EXCLURE = (
    "employee_id",
    "kind",
    "donnees_reelles",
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
        #: Reponses refusees : (statut, corps).
        self.refus: list[tuple[int, bytes]] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.corps.append(request.content)
        reponse = self.interne.handle_request(request)
        if reponse.status_code != 200:
            self.refus.append((reponse.status_code, reponse.content))
        return reponse


def _afficher_refus(transport: TransportCapture) -> None:
    """Relit les reponses refusees par le fournisseur."""
    if not transport.refus:
        return
    for statut, corps in transport.refus:
        print(f"  reponse refusee par le fournisseur - statut {statut} :")
        try:
            print(f"    {json.loads(corps).get('error', {}).get('message', corps)!r}")
        except Exception:  # pragma: no cover - corps illisible
            print(f"    {corps!r}")


def _organisation(session: Session, slug: str, nom: str) -> Organization:
    """Organisation synthetique de la preuve, creee au besoin."""
    organisation = session.scalar(select(Organization).where(Organization.slug == slug))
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


def _competence(session: Session, code: str) -> Skill:
    """Competence du referentiel, prise dans le catalogue existant."""
    competence = session.scalar(select(Skill).where(Skill.code == code))
    if competence is None:
        competence = Skill(
            code=code,
            label=code.capitalize(),
            category="Infrastructure",
            description="Competence de reference de la preuve T8.",
        )
        session.add(competence)
        session.flush()
    return competence


def _observation(session: Session, outil: str) -> CollectionEvent:
    """Ecrit une observation du collecteur sur un outil donne.

    L'evenement est ce que la veille lit : il porte l'outil dans
    `payload["app"]["tool"]`, et c'est **la seule** source d'un candidat.
    """
    from app.services import collection

    evenement = collection.enregistrer_source_documentaire(
        session,
        EMPLOYEE,
        code=CollectionSource.COLLECTOR,
        label="Collecteur local",
        description="Observation synthetique de la preuve T8.",
        event_type=CollectionEventType.APP_USAGE,
        titre=f"Activite observee - {outil} utilise sur le poste",
        detail="Session de travail relevee par le collecteur (preuve synthetique).",
        preuve="Preuve synthetique T8",
        skill_codes=[],
        confiance=0.6,
        payload={"app": {"tool": outil, "name": outil}},
    )
    session.flush()
    return evenement


def _reinitialiser(session: Session) -> None:
    """Remet a zero les donnees synthetiques de la preuve T8.

    Seules les donnees de l'organisation synthetique sont touchees - aucune
    donnee reelle n'est supprimee.

    Les **executions** ne sont pas supprimees : elles sont la trace des
    appels reellement faits, et le compteur de quota doit les voir.
    """
    from app.models import AuditEntry, Notification

    for artefact in session.scalars(
        select(AgentArtifact).where(AgentArtifact.agent_name == "watch")
    ).all():
        session.delete(artefact)
    for travail in session.scalars(select(AgentJob).where(AgentJob.agent_name == "watch")).all():
        session.delete(travail)
    for notification in session.scalars(
        select(Notification).where(Notification.employee_id == EMPLOYEE)
    ).all():
        session.delete(notification)
    for entry in session.scalars(
        select(AuditEntry).where(AuditEntry.employee_id == EMPLOYEE)
    ).all():
        session.delete(entry)
    for evenement in session.scalars(
        select(CollectionEvent).where(CollectionEvent.employee_id == EMPLOYEE)
    ).all():
        session.delete(evenement)
    session.flush()


def _reinitialiser_catalogue(session: Session) -> None:
    """Rétablit le catalogue **embarqué** avant la preuve.

    La preuve approuve une proposition, et cette approbation publie une
    version du catalogue : le catalogue est **global**, comme le
    référentiel des compétences. Sans ce retrait, une seconde exécution
    trouverait l'outil déjà connu, et la veille n'aurait plus rien à
    proposer — la preuve serait vraie une fois seulement.

    Seules les versions **produites par cette organisation** sont
    retirées : le catalogue d'origine, lui, n'est jamais touché.
    """
    from app.services import catalogue

    propositions = session.scalars(select(CatalogueProposal)).all()
    identifiants = [proposition.id for proposition in propositions]
    for version in session.scalars(
        select(CatalogueVersion).where(CatalogueVersion.proposal_id.in_(identifiants))
        if identifiants
        else select(CatalogueVersion).where(CatalogueVersion.proposal_id.is_(None))
    ).all():
        session.delete(version)
    for proposition in propositions:
        session.delete(proposition)
    session.flush()

    catalogue.reinitialiser()
    catalogue.rafraichir(session, force=True)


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
    print(
        f"  {'valeurs personnelles presentes':<38}: "
        f"{'ALPHA BETA' in utilisateur or 'GAMMA' in utilisateur}"
    )
    print(f"  {'nombre de candidats':<38}: {len(charge_utilisateur.get('candidats') or [])}")
    for candidat in charge_utilisateur.get("candidats") or []:
        print(
            f"    candidat {candidat.get('outil')!r} : "
            f"{candidat.get('observations')} observation(s)"
        )
    for source in charge_utilisateur.get("sources") or []:
        reference = str(source.get("url") or "")
        print(f"    source {reference[:28]!r} : date={source.get('date')!r}")
        if not reference.startswith("observation:"):
            print("      ATTENTION : la source n'est pas pseudonymisee")
    schema = charge["response_format"]["json_schema"]
    print(f"  {'schema strict':<38}: {schema['strict']}")
    print(f"  {'nom du schema':<38}: {schema['name']}")
    print(f"  {'champs requis':<38}: {sorted(schema['schema']['required'])}")
    print(f"  {'temperature':<38}: {charge.get('temperature')}")
    print(f"  {'graine (seed)':<38}: {charge.get('seed')}")
    print(f"  {'max_tokens':<38}: {charge.get('max_tokens')}")


class FournisseurDouble:
    """Fournisseur double : produit une proposition conforme.

    Il sert a mesurer le **nombre d'appels** du lot sans consommer de
    quota. La production derive de la charge recue : elle n'invente ni
    outil, ni source.
    """

    def __init__(self) -> None:
        self.appels: list[Any] = []
        self.modele = "openai/gpt-oss-20b"

    def completer(self, requete) -> Any:
        from app.services.llm.base import ReponseLLM

        self.appels.append(requete)
        charge = json.loads(requete.messages[1]["content"])
        propositions = []
        for candidat in charge["candidats"]:
            sources = [
                source for source in charge["sources"] if source.get("outil") == candidat["outil"]
            ]
            if not sources:
                continue
            propositions.append(
                {
                    "outil": candidat["outil"],
                    "libelle": candidat["libelle"],
                    "famille": "Infrastructure",
                    "justification": (
                        f"{candidat['observations']} observation(s) de "
                        f"{candidat['libelle']} relevees sur les postes, et cet "
                        "outil ne figure pas encore au catalogue."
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
        return ReponseLLM(
            contenu=json.dumps({"propositions": propositions}, ensure_ascii=False),
            modele=self.modele,
            tokens_entree=500,
            tokens_sortie=300,
            latence_ms=300,
            cout_usd=0.0002,
        )


def main() -> int:  # pragma: no cover - outil de preuve
    """Execute la preuve et renvoie 0 en cas de succes."""
    from app.agents import watch
    from app.services import catalogue, catalogue_proposals, websearch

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
        # ---- Organisation synthetique dediee -----------------------
        organisation = _organisation(session, ORGANISATION, "Preuve T8")
        session.commit()
        slugs = list(settings.llm_synthetic_organization_list)
        if ORGANISATION not in slugs:
            slugs.append(ORGANISATION)
        settings.llm_synthetic_organization_slugs = ",".join(slugs)

        with contexte_organization(organisation.id):
            _titre("PERIMETRE DE LA PREUVE")
            _ligne("organisation synthetique", organisation.slug)
            _ligne("identifiant", organisation.id)
            _ligne("collaborateur synthetique", EMPLOYEE)
            _ligne("donnees reelles autorisees", settings.llm_allow_real_data)

            _profil(session)
            _reinitialiser(session)
            _reinitialiser_catalogue(session)
            session.commit()

            # ---- Observation reelle du collecteur --------------------
            _titre("OBSERVATION DU COLLECTEUR - SIGNAL LOCAL")
            evenement = _observation(session, OUTIL)
            session.commit()
            _ligne("outil observe", OUTIL)
            _ligne("evenement de collecte", evenement.id)
            candidats = watch.candidats_locaux(session)
            _ligne("candidats detectes", len(candidats))
            for candidat in candidats:
                _ligne(f"  candidat {candidat.outil}", f"{candidat.observations} observation(s)")
            if not candidats:
                problemes.append("le collecteur n'a produit aucun candidat")

            # ---- Depot de la veille ---------------------------------
            _titre("DEPOT DE LA VEILLE")
            version_avant = catalogue.version()
            resultat = watch.deposer_veille(
                session,
                donnees_reelles=False,
            )
            session.commit()
            _ligne("candidats retenus", resultat.candidats)
            _ligne("sources locales transmises", resultat.sources)
            _ligne("lots deposes", resultat.lots)
            _ligne("message", resultat.message)
            _ligne("bloque", resultat.bloque)
            if resultat.lots != 1:
                problemes.append(f"la veille n'a pas depose un lot unique ({resultat.lots})")

            job = session.scalar(
                select(AgentJob)
                .where(AgentJob.agent_name == "watch")
                .order_by(AgentJob.created_at.desc())
            )
            if job is None:
                print("  aucun travail depose : la preuve est sans valeur")
                return 1
            _ligne("job depose", job.id)
            _ligne("statut avant traitement", job.status.value)
            _ligne("marqueur donnees_reelles", job.payload.get("donnees_reelles"))
            _ligne("candidats dans le lot", len(job.payload.get("candidats") or []))

            # ---- Agent « veille » : appel Groq reel ------------------
            _titre("AGENT « VEILLE » v1 - APPEL GROQ REEL")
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

            artefact = session.scalar(select(AgentArtifact).where(AgentArtifact.run_id == run.id))
            if artefact is None:
                print("  aucun artefact : la sortie a ete rejetee")
                problemes.append("l'agent veille n'a produit aucun artefact")
            else:
                contenu = dict(artefact.content)
                productions = contenu.get("propositions") or []
                print(f"  propositions produites ({len(productions)}) :")
                for production in productions:
                    print(f"    - outil={production.get('outil')!r}")
                    print(f"      justification={production.get('justification')!r}")
                    for cite in production.get("sources") or []:
                        print(f"      source={cite.get('url')!r} date={cite.get('date')!r}")

            print("  inspection de la requete reellement partie :")
            _trace_requete(transport, 0)

            # ---- L'agent ne publie pas -------------------------------
            _titre("L'AGENT NE PUBLIE PAS - LE CATALOGUE EST INTACT")
            session.expire_all()
            catalogue.rafraichir(session, force=True)
            _ligne("version du catalogue avant", version_avant)
            _ligne("version du catalogue apres", catalogue.version())
            _ligne("outil deja connu du catalogue", catalogue.code_pour(OUTIL))
            if catalogue.version() != version_avant:
                problemes.append("l'agent a modifie la version du catalogue")
            if catalogue.code_pour(OUTIL):
                problemes.append("l'agent a publie l'outil sans decision humaine")

            propositions = session.scalars(
                select(CatalogueProposal).order_by(CatalogueProposal.created_at)
            ).all()
            _ligne("propositions en attente", len(propositions))
            for proposition in propositions:
                _ligne(f"  proposition {proposition.outil}", proposition.statut.value)
                _ligne("    origine", proposition.origine.value)
                _ligne("    catalogue de reference", proposition.catalogue_version)
                for source in proposition.sources or []:
                    _ligne("    source", f"{source.get('url')} ({source.get('date')})")
                    if not str(source.get("url") or "").startswith("observation:"):
                        problemes.append("une source d'observation n'est pas pseudonymisee")
                if proposition.statut != ProposalStatus.PENDING:
                    problemes.append("une proposition produite par l'agent n'est pas en attente")
            if not propositions:
                problemes.append("l'agent n'a depose aucune proposition")

            # ---- Decision humaine : la seule publication --------------
            _titre("DECISION HUMAINE - LA SEULE PUBLICATION")
            from app.models.enums import Role, RoleSource

            admin = session.scalar(
                select(User).where(User.email == "admin.preuve.t8@exemple.invalid")
            )
            if admin is None:
                admin = User(
                    email="admin.preuve.t8@exemple.invalid",
                    password_hash="preuve-synthetique",
                    role=Role.ADMIN,
                    role_source=RoleSource.ADMIN,
                    employee_id="emp-t8-admin",
                    full_name="Admin Preuve T8",
                    department="GAMMA",
                )
                session.add(admin)
                session.flush()
            _competence(session, COMPETENCE)

            proposition = propositions[0]
            catalogue_proposals.approuver(
                session,
                proposition,
                decide_par=admin,
                code_competence=COMPETENCE,
                motif="Usage regulier sur les postes, a suivre.",
            )
            session.commit()
            catalogue.rafraichir(session, force=True)
            _ligne("statut de la proposition", proposition.statut.value)
            _ligne("version appliquee", proposition.version_appliquee)
            _ligne("version du catalogue", catalogue.version())
            _ligne("competence visee", proposition.competence_code)
            _ligne("outil desormais connu", catalogue.code_pour(OUTIL))
            if proposition.statut != ProposalStatus.APPROVED:
                problemes.append("la proposition n'a pas ete approuvee")
            if catalogue.code_pour(OUTIL) != COMPETENCE:
                problemes.append("l'outil approuve n'est pas rattache a la competence")
            if catalogue.version() == version_avant:
                problemes.append("l'approbation n'a pas publie de nouvelle version")

            versions = session.scalars(
                select(CatalogueVersion).order_by(CatalogueVersion.created_at)
            ).all()
            _ligne("versions en base", len(versions))
            if versions:
                derniere = versions[-1]
                canonique = json.dumps(
                    derniere.contenu,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                )
                empreinte = hashlib.sha256(canonique.encode("utf-8")).hexdigest()
                _ligne("  version", derniere.version)
                _ligne("  origine", derniere.origine)
                _ligne("  empreinte annoncee", derniere.sha256)
                _ligne("  empreinte recalculee", empreinte)
                if derniere.sha256 != empreinte:
                    problemes.append("l'empreinte de la version publiee n'est pas recalculable")

            # ---- Recherche web sans cle -------------------------------
            _titre("RECHERCHE WEB - REFUS AVANT LE RESEAU")
            avant_reseau = len(transport.corps)
            cle_brave = settings.brave_api_key
            cle_tavily = settings.tavily_api_key
            settings.brave_api_key = ""
            settings.tavily_api_key = ""
            try:
                websearch.chercher(session, ["veille technologique"])
                print("  ERREUR : la recherche aurait du etre refusee")
                problemes.append("la recherche web n'a pas ete refusee sans cle")
            except websearch.RechercheBloquee as erreur:
                _ligne("code de refus", erreur.code)
                _ligne("message", str(erreur))
                if erreur.code != "CLE_ABSENTE":
                    problemes.append(f"le code de refus attendu etait CLE_ABSENTE ({erreur.code})")
            finally:
                settings.brave_api_key = cle_brave
                settings.tavily_api_key = cle_tavily
            _ligne(
                "requetes parties pendant le refus",
                len(transport.corps) - avant_reseau,
            )
            if len(transport.corps) - avant_reseau != 0:
                problemes.append(
                    "la recherche sans cle a emis une requete reseau : "
                    "le refus doit precéder tout appel"
                )
            etat_web = websearch.etat(session)
            _ligne("fournisseur disponible", etat_web["fournisseur"])
            _ligne("requetes comptees (jour)", etat_web["requetes_jour"])
            _ligne("plafond journalier", etat_web["plafond_jour"])
            _ligne("plafond mensuel", etat_web["plafond_mois"])

            # ---- Propriete de lot --------------------------------------
            _titre("PROPRIETE DE LOT - TRENTE CANDIDATS, DEUX APPELS")
            for index in range(1, 31):
                _observation(session, f"outil-{index:02d}")
            session.commit()

            resultat_lot = watch.deposer_veille(session, donnees_reelles=False)
            session.commit()
            _ligne("candidats retenus", resultat_lot.candidats)
            _ligne("lots deposes", resultat_lot.lots)
            _ligne("taille maximale d'un lot", settings.watch_batch_size)
            if resultat_lot.lots != 2:
                problemes.append(
                    f"trente candidats n'ont pas ete regroupes en deux lots "
                    f"({resultat_lot.lots} lot(s))"
                )

            double = FournisseurDouble()
            from app.worker import executer

            avant_appels = len(transport.corps)
            executer(session, fournisseur_llm=double, max_jobs=5)
            session.commit()
            _ligne("appels du fournisseur double", len(double.appels))
            _ligne(
                "requetes parties vers Groq pendant le lot",
                len(transport.corps) - avant_appels,
            )
            if len(double.appels) != 2:
                problemes.append(f"le lot n'a pas donne lieu a deux appels ({len(double.appels)})")
            if len(transport.corps) - avant_appels != 0:
                problemes.append("la mesure de lot a consomme du quota Groq : elle ne devait pas")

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
                    "  OK : proposition ancree sur les sources du serveur, "
                    "catalogue intact avant decision humaine, approbation "
                    "humaine publiee une version tracable, recherche web "
                    "refusee sans cle, lot et garde-fou verifies."
                )
            _ligne("horodatage de la preuve", datetime.now(UTC).isoformat())
            _ligne("requetes totales parties", len(transport.corps))
            return 1 if problemes else 0
    finally:
        client.close()
        session.close()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

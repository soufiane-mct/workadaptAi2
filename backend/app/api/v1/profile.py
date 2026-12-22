"""Espace collaborateur : profil, consentements et compétences."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import cv_reader, interviewer, interviewer_questions
from app.api.deps import employee_id_de
from app.core.db import get_db
from app.models import Skill, SkillEstimateHistory, SkillGap
from app.models.enums import CollectionEventType, CollectionSource, Domain
from app.schemas.profile import (
    AgentCvStatusOut,
    ConsentOut,
    ConsentUpdate,
    InterviewIn,
    InterviewOut,
    OrigineContenuOut,
    OrigineResumeOut,
    OriginsOut,
    ProfileOut,
    ProfileUpdate,
    PurgeReportOut,
    QuestionEntretienOut,
    RelanceIn,
    RelanceOut,
    SkillHistoryOut,
)
from app.schemas.skills import GapOut, MarketRequirementOut, SkillsOverview
from app.schemas.signals import TechSignalOut
from app.services import analysis, collection, cv, interview, market, tech_signals
from app.services.origines import contenus_du_collaborateur
from app.services.origines import resume as resume_origines
from app.services.profile import (
    UnknownProfile,
    chemin_transfert_ia,
    consentement_de,
    modifier_consentement,
    modifier_profil,
    profil_complet,
)
from app.services.purge import purger_collecte
from app.services.skills import competences_du_collaborateur, ecarts_du_collaborateur

router = APIRouter(prefix="/profil", tags=["profil"])


def _vers_schema(profil) -> ProfileOut:
    return ProfileOut(
        employee_id=profil.employee_id,
        first_name=profil.first_name,
        last_name=profil.last_name,
        email=profil.email,
        department=profil.department,
        job_title=profil.job_title,
        domain=profil.domain,
        tools=list(profil.tools or []),
        goals=profil.goals,
        cv=profil.cv,
        past_trainings=list(profil.past_trainings or []),
        preferences=dict(profil.preferences or {}),
        onboarding_completed_at=profil.onboarding_completed_at,
    )


def _domaine_de(session: Session, employee_id: str) -> Domain | None:
    """Métier du collaborateur, tel que le serveur l'a enregistré.

    C'est le serveur qui décide du questionnaire d'entretien : un
    collaborateur de gestion administrative ne reçoit pas les questions du
    questionnaire de développement. Un profil sans métier reçoit le
    questionnaire par défaut, et non un questionnaire inventé.
    """
    try:
        profil, _compte = profil_complet(session, employee_id)
    except UnknownProfile:
        return None
    domaine = profil.domain
    if isinstance(domaine, Domain):
        return domaine
    try:
        return Domain(str(domaine))
    except ValueError:
        return None


@router.get("", response_model=ProfileOut)
def lire_profil(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> ProfileOut:
    """Profil du collaborateur connecté."""
    try:
        profil, _compte = profil_complet(session, employee_id)
    except UnknownProfile as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profil introuvable.",
        ) from error
    return _vers_schema(profil)


@router.patch("", response_model=ProfileOut)
def modifier_le_profil(
    donnees: ProfileUpdate,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> ProfileOut:
    """Met à jour les informations gérées par le collaborateur lui-même."""
    try:
        profil, _compte = profil_complet(session, employee_id)
    except UnknownProfile as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profil introuvable.",
        ) from error

    modifications = donnees.model_dump(exclude_none=True)
    profil = modifier_profil(session, profil, modifications)
    return _vers_schema(profil)


@router.post("/cv", response_model=ProfileOut)
async def deposer_cv(
    fichier: UploadFile = File(...),
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> ProfileOut:
    """Enregistre le CV transmis et l'analyse côté serveur.

    Le fichier reçu fait foi : le serveur en extrait le texte, relève les
    termes qu'il contient et conserve cette analyse dans le profil. Les
    compétences citées alimentent ensuite la boucle d'analyse comme des
    **déclarations** : un CV ne prouve jamais la maîtrise.
    """
    try:
        profil, _compte = profil_complet(session, employee_id)
    except UnknownProfile as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profil introuvable.",
        ) from error

    contenu = await fichier.read()
    if not contenu:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Le fichier transmis est vide.",
        )
    if len(contenu) > cv.TAILLE_MAX:
        maximum = cv.TAILLE_MAX // (1024 * 1024)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Le CV dépasse la taille maximale de {maximum} Mo.",
        )

    nom = (fichier.filename or "cv").strip() or "cv"
    try:
        analyse = cv.analyser(contenu, nom, fichier.content_type)
    except cv.CvIllisible as erreur:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(erreur),
        ) from erreur

    analyse["uploadedAt"] = datetime.now(UTC).isoformat()
    profil.cv = analyse
    session.flush()

    competences = sorted({str(item["code"]) for item in analyse["competences"]})
    collection.enregistrer_source_documentaire(
        session,
        employee_id,
        code=CollectionSource.CV,
        label="CV",
        description="Document déclaratif transmis par le collaborateur",
        event_type=CollectionEventType.PROFILE_UPDATE,
        titre=f"CV transmis — {nom}",
        detail=(
            f"{len(competences)} compétence(s) citée(s) dans le document : "
            f"{', '.join(competences) if competences else 'aucune'}."
        ),
        preuve=f"Document {nom} ({len(contenu)} octets), conservé dans le profil",
        skill_codes=competences,
        confiance=0.6,
        payload={"fileName": nom, "competences": analyse["competences"]},
    )
    # Le CV est une déclaration : elle produit une estimation prudente et un
    # écart vérifié, jamais un niveau évalué.
    analysis.declarer(session, employee_id, [str(item["terme"]) for item in analyse["competences"]])

    # L'agent de lecture est câblé en **asynchrone** : le travail est
    # déposé dans la file, et l'appel au modèle se fait dans le worker,
    # dans un processus dédié. Le service HTTP n'attend jamais un modèle.
    #
    # Le dépôt n'a lieu que si le transfert est autorisé : consentement IA
    # du collaborateur, puis — pour une organisation réelle — rétention zéro
    # prouvée ; une organisation déclarée synthétique emprunte le chemin
    # synthétique. Sinon, le statut de l'agent l'explique (route
    # `/profil/agents/cv`).
    autorise, donnees_reelles = chemin_transfert_ia(session, employee_id)
    if autorise:
        texte_complet = cv.extraire_texte(contenu, analyse["nature"])
        cv_reader.deposer_lecture(
            session, profil, texte_complet, donnees_reelles=donnees_reelles
        )

    session.commit()
    session.refresh(profil)
    return _vers_schema(profil)


@router.get("/entretien", response_model=InterviewOut)
def lire_entretien(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> InterviewOut:
    """Questionnaire d'entretien et dernier entretien conservé.

    Le questionnaire est servi par le serveur : c'est lui qui décide des
    thèmes et des relances — et il tient compte du **métier** du
    collaborateur. Le dernier entretien est relu depuis la base, afin
    qu'un rechargement de page ne fasse pas disparaître les réponses.
    """
    domaine = _domaine_de(session, employee_id)
    derniere = interview.derniere_session(session, employee_id, domaine)
    citations = (derniere or {}).get("citations") or []
    return InterviewOut(
        script=interview.script_public(domaine),
        session=derniere,
        diagnostic=(derniere or {}).get("diagnostic"),
        event_id=UUID(str(derniere["id"])) if derniere else None,
        declared_skills=[str(citation.get("code", "")) for citation in citations],
    )


@router.post("/entretien", response_model=InterviewOut)
def enregistrer_entretien(
    donnees: InterviewIn,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> InterviewOut:
    """Conserve les réponses de l'entretien et produit son diagnostic.

    Le diagnostic est **recalculé** par le serveur : un score transmis par le
    navigateur n'est jamais repris tel quel. Les compétences citées dans les
    réponses alimentent la boucle d'analyse comme des déclarations, avec la
    source `INTERVIEW` : elles ne prouvent jamais une maîtrise.
    """
    domaine = _domaine_de(session, employee_id)
    evenement, compte = interview.enregistrer(
        session,
        employee_id,
        donnees.answers,
        donnees.statuses,
        donnees.relances,
        domaine,
    )
    session.commit()
    session.refresh(evenement)
    return InterviewOut(
        script=interview.script_public(domaine),
        session=interview.derniere_session(session, employee_id, domaine),
        diagnostic=compte,
        event_id=evenement.id,
        declared_skills=[str(code) for code in evenement.skill_codes],
    )


@router.get("/agents/cv", response_model=AgentCvStatusOut)
def lire_agent_cv(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> AgentCvStatusOut:
    """État de l'agent « lecture de document » pour le collaborateur.

    L'extraction n'est renvoyée que si l'agent a produit un contenu
    **validé** : schéma strict respecté, citations retrouvées dans le
    document, numéros de ligne recalculés par le serveur. Tant que le
    travail est en attente, l'interface le voit : elle ne comble pas le
    vide avec une analyse déterministe présentée comme une lecture.
    """
    try:
        profil, _compte = profil_complet(session, employee_id)
    except UnknownProfile as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profil introuvable.",
        ) from error
    etat = cv_reader.etat(
        session,
        employee_id,
        document_depose=bool(profil.cv),
    )
    return AgentCvStatusOut(**etat)


@router.post("/entretien/relance", response_model=RelanceOut)
def demander_relance(
    donnees: RelanceIn,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> RelanceOut:
    """Demande une relance contextuelle sur un thème de l'entretien.

    Le serveur reste l'autorité : il compte les relances, refuse la
    troisième, et dépose le travail qui sera traité par le worker. La
    question déterministe du serveur est renvoyée **immédiatement** et
    **étiquetée** : elle ne se déguise jamais en analyse.
    """
    if interview.etape_par_id(donnees.theme, _domaine_de(session, employee_id)) is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Thème d'entretien inconnu.",
        )
    _, donnees_reelles = chemin_transfert_ia(session, employee_id)
    etat = interviewer.demander_relance(
        session,
        employee_id,
        donnees.theme,
        donnees.reponse,
        donnees_reelles=donnees_reelles,
    )
    session.commit()
    return RelanceOut(**etat)


@router.get("/entretien/relance", response_model=RelanceOut)
def lire_relance(
    theme: str = Query(..., min_length=1, max_length=120),
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> RelanceOut:
    """État courant de la relance d'un thème, sans rien déposer.

    L'interface s'en sert pour savoir si l'agent a fini de formuler la
    question : tant qu'il travaille, la question déterministe reste
    affichée, avec son étiquette.
    """
    if interview.etape_par_id(theme, _domaine_de(session, employee_id)) is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Thème d'entretien inconnu.",
        )
    etat = interviewer.etat_relance(session, employee_id, theme, "")
    return RelanceOut(**etat)


@router.post("/entretien/question", response_model=QuestionEntretienOut)
def demander_question_entretien(
    donnees: RelanceIn,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> QuestionEntretienOut:
    """Demande la question contextuelle d'un thème d'entretien.

    Le serveur reste l'autorité : il choisit le chemin de transfert, ne
    dépose aucun travail si le transfert n'est pas autorisé, et sert la
    question déterministe du questionnaire dans ce cas — **en le disant**.
    """
    domaine = _domaine_de(session, employee_id)
    if interview.etape_par_id(donnees.theme, domaine) is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Thème d'entretien inconnu.",
        )
    etat = interviewer_questions.etat_question(
        session, employee_id, donnees.theme, demander=True
    )
    session.commit()
    return QuestionEntretienOut(**etat)


@router.get("/entretien/question", response_model=QuestionEntretienOut)
def lire_question_entretien(
    theme: str = Query(..., min_length=1, max_length=120),
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> QuestionEntretienOut:
    """Question contextuelle d'un thème, relue sans rien déposer.

    L'interface s'en sert pour savoir si l'agent a terminé : tant qu'il
    travaille, la question du questionnaire reste affichée, avec son
    étiquette.
    """
    domaine = _domaine_de(session, employee_id)
    if interview.etape_par_id(theme, domaine) is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Thème d'entretien inconnu.",
        )
    etat = interviewer_questions.etat_question(session, employee_id, theme)
    return QuestionEntretienOut(**etat)


@router.get("/consentements", response_model=ConsentOut)
def lire_consentements(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> ConsentOut:
    """État des trois consentements du collaborateur."""
    consentement = consentement_de(session, employee_id)
    return ConsentOut(
        employee_id=consentement.employee_id,
        collect=consentement.collect,
        share_with_supervisor=consentement.share_with_supervisor,
        ai_transfer=consentement.ai_transfer,
    )


@router.put("/consentements", response_model=ConsentOut)
def modifier_consentements(
    donnees: ConsentUpdate,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> ConsentOut:
    """Suspend ou rétablit la collecte, le partage et le transfert IA."""
    consentement = modifier_consentement(
        session,
        employee_id,
        donnees.collect,
        donnees.share_with_supervisor,
        donnees.reason,
        ai_transfer=donnees.ai_transfer,
    )
    return ConsentOut(
        employee_id=consentement.employee_id,
        collect=consentement.collect,
        share_with_supervisor=consentement.share_with_supervisor,
        ai_transfer=consentement.ai_transfer,
    )


@router.get("/competences", response_model=SkillsOverview)
def lire_competences(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> SkillsOverview:
    """Compétences et écarts du collaborateur connecté."""
    return SkillsOverview(
        employee_id=employee_id,
        skills=competences_du_collaborateur(session, employee_id),
        gaps=ecarts_du_collaborateur(session, employee_id),
    )


@router.delete("/collecte", response_model=PurgeReportOut)
def purger_les_donnees_de_collecte(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> PurgeReportOut:
    """Purge volontaire des données de collecte du collaborateur connecté.

    La purge est irréversible pour les données de collecte : elle n'efface
    que les données brutes et ce qui n'en dérive pas (écarts d'exposition,
    estimations placeholder, historique hors vérification, notifications
    d'exposition). Les consentements, le journal d'audit, les niveaux
    vérifiés, l'historique de formation et les certificats sont conservés.

    L'opération est journalisée dans l'audit.
    """
    rapport = purger_collecte(session, employee_id)
    return PurgeReportOut(
        employee_id=rapport.employee_id,
        total_supprime=rapport.total_supprime,
        evenements_supprimes=rapport.evenements_supprimes,
        executions_supprimees=rapport.executions_supprimees,
        preuves_supprimees=rapport.preuves_supprimees,
        ecarts_supprimes=rapport.ecarts_supprimes,
        estimations_supprimees=rapport.estimations_supprimees,
        historique_supprime=rapport.historique_supprime,
        notifications_supprimees=rapport.notifications_supprimees,
        jetons_revoques=rapport.jetons_revoques,
        conservees=rapport.conservees,
    )


@router.get("/ecarts", response_model=list[GapOut])
def lire_ecarts(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> list[GapOut]:
    """Écarts actionnables du collaborateur connecté."""
    return ecarts_du_collaborateur(session, employee_id)


@router.get("/ecarts/{gap_id}/exigences-marche", response_model=list[MarketRequirementOut])
def lire_exigences_marche(
    gap_id: UUID,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> list[MarketRequirementOut]:
    """Exigences professionnelles du marché, pour un écart du collaborateur.

    Chaque exigence porte **sa source** : l'adresse, la date de
    publication, la date de consultation, et le modèle qui l'a formulée.

    La liste est **vide** quand la veille métier n'a rien établi pour cette
    compétence : c'est un état normal, et l'interface le dit. Une exigence
    n'est jamais déduite, reconstituée ou estimée par le serveur.
    """
    from app.services import training

    try:
        gap = training.gap_du_collaborateur(session, employee_id, gap_id)
    except training.UnknownGap as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Écart introuvable.",
        ) from error
    skill = session.get(Skill, gap.skill_id)
    if skill is None:
        return []
    return [
        MarketRequirementOut(**exigence)
        for exigence in market.exigences_pour_ecart(session, skill.code)
    ]


@router.get("/signaux", response_model=list[TechSignalOut])
def lire_signaux(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> list[TechSignalOut]:
    """Signaux de veille technologique du collaborateur connecté.

    Un signal est la **projection** d'une exigence de marché réellement
    consultée sur les compétences que le collaborateur suit. La projection
    est **matérialisée à la lecture** : elle est idempotente — un signal
    déjà connu est rafraîchi, pas dupliqué — et elle ne touche qu'aux
    signaux de ce collaborateur.

    Cette matérialisation est ce qui permet à l'écran d'être juste même
    juste après une veille : la veille quotidienne rafraîchit les signaux
    de tous les collaborateurs, et la lecture rattrape ce qui aurait pu
    être manqué.

    La liste est **vide** quand la veille n'a rien établi sur ses
    compétences : c'est un état normal, et l'interface le dit. Aucun
    signal n'est inventé pour occuper l'écran.
    """
    tech_signals.projeter(session, employee_id)
    session.commit()
    signaux = tech_signals.signaux_pour_collaborateur(session, employee_id)
    if not signaux:
        return []

    codes_avec_ecart = {
        str(skill.code)
        for skill in session.scalars(
            select(Skill)
            .join(SkillGap, SkillGap.skill_id == Skill.id)
            .where(SkillGap.employee_id == employee_id)
        ).all()
    }

    return [
        TechSignalOut(
            id=signal.id,
            employee_id=signal.employee_id,
            title=signal.title,
            summary=signal.summary,
            source=signal.source,
            url=signal.url,
            relevance=signal.relevance,
            relevance_label=tech_signals.libelle_pertinence(signal.relevance),
            skill_code=signal.skill_code,
            skill_label=signal.competence_label,
            nature=signal.nature,
            importance=signal.importance,
            explicite=signal.explicite,
            source_title=signal.source_title,
            source_date=signal.source_date,
            retrieved_at=signal.retrieved_at,
            detected_at=signal.detected_at,
            status=signal.status,
            suggested_formats=list(signal.suggested_formats or []),
            has_gap=signal.skill_code in codes_avec_ecart,
            market_requirement_id=signal.market_requirement_id,
        )
        for signal in signaux
    ]


@router.post("/signaux/{signal_id}/promouvoir", response_model=GapOut)
def promouvoir_signal(
    signal_id: UUID,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> GapOut:
    """Transforme un signal de veille en écart actionnable.

    L'écart produit est **sourcé et daté** : il porte l'URL réellement
    consultée par la veille, la date de publication de la source, la date
    de consultation, et le niveau que le collaborateur porte déjà dans son
    profil. Aucun niveau n'est inventé, et un écart déjà ouvert sur la
    compétence n'est pas dupliqué.
    """
    try:
        ecart = tech_signals.promouvoir(session, signal_id, employee_id)
    except tech_signals.SignalInconnu as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Signal introuvable.",
        ) from error
    except tech_signals.SignalDejaEcarte as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ce signal a été écarté : il ne produira aucun écart.",
        ) from error
    except tech_signals.EcartDejaExistant as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Un écart existe déjà sur cette compétence.",
        ) from error

    session.commit()
    session.refresh(ecart)
    for ecart_servi in ecarts_du_collaborateur(session, employee_id):
        if ecart_servi.id == ecart.id:
            return ecart_servi
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Écart introuvable.",
    )


@router.post("/signaux/{signal_id}/ecarter", response_model=TechSignalOut)
def ecarter_signal(
    signal_id: UUID,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> TechSignalOut:
    """Écarte un signal : il ne produira ni écart, ni formation.

    L'observation est **conservée** : le signal reste en base, avec sa
    source et ses dates. Seul son état change.
    """
    try:
        signal = tech_signals.ecarter(session, signal_id, employee_id)
    except tech_signals.SignalInconnu as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Signal introuvable.",
        ) from error
    except tech_signals.SignalDejaEcarte as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ce signal a déjà été écarté.",
        ) from error

    session.commit()
    session.refresh(signal)
    return TechSignalOut(
        id=signal.id,
        employee_id=signal.employee_id,
        title=signal.title,
        summary=signal.summary,
        source=signal.source,
        url=signal.url,
        relevance=signal.relevance,
        relevance_label=tech_signals.libelle_pertinence(signal.relevance),
        skill_code=signal.skill_code,
        skill_label=signal.competence_label,
        nature=signal.nature,
        importance=signal.importance,
        explicite=signal.explicite,
        source_title=signal.source_title,
        source_date=signal.source_date,
        retrieved_at=signal.retrieved_at,
        detected_at=signal.detected_at,
        status=signal.status,
        suggested_formats=list(signal.suggested_formats or []),
        has_gap=False,
        market_requirement_id=signal.market_requirement_id,
    )


@router.get("/origines", response_model=OriginsOut)
def lire_origines(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> OriginsOut:
    """Provenance de tout le parcours du collaborateur connecté.

    La page « Comment sont produits vos résultats » consomme cette route
    **unique** : elle ne fait pas un appel par contenu, et elle ne compose
    rien. Le serveur décide de l'origine, lit le modèle réellement utilisé
    dans la base et écrit la date ; l'interface restitue.

    Un contenu écrit par les règles du serveur reste étiqueté « règle
    serveur » : il n'est jamais présenté comme une production de modèle.
    """
    contenus = contenus_du_collaborateur(session, employee_id)
    resume = resume_origines(contenus)
    return OriginsOut(
        employee_id=employee_id,
        contenus=[
            OrigineContenuOut(
                type=contenu.type,
                reference=contenu.reference,
                titre=contenu.titre,
                origin=contenu.origin,
                model=contenu.model,
                version=contenu.version,
                generated_at=contenu.generated_at,
                libelle=contenu.libelle,
            )
            for contenu in contenus
        ],
        resume=OrigineResumeOut(
            total=int(resume["total"]),
            par_origine=dict(resume["par_origine"]),
            produits_par_un_modele=int(resume["produits_par_un_modele"]),
        ),
    )


@router.get("/competences/historique", response_model=list[SkillHistoryOut])
def lire_historique(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> list[SkillHistoryOut]:
    """Historique des niveaux du collaborateur connecté.

    Chaque évolution est conservée : elle explique d'où vient le niveau
    affiché et à quoi elle est due (observation, formation, évaluation).
    """
    lignes = session.execute(
        select(SkillEstimateHistory, Skill)
        .join(Skill, Skill.id == SkillEstimateHistory.skill_id)
        .where(SkillEstimateHistory.employee_id == employee_id)
        .order_by(SkillEstimateHistory.at.desc())
    ).all()
    return [
        SkillHistoryOut(
            id=historique.id,
            at=historique.at,
            skill_code=skill.code,
            skill_label=skill.label,
            previous_level=historique.previous_level,
            new_level=historique.new_level,
            cause=historique.cause.value,
            confidence=historique.confidence,
        )
        for historique, skill in lignes
    ]

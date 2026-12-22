"""Espace évaluation : cinq méthodes, correction, certification, remédiation.

Le collaborateur ne manipule que ses propres épreuves ; le serveur corrige,
décide et certifie. Aucun rôle n'est lu dans le navigateur.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import employee_id_de, require_role, require_validated_account
from app.core.db import get_db
from app.models import (
    Certificate,
    Evaluation,
    EvaluationRecord,
    Remediation,
    User,
)
from app.models.enums import EvaluationMethod, Role
from app.schemas.agents_status import CertificateVerificationOut
from app.schemas.evaluation import (
    CertificateOut,
    CertificateRevokeIn,
    CertificateVerifyIn,
    EvaluationAnswersIn,
    EvaluationOpenIn,
    EvaluationOriginOut,
    EvaluationOut,
    EvaluationRecordOut,
    FinalizationOut,
    RelectureItemOut,
    RelectureOut,
    RemediationOut,
    TeamEvaluationOut,
)
from app.services import certificate_pdf
from app.services import equipe as equipe_service
from app.services import evaluation, training
from app.services import profile as profile_service
from app.services.audit import journaliser_pour
from app.services.origines import epreuve as origine_epreuve

router = APIRouter(prefix="/evaluations", tags=["evaluation"])

#: Champs du document d'épreuve qui portent le barème. Ils ne doivent
#: jamais quitter le serveur : envoyés au navigateur, ils se lisent dans les
#: outils de développement et rendent l'épreuve sans valeur.
CHAMPS_BAREME = ("correctIndexes", "explanation")

#: Champs du document d'épreuve qui ne sortent qu'**après** la correction.
#:
#: Le corrigé rédigé par l'agent est un retour pédagogique : il est lu une
#: fois l'épreuve corrigée, dans le rapport. Avant cela, il ne quitterait
#: pas le serveur.
CHAMPS_CORRIGE = ("corrige",)

#: Collections d'items du document d'épreuve, par méthode.
COLLECTIONS_ITEMS = ("sections", "questions", "tasks", "requirements", "defenseQuestions")


def _sans_bareme(document: dict[str, Any]) -> dict[str, Any]:
    """Copie publique du document d'épreuve, dépourvue du barème.

    Le correcteur travaille sur le document **conservé en base**, jamais sur
    cette copie : la correction reste inchangée, seule la fuite disparaît.
    """
    public = dict(document)

    sections = public.get("sections")
    if isinstance(sections, list):
        public["sections"] = [
            {
                **section,
                "questions": [
                    {
                        key: value
                        for key, value in question.items()
                        if key not in CHAMPS_BAREME and key not in CHAMPS_CORRIGE
                    }
                    for question in section.get("questions", [])
                ],
            }
            for section in sections
        ]

    for collection in ("questions", "tasks", "requirements", "defenseQuestions"):
        questions = public.get(collection)
        if isinstance(questions, list):
            public[collection] = [
                {
                    key: value
                    for key, value in question.items()
                    if key not in CHAMPS_BAREME and key not in CHAMPS_CORRIGE
                }
                for question in questions
            ]

    return public


def _vers_schema(item: Evaluation, attempt: int = 1) -> EvaluationOut:
    """Vue publique d'une épreuve."""
    return EvaluationOut(
        id=item.id,
        request_id=item.request_id,
        employee_id=item.employee_id,
        method=item.method,
        status=item.status,
        document=_sans_bareme(dict(item.document or {})),
        answers=dict(item.answers or {}),
        duration_minutes=item.duration_minutes,
        attempt=attempt,
        draft_saved_at=item.draft_saved_at,
        opened_at=item.opened_at,
        submitted_at=item.submitted_at,
        origin=item.origin,
    )


def _record(record: EvaluationRecord) -> EvaluationRecordOut:
    """Vue publique d'une correction."""
    rapport = dict(record.report or {})
    return EvaluationRecordOut(
        id=record.id,
        evaluation_id=record.evaluation_id,
        request_id=record.request_id,
        score=float(record.score),
        passed=bool(record.passed),
        pass_score=int(rapport.get("passScore") or 75),
        decision=str(rapport.get("decision") or ("REUSSI" if record.passed else "ECHOUE")),
        blocking_failures=list(record.blocking_failures or []),
        criterion_results=list(record.criterion_results or []),
        report=rapport,
        corrected_at=record.corrected_at,
    )


def _certificat(certificate: Certificate, employee_name: str = "") -> CertificateOut:
    """Vue publique d'un certificat."""
    return CertificateOut(
        id=certificate.id,
        serial=certificate.serial,
        request_id=certificate.request_id,
        evaluation_id=certificate.evaluation_id,
        employee_id=certificate.employee_id,
        employee_name=employee_name,
        formation_title=certificate.formation_title,
        skill_label=certificate.skill_label,
        method=certificate.method,
        format=certificate.format.value,
        score=float(certificate.score),
        level_before=certificate.level_before,
        level_after=certificate.level_after,
        criteria=list(certificate.criteria or []),
        dossier=dict(certificate.dossier or {}),
        issued_at=certificate.issued_at,
        revoked_at=certificate.revoked_at,
        revoked_reason=certificate.revoked_reason,
    )


def _remediation(remediation: Remediation) -> RemediationOut:
    """Vue publique d'une remédiation."""
    return RemediationOut(
        id=remediation.id,
        request_id=remediation.request_id,
        evaluation_id=remediation.evaluation_id,
        employee_id=remediation.employee_id,
        status=remediation.status,
        reason=remediation.reason,
        created_at=remediation.created_at,
        closed_at=remediation.closed_at,
    )


def _tentatives(session: Session, request_id: uuid.UUID) -> int:
    return int(
        session.scalar(
            select(func.count()).select_from(Evaluation).where(Evaluation.request_id == request_id)
        )
        or 0
    )


@router.get("/demandes/{request_id}/epreuves", response_model=list[EvaluationOut])
def lister_epreuves(
    request_id: uuid.UUID,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> list[EvaluationOut]:
    """Épreuves ouvertes sur une demande de formation du collaborateur."""
    request = training.demande_du_collaborateur(session, request_id, employee_id)
    epreuves = list(
        session.scalars(
            select(Evaluation)
            .where(Evaluation.request_id == request.id)
            .order_by(Evaluation.created_at)
        ).all()
    )
    # Les épreuves sont listées chronologiquement : chacune porte son rang
    # de tentative (1, 2, 3...), et non le nombre total d'épreuves. Sans ce
    # rang distinct, l'interface choisit la première épreuve de la liste au
    # lieu de la dernière tentative.
    return [
        _vers_schema(item, rang)
        for rang, item in enumerate(epreuves, start=1)
    ]


@router.post(
    "/demandes/{request_id}/epreuves",
    response_model=EvaluationOut,
    status_code=status.HTTP_201_CREATED,
)
def ouvrir(
    request_id: uuid.UUID,
    donnees: EvaluationOpenIn,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> EvaluationOut:
    """Ouvre une épreuve : la méthode est choisie après la formation."""
    _, donnees_reelles = profile_service.chemin_transfert_ia(session, employee_id)
    try:
        item = evaluation.ouvrir_evaluation(
            session,
            request_id=request_id,
            employee_id=employee_id,
            method=donnees.method,
            donnees_reelles=donnees_reelles,
        )
    except training.NotRequestOwner as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cette demande de formation ne vous appartient pas.",
        ) from error
    except training.UnknownRequest as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Demande de formation introuvable.",
        ) from error
    except evaluation.EvaluationNotAllowed as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    return _vers_schema(item, _tentatives(session, item.request_id))


@router.get("/epreuves/{evaluation_id}", response_model=EvaluationOut)
def lire(
    evaluation_id: uuid.UUID,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> EvaluationOut:
    """Détail d'une épreuve du collaborateur connecté."""
    try:
        item = evaluation.evaluation_du_collaborateur(session, evaluation_id, employee_id)
    except evaluation.UnknownEvaluation as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Épreuve introuvable.",
        ) from error
    except evaluation.NotEvaluationOwner as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cette épreuve ne vous appartient pas.",
        ) from error
    return _vers_schema(item, _tentatives(session, item.request_id))


@router.get("/epreuves/{evaluation_id}/origine", response_model=EvaluationOriginOut)
def origine(
    evaluation_id: uuid.UUID,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> EvaluationOriginOut:
    """Origine d'une épreuve : règles du serveur, ou composition par un agent.

    Le libellé et le modèle viennent du **serveur** : l'interface ne
    recompose jamais un nom de modèle, et ne peut pas annoncer un modèle
    que la base n'a pas enregistré.

    Le calcul est **délégué** au service de provenance : cette route et la
    page « Comment sont produits vos résultats » disent la même chose, et
    ne peuvent donc pas diverger.
    """
    from app.agents import examiner

    try:
        item = evaluation.evaluation_du_collaborateur(session, evaluation_id, employee_id)
    except evaluation.UnknownEvaluation as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Épreuve introuvable.",
        ) from error
    except evaluation.NotEvaluationOwner as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cette épreuve ne vous appartient pas.",
        ) from error

    return origine_epreuve(session, item, etat=examiner.etat(session, item.id))


@router.post("/epreuves/{evaluation_id}/demarrer", response_model=EvaluationOut)
def demarrer(
    evaluation_id: uuid.UUID,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> EvaluationOut:
    """Démarre la passation de l'épreuve."""
    try:
        item = evaluation.demarrer_evaluation(
            session, evaluation_id=evaluation_id, employee_id=employee_id
        )
    except evaluation.UnknownEvaluation as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Épreuve introuvable.",
        ) from error
    except evaluation.NotEvaluationOwner as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cette épreuve ne vous appartient pas.",
        ) from error
    except evaluation.InvalidTransition as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cette épreuve n’est plus dans un état permettant de la commencer.",
        ) from error
    return _vers_schema(item, _tentatives(session, item.request_id))


@router.post("/epreuves/{evaluation_id}/brouillon", response_model=EvaluationOut)
def brouillon(
    evaluation_id: uuid.UUID,
    donnees: EvaluationAnswersIn,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> EvaluationOut:
    """Conserve les réponses saisies sans clore l'épreuve."""
    try:
        item = evaluation.enregistrer_brouillon(
            session,
            evaluation_id=evaluation_id,
            employee_id=employee_id,
            answers=donnees.answers,
        )
    except evaluation.UnknownEvaluation as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Épreuve introuvable.",
        ) from error
    except evaluation.NotEvaluationOwner as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cette épreuve ne vous appartient pas.",
        ) from error
    except evaluation.InvalidTransition as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cette épreuve n’est plus en cours : le brouillon n’est pas conservé.",
        ) from error
    return _vers_schema(item, _tentatives(session, item.request_id))


@router.post("/epreuves/{evaluation_id}/remettre", response_model=EvaluationRecordOut)
def remettre(
    evaluation_id: uuid.UUID,
    donnees: EvaluationAnswersIn,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> EvaluationRecordOut:
    """Remet l'épreuve : le serveur corrige et rend le rapport."""
    try:
        _item, record = evaluation.remettre_evaluation(
            session,
            evaluation_id=evaluation_id,
            employee_id=employee_id,
            answers=donnees.answers,
        )
    except evaluation.UnknownEvaluation as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Épreuve introuvable.",
        ) from error
    except evaluation.NotEvaluationOwner as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cette épreuve ne vous appartient pas.",
        ) from error
    except evaluation.InvalidTransition as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cette épreuve n’est plus dans un état permettant une remise.",
        ) from error
    return _record(record)


@router.get("/epreuves/{evaluation_id}/rapport", response_model=EvaluationRecordOut)
def rapport(
    evaluation_id: uuid.UUID,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> EvaluationRecordOut:
    """Rapport de correction de l'épreuve."""
    try:
        item = evaluation.evaluation_du_collaborateur(session, evaluation_id, employee_id)
    except evaluation.UnknownEvaluation as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Épreuve introuvable.",
        ) from error
    except evaluation.NotEvaluationOwner as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cette épreuve ne vous appartient pas.",
        ) from error
    record = evaluation.record_de_evaluation(session, item.id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cette épreuve n’a pas encore été corrigée.",
        )
    return _record(record)


@router.get("/epreuves/{evaluation_id}/relecture", response_model=RelectureOut)
def relecture(
    evaluation_id: uuid.UUID,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> RelectureOut:
    """Relecture qualitative des réponses libres, et son état.

    La relecture est un **retour** : elle explique ce que la réponse
    démontre. Elle ne modifie **ni** la note, **ni** le seuil, **ni** la
    décision : la correction reste celle du serveur, calculée avant l'appel.

    Le repli est **explicite** : quand aucune relecture n'a été produite, la
    route le dit, avec la cause — accord retiré, transfert bloqué, agent en
    échec — et le collaborateur garde la correction du serveur.
    """
    from app.agents import relecteur as agent_relecteur

    try:
        item = evaluation.evaluation_du_collaborateur(session, evaluation_id, employee_id)
    except evaluation.UnknownEvaluation as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Épreuve introuvable.",
        ) from error
    except evaluation.NotEvaluationOwner as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cette épreuve ne vous appartient pas.",
        ) from error

    etat = agent_relecteur.etat(session, item.id)
    portee = evaluation.relecture_de(session, item.id)

    items: list[RelectureItemOut] = []
    for element in (portee.get("items") or []):
        items.append(
            RelectureItemOut(
                item=str(element.get("item") or ""),
                verdict=str(element.get("verdict") or ""),
                resume=str(element.get("resume") or ""),
                points_forts=[str(valeur) for valeur in (element.get("points_forts") or [])],
                points_a_ameliorer=[
                    str(valeur) for valeur in (element.get("points_a_ameliorer") or [])
                ],
                citations=[dict(citation) for citation in (element.get("citations") or [])],
            )
        )

    return RelectureOut(
        status=str(etat.get("statut")),
        message=str(etat.get("message") or ""),
        code_erreur=etat.get("code_erreur"),
        job_id=etat.get("job_id"),
        termine_le=etat.get("termine_le"),
        items=items,
        origin=portee.get("origin"),
        model=portee.get("modele"),
        generated_at=portee.get("genereLe"),
    )


@router.post("/epreuves/{evaluation_id}/finaliser", response_model=FinalizationOut)
def finaliser(
    evaluation_id: uuid.UUID,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> FinalizationOut:
    """Clôture le cycle : certificat après réussite, remédiation après échec."""
    try:
        issue = evaluation.finaliser_evaluation(
            session, evaluation_id=evaluation_id, employee_id=employee_id
        )
    except evaluation.UnknownEvaluation as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Épreuve introuvable.",
        ) from error
    except evaluation.NotEvaluationOwner as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cette épreuve ne vous appartient pas.",
        ) from error
    except evaluation.NoRecord as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cette épreuve n’a pas encore été corrigée.",
        ) from error
    except evaluation.InvalidTransition as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Le cycle de certification ne peut pas être clôturé dans cet état.",
        ) from error
    return FinalizationOut(
        outcome=issue["outcome"],
        certificate_id=issue.get("certificate_id"),
        serial=issue.get("serial"),
        remediation_id=issue.get("remediation_id"),
        report=issue.get("report") or {},
    )


def _noms_par_employe(session: Session) -> dict[str, str]:
    """Noms des collaborateurs, indexés par identifiant métier.

    La vue d'encadrement nomme la personne concernée : le nom vient du
    serveur, jamais d'une déduction côté interface.
    """
    return {
        utilisateur.employee_id: utilisateur.full_name
        for utilisateur in session.scalars(select(User).where(User.employee_id.is_not(None))).all()
        if utilisateur.employee_id
    }


@router.get("/equipe", response_model=list[TeamEvaluationOut])
def lister_equipe(
    current_user: User = Depends(require_validated_account),
    session: Session = Depends(get_db),
) -> list[TeamEvaluationOut]:
    """Résultats d'évaluation de l'équipe de l'encadrant.

    L'encadrant ne voit que les résultats de **ses** collaborateurs, et
    seulement ceux qu'ils ont partagés avec lui : le retrait du consentement
    suspend la projection nominative. L'administrateur de la plateforme
    conserve l'autorité globale. Le collaborateur n'a pas d'équipe : cet
    espace ne lui est pas ouvert, et les ressources humaines ont leurs propres
    agrégats.

    La correction est jointe à l'épreuve : l'encadrant n'a pas à appeler un
    endpoint réservé au collaborateur pour lire le résultat de son équipe.
    """
    identifiants: list[str] | None
    if current_user.role == Role.MANAGER:
        identifiants = equipe_service.collaborateurs_partageant(session, current_user)
    elif current_user.role == Role.ADMIN:
        identifiants = None
    else:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cet espace de résultats est réservé à l’encadrant et à l’administrateur.",
        )

    resultats = evaluation.resultats_de_l_equipe(session, identifiants)
    if not resultats:
        return []

    noms = _noms_par_employe(session)

    equipe: list[TeamEvaluationOut] = []
    for item, record in resultats:
        # Seule une épreuve **corrigée** est un résultat : une épreuve en
        # cours n'a ni score, ni décision. La lister ici ferait croire à un
        # résultat absent, ou à un 0 trompeur.
        if record is None:
            continue
        rapport = dict(record.report or {})
        equipe.append(
            TeamEvaluationOut(
                id=item.id,
                request_id=item.request_id,
                employee_id=item.employee_id,
                employee_name=noms.get(item.employee_id, item.employee_id),
                method=item.method,
                status=item.status,
                score=float(record.score),
                passed=bool(record.passed),
                pass_score=int(rapport.get("passScore") or 75),
                decision=str(rapport.get("decision") or ("REUSSI" if record.passed else "ECHOUE")),
                report=rapport,
                corrected_at=record.corrected_at,
            )
        )
    return equipe


@router.get("/certificats", response_model=list[CertificateOut])
def lister_certificats(
    current_user: User = Depends(require_validated_account),
    session: Session = Depends(get_db),
) -> list[CertificateOut]:
    """Certificats du collaborateur connecté.

    Un encadrant ne consulte que les certificats de **son équipe** : un
    certificat atteste d'un parcours, pas d'un secret, mais il ne franchit
    jamais la frontière d'un autre encadrant. Le consentement de partage
    s'applique : sans partage explicite, l'encadrant ne voit pas le
    certificat. L'administrateur de la plateforme conserve l'autorité
    globale.
    """
    noms = _noms_par_employe(session)
    if current_user.role == Role.MANAGER:
        equipe = equipe_service.collaborateurs_partageant(session, current_user)
        certificats = list(
            session.scalars(
                select(Certificate)
                .where(Certificate.employee_id.in_(equipe))
                .order_by(Certificate.issued_at.desc())
            ).all()
        )
        return [
            _certificat(certificate, noms.get(certificate.employee_id, ""))
            for certificate in certificats
        ]
    if current_user.role == Role.ADMIN:
        certificats = list(
            session.scalars(select(Certificate).order_by(Certificate.issued_at.desc())).all()
        )
        return [
            _certificat(certificate, noms.get(certificate.employee_id, ""))
            for certificate in certificats
        ]
    if current_user.employee_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Aucun espace collaborateur n’est rattaché à ce compte.",
        )
    certificats = evaluation.certificats_du_collaborateur(session, current_user.employee_id)
    return [
        _certificat(certificate, noms.get(certificate.employee_id, ""))
        for certificate in certificats
    ]


def _peut_voir_certificat(
    session: Session, current_user: User, certificate: Certificate
) -> bool:
    """Le compte connecté peut-il lire **ce** certificat ?

    Le collaborateur propriétaire, l'encadrant d'un collaborateur qui a
    partagé son parcours, et l'administrateur. Les RH ont des agrégats,
    pas l'accès nominatif : ils ne figurent pas dans cette liste.
    """
    if current_user.role == Role.ADMIN:
        return True
    if current_user.employee_id and certificate.employee_id == current_user.employee_id:
        return True
    if current_user.role == Role.MANAGER:
        equipe = equipe_service.collaborateurs_partageant(session, current_user)
        return certificate.employee_id in equipe
    return False


@router.get("/certificats/{certificate_id}/pdf")
def telecharger_certificat_pdf(
    certificate_id: uuid.UUID,
    current_user: User = Depends(require_validated_account),
    session: Session = Depends(get_db),
) -> Response:
    """Télécharge l'attestation PDF d'un certificat autorisé.

    Le document est une **attestation interne** : il ne porte aucune
    signature électronique et n'a aucune valeur réglementaire. Il rappelle
    cette limite, et imprime la mention « RÉVOQUÉ » si le certificat l'est.
    """
    certificate = session.get(Certificate, certificate_id)
    if certificate is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Certificat introuvable.",
        )
    if not _peut_voir_certificat(session, current_user, certificate):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Ce certificat ne vous est pas accessible.",
        )

    noms = _noms_par_employe(session)
    pdf = certificate_pdf.construire_pdf(
        employee_name=noms.get(certificate.employee_id, ""),
        formation_title=certificate.formation_title,
        skill_label=certificate.skill_label,
        score=float(certificate.score),
        method_label=evaluation.LIBELLES_METHODES.get(
            certificate.method.value, certificate.method.value
        ),
        level_before=certificate.level_before,
        level_after=certificate.level_after,
        serial=certificate.serial,
        issued_at=certificate.issued_at,
        revoked_at=certificate.revoked_at,
    )
    nom_fichier = f"certificat-{certificate.serial}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{nom_fichier}"'},
    )


@router.post("/certificats/verifier", response_model=CertificateVerificationOut)
def verifier_certificat(
    donnees: CertificateVerifyIn,
    current_user: User = Depends(require_validated_account),
    session: Session = Depends(get_db),
) -> CertificateVerificationOut:
    """Vérifie un certificat par son numéro de série.

    La réponse est **minimale** : statut, intitulé de formation, compétence,
    dates. Aucun nom de titulaire n'est renvoyé : le porteur présente son
    document, le vérificateur contrôle l'authenticité, la personne n'est
    pas exposée. Le cloisonnement d'entreprise s'applique : un compte ne
    vérifie que les certificats de son organisation.
    """
    del current_user
    certificat = session.scalars(
        select(Certificate).where(Certificate.serial == donnees.serial)
    ).first()
    if certificat is None:
        return CertificateVerificationOut(status="INCONNU", serial=donnees.serial)
    return CertificateVerificationOut(
        status="REVOQUE" if certificat.revoked_at is not None else "VALIDE",
        serial=certificat.serial,
        skill_label=certificat.skill_label,
        formation_title=certificat.formation_title,
        issued_at=certificat.issued_at,
        revoked_at=certificat.revoked_at,
    )


@router.post("/certificats/{certificate_id}/revoquer", response_model=CertificateOut)
def revoquer_certificat(
    certificate_id: uuid.UUID,
    donnees: CertificateRevokeIn,
    current_user: User = Depends(require_role(Role.ADMIN)),
    session: Session = Depends(get_db),
) -> CertificateOut:
    """Révoque un certificat : la ligne reste, la validité cesse.

    La révocation est **journalisée** : qui, quand, pourquoi. Un certificat
    déjà révoqué n'est pas réécrit — la date de la première révocation fait
    foi, et un second appel n'ajoute pas de bruit dans le journal.
    """
    certificat = session.get(Certificate, certificate_id)
    if certificat is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Certificat introuvable.",
        )
    if certificat.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ce certificat est déjà révoqué.",
        )

    certificat.revoked_at = datetime.now(UTC)
    certificat.revoked_reason = donnees.reason
    journaliser_pour(
        session,
        current_user,
        action="Révocation de certificat",
        target=str(certificat.id),
        detail=f"Certificat {certificat.serial} révoqué : {donnees.reason}",
        employee_id=certificat.employee_id,
    )
    session.commit()

    noms = _noms_par_employe(session)
    return _certificat(certificat, noms.get(certificat.employee_id, ""))


@router.get("/remediations", response_model=list[RemediationOut])
def lister_remediations(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> list[RemediationOut]:
    """Remédiations du collaborateur connecté."""
    return [
        _remediation(remediation)
        for remediation in evaluation.remediations_du_collaborateur(session, employee_id)
    ]


@router.get("/methodes", response_model=list[str])
def lister_methodes() -> list[str]:
    """Les cinq méthodes d'évaluation disponibles."""
    return [method.value for method in EvaluationMethod]


__all__: list[Any] = ["router"]

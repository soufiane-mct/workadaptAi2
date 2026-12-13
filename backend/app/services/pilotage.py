"""Pilotage : KPI du CDC, agrégats RH et exports.

Tout ce que ce module produit est **agrégé** : aucun nom, aucun e-mail et
aucun identifiant de collaborateur ne figure dans une réponse RH. Les
compteurs sont des nombres ; les identités restent dans les espaces
individuels (espace collaborateur) et dans le journal d'audit, réservé à
l'administrateur.

Les 13 KPI sont **calculés** sur les données réellement enregistrées : aucune
valeur de démonstration n'est recopiée. Chaque formule est explicite et
documentée dans le README du backend.
"""

import calendar
import csv
import io
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import metrics
from app.models import (
    AuditEntry,
    Certificate,
    CollectionRun,
    EmployeeProfile,
    EvaluationRecord,
    Evidence,
    KpiSnapshot,
    Program,
    Skill,
    SkillEstimate,
    SkillEstimateHistory,
    SkillGap,
    TrainingRequest,
    User,
)
from app.models.enums import (
    CollectionRunStatus,
    GapBasis,
    GapLifecycle,
    GapPriority,
    SkillChangeCause,
    TrainingRequestStatus,
)

# Les 13 KPI du CDC : mêmes codes, libellés, unités, sens et cibles que le
# contrat frontend. Seul « current » est calculé, ici, sur les données réelles.
DEFINITIONS_KPI: list[dict[str, Any]] = [
    {
        "code": "COLLECT_COVERAGE",
        "label": "Couverture de collecte",
        "definition": "Exécutions de collecte sans erreur ÷ exécutions lancées",
        "target": 95,
        "unit": "PERCENT",
        "direction": "UP",
    },
    {
        "code": "SKILL_PRECISION",
        "label": "Précision d’identification des compétences",
        "definition": "Compétences adossées à une preuve vérifiée ÷ compétences suivies",
        "target": 80,
        "unit": "PERCENT",
        "direction": "UP",
    },
    {
        "code": "GAP_RELEVANCE",
        "label": "Pertinence des écarts",
        "definition": "Écarts repris ÷ écarts détectés",
        "target": 80,
        "unit": "PERCENT",
        "direction": "UP",
    },
    {
        "code": "RECO_RELEVANCE",
        "label": "Pertinence des recommandations",
        "definition": "Recommandations suivies d’un parcours ÷ recommandations émises",
        "target": 80,
        "unit": "PERCENT",
        "direction": "UP",
    },
    {
        "code": "GENERATION_TIME",
        "label": "Temps de génération d’un parcours",
        "definition": "Entre détection de l’écart et parcours disponible",
        "target": 10,
        "unit": "MINUTES",
        "direction": "DOWN",
    },
    {
        "code": "APPROVAL_RATE",
        "label": "Taux d’approbation",
        "definition": "Parcours approuvés ÷ parcours soumis",
        "target": 70,
        "unit": "PERCENT",
        "direction": "UP",
    },
    {
        "code": "COMPLETION_RATE",
        "label": "Taux de complétion",
        "definition": "Formations terminées ÷ formations approuvées",
        "target": 70,
        "unit": "PERCENT",
        "direction": "UP",
    },
    {
        "code": "EVAL_SUCCESS",
        "label": "Taux de réussite aux évaluations",
        "definition": "Évaluations réussies ÷ évaluations réalisées",
        "target": 75,
        "unit": "PERCENT",
        "direction": "UP",
    },
    {
        "code": "SKILL_GAIN",
        "label": "Amélioration des compétences",
        "definition": "Niveau après formation − niveau avant",
        "target": 15,
        "unit": "POINTS",
        "direction": "UP",
    },
    {
        "code": "GAP_REDUCTION",
        "label": "Réduction des écarts",
        "definition": "(Écart initial − écart final) ÷ écart initial",
        "target": 30,
        "unit": "PERCENT",
        "direction": "UP",
    },
    {
        "code": "LOOP_COMPLETION",
        "label": "Taux de boucles terminées",
        "definition": "Boucles complètes ÷ boucles commencées",
        "target": 60,
        "unit": "PERCENT",
        "direction": "UP",
    },
    {
        "code": "WORKFLOW_SUCCESS",
        "label": "Taux de réussite des flux de travail",
        "definition": "Demandes sorties de l’attente ÷ demandes soumises",
        "target": 90,
        "unit": "PERCENT",
        "direction": "UP",
    },
    {
        "code": "API_LATENCY",
        "label": "Temps de réponse API",
        "definition": "Latence moyenne observée sur les appels récents",
        "target": 2,
        "unit": "SECONDS",
        "direction": "DOWN",
    },
]

# Statuts qui signifient « le parcours a été approuvé ».
STATUTS_APPROUVES = (
    TrainingRequestStatus.APPROVED,
    TrainingRequestStatus.IN_PROGRESS,
    TrainingRequestStatus.COMPLETED,
)

# Priorités, de la plus forte à la plus faible.
PRIORITES = (GapPriority.HIGH, GapPriority.MEDIUM, GapPriority.LOW)

MOIS_FR = [
    "Janvier",
    "Février",
    "Mars",
    "Avril",
    "Mai",
    "Juin",
    "Juillet",
    "Août",
    "Septembre",
    "Octobre",
    "Novembre",
    "Décembre",
]


@dataclass(frozen=True)
class Kpi:
    """Un KPI calculé : valeur observée, cible et sens de lecture."""

    code: str
    label: str
    definition: str
    target: float
    current: float
    unit: str
    direction: str

    def vue(self) -> dict[str, Any]:
        """Vue publique du KPI."""
        return {
            "code": self.code,
            "label": self.label,
            "definition": self.definition,
            "target": self.target,
            "current": self.current,
            "unit": self.unit,
            "direction": self.direction,
        }


def _pourcent(part: float, total: float) -> float:
    """Part en pourcentage, bornée, sans division par zéro."""
    if total <= 0:
        return 0.0
    return round(max(0.0, min(100.0, part / total * 100)), 1)


def _arrondi(valeur: float, decimales: int = 1) -> float:
    return round(valeur, decimales)


# --- Calcul des KPI --------------------------------------------------------


def _collect_coverage(session: Session) -> float:
    """Exécutions de collecte sans erreur ÷ exécutions lancées."""
    total = session.scalar(select(func.count()).select_from(CollectionRun)) or 0
    sans_erreur = (
        session.scalar(
            select(func.count())
            .select_from(CollectionRun)
            .where(
                CollectionRun.status != CollectionRunStatus.FAILED,
                CollectionRun.error.is_(None),
            )
        )
        or 0
    )
    return _pourcent(sans_erreur, total)


def _skill_precision(session: Session) -> float:
    """Compétences adossées à une preuve vérifiée ÷ compétences suivies.

    Une compétence est « précise » lorsqu'une preuve **vérifiée** soutient
    l'estimation qui la porte : la simple observation d'une présence ne suffit
    pas à valider une compétence.
    """
    estimations = session.execute(select(SkillEstimate.employee_id, SkillEstimate.skill_id)).all()
    if not estimations:
        return 0.0
    suivies = {(str(row[0]), row[1]) for row in estimations}

    # Preuves vérifiées rattachées à un écart : elles portent la compétence.
    adossees: set[tuple[str, Any]] = set()
    for employe, skill_id in session.execute(
        select(SkillGap.employee_id, SkillGap.skill_id)
        .join(Evidence, Evidence.gap_id == SkillGap.id)
        .where(Evidence.verified.is_(True))
    ).all():
        adossees.add((str(employe), skill_id))

    # Preuves vérifiées nommant la compétence dans leur charge utile.
    identifiants: dict[str, uuid.UUID] = {
        str(libelle): identifiant
        for identifiant, libelle in session.execute(select(Skill.id, Skill.code)).all()
    }
    for personne, charge, verifie in session.execute(
        select(Evidence.employee_id, Evidence.payload, Evidence.verified)
    ).all():
        if not verifie:
            continue
        charge_utile = charge if isinstance(charge, dict) else {}
        nom = charge_utile.get("skill")
        if not nom:
            continue
        competence = identifiants.get(str(nom))
        if competence is not None:
            adossees.add((str(personne), competence))

    return _pourcent(len(adossees & suivies), len(suivies))


def _gap_relevance(session: Session) -> float:
    """Écarts repris ÷ écarts détectés.

    Seuls les écarts **vérifiés** comptent : une exposition observée n'est
    pas un déficit détecté, et ne peut donc pas être « repris ».
    """
    total = (
        session.scalar(
            select(func.count()).select_from(SkillGap).where(SkillGap.basis == GapBasis.VERIFIED)
        )
        or 0
    )
    repris = (
        session.scalar(
            select(func.count())
            .select_from(SkillGap)
            .where(
                SkillGap.basis == GapBasis.VERIFIED,
                SkillGap.status != GapLifecycle.NOUVEAU,
            )
        )
        or 0
    )
    return _pourcent(repris, total)


def _reco_relevance(session: Session) -> float:
    """Recommandations suivies d'un parcours ÷ recommandations émises."""
    records = session.scalars(select(EvaluationRecord)).all()
    if not records:
        return 0.0

    # Un parcours existe pour ce couple collaborateur / compétence ?
    couples: set[tuple[str, str]] = set()
    lignes = session.execute(
        select(TrainingRequest.employee_id, Skill.code)
        .join(SkillGap, TrainingRequest.gap_id == SkillGap.id)
        .join(Skill, SkillGap.skill_id == Skill.id)
    ).all()
    for employee_id, code in lignes:
        couples.add((employee_id, code))

    emises = 0
    suivies = 0
    for record in records:
        rapport = record.report or {}
        for recommandation in rapport.get("recommendations", []) or []:
            code = str(recommandation.get("skillCode") or "")
            if not code:
                continue
            emises += 1
            if (record.employee_id, code) in couples:
                suivies += 1
    return _pourcent(suivies, emises)


def _generation_time(session: Session) -> float:
    """Délai moyen entre la détection d'un écart et la disponibilité du parcours."""
    lignes = session.execute(
        select(Program.created_at, SkillGap.detected_at)
        .join(TrainingRequest, Program.request_id == TrainingRequest.id)
        .join(SkillGap, TrainingRequest.gap_id == SkillGap.id)
    ).all()
    if not lignes:
        return 0.0
    deltas = [
        (cree - detecte).total_seconds() / 60
        for cree, detecte in lignes
        if cree is not None and detecte is not None
    ]
    if not deltas:
        return 0.0
    return _arrondi(sum(deltas) / len(deltas))


def _approval_rate(session: Session) -> float:
    """Parcours approuvés ÷ parcours soumis."""
    total = session.scalar(select(func.count()).select_from(TrainingRequest)) or 0
    approuves = (
        session.scalar(
            select(func.count())
            .select_from(TrainingRequest)
            .where(TrainingRequest.status.in_(STATUTS_APPROUVES))
        )
        or 0
    )
    return _pourcent(approuves, total)


def _completion_rate(session: Session) -> float:
    """Formations terminées ÷ formations approuvées."""
    approuvees = (
        session.scalar(
            select(func.count())
            .select_from(TrainingRequest)
            .where(TrainingRequest.status.in_(STATUTS_APPROUVES))
        )
        or 0
    )
    terminees = (
        session.scalar(
            select(func.count())
            .select_from(TrainingRequest)
            .where(TrainingRequest.status == TrainingRequestStatus.COMPLETED)
        )
        or 0
    )
    return _pourcent(terminees, approuvees)


def _eval_success(session: Session) -> float:
    """Évaluations réussies ÷ évaluations réalisées."""
    total = session.scalar(select(func.count()).select_from(EvaluationRecord)) or 0
    reussies = (
        session.scalar(
            select(func.count())
            .select_from(EvaluationRecord)
            .where(EvaluationRecord.passed.is_(True))
        )
        or 0
    )
    return _pourcent(reussies, total)


def _skill_gain(session: Session) -> float:
    """Gain moyen de niveau observé sur l'historique des compétences.

    Le gain d'une compétence est le **niveau après formation − niveau avant**
    : les évolutions imputées à une formation ou à une évaluation sont
    regroupées par collaborateur et par compétence, et le gain du groupe est
    la somme de ses évolutions. La moyenne des groupes donne le KPI.
    """
    lignes = session.execute(
        select(
            SkillEstimateHistory.employee_id,
            SkillEstimateHistory.skill_id,
            SkillEstimateHistory.previous_level,
            SkillEstimateHistory.new_level,
        ).where(
            SkillEstimateHistory.cause.in_(
                (SkillChangeCause.FORMATION, SkillChangeCause.EVALUATION)
            )
        )
    ).all()
    if not lignes:
        return 0.0
    groupes: dict[tuple[str, str], int] = {}
    for employe, skill_id, precedent, nouveau in lignes:
        cle = (str(employe), str(skill_id))
        groupes[cle] = groupes.get(cle, 0) + (int(nouveau) - int(precedent))
    if not groupes:
        return 0.0
    return _arrondi(sum(groupes.values()) / len(groupes))


def _niveaux_initiaux(session: Session) -> dict[tuple[str, str], int]:
    """Niveau le plus ancien connu pour chaque couple collaborateur / compétence."""
    lignes = session.execute(
        select(
            SkillEstimateHistory.employee_id,
            SkillEstimateHistory.skill_id,
            SkillEstimateHistory.previous_level,
        ).order_by(SkillEstimateHistory.at)
    ).all()
    niveaux: dict[tuple[str, str], int] = {}
    for employee_id, skill_id, previous_level in lignes:
        niveaux.setdefault((employee_id, str(skill_id)), previous_level)
    return niveaux


def _gap_reduction(session: Session) -> float:
    """(Écart initial − écart final) ÷ écart initial, sur l'ensemble des écarts.

    Seuls les écarts vérifiés sont pris en compte : une exposition n'a pas de
    déficit, elle n'a donc rien à réduire.
    """
    lignes = session.execute(
        select(
            SkillGap.employee_id,
            SkillGap.skill_id,
            SkillGap.current_level,
            SkillGap.target_level,
        ).where(SkillGap.basis == GapBasis.VERIFIED)
    ).all()
    if not lignes:
        return 0.0
    initiaux = _niveaux_initiaux(session)
    ecart_initial_total = 0
    reduction_totale = 0
    for employee_id, skill_id, current_level, target_level in lignes:
        niveau_initial = initiaux.get((employee_id, str(skill_id)), current_level)
        ecart_initial = max(0, target_level - niveau_initial)
        ecart_final = max(0, target_level - current_level)
        ecart_initial_total += ecart_initial
        reduction_totale += ecart_initial - ecart_final
    if ecart_initial_total <= 0:
        return 0.0
    return _arrondi(max(0.0, min(100.0, reduction_totale / ecart_initial_total * 100)))


def _loop_completion(session: Session) -> float:
    """Boucles complètes ÷ boucles commencées."""
    commencées = (
        session.scalar(
            select(func.count())
            .select_from(TrainingRequest)
            .where(TrainingRequest.status.in_(STATUTS_APPROUVES))
        )
        or 0
    )
    completes = session.scalar(select(func.count()).select_from(Certificate)) or 0
    return _pourcent(completes, commencées)


def _workflow_success(session: Session) -> float:
    """Demandes sorties de l'attente ÷ demandes soumises."""
    total = session.scalar(select(func.count()).select_from(TrainingRequest)) or 0
    sorties = (
        session.scalar(
            select(func.count())
            .select_from(TrainingRequest)
            .where(TrainingRequest.status != TrainingRequestStatus.PENDING)
        )
        or 0
    )
    return _pourcent(sorties, total)


def calculer_kpis(session: Session) -> list[Kpi]:
    """Les 13 KPI du CDC, calculés sur les données enregistrées."""
    valeurs: dict[str, float] = {
        "COLLECT_COVERAGE": _collect_coverage(session),
        "SKILL_PRECISION": _skill_precision(session),
        "GAP_RELEVANCE": _gap_relevance(session),
        "RECO_RELEVANCE": _reco_relevance(session),
        "GENERATION_TIME": _generation_time(session),
        "APPROVAL_RATE": _approval_rate(session),
        "COMPLETION_RATE": _completion_rate(session),
        "EVAL_SUCCESS": _eval_success(session),
        "SKILL_GAIN": _skill_gain(session),
        "GAP_REDUCTION": _gap_reduction(session),
        "LOOP_COMPLETION": _loop_completion(session),
        "WORKFLOW_SUCCESS": _workflow_success(session),
        "API_LATENCY": _arrondi(metrics.latence_moyenne(), 3),
    }
    kpis = []
    for definition in DEFINITIONS_KPI:
        code = str(definition["code"])
        kpis.append(
            Kpi(
                code=code,
                label=str(definition["label"]),
                definition=str(definition["definition"]),
                target=float(definition["target"]),
                current=valeurs.get(code, 0.0),
                unit=str(definition["unit"]),
                direction=str(definition["direction"]),
            )
        )
    return kpis


def boucle_de_developpement(session: Session) -> dict[str, int]:
    """Compteurs agrégés de la boucle : écart → parcours → évaluation.

    Ces volumes sont calculés sur les tables réelles. L'interface RH les
    lisait dans l'espace du collaborateur connecté : en mode serveur, elle
    affichait donc « 0 écart, 0 parcours, 0 certificat » alors que la boucle
    avait bien fonctionné. Le serveur est seul juge de ces volumes.
    """
    ecarts = session.scalar(select(func.count()).select_from(SkillGap)) or 0
    parcours = session.scalar(select(func.count()).select_from(TrainingRequest)) or 0
    approuves = (
        session.scalar(
            select(func.count())
            .select_from(TrainingRequest)
            .where(
                TrainingRequest.status.notin_(
                    (TrainingRequestStatus.PENDING, TrainingRequestStatus.REJECTED)
                )
            )
        )
        or 0
    )
    terminees = (
        session.scalar(
            select(func.count())
            .select_from(TrainingRequest)
            .where(TrainingRequest.status == TrainingRequestStatus.COMPLETED)
        )
        or 0
    )
    corrigees = session.scalar(select(func.count()).select_from(EvaluationRecord)) or 0
    certificats = session.scalar(select(func.count()).select_from(Certificate)) or 0
    return {
        "ecarts_detectes": int(ecarts),
        "parcours_generes": int(parcours),
        "parcours_approuves": int(approuves),
        "formations_terminees": int(terminees),
        "evaluations_corrigees": int(corrigees),
        "certificats_delivres": int(certificats),
    }


def certifications_agreges(session: Session) -> dict[str, Any]:
    """Certificats délivrés, agrégés par compétence, méthode et format.

    L'écran RH « Certifications agrégées » lisait l'espace **personnel** du
    compte connecté : pour les ressources humaines et l'administrateur, cet
    espace ne contient aucun certificat, la page affichait donc « 0
    certificat délivré » alors que la plateforme en compte. Le serveur est
    seul juge de ces volumes.

    L'agrégat est **non nominatif** : aucun nom, aucun identifiant de
    collaborateur, aucun numéro de certificat n'y figure.
    """
    certificats = list(session.scalars(select(Certificate)).all())
    total = len(certificats)

    par_competence: dict[str, dict[str, Any]] = {}
    par_methode: dict[str, dict[str, Any]] = {}
    par_format: dict[str, dict[str, Any]] = {}
    par_mois: dict[str, dict[str, Any]] = {}

    for certificat in certificats:
        competence = par_competence.setdefault(
            certificat.skill_label,
            {"count": 0, "scores": [], "methods": set(), "formats": set()},
        )
        competence["count"] += 1
        competence["scores"].append(float(certificat.score))
        competence["methods"].add(certificat.method.value)
        competence["formats"].add(certificat.format.value)

        methode = par_methode.setdefault(certificat.method.value, {"count": 0, "scores": []})
        methode["count"] += 1
        methode["scores"].append(float(certificat.score))

        format_ = par_format.setdefault(certificat.format.value, {"count": 0})
        format_["count"] += 1

        mois = certificat.issued_at.strftime("%Y-%m")
        periode = par_mois.setdefault(mois, {"count": 0, "scores": []})
        periode["count"] += 1
        periode["scores"].append(float(certificat.score))

    score_moyen = round(sum(float(c.score) for c in certificats) / total, 1) if total else 0.0

    return {
        "total": total,
        "average_score": score_moyen,
        "skills": [
            {
                "skill": libelle,
                "count": donnees["count"],
                "average_score": _arrondi(sum(donnees["scores"]) / donnees["count"]),
                "methods": sorted(donnees["methods"]),
                "formats": sorted(donnees["formats"]),
            }
            for libelle, donnees in sorted(
                par_competence.items(),
                key=lambda item: (-item[1]["count"], item[0]),
            )
        ],
        "methods": [
            {
                "method": methode,
                "count": donnees["count"],
                "average_score": _arrondi(sum(donnees["scores"]) / donnees["count"]),
                "share": _pourcent(donnees["count"], total),
            }
            for methode, donnees in sorted(
                par_methode.items(), key=lambda item: (-item[1]["count"], item[0])
            )
        ],
        "formats": [
            {
                "format": format_,
                "count": donnees["count"],
                "share": _pourcent(donnees["count"], total),
            }
            for format_, donnees in sorted(
                par_format.items(), key=lambda item: (-item[1]["count"], item[0])
            )
        ],
        "timeline": [
            {
                "month": mois,
                "count": donnees["count"],
                "average_score": _arrondi(sum(donnees["scores"]) / donnees["count"]),
                "share": _pourcent(donnees["count"], total),
            }
            for mois, donnees in sorted(par_mois.items(), reverse=True)
        ],
    }


def kpis(session: Session) -> list[dict[str, Any]]:
    """Vue publique des 13 KPI."""
    return [kpi.vue() for kpi in calculer_kpis(session)]


# --- Besoins agrégés --------------------------------------------------------


def _priorite(priorites: list[GapPriority]) -> GapPriority:
    """Priorité la plus forte d'un ensemble."""
    for priorite in PRIORITES:
        if priorite in priorites:
            return priorite
    return GapPriority.LOW


def _tendances_par_competence(session: Session) -> dict[str, float]:
    """Variation moyenne du niveau par compétence, sur l'historique."""
    lignes = session.execute(
        select(
            Skill.code,
            SkillEstimateHistory.previous_level,
            SkillEstimateHistory.new_level,
        ).join(
            Skill,
            Skill.id == SkillEstimateHistory.skill_id,
        )
    ).all()
    totaux: dict[str, list[int]] = {}
    for code, previous_level, new_level in lignes:
        totaux.setdefault(code, []).append(new_level - previous_level)
    return {code: sum(valeurs) / len(valeurs) for code, valeurs in totaux.items() if valeurs}


def besoins_agreges(session: Session) -> list[dict[str, Any]]:
    """Besoins de formation agrégés, sans aucune donnée nominative.

    Une ligne décrit une compétence dans un département : combien de
    collaborateurs sont concernés, quel est l'écart moyen, quelle priorité et
    quelle tendance. Aucun nom, aucun e-mail, aucun identifiant.
    """
    lignes = session.execute(
        select(
            Skill.code,
            Skill.label,
            EmployeeProfile.department,
            SkillGap.gap,
            SkillGap.priority,
            SkillGap.recommended_formats,
            SkillGap.employee_id,
        )
        .join(Skill, SkillGap.skill_id == Skill.id)
        .join(EmployeeProfile, EmployeeProfile.employee_id == SkillGap.employee_id)
        .where(SkillGap.basis == GapBasis.VERIFIED)
    ).all()

    groupes: dict[tuple[str, str], dict[str, Any]] = {}
    for row in lignes:
        code = str(row[0])
        label = str(row[1])
        department = str(row[2])
        gap = int(row[3])
        priority = GapPriority(row[4])
        formats = list(row[5] or [])
        employee_id = str(row[6])
        cle = (code, department)
        groupe = groupes.setdefault(
            cle,
            {
                "skill": label,
                "department": department,
                "employees": set(),
                "gaps": [],
                "priorites": [],
                "formats": [],
            },
        )
        groupe["employees"].add(employee_id)
        groupe["gaps"].append(gap)
        groupe["priorites"].append(priority)
        for format in formats:
            if format not in groupe["formats"]:
                groupe["formats"].append(format)

    tendances = _tendances_par_competence(session)
    besoins: list[dict[str, Any]] = []
    for (code, _department), groupe in groupes.items():
        besoins.append(
            {
                "id": f"besoin-{code}-{len(besoins) + 1}",
                "skill": groupe["skill"],
                "department": groupe["department"],
                "employeesConcerned": len(groupe["employees"]),
                "averageGap": _arrondi(sum(groupe["gaps"]) / len(groupe["gaps"])),
                "priority": _priorite(groupe["priorites"]).value,
                "recommendedFormats": list(groupe["formats"])[:3],
                "trend": _arrondi(tendances.get(code, 0.0)),
            }
        )
    besoins.sort(key=lambda besoin: (-besoin["employeesConcerned"], besoin["skill"]))
    return besoins


# --- Tendances --------------------------------------------------------------


def _mois_precedents(nombre: int) -> list[tuple[int, int]]:
    """Les N derniers mois (année, mois), du plus ancien au plus récent."""
    reference = datetime.now(UTC).date().replace(day=1)
    mois: list[tuple[int, int]] = []
    annee = reference.year
    mois_courant = reference.month
    for _ in range(nombre):
        mois.append((annee, mois_courant))
        mois_courant -= 1
        if mois_courant == 0:
            mois_courant = 12
            annee -= 1
    return list(reversed(mois))


def _fin_du_mois(annee: int, mois: int) -> datetime:
    return datetime(
        annee,
        mois,
        calendar.monthrange(annee, mois)[1],
        23,
        59,
        59,
        tzinfo=UTC,
    )


def tendances(session: Session, mois: int = 6) -> list[dict[str, Any]]:
    """Niveaux atteints par compétence, mois par mois.

    Pour chaque mois, on retient le **dernier niveau observé** de chaque
    collaborateur, puis on en fait la moyenne : la série décrit le niveau
    atteint par l'équipe, jamais une personne.
    """
    lignes = session.execute(
        select(
            Skill.code,
            Skill.label,
            Skill.id,
            SkillEstimateHistory.employee_id,
            SkillEstimateHistory.at,
            SkillEstimateHistory.new_level,
        )
        .join(Skill, Skill.id == SkillEstimateHistory.skill_id)
        .order_by(SkillEstimateHistory.at)
    ).all()

    libelles: dict[str, str] = {}
    identifiants: dict[str, str] = {}
    observations: dict[tuple[str, str], list[tuple[datetime, int]]] = {}
    for row in lignes:
        code = str(row[0])
        libelles[code] = str(row[1])
        identifiants[code] = str(row[2])
        cle = (str(row[3]), str(row[2]))
        observations.setdefault(cle, []).append((row[4], int(row[5])))

    periodes = _mois_precedents(mois)
    series: list[dict[str, Any]] = []
    for code, libelle in libelles.items():
        competence = identifiants[code]
        points: list[dict[str, Any]] = []
        for annee, numero in periodes:
            limite = _fin_du_mois(annee, numero)
            niveaux = []
            for (_employe, skill_id), relevés in observations.items():
                if skill_id != competence:
                    continue
                connus = [niveau for moment, niveau in relevés if moment <= limite]
                if connus:
                    niveaux.append(connus[-1])
            if not niveaux:
                continue
            points.append(
                {
                    "month": MOIS_FR[numero - 1],
                    "level": _arrondi(sum(niveaux) / len(niveaux)),
                }
            )
        if points:
            series.append({"skill": libelle, "points": points})
    return series


# --- Exports RH simulés -----------------------------------------------------

TYPES_EXPORT = ("KPI", "NEEDS", "CERTIFICATIONS", "AUDIT")

LIBELLES_EXPORT = {
    "KPI": "Synthèse des 13 KPI",
    "NEEDS": "Besoins de formation agrégés",
    "CERTIFICATIONS": "Certificats délivrés par compétence",
    "AUDIT": "Journal d'audit anonymisé",
}

#: Seul le CSV est réellement produit par le serveur. Le PDF d'export
#: n'est pas implémenté : l'annoncer promettrait un fichier qui n'existe pas.
FORMATS_EXPORT = ("CSV",)


def _acteurs_anonymises(session: Session) -> dict[str, str]:
    """Remplace chaque compte par son rôle : l'export ne nomme personne."""
    acteurs: dict[str, str] = {}
    for utilisateur in session.scalars(select(User)).all():
        identifiant = utilisateur.email or ""
        if identifiant:
            acteurs[identifiant] = f"Compte {utilisateur.role.value}"
    return acteurs


def exports_disponibles(session: Session) -> list[dict[str, Any]]:
    """Exports RH proposés : aucun n'est nominatif."""
    catalogue = []
    for type_export in TYPES_EXPORT:
        catalogue.append(
            {
                "id": f"export-{type_export.lower()}",
                "type": type_export,
                "title": LIBELLES_EXPORT[type_export],
                "format": "CSV",
                "scope": "Organisation",
                "records": _nombre_enregistrements(session, type_export),
                "anonymised": True,
            }
        )
    return catalogue


def _nombre_enregistrements(session: Session, type_export: str) -> int:
    if type_export == "KPI":
        return len(DEFINITIONS_KPI)
    if type_export == "NEEDS":
        return len(besoins_agreges(session))
    if type_export == "CERTIFICATIONS":
        return session.scalar(select(func.count()).select_from(Certificate)) or 0
    return session.scalar(select(func.count()).select_from(AuditEntry)) or 0


def generer_export(session: Session, type_export: str) -> dict[str, Any]:
    """Produit un export RH **agrégé**, prêt à télécharger.

    Le journal d'audit est exporté **anonymisé** : les comptes y sont
    remplacés par leur rôle. Le journal nominatif reste réservé à
    l'administrateur.
    """
    if type_export not in TYPES_EXPORT:
        raise ValueError(f"Type d'export inconnu : {type_export}")

    if type_export == "KPI":
        entetes = ["Code", "Libellé", "Définition", "Valeur", "Cible", "Unité", "Sens"]
        lignes = [
            [
                kpi.code,
                kpi.label,
                kpi.definition,
                kpi.current,
                kpi.target,
                kpi.unit,
                kpi.direction,
            ]
            for kpi in calculer_kpis(session)
        ]
    elif type_export == "NEEDS":
        entetes = [
            "Compétence",
            "Département",
            "Collaborateurs concernés",
            "Écart moyen",
            "Priorité",
            "Formats recommandés",
            "Tendance",
        ]
        lignes = [
            [
                besoin["skill"],
                besoin["department"],
                besoin["employeesConcerned"],
                besoin["averageGap"],
                besoin["priority"],
                " · ".join(besoin["recommendedFormats"]),
                besoin["trend"],
            ]
            for besoin in besoins_agreges(session)
        ]
    elif type_export == "CERTIFICATIONS":
        entetes = ["Compétence", "Certificats délivrés"]
        lignes = [
            [libelle, int(total)]
            for libelle, total in session.execute(
                select(Certificate.skill_label, func.count()).group_by(Certificate.skill_label)
            ).all()
        ]
    else:
        entetes = ["Horodatage", "Acteur", "Action", "Cible", "Détail"]
        acteurs = _acteurs_anonymises(session)
        entrees = session.scalars(
            select(AuditEntry).order_by(AuditEntry.at.desc()).limit(500)
        ).all()
        lignes = [
            [
                entree.at.isoformat(),
                acteurs.get(entree.actor, entree.actor),
                entree.action,
                entree.target,
                entree.detail,
            ]
            for entree in entrees
        ]

    contenu = _vers_csv(entetes, lignes)
    return {
        "type": type_export,
        "title": LIBELLES_EXPORT[type_export],
        "format": "CSV",
        "scope": "Organisation",
        "records": len(lignes),
        "anonymised": True,
        "generated_at": datetime.now(UTC).isoformat(),
        "content": contenu,
    }


def _vers_csv(entetes: list[str], lignes: list[list[Any]]) -> str:
    """Sérialise un export en CSV (séparateur point-virgule, UTF-8)."""
    tampon = io.StringIO()
    redacteur = csv.writer(tampon, delimiter=";", lineterminator="\n")
    redacteur.writerow(entetes)
    for ligne in lignes:
        redacteur.writerow(ligne)
    return tampon.getvalue()


# --- Captures ---------------------------------------------------------------


def capturer_kpis(session: Session) -> KpiSnapshot:
    """Fige l'état des 13 KPI dans un horodatage."""
    instantane = KpiSnapshot(
        captured_at=datetime.now(UTC),
        payload=[kpi.vue() for kpi in calculer_kpis(session)],
    )
    session.add(instantane)
    session.commit()
    session.refresh(instantane)
    return instantane


def captures(session: Session, maximum: int = 30) -> list[KpiSnapshot]:
    """Dernières captures des KPI."""
    return list(
        session.scalars(
            select(KpiSnapshot).order_by(KpiSnapshot.captured_at.desc()).limit(maximum)
        ).all()
    )


def vue_capture(instantane: KpiSnapshot) -> dict[str, Any]:
    """Vue publique d'une capture."""
    return {
        "id": str(instantane.id),
        "captured_at": instantane.captured_at,
        "payload": list(instantane.payload or []),
    }

"""Évaluation et certification côté serveur.

Le serveur est l'autorité du domaine Évaluation :

- l'employé choisit sa méthode **après** la fin de la formation ;
- le document de l'épreuve est construit à partir du parcours réellement
  suivi (jamais d'un gabarit générique) ;
- la correction est un port fidèle de l'agent du frontend : mêmes pondérations,
  mêmes seuils, mêmes règles éliminatoires ;
- le score est une **moyenne pondérée sur 100**, comparée au seuil du
  programme (`program.completion.passScore`) ;
- un certificat n'existe qu'après une réussite ; un échec ouvre une
  remédiation **non bloquante** et laisse la main pour une relecture avec
  une autre méthode ;
- le résultat est réinjecté dans la collecte permanente.
"""

import math
import re
import unicodedata
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    AgentRun,
    Certificate,
    CollectionEvent,
    DataSource,
    Evaluation,
    EvaluationRecord,
    Evidence,
    Program,
    Remediation,
    Skill,
    SkillEstimate,
    SkillEstimateHistory,
    SkillGap,
    TrainingRequest,
)
from app.models.enums import (
    AppNotificationType,
    CollectionEventType,
    CollectionSource,
    DataSourceStatus,
    EvaluationMethod,
    EvaluationOrigin,
    EvaluationStatus,
    GapLifecycle,
    RemediationStatus,
    SkillChangeCause,
    SkillSource,
    TrainingRequestStatus,
)
from app.services import analysis, audit, examination, notifications, training
from app.services.evaluation_content import build_evaluation_document, program_topics
from app.services.profile import (
    chemin_transfert_ia,
    consentement_ia,
    transfert_ia_autorise,
)

# Libellés français des méthodes, repris du contrat frontend.
LIBELLES_METHODES: dict[str, str] = {
    EvaluationMethod.KNOWLEDGE_TEST.value: "Test de connaissances",
    EvaluationMethod.TECHNICAL_CHALLENGE.value: "Épreuve technique",
    EvaluationMethod.CASE_ANALYSIS.value: "Analyse de cas",
    EvaluationMethod.PROFESSIONAL_DOSSIER.value: "Dossier professionnel",
    EvaluationMethod.DEFENSE_INTERVIEW.value: "Soutenance professionnelle",
}

LIBELLES_KIND = {
    "FOND": "Fondamental",
    "RELANCE": "Relance",
    "CONTRE_EXEMPLE": "Contre-exemple",
    "SITUATION": "Situation",
}

_SEPARATEUR = re.compile(r"[^a-z0-9]+")


class EvaluationNotAllowed(Exception):
    """L'épreuve ne peut pas être ouverte dans l'état courant."""


class UnknownEvaluation(Exception):
    """L'épreuve n'existe pas."""


class NotEvaluationOwner(Exception):
    """L'épreuve appartient à un autre collaborateur."""


class InvalidTransition(Exception):
    """L'action demandée n'est pas possible dans l'état courant."""


class NoRecord(Exception):
    """L'épreuve n'a pas encore été corrigée."""


class CompositionRefusee(Exception):
    """Le domaine refuse une composition ou un dossier proposé par un agent.

    Le code est stable : il est journalisé et renvoyé à l'interface, sans
    aucun contenu. Le domaine n'est **pas** modifié : l'épreuve et le
    certificat restent exactement ce qu'ils étaient.
    """

    #: Code stable de la cause du refus.
    code: str = "COMPOSITION_REFUSEE"

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def _now() -> datetime:
    return datetime.now(UTC)


def normalise(value: str) -> str:
    """Minuscules sans accent, pour comparer des formulations libres."""
    decompose = unicodedata.normalize("NFD", value.lower())
    return "".join(caractere for caractere in decompose if not unicodedata.combining(caractere))


def words(value: str) -> list[str]:
    """Mots significatifs d'un texte (plus de quatre lettres)."""
    return [mot for mot in _SEPARATEUR.split(normalise(value)) if len(mot) > 4]


def coverage(text: str, themes: list[str]) -> float:
    """Part des thèmes attendus réellement couverts par un texte."""
    if not text or not themes:
        return 0.0
    haystack = normalise(text)
    hits = 0
    for theme in themes:
        tokens = words(theme)
        if not tokens:
            if normalise(theme) in haystack:
                hits += 1
            continue
        if any(token in haystack for token in tokens):
            hits += 1
    return hits / len(themes)


def _round(value: float) -> int:
    """Note sur 100, bornée, comme dans le frontend."""
    return round(max(0.0, min(100.0, value)))


def _arrondi_une(valeur: float) -> float:
    """Arrondi au dixième, comme dans le frontend."""
    return math.floor(valeur * 10 + 0.5) / 10


# --- Correction ------------------------------------------------------------


def knowledge_ratio(question: dict[str, Any], answer: Any) -> float:
    """Ratio de réussite d'une question du test de connaissances.

    Règle unique partagée par la correction et le contrôle des questions
    éliminatoires : les deux ne peuvent pas diverger.
    """
    type_question = question.get("type")
    if type_question in ("QCM", "TRUE_FALSE", "SCENARIO"):
        picked = list(answer) if isinstance(answer, list) else []
        attendus = list(question.get("correctIndexes") or [])
        ok = len(picked) == len(attendus) and all(value in attendus for value in picked)
        return 1.0 if ok else 0.0
    if type_question == "MULTI":
        picked = list(answer) if isinstance(answer, list) else []
        attendus = list(question.get("correctIndexes") or [])
        hits = sum(1 for value in picked if value in attendus)
        wrong = len(picked) - hits
        return max(0.0, (hits - wrong) / max(1, len(attendus)))
    text = answer if isinstance(answer, str) else ""
    # Règle affichée dans l'épreuve : une réponse non justifiée (aucune notion
    # attendue réellement couverte) ne rapporte aucun point.
    covered = coverage(text, words(question.get("explanation", ""))[:8])
    if len(text.strip()) < 40:
        return 0.0
    return covered if covered >= 0.25 else 0.0


def correct_knowledge_test(
    document: dict[str, Any], answers: dict[str, Any]
) -> list[dict[str, Any]]:
    """Examen écrit : QCM exact, multi partiel, questions ouvertes par mots-clés."""
    resultats = []
    for section in document.get("sections", []):
        earned = 0.0
        maximum = 0
        notes: list[str] = []
        for question in section.get("questions", []):
            maximum += int(question.get("points") or 0)
            ratio = knowledge_ratio(question, answers.get(question["id"]))
            earned += int(question.get("points") or 0) * ratio
            if ratio < 0.7:
                notes.append(question.get("explanation", ""))
        uniques = list(dict.fromkeys(notes))
        resultats.append(
            {
                "id": section["id"],
                "label": section["title"],
                "weight": maximum,
                "earned": _arrondi_une(earned),
                "max": maximum,
                "comment": (
                    "Section maîtrisée : aucune erreur significative."
                    if not uniques
                    else f"Points à revoir : {' · '.join(uniques[:2])}"
                ),
            }
        )
    return resultats


def correct_technical_challenge(
    document: dict[str, Any], answers: dict[str, Any]
) -> list[dict[str, Any]]:
    """Épreuve technique : critères vérifiés, critère éliminatoire, note d'exécution."""
    resultats = []
    for task in document.get("tasks", []):
        answer = answers.get(task["id"])
        checked = list(answer) if isinstance(answer, list) else []
        criteres = list(task.get("successCriteria") or [])
        blocking = list(task.get("blockingCriteria") or [])
        missing = [index for index in blocking if index not in checked]
        blocking_satisfied = not missing
        hint_used = f"{task['id']}::hint" in answers
        # Les indices sont annoncés comme réduisant le score de la tâche.
        ratio = (
            (len(checked) / max(1, len(criteres))) * (0.9 if hint_used else 1.0)
            if blocking_satisfied
            else 0.0
        )
        points = int(task.get("points") or 0)
        earned = points * ratio
        note = answers.get(f"{task['id']}::note")
        log = answers.get(f"{task['id']}::log")
        if not blocking_satisfied:
            comment = (
                "Critère éliminatoire non satisfait : "
                + " · ".join(criteres[index] for index in missing if index < len(criteres))
                + ". La tâche est invalidée."
            )
        elif hint_used:
            comment = "Tâche conforme, mais un indice a été utilisé : score réduit."
        elif ratio >= 0.8:
            comment = "Tâche conforme, résultat reproductible."
        else:
            manquant = [label for index, label in enumerate(criteres) if index not in checked]
            comment = f"Critères manquants : {' · '.join(manquant[:2])}"
        resultats.append(
            {
                "id": task["id"],
                "label": task["title"],
                "weight": points,
                "earned": _arrondi_une(earned),
                "max": points,
                "comment": comment,
                "evidence": "\n".join(
                    value for value in (note, log) if isinstance(value, str) and value.strip()
                ),
            }
        )
    return resultats


def correct_case_analysis(
    document: dict[str, Any], answers: dict[str, Any]
) -> list[dict[str, Any]]:
    """Analyse de cas : raisonnement évalué thème par thème."""
    resultats = []
    for question in document.get("questions", []):
        answer = answers.get(question["id"])
        text = answer if isinstance(answer, str) else ""
        themes = list(question.get("expectedThemes") or [])
        couvert = coverage(text, themes)
        # Seuil identique à celui affiché dans l'épreuve (60 caractères). En
        # dessous, ou sans aucun thème attendu couvert, la réponse ne rapporte
        # aucun point : une absence de raisonnement n'est pas une réponse
        # partielle.
        ratio = 0.0 if len(text.strip()) < 60 or couvert < 0.25 else min(1.0, 0.3 + 0.7 * couvert)
        points = int(question.get("points") or 0)
        resultats.append(
            {
                "id": question["id"],
                "label": question["prompt"],
                "weight": points,
                "earned": _arrondi_une(points * ratio),
                "max": points,
                "comment": (
                    "Raisonnement structuré, faits et hypothèses distingués."
                    if ratio >= 0.8
                    else f"Thèmes attendus non couverts : {' · '.join(themes)}"
                ),
            }
        )
    return resultats


def correct_professional_dossier(
    document: dict[str, Any], answers: dict[str, Any]
) -> list[dict[str, Any]]:
    """Dossier professionnel : dépôt pondéré + entretien de vérification."""
    exigences = []
    for requirement in document.get("requirements", []):
        answer = answers.get(requirement["id"])
        text = answer if isinstance(answer, str) else ""
        present = len(text.strip()) >= 30
        ratio = (
            min(
                1.0,
                0.7 + 0.3 * coverage(text, words(requirement.get("description", ""))),
            )
            if present
            else 0.0
        )
        if present:
            comment = (
                "Exigence obligatoire couverte."
                if requirement.get("mandatory")
                else "Exigence complémentaire couverte."
            )
        else:
            comment = (
                "Exigence obligatoire absente : dossier incomplet."
                if requirement.get("mandatory")
                else "Exigence complémentaire absente."
            )
        poids = int(requirement.get("weight") or 0)
        exigences.append(
            {
                "id": requirement["id"],
                "label": requirement["label"],
                # Seules les deux synthèses pondérées comptent dans le score.
                "weight": 0,
                "earned": _arrondi_une(poids * ratio),
                "max": poids,
                "comment": comment,
            }
        )

    entretien = []
    for index, question in enumerate(document.get("defenseQuestions", [])):
        answer = answers.get(question["id"])
        text = answer if isinstance(answer, str) else ""
        themes = list(question.get("expectedThemes") or [])
        ratio = 0.0 if len(text.strip()) < 40 else min(1.0, 0.4 + 0.6 * coverage(text, themes))
        maximum = 10 if index == 0 else 5
        entretien.append(
            {
                "id": question["id"],
                "label": f"Entretien : {question['prompt']}",
                # Ligne de détail : seule la synthèse « dossier-defense » (15 %)
                # compte.
                "weight": 0,
                "earned": _arrondi_une(maximum * ratio),
                "max": maximum,
                "comment": (
                    "Paternité et maîtrise confirmées."
                    if ratio >= 0.8
                    else "Réponse trop générale : la maîtrise du dossier n’est pas démontrée."
                ),
            }
        )

    dossier_max = sum(item["max"] for item in exigences)
    dossier_earned = sum(item["earned"] for item in exigences)
    dossier_percent = 0.0 if dossier_max == 0 else (dossier_earned / dossier_max) * 100
    entretien_max = sum(item["max"] for item in entretien)
    entretien_earned = sum(item["earned"] for item in entretien)
    entretien_percent = 0.0 if entretien_max == 0 else (entretien_earned / entretien_max) * 100

    return [
        *exigences,
        {
            "id": "dossier-global",
            "label": "Dossier complet (pondération 85 %)",
            "weight": 85,
            "earned": _arrondi_une(dossier_percent * 0.85),
            "max": 85,
            "comment": (
                "Dossier autonome et reproductible."
                if dossier_percent >= 80
                else "Le dossier ne permet pas encore une reprise par un pair."
            ),
        },
        {
            "id": "dossier-defense",
            "label": "Entretien de vérification (15 %)",
            "weight": 15,
            "earned": _arrondi_une(entretien_percent * 0.15),
            "max": 15,
            "comment": (
                "Le candidat sait défendre ses choix."
                if entretien_percent >= 70
                else "Les choix du dossier ne sont pas suffisamment justifiés à l’oral."
            ),
        },
    ]


def correct_defense_interview(
    document: dict[str, Any], answers: dict[str, Any]
) -> list[dict[str, Any]]:
    """Soutenance : couverture des thèmes, relances, contre-exemples, drapeaux rouges."""
    resultats = []
    for question in document.get("questions", []):
        answer = answers.get(question["id"])
        text = answer if isinstance(answer, str) else ""
        red_flag = is_red_flag(text)
        themes = list(question.get("expectedThemes") or [])
        # Un fond de réponse hors sujet ne vaut pas de point : la maîtrise doit
        # être démontrée, pas affirmée.
        if red_flag or coverage(text, themes) < 0.25:
            ratio = 0.0
        else:
            ratio = min(1.0, 0.25 + 0.75 * coverage(text, themes))
        points = int(question.get("points") or 0)
        kind = question.get("kind", "FOND")
        if red_flag:
            drapeaux = list(question.get("redFlags") or [])
            suffix = f" Signaux attendus : {' · '.join(drapeaux[:2])}." if drapeaux else ""
            comment = f"Réponse insuffisante : le jury ne peut pas conclure à la maîtrise.{suffix}"
        elif ratio >= 0.8:
            comment = "Réponse étayée, limites reconnues."
        else:
            comment = "Réponse partielle : notions attendues non explicitées."
        resultats.append(
            {
                "id": question["id"],
                "label": f"{LIBELLES_KIND.get(kind, kind)} — {question['prompt']}",
                "weight": 0,
                "earned": _arrondi_une(points * ratio),
                "max": points,
                "comment": comment,
            }
        )

    maximum = sum(item["max"] for item in resultats)
    earned = sum(item["earned"] for item in resultats)
    return [
        *resultats,
        {
            "id": "defense-global",
            "label": "Grille d’entretien normalisée",
            "weight": 100,
            "earned": _arrondi_une((earned / max(1, maximum)) * 100),
            "max": 100,
            "comment": "Synthèse du jury sur l’ensemble de l’entretien.",
        },
    ]


def correct(
    method: EvaluationMethod, document: dict[str, Any], answers: dict[str, Any]
) -> list[dict[str, Any]]:
    """Correction adaptée à la méthode : jamais un gabarit commun."""
    if method == EvaluationMethod.KNOWLEDGE_TEST:
        return correct_knowledge_test(document, answers)
    if method == EvaluationMethod.TECHNICAL_CHALLENGE:
        return correct_technical_challenge(document, answers)
    if method == EvaluationMethod.CASE_ANALYSIS:
        return correct_case_analysis(document, answers)
    if method == EvaluationMethod.PROFESSIONAL_DOSSIER:
        return correct_professional_dossier(document, answers)
    if method == EvaluationMethod.DEFENSE_INTERVIEW:
        return correct_defense_interview(document, answers)
    return []


def is_red_flag(text: str) -> bool:
    """Réponse de non-maîtrise : trop courte, ou aveu d'ignorance.

    Le texte est normalisé (accents retirés) : « aucune idée » doit être
    détecté comme « je ne sais pas ».
    """
    flat = normalise(text)
    return (
        len(flat.strip()) < 30
        or "je ne sais pas" in flat
        or "aucune idee" in flat
        or "aucune connaissance" in flat
    )


def blocking_failures(
    method: EvaluationMethod, document: dict[str, Any], answers: dict[str, Any]
) -> list[str]:
    """Exigences éliminatoires violées : elles invalident l'épreuve.

    L'exigence est **déclarée** dans le document (drapeau `critical`,
    `mandatory`, `blockingCriteria`, `blocking`) : elle n'est jamais déduite
    d'une position supposée.
    """
    failures: list[str] = []

    if method == EvaluationMethod.KNOWLEDGE_TEST:
        for section in document.get("sections", []):
            for question in section.get("questions", []):
                if question.get("critical") is not True:
                    continue
                if knowledge_ratio(question, answers.get(question["id"])) < 0.7:
                    failures.append(f"Question éliminatoire non maîtrisée : {question['prompt']}")

    if method == EvaluationMethod.PROFESSIONAL_DOSSIER:
        for requirement in document.get("requirements", []):
            if not requirement.get("mandatory"):
                continue
            answer = answers.get(requirement["id"])
            text = answer if isinstance(answer, str) else ""
            if len(text.strip()) < 30:
                failures.append(f"Exigence obligatoire absente : {requirement['label']}")

    if method == EvaluationMethod.TECHNICAL_CHALLENGE:
        for task in document.get("tasks", []):
            answer = answers.get(task["id"])
            checked = list(answer) if isinstance(answer, list) else []
            criteres = list(task.get("successCriteria") or [])
            missing = [
                index for index in (task.get("blockingCriteria") or []) if index not in checked
            ]
            if missing:
                labels = [criteres[index] for index in missing if index < len(criteres)]
                suffix = f" : {' · '.join(labels)}" if labels else ""
                failures.append(
                    f"Critère éliminatoire non satisfait pour la tâche « {task['title']} »{suffix}."
                )

    if method == EvaluationMethod.DEFENSE_INTERVIEW:
        for question in document.get("questions", []):
            if question.get("blocking") is not True:
                continue
            answer = answers.get(question["id"])
            text = answer if isinstance(answer, str) else ""
            # Une réponse longue reste insuffisante si elle ne démontre aucune
            # des notions attendues. La longueur ne neutralise jamais une règle
            # éliminatoire.
            themes = list(question.get("expectedThemes") or [])
            if is_red_flag(text) or coverage(text, themes) < 0.25:
                failures.append(
                    f"Maîtrise non démontrée sur une question fondamentale : {question['prompt']}"
                )

    return failures


def level_after(program: dict[str, Any], score: float, decision: str) -> int:
    """Niveau atteint après l'épreuve.

    Une réussite vaut la progression complète de l'écart ; un échec n'en vaut
    que la moitié.
    """
    span = int(program["levelTo"]) - int(program["levelFrom"])
    gain = span * (score / 100) if decision == "REUSSI" else span * (score / 100) * 0.5
    return _round(int(program["levelFrom"]) + gain)


def recommendations(
    program: dict[str, Any], decision: str, gaps: list[str]
) -> list[dict[str, Any]]:
    """Recommandation suivante : approfondir après une réussite, remédier après un échec."""
    if decision == "REUSSI":
        return [
            {
                "title": f"Approfondir {program['skillLabel']} sur un cas plus complexe",
                "skillCode": program["skillCode"],
                "skillLabel": program["skillLabel"],
                "reason": (
                    "La maîtrise est démontrée sur le périmètre de la formation. "
                    "Un cas plus complexe consoliderait le niveau atteint."
                ),
                "formats": ["PROJECT", "SIMULATION"],
                "estimatedHours": 12,
                "levelFrom": program["levelTo"],
                "levelTo": min(100, int(program["levelTo"]) + 10),
            }
        ]
    raison = (
        f"Points faibles identifiés : {' · '.join(gaps[:2])}. "
        "Une nouvelle formation est nécessaire avant un nouveau passage."
        if gaps
        else "Le seuil de réussite n’est pas atteint. Une nouvelle formation est nécessaire."
    )
    return [
        {
            "title": f"Remédiation ciblée — {program['skillLabel']}",
            "skillCode": program["skillCode"],
            "skillLabel": program["skillLabel"],
            "reason": raison,
            "formats": [program["format"], "PRACTICAL"],
            "estimatedHours": max(6, round(float(program["estimatedHours"]) * 0.6)),
            "levelFrom": program["levelFrom"],
            "levelTo": program["levelTo"],
        }
    ]


# --- Lecture ----------------------------------------------------------------


def evaluation(session: Session, evaluation_id: uuid.UUID) -> Evaluation:
    """Épreuve d'évaluation."""
    item = session.get(Evaluation, evaluation_id)
    if item is None:
        raise UnknownEvaluation()
    return item


def evaluation_du_collaborateur(
    session: Session, evaluation_id: uuid.UUID, employee_id: str
) -> Evaluation:
    """Épreuve appartenant au collaborateur connecté."""
    item = evaluation(session, evaluation_id)
    if item.employee_id != employee_id:
        raise NotEvaluationOwner()
    return item


def record_de_evaluation(session: Session, evaluation_id: uuid.UUID) -> EvaluationRecord | None:
    """Correction enregistrée pour une épreuve."""
    return session.scalar(
        select(EvaluationRecord).where(EvaluationRecord.evaluation_id == evaluation_id)
    )


def certificats_du_collaborateur(session: Session, employee_id: str) -> list[Certificate]:
    """Certificats du collaborateur connecté."""
    return list(
        session.scalars(
            select(Certificate)
            .where(Certificate.employee_id == employee_id)
            .order_by(Certificate.issued_at.desc())
        ).all()
    )


def remediations_du_collaborateur(session: Session, employee_id: str) -> list[Remediation]:
    """Remédiations du collaborateur connecté."""
    return list(
        session.scalars(
            select(Remediation)
            .where(Remediation.employee_id == employee_id)
            .order_by(Remediation.created_at.desc())
        ).all()
    )


def resultats_de_l_equipe(
    session: Session, employee_ids: list[str] | None = None
) -> list[tuple[Evaluation, EvaluationRecord | None]]:
    """Épreuves et corrections des collaborateurs indiqués.

    `employee_ids` restreint la projection à l'équipe de l'encadrant. Sans
    équipe fournie, la projection est complète (usage interne). La correction
    est jointe à l'épreuve : l'encadrant lit le résultat de son équipe sans
    passer par un endpoint réservé au collaborateur.
    """
    requete = select(Evaluation)
    if employee_ids is not None:
        requete = requete.where(Evaluation.employee_id.in_(employee_ids))
    epreuves = list(session.scalars(requete.order_by(Evaluation.created_at.desc())).all())
    if not epreuves:
        return []
    corrections = {
        record.evaluation_id: record
        for record in session.scalars(
            select(EvaluationRecord).where(
                EvaluationRecord.evaluation_id.in_([item.id for item in epreuves])
            )
        ).all()
    }
    return [(item, corrections.get(item.id)) for item in epreuves]


# --- Cycle de vie -----------------------------------------------------------


def _programme(session: Session, request_id: uuid.UUID) -> Program:
    program = session.scalar(select(Program).where(Program.request_id == request_id))
    if program is None:
        raise InvalidTransition()
    return program


def _contenu_programme(program: Program) -> dict[str, Any]:
    contenu = dict(program.content)
    contenu.setdefault("format", program.format.value)
    contenu.setdefault("completion", dict(program.completion))
    return contenu


def can_evaluate(request: TrainingRequest) -> tuple[bool, str]:
    """Une évaluation ne s'ouvre qu'après la fin réelle de la formation."""
    if request.status != TrainingRequestStatus.COMPLETED:
        return (
            False,
            "L’évaluation est accessible uniquement après la fin complète de la formation.",
        )
    if request.certificate_id is not None:
        return (
            False,
            "Un certificat a déjà été délivré pour cette formation : aucune "
            "nouvelle évaluation n’est nécessaire.",
        )
    return True, ""


def ouvrir_evaluation(
    session: Session,
    *,
    request_id: uuid.UUID,
    employee_id: str,
    method: EvaluationMethod,
    donnees_reelles: bool = True,
) -> Evaluation:
    """Ouvre une épreuve à partir du parcours réellement suivi.

    La méthode est choisie par le collaborateur **après** la formation.

    L'épreuve est d'abord construite par le serveur : c'est le filet de
    sécurité, et son barème est définitif. Si l'agent peut composer — accord
    de transfert IA donné, questions ouvertes à composer, transfert réel
    autorisé — le travail est déposé dans la file et l'épreuve passe en
    `GENERATION` ; elle n'est servie qu'une fois la composition **validée
    par le serveur**, ou, si l'agent ne produit rien, une fois le repli
    déterministe **explicite**.

    `donnees_reelles` vaut `True` par défaut : une charge utile est présumée
    contenir des données personnelles tant qu'elle ne déclare pas le
    contraire. Quand il est vrai et que le transfert réel est bloqué — la
    rétention zéro du compte fournisseur n'est pas prouvée — l'épreuve est
    servie **directement** par les règles du serveur : on ne dépose pas un
    travail qui ne peut aboutir.
    """
    request = training.demande_du_collaborateur(session, request_id, employee_id)
    autorise, raison = can_evaluate(request)
    if not autorise:
        raise EvaluationNotAllowed(raison)

    program = _programme(session, request.id)
    contenu = _contenu_programme(program)
    document = build_evaluation_document(contenu, method)

    if "durationMinutes" in document:
        duration = int(document["durationMinutes"])
    else:
        # Un dossier professionnel se produit sur plusieurs jours.
        duration = int(document.get("submissionDays") or 1) * 8 * 60

    nombre = session.scalar(
        select(func.count()).select_from(Evaluation).where(Evaluation.request_id == request.id)
    )
    item = Evaluation(
        request_id=request.id,
        employee_id=employee_id,
        method=method,
        status=EvaluationStatus.GENERATION,
        document=document,
        answers={},
        duration_minutes=max(1, duration),
        opened_at=_now(),
        origin=EvaluationOrigin.DETERMINISTE,
    )
    session.add(item)
    session.flush()
    request.evaluation_id = item.id

    #: La composition par l'agent n'a lieu que si l'accord de transfert IA
    #: est donné, qu'il reste des questions ouvertes à composer, et que le
    #: transfert de données réelles est autorisé. Sans accord, l'épreuve
    #: reste celle des règles du serveur : c'est une evaluation valide, pas
    #: une dégradation.
    composable = bool(examination.catalogue_composable(document))
    accord = consentement_ia(session, employee_id)
    transfert_autorise = (
        True if not donnees_reelles else transfert_ia_autorise(session, employee_id)
    )
    depose = False
    if composable and accord and transfert_autorise:
        from app.agents import examiner

        examiner.deposer_composition(
            session,
            evaluation=item,
            programme=contenu,
            donnees_reelles=donnees_reelles,
        )
        depose = True

    if depose:
        notifications.notifier(
            session,
            employee_id=employee_id,
            type=AppNotificationType.EVALUATION_READY,
            title=f"Épreuve en préparation : {LIBELLES_METHODES[method.value]}",
            message=(
                f"La composition de l'épreuve est confiée à l'agent, à partir du "
                f"parcours {program.title}. Le barème et la correction restent "
                "ceux du serveur."
            ),
            audience=["EMPLOYEE"],
            link=f"/app/evaluations/{request.id}",
        )
    else:
        item.status = EvaluationStatus.PRETE
        if composable and accord and not transfert_autorise:
            #: Le transfert est bloqué : le collaborateur doit le savoir, et
            #: savoir que son épreuve n'est pas dégradée pour autant.
            message = (
                f"{LIBELLES_METHODES[method.value]} généré depuis le parcours "
                f"{program.title} ({len(program_topics(contenu))} sujets travaillés). "
                f"Durée indicative : {duration // 60} min. La composition par "
                "l'agent n'a pas été engagée : le transfert de données vers le "
                "fournisseur IA (Groq, hors UE) reste bloqué. Épreuve servie "
                "selon les règles du serveur : barème et correction inchangés."
            )
        else:
            message = (
                f"{LIBELLES_METHODES[method.value]} généré depuis le parcours "
                f"{program.title} ({len(program_topics(contenu))} sujets travaillés). "
                f"Durée indicative : {duration // 60} min. Épreuve selon les règles "
                "du serveur : barème et correction inchangés."
            )
        notifications.notifier(
            session,
            employee_id=employee_id,
            type=AppNotificationType.EVALUATION_READY,
            title=f"Épreuve prête : {LIBELLES_METHODES[method.value]}",
            message=message,
            audience=["EMPLOYEE"],
            link=f"/app/evaluations/{request.id}",
        )

    audit.journaliser(
        session,
        actor="Agent d’évaluation et de certification",
        action="Génération d’évaluation",
        target=str(item.id),
        detail=(
            f"{LIBELLES_METHODES[method.value]} depuis le parcours "
            f"{program.title} (tentative {int(nombre or 0) + 1}) — "
            f"composition confiée à l'agent : {depose}."
        ),
        employee_id=employee_id,
    )
    session.commit()
    session.refresh(item)
    return item


# --- Composition par un agent ------------------------------------------------


def _modele_de(session: Session, run_id: uuid.UUID | None) -> str | None:
    """Modèle **réellement** utilisé par l'exécution d'agent.

    C'est la base qui l'a produit qui le dit : l'interface ne recompose
    jamais un nom de modèle.
    """
    if run_id is None:
        return None
    run = session.get(AgentRun, run_id)
    return run.model if run is not None else None


def appliquer_composition(
    session: Session,
    *,
    evaluation_id: uuid.UUID,
    composition: dict[str, Any],
    run_id: uuid.UUID,
) -> Evaluation:
    """Applique la composition d'un agent à l'épreuve visée.

    La composition a déjà passé le **schéma strict**. Elle est ici soumise
    aux **invariants du domaine** : couverture exacte du catalogue, item
    inconnu, item dupliqué, situation ou corrigé manquant.

    Le barème n'est **jamais** touché : l'assemblage reprend chaque champ de
    correction du document du serveur, tel quel. Une composition refusée
    laisse l'épreuve déterministe exactement telle qu'elle était.
    """
    item = session.get(Evaluation, evaluation_id)
    if item is None:
        raise UnknownEvaluation()
    if item.status not in (EvaluationStatus.GENERATION, EvaluationStatus.PRETE):
        raise CompositionRefusee(
            "L’épreuve a déjà été commencée : sa composition n’est plus modifiable.",
            code="EPREUVE_COMMENCEE",
        )

    document = dict(item.document or {})
    catalogue = examination.catalogue_composable(document)
    if not catalogue:
        raise CompositionRefusee(
            "L’épreuve ne comporte aucune question ouverte à composer.",
            code="AUCUN_ITEM_COMPOSABLE",
        )

    composes = examination.valider_composition(composition, catalogue)
    nouveau = examination.assembler_document(
        document,
        composes,
        origine=EvaluationOrigin.AGENT.value,
        modele=_modele_de(session, run_id),
        genere_le=_now().isoformat(),
    )

    item.document = nouveau
    item.origin = EvaluationOrigin.AGENT
    item.generator_run_id = run_id
    item.status = EvaluationStatus.PRETE

    notifications.notifier(
        session,
        employee_id=item.employee_id,
        type=AppNotificationType.EVALUATION_READY,
        title=f"Épreuve prête : {LIBELLES_METHODES[item.method.value]}",
        message=(
            f"Mises en situation et corrigés composés par l’agent sur "
            f"{len(composes)} question(s) ouverte(s). Le barème et la correction "
            "restent ceux du serveur."
        ),
        audience=["EMPLOYEE"],
        link=f"/app/evaluations/{item.request_id}",
    )
    audit.journaliser(
        session,
        actor="Agent évaluateur (composition de l’épreuve)",
        action="Composition d’épreuve",
        target=str(item.id),
        detail=(
            f"{len(composes)} question(s) ouverte(s) composée(s) — barème et correction inchangés."
        ),
        employee_id=item.employee_id,
    )
    return item


def preparer_evaluation_deterministe(
    session: Session,
    *,
    evaluation_id: uuid.UUID,
    motif: str,
) -> Evaluation:
    """Sert l'épreuve des règles du serveur, quand l'agent n'a rien produit.

    Le repli est **explicite** : l'épreuve est préparée, son origine reste
    `DETERMINISTE`, et le collaborateur en est informé. Rien n'est jamais
    présenté comme produit par un agent qui n'a rien produit.
    """
    item = session.get(Evaluation, evaluation_id)
    if item is None:
        raise UnknownEvaluation()
    if item.status != EvaluationStatus.GENERATION:
        return item

    item.status = EvaluationStatus.PRETE
    item.origin = EvaluationOrigin.DETERMINISTE

    notifications.notifier(
        session,
        employee_id=item.employee_id,
        type=AppNotificationType.EVALUATION_READY,
        title=f"Épreuve prête : {LIBELLES_METHODES[item.method.value]}",
        message=(
            "L’agent n’a pas produit de composition (motif : "
            f"{motif}). L’épreuve est servie selon les règles du serveur : "
            "barème et correction inchangés."
        ),
        audience=["EMPLOYEE"],
        link=f"/app/evaluations/{item.request_id}",
    )
    audit.journaliser(
        session,
        actor="Serveur (repli explicite)",
        action="Épreuve servie sans composition d’agent",
        target=str(item.id),
        detail=f"Motif : {motif}.",
        employee_id=item.employee_id,
    )
    return item


# --- Relecture des réponses libres -------------------------------------------

#: Longueur maximale d'une question transmise au relecteur.
MAX_INTITULE_RELECTURE = 600

#: Longueur maximale d'une réponse transmise au relecteur, par item.
MAX_REPONSE_RELECTURE = 6_000


def _forme_de_comparaison(texte: str) -> str:
    """Forme de comparaison : casse, accents et espaces normalisés.

    Un extrait cité avec une ponctuation différente reste un extrait
    **présent** dans la réponse. Ce qui n'y est pas — un mot inventé, un
    fait absent — ne passe pas.
    """
    sans_accents = unicodedata.normalize("NFKD", texte or "")
    sans_accents = "".join(c for c in sans_accents if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sans_accents).strip().lower()


def items_libres(
    document: dict[str, Any], answers: dict[str, Any]
) -> list[dict[str, Any]]:
    """Items dont la réponse est **libre**, et qui peuvent donc être relus.

    Les questions à choix en sont exclues : leur correction est entièrement
    automatique, et il n'y a rien à relire dans un choix d'option.

    Chaque item porte ce que l'agent doit lire : la question posée, les
    notions attendues par le serveur, et **le texte même de la réponse**.
    """
    items: list[dict[str, Any]] = []

    def _ajouter(
        identifiant: Any,
        question: Any,
        attendu: list[Any],
        reponse: Any,
    ) -> None:
        texte = reponse if isinstance(reponse, str) else ""
        if not texte.strip():
            return
        identifiant = str(identifiant or "")
        if not identifiant:
            return
        items.append(
            {
                "id": identifiant,
                "question": str(question or "")[:MAX_INTITULE_RELECTURE],
                "attendu": [
                    str(notion)[:200]
                    for notion in (attendu or [])
                    if str(notion or "").strip()
                ][:8],
                "reponse": texte[:MAX_REPONSE_RELECTURE],
            }
        )

    for section in document.get("sections", []):
        for question in section.get("questions", []):
            if question.get("type") in examination.TYPES_FERMES:
                continue
            _ajouter(
                question.get("id"),
                question.get("prompt"),
                [question.get("explanation")],
                answers.get(question.get("id")),
            )

    for task in document.get("tasks", []):
        for suffixe, libelle in (
            ("::note", "note de réalisation"),
            ("::log", "journal des commandes"),
        ):
            _ajouter(
                f"{task.get('id')}{suffixe}",
                f"{task.get('title')} — {libelle}",
                list(task.get("successCriteria") or []),
                answers.get(f"{task.get('id')}{suffixe}"),
            )

    for question in document.get("questions", []):
        _ajouter(
            question.get("id"),
            question.get("prompt"),
            list(question.get("expectedThemes") or []),
            answers.get(question.get("id")),
        )

    for requirement in document.get("requirements", []):
        _ajouter(
            requirement.get("id"),
            requirement.get("label"),
            [requirement.get("description")],
            answers.get(requirement.get("id")),
        )

    for question in document.get("defenseQuestions", []):
        _ajouter(
            question.get("id"),
            question.get("prompt"),
            list(question.get("expectedThemes") or []),
            answers.get(question.get("id")),
        )

    return items


def valider_relecture(
    relecture: dict[str, Any],
    items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Vérifie la relecture proposée par l'agent.

    Trois règles, appliquées dans l'ordre :

    1. chaque item reçu est relu **exactement une fois** — ni absent, ni
       inventé, ni dupliqué ;
    2. chaque citation est **verbatim** : l'extrait se retrouve mot pour mot
       dans la réponse reçue ;
    3. aucune valeur de décision n'est lue : le verdict est une appréciation
       qualitative, et il ne modifie **ni** la note, **ni** le seuil, **ni**
       la décision du serveur.

    Une relecture refusée ne modifie pas le rapport : la correction
    déterministe reste ce qu'elle est.
    """
    relus = list(relecture.get("items") or [])
    if not relus:
        raise CompositionRefusee(
            "La relecture ne contient aucun item.",
            code="RELECTURE_VIDE",
        )

    connus = {str(item.get("id")) for item in items}
    vus: dict[str, int] = {}
    for element in relus:
        identifiant = str(element.get("item") or "")
        if identifiant not in connus:
            raise CompositionRefusee(
                "La relecture cite un item que le serveur n’a pas proposé.",
                code="ITEM_INCONNU",
            )
        vus[identifiant] = vus.get(identifiant, 0) + 1
        if vus[identifiant] > 1:
            raise CompositionRefusee(
                "La relecture cite deux fois le même item.",
                code="ITEM_DOUBLONNE",
            )

    manquants = [str(item.get("id")) for item in items if str(item.get("id")) not in vus]
    if manquants:
        raise CompositionRefusee(
            "La relecture ne couvre pas tous les items proposés par le serveur.",
            code="ITEM_MANQUANT",
        )

    reponses = {
        str(item.get("id")): str(item.get("reponse") or "") for item in items
    }
    for element in relus:
        identifiant = str(element.get("item") or "")
        texte = reponses.get(identifiant, "")
        for citation in (element.get("citations") or []):
            extrait = str(citation.get("extrait") or "")
            if not extrait.strip():
                raise CompositionRefusee(
                    "Une citation de la relecture est vide.",
                    code="CITATION_VIDE",
                )
            if _forme_de_comparaison(extrait) not in _forme_de_comparaison(texte):
                raise CompositionRefusee(
                    "Une citation de la relecture ne se retrouve pas dans la "
                    "réponse du collaborateur.",
                    code="CITATION_INCONNUE",
                )

    return relus


def porter_relecture(
    session: Session,
    *,
    evaluation_id: uuid.UUID,
    relecture: list[dict[str, Any]],
    run_id: uuid.UUID,
) -> EvaluationRecord:
    """Attache la relecture qualitative au rapport de correction.

    Le rapport garde **sa** correction : la relecture s'y ajoute, elle ne
    la remplace pas. Le score, le seuil et la décision restent ceux que le
    serveur a calculés avant l'appel.
    """
    record = session.scalar(
        select(EvaluationRecord).where(EvaluationRecord.evaluation_id == evaluation_id)
    )
    if record is None:
        raise ValueError("Le rapport visé est introuvable.")
    rapport = dict(record.report or {})
    rapport["relecture"] = {
        "items": list(relecture),
        "origin": EvaluationOrigin.AGENT.value,
        "modele": _modele_de(session, run_id),
        "genereLe": _now().isoformat(),
    }
    record.report = rapport
    return record


def demander_relecture(
    session: Session,
    *,
    item: Evaluation,
    answers: dict[str, Any],
) -> Any:
    """Dépose le travail de relecture des réponses libres dans la file.

    Le travail n'est déposé que si le **chemin de transfert** est ouvert :
    accord du collaborateur, puis — pour une organisation réelle — retention
    zéro prouvée. Dans une organisation explicitement synthétique, le chemin
    synthétique est retenu : la charge utile y est déclarée synthétique.

    Le serveur a **déjà** calculé la note à ce stade : la relecture s'y
    ajoute, elle ne la modifie pas.
    """
    items = items_libres(dict(item.document or {}), answers)
    if not items:
        return None

    autorise, donnees_reelles = chemin_transfert_ia(session, item.employee_id)
    if not autorise:
        return None

    from app.agents import relecteur

    return relecteur.deposer_relecture(
        session,
        evaluation=item,
        items=items,
        donnees_reelles=donnees_reelles,
    )


def relecture_de(session: Session, evaluation_id: uuid.UUID | str) -> dict[str, Any]:
    """Relecture qualitative portée par le rapport, si elle existe."""
    record = session.scalar(
        select(EvaluationRecord).where(EvaluationRecord.evaluation_id == evaluation_id)
    )
    if record is None:
        return {}
    rapport = dict(record.report or {})
    relecture = rapport.get("relecture")
    return dict(relecture) if isinstance(relecture, dict) else {}


# --- Dossier de certification ------------------------------------------------


def preuves_du_dossier(session: Session, *, certificat: Certificate) -> list[dict[str, Any]]:
    """Preuves mesurées par le serveur, pour le dossier de certification.

    Ce sont les critères **mesurés** par la correction du serveur : aucun
    agent ne les produit, et aucun agent ne peut en inventer un seul.
    """
    record = session.scalar(
        select(EvaluationRecord).where(EvaluationRecord.evaluation_id == certificat.evaluation_id)
    )
    if record is None:
        return []

    preuves: list[dict[str, Any]] = []
    for index, critere in enumerate(record.criterion_results or [], start=1):
        maximum = float(critere.get("max") or 0)
        if maximum <= 0:
            continue
        if float(critere.get("earned") or 0) / maximum < 0.8:
            continue
        commentaires = str(critere.get("comment") or "").strip()
        preuves.append(
            {
                "id": f"p{index}",
                "intitule": str(critere.get("label") or ""),
                "detail": (
                    f"{critere.get('earned')} / {critere.get('max')} points"
                    + (f" — {commentaires}" if commentaires else "")
                ),
            }
        )
    return preuves


def valider_dossier(
    dossier: dict[str, Any],
    preuves: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Vérifie le dossier proposé par l'agent.

    Le dossier doit citer **chaque** preuve mesurée par le serveur, une fois
    et une seule : une preuve inventée, une preuve omise ou une preuve citée
    deux fois fait refuser le dossier entier.
    """
    cites = [str(element.get("preuve") or "") for element in (dossier.get("preuves") or [])]
    if not cites:
        raise CompositionRefusee(
            "Le dossier de certification ne cite aucune preuve.",
            code="PREUVE_MANQUANTE",
        )
    connus = {str(preuve.get("id") or "") for preuve in preuves}
    for identifiant in cites:
        if identifiant not in connus:
            raise CompositionRefusee(
                "Le dossier cite une preuve que l’évaluation n’a pas mesurée.",
                code="PREUVE_INCONNUE",
            )
    if len(cites) != len(set(cites)):
        raise CompositionRefusee(
            "Le dossier cite deux fois la même preuve.",
            code="PREUVE_DOUBLONNE",
        )
    if set(cites) != connus:
        raise CompositionRefusee(
            "Le dossier ne cite pas toutes les preuves de l’évaluation.",
            code="PREUVE_MANQUANTE",
        )
    return list(dossier.get("preuves") or [])


def porter_dossier(
    session: Session,
    *,
    certificat_id: uuid.UUID,
    dossier: dict[str, Any],
    run_id: uuid.UUID,
) -> Certificate:
    """Attache le dossier rédigé au certificat délivré par le serveur.

    Le certificat lui-même — numéro de série, horodatage, audit — a déjà
    été produit par le serveur, avant l'appel : l'agent ne fait que le
    documenter, et ne le remplace jamais.
    """
    certificat = session.get(Certificate, certificat_id)
    if certificat is None:
        raise ValueError("Le certificat visé est introuvable.")
    certificat.dossier = {
        **dict(dossier),
        "origin": EvaluationOrigin.AGENT.value,
        "modele": _modele_de(session, run_id),
        "genereLe": _now().isoformat(),
    }
    return certificat


def demarrer_evaluation(
    session: Session, *, evaluation_id: uuid.UUID, employee_id: str
) -> Evaluation:
    """Démarre la passation."""
    item = evaluation_du_collaborateur(session, evaluation_id, employee_id)
    if item.status not in (EvaluationStatus.PRETE, EvaluationStatus.EN_COURS):
        raise InvalidTransition()
    item.status = EvaluationStatus.EN_COURS
    item.opened_at = item.opened_at or _now()
    audit.journaliser(
        session,
        actor=employee_id,
        action="Début d’évaluation",
        target=str(item.id),
        detail=f"{LIBELLES_METHODES[item.method.value]} commencée.",
        employee_id=employee_id,
    )
    session.commit()
    session.refresh(item)
    return item


def enregistrer_brouillon(
    session: Session,
    *,
    evaluation_id: uuid.UUID,
    employee_id: str,
    answers: dict[str, Any],
) -> Evaluation:
    """Enregistre le brouillon de réponses sans clore l'épreuve.

    Les réponses saisies sont conservées au fil de la navigation : quitter
    l'épreuve puis y revenir ne doit pas effacer le travail.
    """
    item = evaluation_du_collaborateur(session, evaluation_id, employee_id)
    if item.status not in (EvaluationStatus.PRETE, EvaluationStatus.EN_COURS):
        raise InvalidTransition()
    item.answers = dict(answers)
    item.draft_saved_at = _now()
    if item.status == EvaluationStatus.PRETE:
        item.status = EvaluationStatus.EN_COURS
    session.commit()
    session.refresh(item)
    return item


def remettre_evaluation(
    session: Session,
    *,
    evaluation_id: uuid.UUID,
    employee_id: str,
    answers: dict[str, Any],
) -> tuple[Evaluation, EvaluationRecord]:
    """Remet l'épreuve et la corrige.

    Le score est une **moyenne pondérée sur 100** : jamais la somme brute des
    points, qui dépend du barème de chaque méthode.
    """
    item = evaluation_du_collaborateur(session, evaluation_id, employee_id)
    if item.status not in (EvaluationStatus.PRETE, EvaluationStatus.EN_COURS):
        existing = record_de_evaluation(session, item.id)
        if existing is None:
            raise InvalidTransition()
        return item, existing

    request = training.demande_du_collaborateur(session, item.request_id, employee_id)
    program = _programme(session, request.id)
    contenu = _contenu_programme(program)

    corrections = correct(item.method, item.document, answers)
    poids_total = sum(float(critere.get("weight") or 0) for critere in corrections)
    pondere = sum(
        float(critere.get("earned") or 0)
        / float(critere["max"])
        * float(critere.get("weight") or 0)
        for critere in corrections
        if float(critere.get("max") or 0) > 0
    )
    score = _round((pondere / poids_total) * 100) if poids_total > 0 else 0

    completion = dict(program.completion)
    pass_score = int(completion.get("passScore") or program.pass_score or 75)

    # Une règle éliminatoire violée invalide l'épreuve : le score ne peut pas
    # compenser une exigence bloquante non satisfaite.
    blocking = blocking_failures(item.method, item.document, answers)
    decision = "ECHOUE" if blocking else ("REUSSI" if score >= pass_score else "ECHOUE")

    level_before = int(contenu["levelFrom"])
    niveau = level_after(contenu, score, decision)

    forces = [
        f"{critere['label']} : {round(float(critere['earned']) / float(critere['max']) * 100)} %"
        for critere in corrections
        if float(critere.get("max") or 0) > 0
        and float(critere["earned"]) / float(critere["max"]) >= 0.8
    ]
    lacunes = [
        f"{critere['label']} : {round(float(critere['earned']) / float(critere['max']) * 100)} %"
        for critere in corrections
        if float(critere.get("max") or 0) > 0
        and float(critere["earned"]) / float(critere["max"]) < 0.6
    ]
    lacunes.extend(blocking)

    rapport = {
        "id": f"rep-{item.id}",
        "evaluationId": str(item.id),
        "requestId": str(request.id),
        "method": item.method.value,
        "score": score,
        "passScore": pass_score,
        "decision": decision,
        "criteria": corrections,
        "strengths": forces,
        "gaps": lacunes,
        "blocking": blocking,
        "feedback": [
            {
                "notion": critere["label"],
                "detail": critere["comment"],
                "advice": (
                    "À consolider par la pratique régulière."
                    if float(critere.get("max") or 0) > 0
                    and float(critere["earned"]) / float(critere["max"]) >= 0.8
                    else "À retravailler : reprenez les unités correspondantes "
                    "avant un nouveau passage."
                ),
            }
            for critere in corrections
            if critere.get("comment")
        ],
        "levelBefore": level_before,
        "levelAfter": niveau,
        "recommendations": recommendations(contenu, decision, lacunes),
        #: Corrigés des questions ouvertes. Ils ne sont lus qu'**après** la
        #: correction : c'est un retour pédagogique, pas une aide à la
        #: triche. Ils ne contiennent aucun élément de barème.
        "corriges": examination.corriges_du_document(dict(item.document or {})),
        "at": _now().isoformat(),
        "attempt": int(
            session.scalar(
                select(func.count())
                .select_from(Evaluation)
                .where(Evaluation.request_id == request.id)
            )
            or 1
        ),
    }

    record = EvaluationRecord(
        evaluation_id=item.id,
        request_id=request.id,
        employee_id=employee_id,
        score=float(score),
        passed=decision == "REUSSI",
        blocking_failures=list(blocking),
        criterion_results=list(corrections),
        report=rapport,
    )
    session.add(record)

    item.answers = dict(answers)
    item.status = EvaluationStatus.CORRIGEE if decision == "REUSSI" else EvaluationStatus.ECHEC
    item.submitted_at = _now()

    request.evaluation_id = item.id

    #: La relecture qualitative des réponses libres est confiée à l'agent,
    #: **après** le calcul du score. Elle ne le modifie pas : le serveur a
    #: déjà corrigé, et c'est sa note qui fait foi. Le travail n'est déposé
    #: que si le chemin de transfert est ouvert — sinon le rapport reste
    #: celui des règles du serveur, sans relecture.
    demander_relecture(session, item=item, answers=answers)

    audit.journaliser(
        session,
        actor="Agent d’évaluation et de certification",
        action="Correction d’évaluation",
        target=str(item.id),
        detail=f"Score {score}/100 (seuil {pass_score}) — décision {decision}.",
        employee_id=employee_id,
    )
    session.commit()
    session.refresh(item)
    session.refresh(record)
    return item, record


def _progression_niveau(
    session: Session,
    *,
    employee_id: str,
    skill: Skill,
    gap: SkillGap,
    niveau: int,
    reussi: bool,
    event_id: str,
) -> None:
    """Fait progresser le niveau estimé et trace la variation.

    L'évaluation est le seul mécanisme qui vérifie une maîtrise : elle fixe
    donc le niveau, qu'il soit supérieur ou inférieur à l'estimation
    précédente. L'historique conserve l'ancienne valeur, et l'écart suit le
    niveau réellement atteint.
    """
    estimation = session.scalar(
        select(SkillEstimate).where(
            SkillEstimate.employee_id == employee_id,
            SkillEstimate.skill_id == skill.id,
        )
    )
    if estimation is None:
        # Aucune estimation préalable : l'évaluation en pose une, datée.
        session.add(
            SkillEstimate(
                employee_id=employee_id,
                skill_id=skill.id,
                level=niveau,
                target=gap.target_level,
                confidence=0.95,
                trend=1 if reussi else 0,
                source=SkillSource.CERTIFIED if reussi else SkillSource.ASSESSED,
                last_assessed_at=_now(),
            )
        )
    else:
        session.add(
            SkillEstimateHistory(
                employee_id=employee_id,
                skill_id=skill.id,
                previous_level=estimation.level,
                new_level=niveau,
                cause=SkillChangeCause.EVALUATION,
                confidence=0.95,
                evidence_ids=[event_id],
            )
        )
        estimation.level = niveau
        estimation.source = SkillSource.CERTIFIED if reussi else SkillSource.ASSESSED
        estimation.confidence = 0.95
        estimation.last_assessed_at = _now()
        estimation.trend = 1 if reussi else 0
    gap.current_level = niveau
    # La priorité est une valeur dérivée du déficit : elle suit le niveau
    # réellement atteint, et le recalcul est daté.
    analysis.recalculer_priorite(gap)
    # L'écart suit la base réelle du niveau : après une évaluation, la
    # confiance et l'inférence ne peuvent plus décrire une simple
    # déclaration. Elles sont réécrites ici pour que toute lecture de la
    # ligne d'écart — écran collaborateur, encadrant, RH — reste exacte.
    gap.confidence = 0.95
    gap.inference = (
        f"Niveau vérifié par l'évaluation du {_now().date().isoformat()} : "
        f"{niveau}/100 pour une cible de {gap.target_level}. "
        "L'activité du poste ne prouve pas la maîtrise : c'est l'épreuve qui l'établit."
    )


def _reinjecter_resultat(
    session: Session,
    *,
    employee_id: str,
    request: TrainingRequest,
    evaluation_id: uuid.UUID,
    method: EvaluationMethod,
    skill_code: str,
    niveau: int,
    reussi: bool,
    score: int,
    note: str,
) -> str:
    """Réinjecte le résultat d'évaluation dans la collecte permanente."""
    libelle = LIBELLES_METHODES[method.value]
    evenement = CollectionEvent(
        employee_id=employee_id,
        event_id=f"er-{evaluation_id}",
        source=CollectionSource.EVALUATION_RESULT,
        event_type=CollectionEventType.ASSESSMENT_DONE,
        occurred_at=_now(),
        label=f"Évaluation {'réussie' if reussi else 'échouée'} — {libelle}",
        detail=f"Score {score}/100. {note}",
        skill_codes=[skill_code],
        observed=True,
        confidence=0.95,
        proof=f"Rapport d’évaluation {evaluation_id}",
        payload={
            "requestId": str(request.id),
            "evaluationId": str(evaluation_id),
            "method": method.value,
            "score": score,
            "passed": reussi,
            "levelAfter": niveau,
        },
    )
    session.add(evenement)
    session.flush()

    source = session.scalar(
        select(DataSource).where(
            DataSource.employee_id == employee_id,
            DataSource.code == CollectionSource.EVALUATION_RESULT,
        )
    )
    if source is None:
        source = DataSource(
            employee_id=employee_id,
            code=CollectionSource.EVALUATION_RESULT,
            label="Résultat d’évaluation",
            description=None,
            status=DataSourceStatus.CONNECTED,
        )
        session.add(source)
    source.last_sync = _now()
    source.records = (source.records or 0) + 1
    return str(evenement.id)


def _prochain_serial(session: Session) -> str:
    """Numéro de série du prochain certificat."""
    total = session.scalar(select(func.count()).select_from(Certificate)) or 0
    return f"WA-{_now().year}-{int(total) + 1:06d}"


def _delivrer_certificat(
    session: Session,
    *,
    employee_id: str,
    request: TrainingRequest,
    program: Program,
    evaluation_id: uuid.UUID,
    method: EvaluationMethod,
    score: float,
    rapport: dict[str, Any],
    serial: str,
) -> Certificate:
    """Délivre le certificat interne : uniquement après une réussite."""
    contenu = _contenu_programme(program)
    criteres = [
        critere["label"]
        for critere in rapport.get("criteria", [])
        if float(critere.get("max") or 0) > 0
        and float(critere["earned"]) / float(critere["max"]) >= 0.8
    ]

    certificat = Certificate(
        employee_id=employee_id,
        request_id=request.id,
        evaluation_id=evaluation_id,
        formation_title=program.title,
        skill_label=contenu.get("skillLabel", ""),
        method=method,
        format=program.format,
        score=float(score),
        level_before=int(rapport.get("levelBefore") or 0),
        level_after=int(rapport.get("levelAfter") or 0),
        criteria=criteres,
        serial=serial,
    )
    session.add(certificat)
    session.flush()
    #: Le dossier est **d'abord** rédigé par les règles du serveur : un
    #: certificat délivré porte toujours un dossier, même si aucun agent ne
    #: peut le rédiger. Le dossier de l'agent, s'il arrive, le remplace.
    record = session.scalar(
        select(EvaluationRecord).where(EvaluationRecord.evaluation_id == evaluation_id)
    )
    certificat.dossier = dossier_deterministe(
        session, certificat=certificat, record=record
    )
    request.certificate_id = certificat.id
    return certificat


def _fermer_remediations(session: Session, gap_id: uuid.UUID, motif: str) -> int:
    """Ferme les remédiations devenues inutiles après une réussite."""
    demandes = list(
        session.scalars(select(TrainingRequest).where(TrainingRequest.gap_id == gap_id)).all()
    )
    identifiants = [demande.id for demande in demandes]
    if not identifiants:
        return 0
    remediations = list(
        session.scalars(
            select(Remediation).where(
                Remediation.request_id.in_(identifiants),
                Remediation.status == RemediationStatus.OPEN,
            )
        ).all()
    )
    for remediation in remediations:
        remediation.status = RemediationStatus.CLOSED
        remediation.closed_at = _now()
        demande = session.get(TrainingRequest, remediation.request_id)
        if demande is not None and demande.status in (
            TrainingRequestStatus.PENDING,
            TrainingRequestStatus.APPROVED,
            TrainingRequestStatus.CHANGES_REQUESTED,
        ):
            demande.status = TrainingRequestStatus.CANCELLED
            demande.decided_at = _now()
            demande.supervisor_note = motif
    return len(remediations)


def _creer_remediation(
    session: Session,
    *,
    employee_id: str,
    request: TrainingRequest,
    record: EvaluationRecord,
    rapport: dict[str, Any],
    motif: str,
    skill_label: str,
) -> Remediation | None:
    """Ouvre une remédiation non bloquante après un échec.

    Un nouveau parcours est généré pour le même écart et soumis au
    superviseur. La remédiation ne bloque pas la relecture : le collaborateur
    peut repasser une autre méthode sur la demande d'origine.
    """
    gap = session.get(SkillGap, request.gap_id)
    if gap is None:
        return None

    try:
        nouvelle = training.demander_formation(
            session,
            employee_id=employee_id,
            gap_id=gap.id,
            format=request.format,
            justification=(
                f"Remédiation ciblée : {motif} Objectif : repasser de "
                f"{rapport.get('levelAfter')} à {gap.target_level}/100 sur "
                f"{skill_label}."
            ),
            commit=False,
        )
    except training.DuplicateRequest:
        # Une remédiation est déjà ouverte sur cet écart : on n'en crée pas une
        # seconde.
        active = session.scalar(
            select(TrainingRequest).where(
                TrainingRequest.gap_id == gap.id,
                TrainingRequest.status.in_(training.STATUTS_ACTIFS),
            )
        )
        if active is None:
            return None
        deja = session.scalar(select(Remediation).where(Remediation.request_id == active.id))
        if deja is not None:
            return deja
        remediation = Remediation(
            employee_id=employee_id,
            request_id=active.id,
            evaluation_id=record.evaluation_id,
            status=RemediationStatus.OPEN,
            reason=motif,
            program={},
        )
        session.add(remediation)
        session.flush()
        return remediation

    # Le parcours de remédiation vient d'être créé : il est écrit en base
    # avant d'être relu.
    session.flush()
    program = _programme(session, nouvelle.id)
    remediation = Remediation(
        employee_id=employee_id,
        request_id=nouvelle.id,
        evaluation_id=record.evaluation_id,
        status=RemediationStatus.OPEN,
        reason=motif,
        program=dict(program.content),
    )
    session.add(remediation)
    session.flush()

    notifications.notifier(
        session,
        employee_id=employee_id,
        type=AppNotificationType.REMEDIATION_CREATED,
        title=f"Remédiation créée : {skill_label}",
        message=(
            f"{motif} Un nouveau parcours a été généré et soumis au superviseur. "
            "La remédiation n’empêche pas de repasser une autre évaluation."
        ),
        audience=["EMPLOYEE", "MANAGER"],
        link=f"/app/validations/{nouvelle.id}",
    )
    return remediation


def dossier_deterministe(
    session: Session,
    *,
    certificat: Certificate,
    record: EvaluationRecord | None,
) -> dict[str, Any]:
    """Dossier de certification rédigé par les **règles du serveur**.

    Le dossier existe **toujours** : un certificat délivré porte toujours un
    dossier, même lorsqu'aucun agent n'a pu le rédiger — accord retiré,
    transfert bloqué, agent en échec.

    Ce dossier n'invente rien : il ne fait que reformuler les faits que le
    serveur a mesurés — compétence, formation, méthode, niveaux, score,
    seuil, et les critères effectivement remplis. Quand l'agent certificateur
    produit son dossier, celui-ci **remplace** celui-ci et en devient la
    version rédigée ; les deux décrivent les mêmes faits mesurés.
    """
    rapport = dict((record.report if record is not None else {}) or {})
    criteres = list((record.criterion_results if record is not None else []) or [])
    niveau_avant = int(certificat.level_before or 0)
    niveau_apres = int(certificat.level_after or 0)
    score = int(certificat.score or 0)
    seuil = int(rapport.get("passScore") or 0)
    methode = str(getattr(certificat.method, "value", certificat.method) or "")
    competence = str(certificat.skill_label or "")
    formation = str(certificat.formation_title or "")

    preuves = [
        {
            "preuve": critere.get("id") or f"c{index}",
            "portee": (
                f"{critere.get('label')} : {critere.get('earned')} / "
                f"{critere.get('max')} points vérifiés par le serveur."
            ),
        }
        for index, critere in enumerate(criteres, start=1)
        if float(critere.get("max") or 0) > 0
    ]

    resume = (
        f"Le collaborateur a démontré la compétence « {competence} » par "
        f"{LIBELLES_METHODES.get(methode, methode)}, en obtenant {score}/100 "
        f"lors de l’évaluation de la formation « {formation} ». Le score, le "
        "seuil et les critères retenus ont été calculés et vérifiés par le "
        "serveur, à partir des réponses remises."
    )
    perimetre = (
        f"Attestation limitée à la compétence « {competence} », évaluée par "
        f"{LIBELLES_METHODES.get(methode, methode)}, sur le périmètre de la "
        f"formation « {formation} ». Le niveau attesté va de {niveau_avant} à "
        f"{niveau_apres}."
    )
    niveau = (
        f"Niveau {niveau_apres} sur 100, soit {niveau_apres}% de maîtrise "
        f"mesurée par le serveur (score {score}/100, seuil de réussite "
        f"{seuil if seuil else 'non applicable'})."
    )
    limites = [
        "Le certificat atteste du périmètre décrit ci-dessus, et de rien "
        "d'autre : il ne vaut pas qualification professionnelle réglementaire.",
        "Seuls les critères effectivement remplis lors de cette évaluation "
        "sont attestés ; les autres compétences du poste ne sont pas couvertes.",
    ]

    return {
        "resume": resume,
        "perimetre": perimetre,
        "niveau": niveau,
        "preuves": preuves,
        "limites": limites,
        "origin": EvaluationOrigin.DETERMINISTE.value,
        "modele": None,
        "genereLe": _now().isoformat(),
    }


def _demander_dossier(
    session: Session,
    certificat: Certificate,
    donnees_reelles: bool | None = None,
) -> None:
    """Dépose le travail de rédaction du dossier de certification.

    Le dossier est rédigé par l'agent, **après** la délivrance : il décrit
    ce qui est attesté, il ne délivre rien. Le certificat porte **déjà** un
    dossier rédigé par les règles du serveur : le dossier de l'agent, s'il
    arrive, le remplace et en devient la version rédigée.

    Le chemin de transfert est retenu **par le serveur** : accord du
    collaborateur, puis — pour une organisation réelle — retention zéro
    prouvée. Dans une organisation explicitement synthétique, le chemin
    synthétique est retenu : la charge utile y est déclarée synthétique.

    `donnees_reelles` permet à l'appelant de **fixer** le chemin attendu ;
    `None` — le cas par défaut — laisse le serveur le retenir. Un chemin
    fixé qui ne correspond pas au chemin du serveur ne dépose rien : on ne
    dépose pas un travail qui ne peut aboutir.
    """
    if not consentement_ia(session, certificat.employee_id):
        return
    autorise, reel = chemin_transfert_ia(session, certificat.employee_id)
    if not autorise:
        return
    if donnees_reelles is not None and donnees_reelles != reel:
        return
    preuves = preuves_du_dossier(session, certificat=certificat)
    if not preuves:
        return
    from app.agents import certifier

    certifier.deposer_dossier(
        session,
        certificat=certificat,
        preuves=preuves,
        donnees_reelles=reel,
    )


def finaliser_evaluation(
    session: Session,
    *,
    evaluation_id: uuid.UUID,
    employee_id: str,
    donnees_reelles: bool | None = None,
) -> dict[str, Any]:
    """Clôture le cycle après correction.

    - réussite → certificat, niveau certifié, écart recalculé, remédiations
      closes ;
    - échec → aucun certificat, remédiation non bloquante, relecture possible.

    `donnees_reelles` fixe le chemin de transfert attendu pour la rédaction
    du dossier ; `None` — le cas par défaut — laisse le serveur le retenir.
    """
    item = evaluation_du_collaborateur(session, evaluation_id, employee_id)
    record = record_de_evaluation(session, item.id)
    if record is None:
        raise NoRecord()

    request = training.demande_du_collaborateur(session, item.request_id, employee_id)
    program = _programme(session, request.id)
    gap = session.get(SkillGap, request.gap_id)
    skill = session.get(Skill, gap.skill_id) if gap is not None else None
    if gap is None or skill is None:
        raise InvalidTransition()

    rapport = dict(record.report)
    rapport.setdefault("method", item.method.value)
    rapport.setdefault("levelBefore", int(_contenu_programme(program)["levelFrom"]))
    rapport.setdefault("levelAfter", gap.current_level)

    existant = session.scalar(select(Certificate).where(Certificate.request_id == request.id))
    if existant is not None:
        return {
            "outcome": "ALREADY",
            "certificate_id": str(existant.id),
            "serial": existant.serial,
            "report": rapport,
        }

    reussi = bool(record.passed)
    niveau = int(rapport.get("levelAfter") or gap.current_level)
    skill_code = skill.code
    skill_label = skill.label

    if reussi:
        serial = _prochain_serial(session)
        motif = f"Certificat {serial} délivré."
    else:
        blocking = list(record.blocking_failures or [])
        motif = (
            f"Une exigence bloquante n’est pas satisfaite : {blocking[0]}"
            if blocking
            else f"Score {int(record.score)}/100, inférieur au seuil de "
            f"{int(rapport.get('passScore') or 75)}."
        )

    evenement_id = _reinjecter_resultat(
        session,
        employee_id=employee_id,
        request=request,
        evaluation_id=item.id,
        method=item.method,
        skill_code=skill_code,
        niveau=niveau,
        reussi=reussi,
        score=int(record.score),
        note=motif,
    )

    _progression_niveau(
        session,
        employee_id=employee_id,
        skill=skill,
        gap=gap,
        niveau=niveau,
        reussi=reussi,
        event_id=evenement_id,
    )
    session.add(
        Evidence(
            employee_id=employee_id,
            gap_id=gap.id,
            source=CollectionSource.EVALUATION_RESULT,
            label=(
                f"Évaluation réussie — {LIBELLES_METHODES[item.method.value]}"
                if reussi
                else f"Évaluation non réussie — {LIBELLES_METHODES[item.method.value]}"
            ),
            observed_at=_now(),
            verified=reussi,
            weight=0.95,
            payload={
                "requestId": str(request.id),
                "evaluationId": str(item.id),
                "score": int(record.score),
                "passed": reussi,
                "niveau": niveau,
            },
        )
    )

    # L'écart suit le niveau atteint : il n'est clos que si le niveau cible est
    # atteint, et une évaluation échouée le laisse ouvert.
    if gap.target_level - niveau <= 0:
        gap.status = GapLifecycle.RESOLU
        gap.resolved_at = _now()
    elif not reussi:
        gap.status = GapLifecycle.TOUJOURS_OUVERT
        gap.resolved_at = None
    else:
        gap.status = GapLifecycle.PARTIELLEMENT_RESOLU
        gap.resolved_at = None

    if reussi:
        certificat = _delivrer_certificat(
            session,
            employee_id=employee_id,
            request=request,
            program=program,
            evaluation_id=item.id,
            method=item.method,
            score=float(record.score),
            rapport=rapport,
            serial=serial,
        )
        #: Le certificat est **déjà délivré** par le serveur — numéro de
        #: série, horodatage, audit. L'agent certificateur ne fait que
        #: rédiger le dossier qui l'accompagne, et le travail est déposé
        #: dans la file : aucun appel ne part depuis le service HTTP.
        _demander_dossier(session, certificat, donnees_reelles=donnees_reelles)
        closes = _fermer_remediations(
            session,
            gap.id,
            f"Fermée automatiquement : certificat {certificat.serial} délivré "
            "après une évaluation réussie.",
        )
        notifications.notifier(
            session,
            employee_id=employee_id,
            type=AppNotificationType.CERTIFICATE_ISSUED,
            title=f"Certificat délivré : {skill_label}",
            message=(
                f"{LIBELLES_METHODES[item.method.value]} réussi avec "
                f"{int(record.score)}/100. Niveau {rapport.get('levelBefore')} → "
                f"{niveau}."
            ),
            audience=["EMPLOYEE", "MANAGER", "RH"],
            link=f"/app/certificats/{certificat.id}",
        )
        if closes > 0:
            notifications.notifier(
                session,
                employee_id=employee_id,
                type=AppNotificationType.TRAINING_COMPLETED,
                title=f"Remédiation close : {skill_label}",
                message=(
                    "La remédiation n’est plus nécessaire : un certificat a été "
                    f"délivré (tentative {rapport.get('attempt')})."
                ),
                audience=["EMPLOYEE", "MANAGER"],
                link=f"/app/validations/{request.id}",
            )
        audit.journaliser(
            session,
            actor="Agent d’évaluation et de certification",
            action="Délivrance de certificat",
            target=str(certificat.id),
            detail=(
                f"{program.title} — {int(record.score)}/100, niveau "
                f"{rapport.get('levelBefore')} → {niveau}."
            ),
            employee_id=employee_id,
        )
        session.commit()
        return {
            "outcome": "CERTIFIED",
            "certificate_id": str(certificat.id),
            "serial": certificat.serial,
            "report": rapport,
        }

    remediation = _creer_remediation(
        session,
        employee_id=employee_id,
        request=request,
        record=record,
        rapport=rapport,
        motif=motif,
        skill_label=skill_label,
    )
    notifications.notifier(
        session,
        employee_id=employee_id,
        type=AppNotificationType.EVALUATION_FAILED,
        title=f"Évaluation non réussie : {skill_label}",
        message=(
            f"{LIBELLES_METHODES[item.method.value]} — {motif} Aucun certificat "
            "émis. Une remédiation a été créée : vous pouvez repasser une "
            "autre méthode."
        ),
        audience=["EMPLOYEE", "MANAGER"],
        link=(
            f"/app/validations/{remediation.request_id}"
            if remediation is not None
            else f"/app/evaluations/{request.id}"
        ),
    )
    audit.journaliser(
        session,
        actor="Agent d’évaluation et de certification",
        action="Échec d’évaluation",
        target=str(item.id),
        detail=f"{motif} Aucun certificat. Remédiation créée.",
        employee_id=employee_id,
    )
    session.commit()
    return {
        "outcome": "REMEDIATION",
        "remediation_id": str(remediation.id) if remediation is not None else None,
        "report": rapport,
    }

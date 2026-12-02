"""Analyse des preuves d'étape de formation.

Le port fidèle de l'agent d'analyse des preuves du frontend
(`frontend/src/app/core/data/step-verification.service.ts`). Le serveur
applique les mêmes contrôles, avec les mêmes pondérations et les mêmes
verdicts : une case cochée seule ne valide jamais une étape.

Règles structurantes :

- une étape sans trace vérifiable est renvoyée à l'employé (`INCOMPLET`) ;
- un parcours uniquement cliqué, sans aucune trace, est refusé (`REJETE`) ;
- le verdict et le score sont conservés dans la base et réinjectés dans la
  collecte permanente.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

# Seuil de validation d'une preuve d'étape.
PASS_SCORE = 70
REVIEW_SCORE = 45

# Longueur minimale d'une observation attachée à un critère.
MIN_OBSERVATION = 20

AGENT = "Agent d’analyse des preuves"

_SEPARATEUR = re.compile(r"[^a-z0-9]+")


def normalise(value: str) -> str:
    """Minuscules sans accent, pour comparer des formulations libres."""
    decompose = unicodedata.normalize("NFD", value.lower())
    return "".join(caractere for caractere in decompose if not unicodedata.combining(caractere))


def tokens(value: str) -> list[str]:
    """Mots significatifs d'un texte (plus de quatre lettres)."""
    return [mot for mot in _SEPARATEUR.split(normalise(value)) if len(mot) > 4]


@dataclass
class EvidenceItem:
    """Élément d'une preuve : une action, un critère ou une décision."""

    label: str
    done: bool = False
    detail: str | None = None


@dataclass
class StepEvidenceInput:
    """Preuve transmise par le collaborateur pour une unité."""

    narrative: str = ""
    expected_minutes: int = 30
    duration_minutes: float = 0
    steps: list[EvidenceItem] = field(default_factory=list)
    criteria: list[EvidenceItem] = field(default_factory=list)
    decisions: list[EvidenceItem] = field(default_factory=list)
    commands: list[str] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)
    kind: str = "CRITERIA"


@dataclass
class VerificationResult:
    """Verdict de l'agent sur une preuve d'étape."""

    verdict: str
    score: int
    confidence: float
    checked: list[str]
    gaps: list[str]
    feedback: str
    reviewed: list[str]
    agent: str = AGENT

    def as_dict(self) -> dict[str, Any]:
        """Forme conservée en base et renvoyée au frontend."""
        return {
            "verdict": self.verdict,
            "score": self.score,
            "confidence": self.confidence,
            "checked": self.checked,
            "gaps": self.gaps,
            "feedback": self.feedback,
            "reviewed": self.reviewed,
            "agent": self.agent,
        }


def _criterion_covered(item: EvidenceItem) -> bool:
    """Un critère est couvert s'il est réalisé, ou si une observation le prouve."""
    detail = (item.detail or "").strip()
    if item.done and len(detail) >= MIN_OBSERVATION:
        return True
    if len(detail) < MIN_OBSERVATION:
        return False
    words = tokens(item.label)
    if not words:
        return True
    haystack = normalise(detail)
    return any(word in haystack for word in words)


def _feedback_for(verdict: str, gaps: list[str]) -> str:
    if verdict == "VALIDE":
        return "Preuve vérifiée : l’étape est validée et versée au dossier de maîtrise."
    if verdict == "INCOMPLET":
        return (
            "Preuve incomplète : "
            f"{gaps[0] if gaps else 'renseignez les éléments manquants'} "
            "puis relancez la vérification."
        )
    return (
        "Preuve refusée : "
        f"{gaps[0] if gaps else 'le travail réalisé ne correspond pas aux critères attendus'}. "
        "Reprenez l’étape avec des traces vérifiables."
    )


def verify_step(
    *,
    unit_title: str,
    notions: list[str],
    evidence: StepEvidenceInput,
) -> VerificationResult:
    """Analyse une preuve d'étape et renvoie le verdict de l'agent."""
    checked: list[str] = []
    gaps: list[str] = []
    reviewed: list[str] = []

    narrative = evidence.narrative.strip()
    imposed = [*evidence.steps, *evidence.decisions]
    checks: list[tuple[int, float, str]] = []

    # A. Complétude : tout ce qui était imposé a-t-il été fait ?
    if imposed:
        done_imposed = sum(1 for item in imposed if item.done)
        ratio = done_imposed / len(imposed)
        checks.append((30, ratio, "complétude des étapes"))
        if ratio < 1:
            missing = [item.label for item in imposed if not item.done]
            gaps.append(
                f"{len(imposed) - done_imposed} action(s) imposée(s) non réalisée(s) : "
                f"{' · '.join(missing[:3])}."
            )
        else:
            checked.append(f"{done_imposed} action(s) imposée(s) réalisée(s) et tracée(s).")

    # B. Couverture des critères : une case cochée ne suffit pas.
    if evidence.criteria:
        covered = sum(1 for item in evidence.criteria if _criterion_covered(item))
        ratio = covered / len(evidence.criteria)
        checks.append((25, ratio, "critères observés"))
        if covered < len(evidence.criteria):
            undocumented = [
                item.label for item in evidence.criteria if not _criterion_covered(item)
            ]
            gaps.append(
                f"{len(evidence.criteria) - covered} critère(s) de réussite sans "
                "observation vérifiable : "
                f"{' · '.join(undocumented[:3])}. Une case cochée seule ne prouve rien : "
                "décrivez ce qui a été observé."
            )
        else:
            checked.append(f"{covered} critère(s) de réussite observés et documentés.")

    # C. Preuve d'exécution : les commandes ont-elles produit une sortie ?
    if evidence.kind == "COMMANDES":
        commands = evidence.commands
        outputs = evidence.outputs
        if not commands:
            gaps.append("Aucune commande exécutée : la preuve d’exécution est absente.")
            checks.append((20, 0.0, "exécution réelle"))
        else:
            with_output = sum(
                1 for output in outputs if output.strip() and len(output.strip()) >= 10
            )
            ratio = with_output / len(commands)
            checks.append((20, ratio, "exécution réelle"))
            if ratio < 1:
                gaps.append(
                    f"{len(commands) - with_output} commande(s) exécutée(s) sans sortie "
                    "observable : le résultat n’est pas démontré."
                )
            else:
                checked.append(f"{with_output} commande(s) exécutée(s) avec sortie observable.")
            distinct = len({output.strip() for output in outputs})
            if len(outputs) > 1 and distinct <= 1:
                gaps.append(
                    "Sorties de commande identiques : l’exécution réelle n’est pas démontrée."
                )

    # D. Restitution écrite : l'employé doit reformuler ce qu'il a fait.
    narrative_ratio = 1 if len(narrative) >= 60 else len(narrative) / 60
    checks.append((15, narrative_ratio, "restitution écrite"))
    if len(narrative) < 60:
        gaps.append(
            "Restitution écrite absente ou trop courte (60 caractères minimum) : "
            "l’agent ne peut pas vérifier ce qui a été fait."
        )
    else:
        checked.append(f"Restitution écrite de {len(narrative)} caractères.")

    # E. Ancrage : la restitution relie-t-elle l'action à l'objectif ?
    attendues = [notion for notion in notions if notion.strip()]
    anchored = 0
    for notion in attendues:
        words = tokens(notion)
        if not words:
            if normalise(notion) in normalise(narrative):
                anchored += 1
        elif any(word in normalise(narrative) for word in words):
            anchored += 1
    anchor_target = 0 if not attendues else min(2, max(1, len(attendues)))
    anchor_ratio = 1 if anchor_target == 0 else min(1, anchored / anchor_target)
    checks.append((10, anchor_ratio, "ancrage dans l’objectif"))
    if anchor_target > 0 and len(narrative) >= 60 and anchored < anchor_target:
        gaps.append(
            "La restitution ne fait pas le lien explicite avec l’objectif de l’étape : "
            "citez les notions attendues."
        )
    elif anchor_target > 0:
        checked.append(f"{anchored} notion(s) du curriculum citée(s) dans la restitution.")

    # F. Cohérence temporelle — le temps passé correspond-il au contenu attendu ?
    expected = max(1, evidence.expected_minutes)
    ratio_time = evidence.duration_minutes / expected
    checks.append((10, min(1, max(0, ratio_time)), "cohérence temporelle"))
    if evidence.duration_minutes <= 0:
        gaps.append("Aucune durée passée sur cette étape : le travail réel n’est pas mesurable.")
    elif ratio_time < 0.3:
        gaps.append(
            f"Temps passé ({round(evidence.duration_minutes)} min) incohérent avec le "
            f"contenu attendu ({expected} min) : vérifiez que l’étape a réellement été réalisée."
        )
    else:
        checked.append(
            f"Temps passé : {round(evidence.duration_minutes)} min pour {expected} min attendues."
        )

    # Score : moyenne pondérée des contrôles applicables.
    total_weight = sum(weight for weight, _ratio, _label in checks)
    weighted = sum(ratio * weight for weight, ratio, _label in checks)
    score = 0 if total_weight == 0 else round((weighted / total_weight) * 100)

    # Verdict : le score seul ne suffit pas, certaines lacunes bloquent.
    blocking_markers = (
        "sans observation vérifiable",
        "Restitution écrite absente",
        "preuve d’exécution est absente",
        "sans sortie observable",
        "Sorties de commande identiques",
        "travail réel n’est pas mesurable",
    )
    blocking = any(any(marker in gap for marker in blocking_markers) for gap in gaps)
    superficial = (
        bool(imposed)
        and all(item.done for item in imposed)
        and not narrative
        and all(not (item.detail or "").strip() for item in evidence.criteria)
    )

    if superficial:
        verdict = "REJETE"
        gaps.append(
            "Validation superficielle détectée : toutes les cases sont cochées mais "
            "aucune trace n’a été produite. L’étape est renvoyée."
        )
    elif score >= PASS_SCORE and not blocking:
        verdict = "VALIDE"
    elif score >= REVIEW_SCORE:
        verdict = "INCOMPLET"
    else:
        verdict = "REJETE"

    # Traçabilité : ce qui a été transmis à l'agent.
    for command in evidence.commands:
        reviewed.append(f"Commande exécutée : {command}")
    for output in evidence.outputs:
        reviewed.append(f"Sortie observée : {output}")
    for item in [*evidence.steps, *evidence.decisions, *evidence.criteria]:
        if item.done:
            suffix = f" — {item.detail}" if item.detail else ""
            reviewed.append(f"Élément réalisé : {item.label}{suffix}")
        else:
            reviewed.append(f"Élément non réalisé : {item.label}")
    if narrative:
        reviewed.append(f"Restitution : {narrative}")

    confidence = 0.88 if verdict == "VALIDE" else 0.72 if verdict == "INCOMPLET" else 0.61

    return VerificationResult(
        verdict=verdict,
        score=score,
        confidence=confidence,
        checked=checked,
        gaps=gaps,
        feedback=_feedback_for(verdict, gaps),
        reviewed=reviewed,
    )

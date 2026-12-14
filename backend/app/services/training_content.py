"""Contenu pédagogique : port fidèle des sept constructeurs de parcours.

Le frontend porte la même logique en TypeScript
(`frontend/src/app/core/data/training/`). Le serveur en devient l'autorité :
le curriculum d'un parcours est construit ici, à partir de la base de
connaissances, et jamais dans le navigateur.

Le JSON produit conserve les clés `camelCase` du contrat frontend : le
raccordement de l'interface (incrément B7) n'a alors aucune conversion à
faire, et les tests peuvent comparer les deux implémentations.
"""

import math
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.models.enums import Domain, EvaluationMethod, TrainingFormat

# --- Règles de volume et de plan d'étude (helpers.ts) -----------------------


@dataclass(frozen=True)
class BuildContext:
    """Contexte de construction d'un parcours."""

    request_id: str
    format: TrainingFormat
    skill_code: str
    skill_label: str
    subject: str
    domain: Domain
    level_from: int
    level_to: int
    weekly_hours: int


def _round_half_up(value: float) -> int:
    """Arrondi comme en JavaScript : 0,5 arrondit à l'unité supérieure."""
    return math.floor(value + 0.5)


def _round_to_tenth(value: float) -> float:
    """Durée exprimée au dixième d'heure, comme dans le frontend."""
    return _round_half_up(value * 10) / 10


def gap_size(ctx: BuildContext) -> int:
    """Écart visé, au moins d'un point."""
    return max(1, ctx.level_to - ctx.level_from)


def target_hours(ctx: BuildContext) -> int:
    """Volume cible en heures, proportionné à l'écart."""
    gap = gap_size(ctx)
    if gap <= 10:
        return 7
    if gap <= 20:
        return 10
    if gap <= 35:
        return 15
    return 20


def unit_count(
    ctx: BuildContext, minutes_per_unit: int, minimum: int = 6, maximum: int = 12
) -> int:
    """Nombre d'unités nécessaires pour atteindre le volume cible."""
    target = target_hours(ctx) * 60
    return min(maximum, max(minimum, math.ceil(target / minutes_per_unit)))


def estimated_days(ctx: BuildContext, hours: float) -> int:
    """Nombre de jours de travail estimé, entre 3 et 20."""
    per_day = max(1, min(3, ctx.weekly_hours / 2))
    return max(3, min(20, math.ceil(hours / per_day)))


def _day_label(index: int) -> str:
    noms = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi"]
    semaine = index // 6 + 1
    return f"Semaine {semaine} · {noms[index % 6]}"


def build_study_plan(ctx: BuildContext, hours: float, focuses: list[str]) -> list[dict[str, Any]]:
    """Plan d'étude : une session par jour, avec un focus par session."""
    jours = estimated_days(ctx, hours)
    per_day = max(45, _round_half_up((hours * 60) / jours))
    sessions: list[dict[str, Any]] = []
    for index in range(jours):
        focus = focuses[index % max(1, len(focuses))] if focuses else ""
        sessions.append(
            {
                "id": f"ses-{ctx.request_id}-{index + 1}",
                "day": _day_label(index),
                "label": f"Session {index + 1}",
                "focus": focus or f"Consolidation — {ctx.skill_label}",
                "minutes": per_day,
            }
        )
    return sessions


def completion_criteria(
    hours: float,
    units: int,
    evidence_label: str,
    require_all_checkpoints: bool = True,
) -> dict[str, Any]:
    """Critères de fin du parcours. Le seuil de réussite est toujours 75/100."""
    return {
        "minMinutes": _round_half_up(hours * 60),
        "requiredUnits": units,
        "requireAllCheckpoints": require_all_checkpoints,
        "requireCapstone": True,
        "passScore": 75,
        "evidenceLabel": evidence_label,
    }


def recommended_evaluations(format: TrainingFormat) -> list[str]:
    """Évaluation recommandée selon le format dominant (l'employé reste libre)."""
    if format == TrainingFormat.PRACTICAL:
        return [
            EvaluationMethod.TECHNICAL_CHALLENGE.value,
            EvaluationMethod.PROFESSIONAL_DOSSIER.value,
            EvaluationMethod.CASE_ANALYSIS.value,
        ]
    if format == TrainingFormat.PROJECT:
        return [
            EvaluationMethod.PROFESSIONAL_DOSSIER.value,
            EvaluationMethod.TECHNICAL_CHALLENGE.value,
            EvaluationMethod.DEFENSE_INTERVIEW.value,
        ]
    if format == TrainingFormat.SIMULATION:
        return [
            EvaluationMethod.CASE_ANALYSIS.value,
            EvaluationMethod.TECHNICAL_CHALLENGE.value,
            EvaluationMethod.DEFENSE_INTERVIEW.value,
        ]
    if format == TrainingFormat.AI_TUTORED:
        return [
            EvaluationMethod.DEFENSE_INTERVIEW.value,
            EvaluationMethod.KNOWLEDGE_TEST.value,
            EvaluationMethod.CASE_ANALYSIS.value,
        ]
    if format == TrainingFormat.COLLABORATIVE:
        return [
            EvaluationMethod.PROFESSIONAL_DOSSIER.value,
            EvaluationMethod.DEFENSE_INTERVIEW.value,
            EvaluationMethod.CASE_ANALYSIS.value,
        ]
    if format == TrainingFormat.INTERACTIVE:
        return [
            EvaluationMethod.KNOWLEDGE_TEST.value,
            EvaluationMethod.DEFENSE_INTERVIEW.value,
            EvaluationMethod.TECHNICAL_CHALLENGE.value,
        ]
    return [
        EvaluationMethod.KNOWLEDGE_TEST.value,
        EvaluationMethod.DEFENSE_INTERVIEW.value,
        EvaluationMethod.PROFESSIONAL_DOSSIER.value,
    ]


def complementary_for(format: TrainingFormat) -> list[dict[str, Any]]:
    """Au maximum deux activités complémentaires, rendues dans leur format natif."""
    if format == TrainingFormat.MULTIMEDIA:
        return [
            {
                "id": "comp-mm-1",
                "format": TrainingFormat.INTERACTIVE.value,
                "title": "Série de drills de consolidation",
                "rationale": "Ancrer les notions par répétition espacée après les épisodes.",
                "minutes": 45,
            },
            {
                "id": "comp-mm-2",
                "format": TrainingFormat.PRACTICAL.value,
                "title": "Lab d’application guidée",
                "rationale": "Vérifier le passage de la compréhension à l’exécution.",
                "minutes": 60,
            },
        ]
    if format == TrainingFormat.INTERACTIVE:
        return [
            {
                "id": "comp-int-1",
                "format": TrainingFormat.MULTIMEDIA.value,
                "title": "Épisode de synthèse",
                "rationale": "Recontextualiser les notions révisées.",
                "minutes": 40,
            }
        ]
    if format == TrainingFormat.PRACTICAL:
        return [
            {
                "id": "comp-pra-1",
                "format": TrainingFormat.SIMULATION.value,
                "title": "Incident à diagnostiquer",
                "rationale": "Confronter la pratique à une situation dégradée.",
                "minutes": 60,
            },
            {
                "id": "comp-pra-2",
                "format": TrainingFormat.MULTIMEDIA.value,
                "title": "Fiche de référence",
                "rationale": "Consolider les commandes et les pièges.",
                "minutes": 30,
            },
        ]
    if format == TrainingFormat.PROJECT:
        return [
            {
                "id": "comp-pro-1",
                "format": TrainingFormat.PRACTICAL.value,
                "title": "Lab préparatoire",
                "rationale": "Sécuriser les gestes techniques avant le projet.",
                "minutes": 60,
            },
            {
                "id": "comp-pro-2",
                "format": TrainingFormat.COLLABORATIVE.value,
                "title": "Revue par les pairs",
                "rationale": "Confronter le livrable à un regard extérieur.",
                "minutes": 45,
            },
        ]
    if format == TrainingFormat.SIMULATION:
        return [
            {
                "id": "comp-sim-1",
                "format": TrainingFormat.PRACTICAL.value,
                "title": "Lab de remédiation",
                "rationale": "Rejouer les gestes échoués en environnement guidé.",
                "minutes": 50,
            }
        ]
    if format == TrainingFormat.AI_TUTORED:
        return [
            {
                "id": "comp-iai-1",
                "format": TrainingFormat.PRACTICAL.value,
                "title": "Exercice appliqué",
                "rationale": "Transformer l’explication en exécution.",
                "minutes": 45,
            }
        ]
    if format == TrainingFormat.COLLABORATIVE:
        return [
            {
                "id": "comp-col-1",
                "format": TrainingFormat.PROJECT.value,
                "title": "Contribution individuelle",
                "rationale": "Isoler la part personnelle du livrable collectif.",
                "minutes": 90,
            }
        ]
    return []


def pad_concepts(pack: dict[str, Any], count: int) -> list[dict[str, Any]]:
    """Complète les notions du pack jusqu'au nombre d'unités attendu."""
    base = pack.get("concepts") or []
    resultats: list[dict[str, Any]] = []
    for index in range(count):
        if not base:
            break
        concept = base[index % max(1, len(base))]
        if index < len(base):
            resultats.append(concept)
        else:
            approfondissement = index // len(base) + 1
            resultats.append(
                {
                    **concept,
                    "title": f"{concept['title']} — approfondissement {approfondissement}",
                    "objective": f"Approfondir : {concept['objective']}",
                }
            )
    return resultats


def labs_for(pack: dict[str, Any], count: int, ctx: BuildContext) -> list[dict[str, Any]]:
    """Ateliers du pack, complétés par des ateliers de remobilisation."""
    labs = pack.get("labs") or []
    concepts = pack.get("concepts") or []
    resultats: list[dict[str, Any]] = []
    for index in range(count):
        if index < len(labs):
            resultats.append(labs[index])
            continue
        concept = concepts[index % max(1, len(concepts))] if concepts else {}
        titre = concept.get("title", ctx.skill_label)
        resultats.append(
            {
                "title": f"Lab complémentaire — {titre}",
                "brief": (f"Appliquer « {titre} » dans un cas différent de celui du module."),
                "environment": "Environnement de travail simulé",
                "steps": [
                    "Reformuler l’objectif",
                    "Réaliser l’activité",
                    "Vérifier selon les critères",
                    "Documenter les écarts",
                ],
                "criteria": [
                    "L’objectif est atteint",
                    "La preuve est produite",
                    "Les décisions sont justifiées",
                ],
                "commands": ["préparer", "exécuter", "vérifier"],
                "hints": [
                    "Comparer avec le cas guidé",
                    "Relire les critères avant de soumettre",
                ],
            }
        )
    return resultats


def scenarios_for(pack: dict[str, Any], count: int, ctx: BuildContext) -> list[dict[str, Any]]:
    """Scénarios du pack, complétés par des situations équivalentes."""
    scenarios = pack.get("scenarios") or []
    concepts = pack.get("concepts") or []
    resultats: list[dict[str, Any]] = []
    for index in range(count):
        if index < len(scenarios):
            resultats.append(scenarios[index])
            continue
        concept = concepts[index % max(1, len(concepts))] if concepts else {}
        titre = concept.get("title", ctx.skill_label)
        resultats.append(
            {
                "title": f"Scénario complémentaire — {titre}",
                "situation": (
                    f"Une situation professionnelle mobilise « {titre} » et dérive progressivement."
                ),
                "signals": [
                    "Écart entre attendu et observé",
                    "Pression de délai",
                    "Documentation incomplète",
                ],
                "console": ["$ statut", "anomalie", "$ historique", "trace partielle"],
                "decisions": [
                    {
                        "prompt": "Première décision ?",
                        "options": [
                            {
                                "label": "Collecter les faits avant d’agir",
                                "outcome": "La cause probable est identifiée.",
                                "score": 2,
                                "feedback": "Le diagnostic précède la correction.",
                            },
                            {
                                "label": "Appliquer une correction immédiate",
                                "outcome": "Le symptôme masque la cause.",
                                "score": 0,
                                "feedback": "Correction non fondée.",
                            },
                        ],
                    },
                    {
                        "prompt": "Comment sécuriser la suite ?",
                        "options": [
                            {
                                "label": "Documenter et faire valider",
                                "outcome": "La décision est traçable.",
                                "score": 2,
                                "feedback": "Validation humaine et traçabilité.",
                            },
                            {
                                "label": "Continuer sans trace",
                                "outcome": "Aucune revue possible.",
                                "score": 0,
                                "feedback": "Risque non maîtrisé.",
                            },
                        ],
                    },
                ],
            }
        )
    return resultats


def iso_timestamp(offset_minutes: int = 0) -> str:
    """Horodatage ISO 8601, identique au format produit par le frontend."""
    moment = datetime.now(UTC).timestamp() + offset_minutes * 60
    return (
        datetime.fromtimestamp(moment, tz=UTC)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def program_id(prefix: str, request_id: str) -> str:
    """Identifiant lisible d'un parcours."""
    return f"{prefix}-{request_id}"


def _raison(unite: dict[str, Any]) -> dict[str, Any]:
    """Raison de présence d'une unité, si elle existe.

    La clé est **absente** quand l'unité n'en porte pas : le serveur ne
    fabrique jamais de justification, et une raison vide ne doit pas être
    confondue avec une raison absente.
    """
    raison = str(unite.get("reason") or "").strip()
    return {"reason": raison} if raison else {}


def program_units(program: dict[str, Any]) -> list[dict[str, Any]]:
    """Liste des unités réelles d'un programme, quel que soit son format.

    Chaque unité porte, lorsqu'elle existe, la **raison** de sa présence :
    elle n'est présente que sur un parcours composé par un agent, et le
    serveur l'a validée. Sur un parcours écrit par les règles du serveur,
    la clé est absente — le serveur ne fabrique jamais de justification.
    """
    format = program.get("format")
    if format == TrainingFormat.MULTIMEDIA.value:
        return [
            {
                "id": item["id"],
                "title": item["title"],
                "minutes": item["estimatedMinutes"],
                "kind": "Épisode",
                **_raison(item),
            }
            for item in program.get("episodes", [])
        ]
    if format == TrainingFormat.INTERACTIVE.value:
        return [
            {
                "id": item["id"],
                "title": item["title"],
                "minutes": item["estimatedMinutes"],
                "kind": "Cartes mémoire",
                **_raison(item),
            }
            for item in program.get("drillSets", [])
        ]
    if format == TrainingFormat.PRACTICAL.value:
        return [
            {
                "id": item["id"],
                "title": item["title"],
                "minutes": item["estimatedMinutes"],
                "kind": "Atelier",
                **_raison(item),
            }
            for item in program.get("labs", [])
        ]
    if format == TrainingFormat.PROJECT.value:
        return [
            {
                "id": item["id"],
                "title": item["title"],
                "minutes": item["estimatedMinutes"],
                "kind": "Jalon",
                **_raison(item),
            }
            for item in program.get("milestones", [])
        ]
    if format == TrainingFormat.SIMULATION.value:
        return [
            {
                "id": item["id"],
                "title": item["title"],
                "minutes": item["estimatedMinutes"],
                "kind": "Scénario",
                **_raison(item),
            }
            for item in program.get("scenarios", [])
        ]
    if format == TrainingFormat.AI_TUTORED.value:
        return [
            {
                "id": item["id"],
                "title": item["topic"],
                "minutes": item["estimatedMinutes"],
                "kind": "Session",
                **_raison(item),
            }
            for item in program.get("tutorSessions", [])
        ]
    if format == TrainingFormat.COLLABORATIVE.value:
        return [
            {
                "id": item["id"],
                "title": item["title"],
                "minutes": item["estimatedMinutes"],
                "kind": "Itération",
                **_raison(item),
            }
            for item in program.get("sprints", [])
        ]
    return []


def program_unit(program: dict[str, Any], unit_id: str) -> dict[str, Any] | None:
    """Objet unité **brut** du programme, par identifiant.

    C'est l'unité telle que le serveur l'a écrite : elle porte tous les
    champs du format — objectif, consignes, exercice, critères. Elle est
    lue pour **contexte** : le tuteur et le formateur s'y appuient, et
    aucun des deux ne la modifie.
    """
    format = program.get("format")
    if format == TrainingFormat.MULTIMEDIA.value:
        collection = program.get("episodes", [])
    elif format == TrainingFormat.INTERACTIVE.value:
        collection = program.get("drillSets", [])
    elif format == TrainingFormat.PRACTICAL.value:
        collection = program.get("labs", [])
    elif format == TrainingFormat.PROJECT.value:
        collection = program.get("milestones", [])
    elif format == TrainingFormat.SIMULATION.value:
        collection = program.get("scenarios", [])
    elif format == TrainingFormat.AI_TUTORED.value:
        collection = program.get("tutorSessions", [])
    elif format == TrainingFormat.COLLABORATIVE.value:
        collection = program.get("sprints", [])
    else:
        return None
    for item in collection:
        if isinstance(item, dict) and item.get("id") == unit_id:
            return item
    return None


def unit_notions(program: dict[str, Any], unit_id: str) -> list[str]:
    """Notions attendues par une unité, telles que le curriculum les définit.

    Ces notions servent de référence à l'analyse des preuves : elles viennent
    du serveur, jamais du client.
    """
    format = program.get("format")
    if format == TrainingFormat.MULTIMEDIA.value:
        for item in program.get("episodes", []):
            if item["id"] == unit_id:
                return list(item.get("keyPoints") or [])
    if format == TrainingFormat.INTERACTIVE.value:
        for item in program.get("drillSets", []):
            if item["id"] == unit_id:
                notions = [item.get("notion", "")]
                notions.extend(card.get("back", "") for card in item.get("cards", []))
                return [notion for notion in notions if notion]
    if format == TrainingFormat.PRACTICAL.value:
        for item in program.get("labs", []):
            if item["id"] == unit_id:
                return [
                    *item.get("successCriteria", []),
                    *item.get("steps", []),
                ]
    if format == TrainingFormat.PROJECT.value:
        for item in program.get("milestones", []):
            if item["id"] == unit_id:
                return [*item.get("criteria", []), *item.get("tasks", [])]
    if format == TrainingFormat.SIMULATION.value:
        for item in program.get("scenarios", []):
            if item["id"] == unit_id:
                return [
                    *item.get("signals", []),
                    *[decision["prompt"] for decision in item.get("decisions", [])],
                ]
    if format == TrainingFormat.AI_TUTORED.value:
        for item in program.get("tutorSessions", []):
            if item["id"] == unit_id:
                return [
                    item.get("objective", ""),
                    *item.get("exercise", {}).get("expected", []),
                ]
    if format == TrainingFormat.COLLABORATIVE.value:
        for item in program.get("sprints", []):
            if item["id"] == unit_id:
                return [
                    item.get("individualTask", ""),
                    *item.get("peerReviewCriteria", []),
                ]
    return []


def capstone_of(program: dict[str, Any]) -> dict[str, str]:
    """Preuve de fin attendue, propre au format."""
    format = program.get("format")
    if format == TrainingFormat.MULTIMEDIA.value:
        return {
            "title": program["synthesisDossier"]["title"],
            "deliverable": ("Dossier de synthèse : quatre sections rédigées + carte conceptuelle"),
        }
    if format == TrainingFormat.INTERACTIVE.value:
        return {
            "title": program["finalChallenge"]["title"],
            "deliverable": "Série mélangée terminée au-dessus du seuil de maîtrise",
        }
    if format == TrainingFormat.PRACTICAL.value:
        return {
            "title": program["finalTask"]["title"],
            "deliverable": program["finalTask"]["deliverable"],
        }
    if format == TrainingFormat.PROJECT.value:
        return {
            "title": "Livrable final du projet",
            "deliverable": " · ".join(program["finalReview"]["acceptance"]),
        }
    if format == TrainingFormat.SIMULATION.value:
        return {
            "title": program["incidentReport"]["title"],
            "deliverable": "Journal de décisions et débrief complété",
        }
    if format == TrainingFormat.AI_TUTORED.value:
        return {
            "title": "Dialogue de maîtrise",
            "deliverable": program["masteryDialogue"]["prompt"],
        }
    if format == TrainingFormat.COLLABORATIVE.value:
        return {
            "title": program["teamDeliverable"]["title"],
            "deliverable": program["teamDeliverable"]["contributionProof"],
        }
    return {"title": "Livrable final", "deliverable": "Preuve de fin de parcours"}


# --- Sept constructeurs (builders.ts) --------------------------------------


def exam_questions(pack: dict[str, Any], count: int, prefix: str) -> list[dict[str, Any]]:
    """Questions d'examen reprises du pack de connaissance."""
    source = pack.get("exam") or []
    resultats: list[dict[str, Any]] = []
    for index in range(count):
        if not source:
            break
        item = source[index % max(1, len(source))]
        resultats.append(
            {
                "id": f"{prefix}-q{index + 1}",
                "type": item["type"],
                "prompt": item["prompt"],
                "options": item["options"],
                "correctIndexes": item["correctIndexes"],
                "explanation": item["explanation"],
                "points": 1,
                "critical": index < 2,
            }
        )
    return resultats


def _socle(
    ctx: BuildContext,
    prefix: str,
    titre: str,
    resume: str,
    objectifs: list[str],
    heures: float,
    unites: list[str],
    evidence_label: str,
    complementary: list[dict[str, Any]],
    recommended: list[str],
    contenu_specifique: dict[str, Any],
    require_all_checkpoints: bool = True,
) -> dict[str, Any]:
    """Socle commun à tous les formats : identité, volume, plan et critères."""
    return {
        "id": program_id(prefix, ctx.request_id),
        "requestId": ctx.request_id,
        "format": ctx.format.value,
        "skillCode": ctx.skill_code,
        "skillLabel": ctx.skill_label,
        "title": titre,
        "summary": resume,
        "domain": ctx.domain.value,
        "subject": ctx.subject,
        "levelFrom": ctx.level_from,
        "levelTo": ctx.level_to,
        "estimatedHours": heures,
        "estimatedDays": estimated_days(ctx, heures),
        "objectives": objectifs,
        "studyPlan": build_study_plan(ctx, heures, unites),
        "completion": completion_criteria(
            heures, len(unites), evidence_label, require_all_checkpoints
        ),
        "complementary": complementary,
        "recommendedEvaluation": recommended,
        "status": "READY",
        "generatedAt": iso_timestamp(),
        **contenu_specifique,
    }


def build_multimedia_program(ctx: BuildContext, pack: dict[str, Any]) -> dict[str, Any]:
    """1. MULTIMÉDIA — épisodes vidéo / article / podcast + dossier de synthèse."""
    count = unit_count(ctx, 55)
    concepts = pad_concepts(pack, count)

    episodes: list[dict[str, Any]] = []
    for index, concept in enumerate(concepts):
        episodes.append(
            {
                "id": f"ep-{ctx.request_id}-{index + 1}",
                "order": index + 1,
                "title": f"Épisode {index + 1} — {concept['title']}",
                "objective": concept["objective"],
                "video": {
                    "title": f"Vidéo : {concept['title']}",
                    "durationMinutes": 18,
                    "chapters": concept["notions"],
                },
                "article": {
                    "title": f"Article de référence : {concept['title']}",
                    "sections": [
                        *concept["notions"],
                        f"Exemple concret : {concept['example']}",
                        f"Piège fréquent : {concept['pitfall']}",
                    ],
                },
                "podcast": {
                    "title": (f"Podcast : retour d’expérience sur {concept['title'].lower()}"),
                    "durationMinutes": 12,
                    "summary": (
                        f"Un professionnel raconte comment il applique "
                        f"« {concept['title']} » et ce qu’il aurait fait différemment."
                    ),
                },
                "keyPoints": concept["notions"],
                "notesPrompt": (
                    f"Rédigez 5 lignes : ce que vous retenez de « {concept['title']} », "
                    f"et comment vous l’appliqueriez à {ctx.subject}."
                ),
                "restitutionQuestion": (
                    f"Expliquez « {concept['title']} » à un collègue en 3 phrases, sans support."
                ),
                "estimatedMinutes": 55,
            }
        )

    unit_minutes = sum(episode["estimatedMinutes"] for episode in episodes)
    total_hours = _round_to_tenth(unit_minutes / 60)

    return _socle(
        ctx,
        "prg-mm",
        f"{ctx.skill_label} — parcours multimédias",
        (
            f"Un parcours documenté en {len(episodes)} épisodes : vidéo, article, podcast "
            f"et notes guidées, jusqu’à un dossier de synthèse personnel sur "
            f"« {ctx.subject} »."
        ),
        [
            f"Comprendre les notions clés de « {ctx.subject} »",
            "Relier chaque notion à une situation réelle de votre poste",
            "Constituer un dossier de synthèse réutilisable",
            "Restituer la démarche sans support",
        ],
        total_hours,
        [episode["title"] for episode in episodes],
        "Dossier de synthèse complet, carte conceptuelle et restitution écrite",
        complementary_for(TrainingFormat.MULTIMEDIA),
        recommended_evaluations(TrainingFormat.MULTIMEDIA),
        {
            "episodes": episodes,
            "synthesisDossier": {
                "title": f"Dossier de synthèse — {ctx.subject}",
                "sections": [
                    "Ce que j’ai compris : notions et définitions personnelles",
                    "Ce que j’ai observé : exemples issus de mon poste",
                    "Ce que je saurais faire demain : trois applications concrètes",
                    "Ce qui reste fragile : points à consolider",
                ],
                "conceptMap": [concept["title"] for concept in (pack.get("concepts") or [])[:8]],
            },
        },
        require_all_checkpoints=False,
    )


def build_interactive_program(ctx: BuildContext, pack: dict[str, Any]) -> dict[str, Any]:
    """2. INTERACTIVE — decks de drills, répétition espacée, seuil de maîtrise."""
    count = unit_count(ctx, 55)
    concepts = pad_concepts(pack, count)

    drill_sets: list[dict[str, Any]] = []
    for index, concept in enumerate(concepts):
        questions = exam_questions(pack, 6, f"deck{index + 1}-{ctx.request_id}")
        drill_sets.append(
            {
                "id": f"deck-{ctx.request_id}-{index + 1}",
                "order": index + 1,
                "title": f"Deck {index + 1} — {concept['title']}",
                "notion": concept["title"],
                "cards": [
                    {
                        "front": f"{concept['title']} — notion {card_index + 1}",
                        "back": notion,
                    }
                    for card_index, notion in enumerate(concept["notions"])
                ],
                "drills": [
                    {
                        **question,
                        "id": f"deck-{ctx.request_id}-{index + 1}-q{question_index + 1}",
                        "prompt": str(question["prompt"]),
                    }
                    for question_index, question in enumerate(questions)
                ],
                "masteryThreshold": 80,
                "spacedReview": [
                    "J+1 — rappel actif",
                    "J+3 — série mélangée",
                    "J+7 — test de rétention",
                ],
                "estimatedMinutes": 55,
            }
        )

    unit_minutes = sum(item["estimatedMinutes"] for item in drill_sets)
    total_hours = _round_to_tenth(unit_minutes / 60)

    return _socle(
        ctx,
        "prg-int",
        f"{ctx.skill_label} — parcours interactif",
        (
            "Une progression par decks de drills avec répétition espacée : "
            f"{len(drill_sets)} decks, cartes de révision, séries de questions "
            "et seuil de maîtrise à 80 %."
        ),
        [
            f"Mémoriser durablement les notions de « {ctx.subject} »",
            "Répondre avec précision sur les cas ambigus",
            "Maintenir la rétention sur plusieurs jours",
        ],
        total_hours,
        [item["title"] for item in drill_sets],
        "Tous les decks au-dessus de 80 % de maîtrise, sur plusieurs sessions espacées",
        complementary_for(TrainingFormat.INTERACTIVE),
        recommended_evaluations(TrainingFormat.INTERACTIVE),
        {
            "drillSets": drill_sets,
            "finalChallenge": {
                "title": f"Défi final — série mélangée sur {ctx.subject}",
                "rules": [
                    "30 questions mélangées, sans indice",
                    "Chronomètre indicatif : 25 minutes",
                    "Seuil de maîtrise : 80 %",
                    "Les erreurs renvoient au deck correspondant",
                ],
                "questions": exam_questions(pack, 10, f"final-{ctx.request_id}"),
            },
        },
    )


def build_practical_program(ctx: BuildContext, pack: dict[str, Any]) -> dict[str, Any]:
    """3. PRATIQUE — ateliers réels, environnement, critères, validation par preuve."""
    count = unit_count(ctx, 75)
    labs = labs_for(pack, count, ctx)

    unites: list[dict[str, Any]] = []
    for index, lab in enumerate(labs):
        unites.append(
            {
                "id": f"lab-{ctx.request_id}-{index + 1}",
                "order": index + 1,
                "title": f"Atelier {index + 1} — {lab['title']}",
                "brief": lab["brief"],
                "environment": lab["environment"],
                "steps": lab["steps"],
                "hints": lab["hints"],
                "commands": lab["commands"],
                "successCriteria": lab["criteria"],
                "validationMode": "CRITERIA" if index == len(labs) - 1 else "AUTO",
                "estimatedMinutes": 75,
            }
        )

    unit_minutes = sum(unit["estimatedMinutes"] for unit in unites)
    total_hours = _round_to_tenth(unit_minutes / 60)

    return _socle(
        ctx,
        "prg-pra",
        f"{ctx.skill_label} — parcours pratique",
        (
            f"{len(unites)} ateliers en environnement contrôlé, avec consignes, indices, "
            "commandes et critères de validation. La preuve de maîtrise est l’exécution, "
            "pas un questionnaire."
        ),
        [
            f"Exécuter les gestes techniques de « {ctx.subject} »",
            "Diagnostiquer et corriger une erreur",
            "Produire un résultat vérifiable selon des critères",
        ],
        total_hours,
        [unit["title"] for unit in unites],
        "Tous les ateliers validés + tâche pratique finale conforme aux critères",
        complementary_for(TrainingFormat.PRACTICAL),
        recommended_evaluations(TrainingFormat.PRACTICAL),
        {
            "labs": unites,
            "finalTask": {
                "title": f"Tâche pratique finale — {ctx.subject}",
                "brief": (
                    "Sans aide ni indice : réalisez la tâche complète de bout en bout "
                    "et documentez vos décisions."
                ),
                "criteria": [
                    "Le résultat attendu est produit",
                    "Les critères du dernier atelier sont tous respectés",
                    "Les décisions techniques sont justifiées",
                    "Aucune étape critique n’a été sautée",
                ],
                "deliverable": ("Résultat d’exécution + journal des commandes et décisions"),
            },
        },
    )


def build_project_program(ctx: BuildContext, pack: dict[str, Any]) -> dict[str, Any]:
    """4. PROJET — jalons, livrables intermédiaires, revue finale par rubrique."""
    count = unit_count(ctx, 150, 6, 8)
    concepts = pad_concepts(pack, count)

    milestones: list[dict[str, Any]] = []
    for index, concept in enumerate(concepts):
        premiere_notion = concept["notions"][0] if concept["notions"] else concept["title"]
        milestones.append(
            {
                "id": f"ms-{ctx.request_id}-{index + 1}",
                "order": index + 1,
                "title": f"Jalon {index + 1} — {concept['title']}",
                "brief": (
                    f"Produisez le livrable de ce jalon en mobilisant "
                    f"« {concept['title']} » sur le projet « {ctx.subject} »."
                ),
                "deliverable": f"Livrable J{index + 1} : {premiere_notion}",
                "tasks": [
                    f"Analyser le besoin lié à {concept['title'].lower()}",
                    f"Réaliser : {concept['example']}",
                    "Documenter les décisions et les compromis",
                    "Soumettre le livrable pour revue",
                ],
                "criteria": [
                    "Le livrable répond au besoin",
                    f"Le piège suivant est évité : {concept['pitfall']}",
                    "La documentation permet une reprise par un pair",
                ],
                "estimatedMinutes": 150,
            }
        )

    unit_minutes = sum(item["estimatedMinutes"] for item in milestones)
    total_hours = _round_to_tenth(unit_minutes / 60)

    return _socle(
        ctx,
        "prg-pro",
        f"{ctx.skill_label} — projet guidé",
        (
            f"Un projet réel découpé en {len(milestones)} jalons avec livrables "
            "intermédiaires, revue par critères et livrable final."
        ),
        [
            f"Piloter un projet complet sur « {ctx.subject} »",
            "Produire des livrables intermédiaires de qualité",
            "Justifier les décisions techniques et organisationnelles",
        ],
        total_hours,
        [item["title"] for item in milestones],
        "Tous les jalons validés + livrable final accepté selon la rubrique",
        complementary_for(TrainingFormat.PROJECT),
        recommended_evaluations(TrainingFormat.PROJECT),
        {
            "milestones": milestones,
            "finalReview": {
                "rubric": [
                    "Pertinence de la solution (30 %)",
                    "Qualité de la réalisation (25 %)",
                    "Documentation et reproductibilité (20 %)",
                    "Justification des décisions (15 %)",
                    "Autonomie et gestion des risques (10 %)",
                ],
                "acceptance": [
                    "Tous les jalons ont un livrable",
                    "Le livrable final fonctionne ou est démontrable",
                    "La documentation permet une reprise",
                    "Les critères éliminatoires sont respectés",
                ],
            },
        },
    )


def build_simulation_program(ctx: BuildContext, pack: dict[str, Any]) -> dict[str, Any]:
    """5. SIMULATION — scénarios, décisions, conséquences, débrief."""
    count = unit_count(ctx, 80)
    scenarios = scenarios_for(pack, count, ctx)

    unites: list[dict[str, Any]] = []
    for index, scenario in enumerate(scenarios):
        decisions = []
        for decision_index, decision in enumerate(scenario["decisions"]):
            decisions.append(
                {
                    "id": f"dec-{index + 1}-{decision_index + 1}",
                    "prompt": decision["prompt"],
                    "options": [
                        {
                            "label": option["label"],
                            "outcome": option["outcome"],
                            "score": option["score"],
                            "feedback": option["feedback"],
                        }
                        for option in decision["options"]
                    ],
                }
            )
        unites.append(
            {
                "id": f"sim-{ctx.request_id}-{index + 1}",
                "order": index + 1,
                "title": f"Scénario {index + 1} — {scenario['title']}",
                "situation": scenario["situation"],
                "signals": scenario["signals"],
                "consoleLines": scenario["console"],
                "decisions": decisions,
                "debriefQuestions": [
                    (
                        "Quel signal avez-vous exploité en premier "
                        f"({', '.join(scenario['signals'])}) ? Pourquoi ?"
                    ),
                    ("Quelle décision auriez-vous prise différemment avec plus d’informations ?"),
                    "Quelle mesure préventive auriez-vous mise en place ?",
                ],
                "estimatedMinutes": 80,
            }
        )

    unit_minutes = sum(unit["estimatedMinutes"] for unit in unites)
    total_hours = _round_to_tenth(unit_minutes / 60)

    return _socle(
        ctx,
        "prg-sim",
        f"{ctx.skill_label} — laboratoire de simulation",
        (
            f"{len(unites)} incidents simulés sur « {ctx.subject} » : signaux, décisions, "
            "conséquences immédiates et débrief. La maîtrise se prouve par les décisions prises."
        ),
        [
            "Diagnostiquer une situation dégradée",
            "Décider sous contrainte et assumer les conséquences",
            "Tirer un enseignement de chaque scénario",
        ],
        total_hours,
        [unit["title"] for unit in unites],
        "Tous les scénarios résolus avec un score de décision suffisant + débrief complété",
        complementary_for(TrainingFormat.SIMULATION),
        recommended_evaluations(TrainingFormat.SIMULATION),
        {
            "scenarios": unites,
            "incidentReport": {
                "title": f"Journal de décisions — {ctx.subject}",
                "sections": [
                    "Situation et signaux observés",
                    "Hypothèses écartées et raisons",
                    "Décisions prises et conséquences",
                    "Mesure préventive proposée",
                ],
            },
        },
    )


def build_ai_tutored_program(ctx: BuildContext, pack: dict[str, Any]) -> dict[str, Any]:
    """6. TUTEUR IA — sessions socratiques, niveaux d’explication, teach-back."""
    count = unit_count(ctx, 55)
    concepts = pad_concepts(pack, count)

    sessions: list[dict[str, Any]] = []
    for index, concept in enumerate(concepts):
        sessions.append(
            {
                "id": f"tut-{ctx.request_id}-{index + 1}",
                "order": index + 1,
                "topic": concept["title"],
                "objective": concept["objective"],
                "opening": (
                    "Expliquez-moi avec vos mots ce que vous comprenez déjà de "
                    f"« {concept['title']} »."
                ),
                "socraticPrompts": [
                    "Pourquoi cela fonctionne-t-il selon vous ?",
                    "Que se passerait-il si l’on faisait l’inverse ?",
                    f"Quel exemple de votre poste illustre « {concept['title']} » ?",
                    "Quelle est la limite de cette approche ?",
                ],
                "explanationLevels": [
                    f"Niveau 1 — analogie simple : {concept['example']}",
                    f"Niveau 2 — mécanisme : {' ; '.join(concept['notions'])}",
                    f"Niveau 3 — cas limite et piège : {concept['pitfall']}",
                ],
                "exercise": {
                    "prompt": (
                        f"Résolvez un exercice nouveau sur « {concept['title']} » sans aide."
                    ),
                    "expected": concept["notions"],
                    "hints": [
                        "Reformuler la question",
                        "Identifier la notion concernée",
                    ],
                },
                "teachBack": {
                    "prompt": (
                        f"Expliquez « {concept['title']} » comme si votre interlocuteur "
                        "ne connaissait rien au sujet."
                    ),
                    "keywords": concept["notions"],
                },
                "estimatedMinutes": 55,
            }
        )

    unit_minutes = sum(item["estimatedMinutes"] for item in sessions)
    total_hours = _round_to_tenth(unit_minutes / 60)

    return _socle(
        ctx,
        "prg-iai",
        f"{ctx.skill_label} — tutorat IA",
        (
            f"{len(sessions)} sessions de dialogue socratique, avec explications à trois "
            "niveaux, exercices générés et teach-back final."
        ),
        [
            f"Formuler avec précision les notions de « {ctx.subject} »",
            "Résoudre un exercice nouveau sans aide",
            "Expliquer la démarche à un non-spécialiste",
        ],
        total_hours,
        [item["topic"] for item in sessions],
        "Toutes les sessions terminées + teach-back validé + exercice nouveau réussi",
        complementary_for(TrainingFormat.AI_TUTORED),
        recommended_evaluations(TrainingFormat.AI_TUTORED),
        {
            "tutorSessions": sessions,
            "masteryDialogue": {
                "prompt": (
                    "Dernière étape : le tuteur vous propose un cas inédit sur "
                    f"« {ctx.subject} ». Vous devez le résoudre en expliquant chaque choix."
                ),
                "criteria": [
                    "Le raisonnement est explicite",
                    "Les notions sont nommées correctement",
                    "Les limites sont reconnues",
                    "L’exercice nouveau est résolu",
                ],
            },
        },
        require_all_checkpoints=False,
    )


def build_collaborative_program(ctx: BuildContext, pack: dict[str, Any]) -> dict[str, Any]:
    """7. COLLABORATIF — sprints d’équipe, rôles, revue par les pairs, livrable commun."""
    count = unit_count(ctx, 210, 4, 6)
    concepts = pad_concepts(pack, count)

    sprints: list[dict[str, Any]] = []
    for index, concept in enumerate(concepts):
        sprints.append(
            {
                "id": f"spr-{ctx.request_id}-{index + 1}",
                "order": index + 1,
                "title": f"Sprint {index + 1} — {concept['title']}",
                "teamGoal": (
                    f"L’équipe fait progresser le livrable commun sur « {ctx.subject} » "
                    f"en travaillant « {concept['title']} »."
                ),
                "roles": [
                    {
                        "name": "Pilote de sprint",
                        "mission": "Cadre l’objectif et arbitre les priorités",
                        "assignee": "Membre A",
                    },
                    {
                        "name": "Réalisateur",
                        "mission": (f"Produit la partie liée à {concept['title'].lower()}"),
                        "assignee": "Vous",
                    },
                    {
                        "name": "Relecteur",
                        "mission": "Revue critique et contrôle qualité",
                        "assignee": "Membre B",
                    },
                ],
                "individualTask": (
                    f"Produire votre contribution personnelle sur « {concept['title']} » "
                    "et la documenter."
                ),
                "deliverable": (
                    "Contribution individuelle + mise à jour du livrable d’équipe "
                    f"(sprint {index + 1})"
                ),
                "peerReviewCriteria": [
                    "La contribution répond au besoin du sprint",
                    "Les décisions sont explicables",
                    "Le livrable reste compréhensible par un pair",
                ],
                "syncCheckpoints": [
                    "Début de sprint — cadrage",
                    "Mi-sprint — point de blocage",
                    "Fin de sprint — revue",
                ],
                "estimatedMinutes": 210,
            }
        )

    unit_minutes = sum(item["estimatedMinutes"] for item in sprints)
    total_hours = _round_to_tenth(unit_minutes / 60)

    return _socle(
        ctx,
        "prg-col",
        f"{ctx.skill_label} — parcours collaboratif",
        (
            f"{len(sprints)} sprints d’équipe autour d’un livrable commun : rôles "
            "tournants, contribution individuelle identifiable, revues par les pairs."
        ),
        [
            f"Contribuer à un livrable collectif sur « {ctx.subject} »",
            "Réviser le travail d’un pair avec des critères explicites",
            "Rendre sa contribution individuelle vérifiable",
        ],
        total_hours,
        [item["title"] for item in sprints],
        (
            "Livrable d’équipe accepté + contribution individuelle identifiée "
            "+ toutes les revues réalisées"
        ),
        complementary_for(TrainingFormat.COLLABORATIVE),
        recommended_evaluations(TrainingFormat.COLLABORATIVE),
        {
            "sprints": sprints,
            "teamDeliverable": {
                "title": pack.get("teamMission", f"Livrable collectif — {ctx.subject}"),
                "acceptance": [
                    "Le livrable commun est complet",
                    "Chaque membre a une contribution traçable",
                    "Les revues sont documentées",
                    "Les décisions collectives sont justifiées",
                ],
                "contributionProof": (
                    "Journal de contribution individuelle : tâches, décisions, revues effectuées"
                ),
            },
        },
    )


def _liste_unites(program: dict[str, Any]) -> str:
    """Nom de la collection qui porte les unités du programme."""
    format = program.get("format")
    if format == TrainingFormat.MULTIMEDIA.value:
        return "episodes"
    if format == TrainingFormat.INTERACTIVE.value:
        return "drillSets"
    if format == TrainingFormat.PRACTICAL.value:
        return "labs"
    if format == TrainingFormat.PROJECT.value:
        return "milestones"
    if format == TrainingFormat.SIMULATION.value:
        return "scenarios"
    if format == TrainingFormat.AI_TUTORED.value:
        return "tutorSessions"
    if format == TrainingFormat.COLLABORATIVE.value:
        return "sprints"
    return ""


def filter_units(program: dict[str, Any], removed: list[str]) -> dict[str, Any]:
    """Retire les unités désignées par le superviseur."""
    if not removed:
        return program
    cle = _liste_unites(program)
    if not cle:
        return program
    gardes = [item for item in program.get(cle, []) if item["id"] not in removed]
    return {**program, cle: gardes}


def scale_units(program: dict[str, Any], target_minutes: int) -> dict[str, Any]:
    """Redistribue une durée cible sur les unités réellement conservées.

    La somme des minutes unitaires devient exactement la cible : la condition
    de fin reste toujours atteignable et la durée affichée reste celle qui est
    réellement créditée.
    """
    unites = program_units(program)
    if not unites:
        return program
    total = sum(unit["minutes"] for unit in unites)
    if total <= 0:
        return program
    cible = max(round(target_minutes), len(unites))
    bruts = [max(1, math.floor((unit["minutes"] / total) * cible)) for unit in unites]
    reste = cible - sum(bruts)
    redimensionnes = []
    for valeur in bruts:
        if reste > 0:
            reste -= 1
            valeur += 1
        redimensionnes.append(valeur)
    par_id = {unit["id"]: redimensionnes[index] for index, unit in enumerate(unites)}
    cle = _liste_unites(program)
    if not cle:
        return program
    return {
        **program,
        cle: [
            {**item, "estimatedMinutes": par_id.get(item["id"], item["estimatedMinutes"])}
            for item in program.get(cle, [])
        ],
    }


def apply_modification(
    program: dict[str, Any], removed: list[str], adjusted_hours: float | None
) -> dict[str, Any]:
    """Applique une modification réelle du superviseur au curriculum.

    Le plan d'étude, les critères de fin et la durée changent vraiment : ce
    n'est pas un commentaire.
    """
    if not removed and not adjusted_hours:
        return program
    mis_a_jour = filter_units(program, removed)
    restantes = program_units(mis_a_jour)
    minutes = sum(unit["minutes"] for unit in restantes)
    redimensionne = mis_a_jour

    if adjusted_hours and adjusted_hours > 0:
        cible = max(round(adjusted_hours * 60), len(restantes))
        redimensionne = scale_units(mis_a_jour, cible)
        minutes = sum(unit["minutes"] for unit in program_units(redimensionne))

    heures = _round_to_tenth(minutes / 60)
    completion = dict(redimensionne.get("completion", {}))
    completion["requiredUnits"] = len(restantes)
    completion["minMinutes"] = minutes
    plan = list(redimensionne.get("studyPlan", []))

    return {
        **redimensionne,
        "estimatedHours": heures,
        "estimatedDays": max(2, round(heures / 2)),
        "studyPlan": plan[: max(3, len(restantes))],
        "completion": completion,
    }


def build_program(ctx: BuildContext, pack: dict[str, Any]) -> dict[str, Any]:
    """Point d'entrée unique : choisit le constructeur, jamais un gabarit commun."""
    builders = {
        TrainingFormat.MULTIMEDIA: build_multimedia_program,
        TrainingFormat.INTERACTIVE: build_interactive_program,
        TrainingFormat.PRACTICAL: build_practical_program,
        TrainingFormat.PROJECT: build_project_program,
        TrainingFormat.SIMULATION: build_simulation_program,
        TrainingFormat.AI_TUTORED: build_ai_tutored_program,
        TrainingFormat.COLLABORATIVE: build_collaborative_program,
    }
    builder = builders.get(ctx.format, build_multimedia_program)
    return builder(ctx, pack)

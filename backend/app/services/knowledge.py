"""Socle de connaissances pédagogiques.

Le serveur est l'autorité : le contenu des parcours et des épreuves vit ici,
pas dans le navigateur. Le fichier `app/data/knowledge.json` porte les six
packs suivis en démonstration ; toute compétence sans pack reçoit un pack
procédural, construit à partir du domaine métier.
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.models.enums import Domain

CHEMIN = Path(__file__).resolve().parent.parent / "data" / "knowledge.json"

# Vocabulaire par domaine pour les compétences sans pack dédié.
VOCABULAIRE: dict[str, dict[str, str]] = {
    "DEV": {
        "unit": "module applicatif",
        "actor": "développeur",
        "artefact": "dépôt de code",
        "measure": "qualité de livraison",
    },
    "DATA_AI": {
        "unit": "pipeline de données",
        "actor": "data engineer",
        "artefact": "jeu de données validé",
        "measure": "fiabilité des résultats",
    },
    "ECOMMERCE": {
        "unit": "parcours d’achat",
        "actor": "responsable e-commerce",
        "artefact": "tableau de conversion",
        "measure": "taux de conversion",
    },
    "AUDIT_QUALITY": {
        "unit": "chantier d’audit",
        "actor": "auditeur",
        "artefact": "rapport d’audit",
        "measure": "conformité constatée",
    },
    "MARKETING": {
        "unit": "campagne",
        "actor": "responsable marketing",
        "artefact": "plan de campagne",
        "measure": "performance des campagnes",
    },
    "RH": {
        "unit": "processus RH",
        "actor": "responsable RH",
        "artefact": "dossier structuré",
        "measure": "qualité du processus",
    },
    "FINANCE": {
        "unit": "cycle financier",
        "actor": "analyste financier",
        "artefact": "analyse chiffrée",
        "measure": "fiabilité des analyses",
    },
    "DESIGN": {
        "unit": "parcours utilisateur",
        "actor": "designer",
        "artefact": "maquette testée",
        "measure": "utilisabilité",
    },
    "OTHER": {
        "unit": "activité professionnelle",
        "actor": "professionnel",
        "artefact": "livrable documenté",
        "measure": "maîtrise observée",
    },
}

ANGLES = (
    "Fondamentaux et vocabulaire",
    "Cadre professionnel",
    "Méthode et démarche",
    "Outils et environnement",
    "Cas standard",
    "Cas dégradé",
    "Qualité et contrôle",
    "Risques et conformité",
    "Communication",
    "Amélioration continue",
    "Cas complexe",
    "Synthèse et transfert",
)


@lru_cache(maxsize=1)
def packs() -> tuple[dict[str, Any], ...]:
    """Packs de connaissance suivis, chargés une seule fois."""
    with CHEMIN.open(encoding="utf-8") as fichier:
        return tuple(json.load(fichier))


def pack_procedural(
    skill_code: str, skill_label: str, subject: str, domain: Domain
) -> dict[str, Any]:
    """Pack construit à partir du métier, pour une compétence sans pack dédié."""
    vocabulaire = VOCABULAIRE[domain.value]
    base = subject or skill_label

    objectifs = {
        "Fondamentaux et vocabulaire": f"Poser les bases de {base} et lever les ambiguïtés.",
        "Cadre professionnel": f"Situer {base} dans le métier de {vocabulaire['actor']}.",
        "Méthode et démarche": f"Appliquer une démarche structurée sur {base}.",
        "Outils et environnement": f"Maîtriser les outils associés à {base}.",
        "Cas standard": f"Traiter un cas standard de {base} sans aide.",
        "Cas dégradé": f"Diagnostiquer une situation dégradée liée à {base}.",
        "Qualité et contrôle": f"Contrôler la qualité du {vocabulaire['unit']}.",
        "Risques et conformité": "Identifier les risques et les règles applicables.",
        "Communication": f"Présenter et justifier une décision sur {base}.",
        "Amélioration continue": f"Mesurer et améliorer {vocabulaire['measure']}.",
        "Cas complexe": "Résoudre un cas complexe mobilisant plusieurs notions.",
        "Synthèse et transfert": f"Transposer la maîtrise de {base} à un nouveau contexte.",
    }

    concepts = [
        {
            "title": f"{base} — {suffix}",
            "objective": objectifs[suffix],
            "notions": [
                f"Notion clé : {base.lower()} dans le contexte {vocabulaire['unit']}",
                f"Repère professionnel attendu pour un {vocabulaire['actor']}",
                f"Critère d’évaluation observable sur {vocabulaire['artefact']}",
            ],
            "example": (
                f"Un {vocabulaire['actor']} applique {base} sur un "
                f"{vocabulaire['unit']} et documente le résultat dans le "
                f"{vocabulaire['artefact']}."
            ),
            "pitfall": (f"Traiter {base} de façon isolée sans mesurer {vocabulaire['measure']}."),
        }
        for suffix in ANGLES
    ]

    labs = []
    for index, suffix in enumerate(ANGLES[:6]):
        labs.append(
            {
                "title": f"Mise en pratique — {suffix}",
                "brief": f"{objectifs[suffix]} Vous produisez un résultat vérifiable.",
                "environment": f"Environnement de travail simulé ({vocabulaire['unit']})",
                "steps": [
                    "Lire la consigne et reformuler l’objectif",
                    f"Réaliser l’activité sur {base}",
                    "Documenter les décisions prises",
                    "Vérifier le résultat selon les critères",
                ],
                "criteria": [
                    "L’objectif est atteint",
                    f"Le {vocabulaire['artefact']} est complet",
                    "Les décisions sont justifiées",
                ],
                "commands": (
                    ["étape 1", "étape 2", "vérification"]
                    if index < 3
                    else ["analyse", "correction", "validation"]
                ),
                "hints": [
                    "Revenir à l’objectif pédagogique",
                    "Comparer avec un cas standard",
                ],
            }
        )

    scenarios = [
        {
            "title": f"Incident sur {base}",
            "situation": (
                f"Un {vocabulaire['unit']} présente un dysfonctionnement lié à "
                f"{base}. Le {vocabulaire['actor']} doit réagir."
            ),
            "signals": [
                "Écart constaté sur le résultat attendu",
                "Aucune documentation récente",
                "Pression de délai",
            ],
            "console": [
                "$ statut",
                "anomalie détectée",
                "$ historique",
                "aucune trace récente",
            ],
            "decisions": [
                {
                    "prompt": "Première action ?",
                    "options": [
                        {
                            "label": "Collecter les faits et délimiter le problème",
                            "outcome": "Vous identifiez la cause probable.",
                            "score": 2,
                            "feedback": "Le diagnostic précède la correction.",
                        },
                        {
                            "label": "Corriger immédiatement au hasard",
                            "outcome": "Le problème persiste et le risque augmente.",
                            "score": 0,
                            "feedback": "Action non fondée sur des faits.",
                        },
                    ],
                },
                {
                    "prompt": "Comment sécuriser la décision ?",
                    "options": [
                        {
                            "label": "Documenter et faire valider par un pair",
                            "outcome": "La décision est traçable et validée.",
                            "score": 2,
                            "feedback": "Traçabilité et validation humaine.",
                        },
                        {
                            "label": "Décider seul sans trace",
                            "outcome": "Aucune possibilité de revue.",
                            "score": 0,
                            "feedback": "Risque de décision non vérifiable.",
                        },
                    ],
                },
            ],
        }
    ]

    examen = [
        {
            "type": "QCM",
            "prompt": (f"Quel est l’objectif principal de {base} pour un {vocabulaire['actor']} ?"),
            "options": [
                f"Améliorer {vocabulaire['measure']}",
                "Réduire les coûts uniquement",
                "Supprimer les contrôles",
                "Éviter la documentation",
            ],
            "correctIndexes": [0],
            "explanation": f"La maîtrise de {base} sert {vocabulaire['measure']}.",
        },
        {
            "type": "TRUE_FALSE",
            "prompt": f"Une observation d’usage suffit à prouver la maîtrise de {base}.",
            "options": ["Vrai", "Faux"],
            "correctIndexes": [1],
            "explanation": (
                "Une observation ne prouve pas la maîtrise ; une évaluation est nécessaire."
            ),
        },
        {
            "type": "MULTI",
            "prompt": f"Quelles pratiques renforcent la maîtrise de {base} ?",
            "options": [
                "Pratique délibérée",
                "Documentation",
                "Évitement des cas difficiles",
                "Retour d’expérience",
            ],
            "correctIndexes": [0, 1, 3],
            "explanation": "Éviter les cas difficiles empêche la progression.",
        },
        {
            "type": "SCENARIO",
            "prompt": f"Un {vocabulaire['unit']} dérive. Que faites-vous en premier ?",
            "options": [
                "Collecter les faits",
                "Changer tout le processus",
                "Ignorer",
                "Attendre la fin du mois",
            ],
            "correctIndexes": [0],
            "explanation": "Le diagnostic factuel précède toute décision.",
        },
        {
            "type": "TECHNICAL",
            "prompt": (
                f"Décrivez une situation où vous avez appliqué {base} et le résultat obtenu."
            ),
            "options": ["Réponse libre"],
            "correctIndexes": [],
            "explanation": "La réponse est évaluée sur la structure et la preuve.",
        },
    ]

    return {
        "key": skill_code.lower(),
        "label": skill_label,
        "subject": base,
        "concepts": concepts,
        "labs": labs,
        "scenarios": scenarios,
        "exam": examen,
        "tutorSeeds": [f"Comment abordez-vous {suffix.lower()} ?" for suffix in ANGLES[:6]],
        "teamMission": (
            f"Produire un {vocabulaire['artefact']} collectif démontrant la maîtrise de {base}"
        ),
        "caseContext": (
            f"Une organisation doit améliorer {vocabulaire['measure']} sur son "
            f"{vocabulaire['unit']}, avec des moyens limités."
        ),
        "caseSymptoms": [
            "Résultats irréguliers",
            "Processus non documenté",
            "Décisions non tracées",
        ],
    }


def knowledge_for(
    skill_code: str, skill_label: str, subject: str, domain: Domain
) -> dict[str, Any]:
    """Pack de connaissance adapté à une compétence suivie."""
    recherche = f"{skill_code} {skill_label} {subject}".lower()
    for pack in packs():
        if pack["key"] in recherche:
            return {**pack, "subject": subject or pack["subject"]}
    return pack_procedural(skill_code, skill_label, subject, domain)

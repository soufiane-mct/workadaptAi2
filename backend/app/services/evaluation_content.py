"""Contenu des épreuves : port fidèle des cinq constructeurs du frontend.

Le frontend porte la même logique en TypeScript
(`frontend/src/app/core/data/evaluation/builders.ts`). Le serveur en devient
l'autorité : le document d'une épreuve est construit ici, à partir du
parcours réellement suivi, et jamais dans le navigateur.

Les cinq méthodes restent cinq instruments réellement distincts : aucun
contenu de formation n'est réutilisé. Le JSON produit conserve les clés
`camelCase` du contrat frontend : le raccordement de l'interface (incrément
B7) n'a alors aucune conversion à faire.
"""

from typing import Any

from app.models.enums import EvaluationMethod
from app.services.knowledge import knowledge_for

# Types de question du test de connaissances.
QCM = "QCM"
MULTI = "MULTI"
SCENARIO = "SCENARIO"
TRUE_FALSE = "TRUE_FALSE"
TECHNICAL = "TECHNICAL"

# Sections du test de connaissances.
SECTIONS_TEST = [
    ("Notions fondamentales", 0, 6),
    ("Application professionnelle", 6, 12),
    ("Diagnostic et erreurs fréquentes", 12, 18),
    ("Mises en situation", 18, 24),
]

OBJECTIFS_SECTION = [
    "Vérifier les définitions et les mécanismes",
    "Vérifier le passage à la pratique",
    "Vérifier la capacité à repérer une erreur",
    "Vérifier le jugement en situation",
]


def program_topics(program: dict[str, Any]) -> list[dict[str, Any]]:
    """Sujets réellement travaillés dans le programme suivi."""
    format = program.get("format")
    if format == "MULTIMEDIA":
        return [
            {
                "title": episode["title"],
                "objective": episode["objective"],
                "notions": list(episode.get("keyPoints") or []),
            }
            for episode in program.get("episodes", [])
        ]
    if format == "INTERACTIVE":
        return [
            {
                "title": item["title"],
                "objective": f"Maîtriser {item['notion']}",
                "notions": [card.get("back", "") for card in item.get("cards", [])],
            }
            for item in program.get("drillSets", [])
        ]
    if format == "PRACTICAL":
        return [
            {
                "title": lab["title"],
                "objective": lab["brief"],
                "notions": list(lab.get("successCriteria") or []),
            }
            for lab in program.get("labs", [])
        ]
    if format == "PROJECT":
        return [
            {
                "title": milestone["title"],
                "objective": milestone["brief"],
                "notions": list(milestone.get("criteria") or []),
            }
            for milestone in program.get("milestones", [])
        ]
    if format == "SIMULATION":
        return [
            {
                "title": scenario["title"],
                "objective": scenario["situation"],
                "notions": list(scenario.get("signals") or []),
            }
            for scenario in program.get("scenarios", [])
        ]
    if format == "AI_TUTORED":
        return [
            {
                "title": session["topic"],
                "objective": session["objective"],
                "notions": list(session.get("teachBack", {}).get("keywords") or []),
            }
            for session in program.get("tutorSessions", [])
        ]
    if format == "COLLABORATIVE":
        return [
            {
                "title": sprint["title"],
                "objective": sprint["teamGoal"],
                "notions": list(sprint.get("peerReviewCriteria") or []),
            }
            for sprint in program.get("sprints", [])
        ]
    return []


def question_from_topic(topic: dict[str, Any], index: int, prefix: str) -> dict[str, Any]:
    """Question dérivée d'un sujet travaillé, quand le pack n'en fournit pas."""
    notion = (topic.get("notions") or [topic.get("title", "")])[0]
    kind = index % 4
    types = {0: MULTI, 1: SCENARIO, 2: TRUE_FALSE, 3: TECHNICAL}
    if kind == 1:
        prompt = (
            f"Situation : {topic.get('objective', '')} Quelle décision est la plus défendable ?"
        )
    elif kind == 2:
        prompt = (
            f"Affirmation : « {notion} » suffit à garantir la maîtrise de {topic.get('title', '')}."
        )
    else:
        prompt = f"Dans « {topic.get('title', '')} », quel élément est central ?"

    if kind == 2:
        options = ["Vrai", "Faux"]
        correct = [1]
    elif kind == 3:
        options = ["Réponse libre et argumentée"]
        correct = []
    else:
        options = [
            notion,
            "Un élément sans lien avec l’objectif",
            "Une option volontairement contraire",
            "Une approximation fréquente",
        ]
        correct = [0]

    return {
        "id": f"{prefix}-q{index + 1}",
        "type": types[kind],
        "prompt": prompt,
        "options": options,
        "correctIndexes": correct,
        "explanation": (f"Attendu : {topic.get('objective', '')} — notion clé : {notion}."),
        "points": 3 if kind == 3 else 1,
        "critical": index < 3,
    }


def build_knowledge_test(program: dict[str, Any]) -> dict[str, Any]:
    """1. TEST DE CONNAISSANCES — examen écrit, plusieurs sections, 24 questions."""
    pack = knowledge_for(
        program["skillCode"], program["skillLabel"], program["subject"], program["domain"]
    )
    topics = program_topics(program)

    sections = []
    for section_index, (titre, debut, fin) in enumerate(SECTIONS_TEST):
        questions = []
        for index in range(debut, fin):
            if section_index == 0 and index < len(pack.get("exam") or []):
                source = pack["exam"][index]
                questions.append(
                    {
                        "id": f"kt-q{index + 1}",
                        "type": source["type"],
                        "prompt": source["prompt"],
                        "options": source["options"],
                        "correctIndexes": source["correctIndexes"],
                        "explanation": source["explanation"],
                        "points": 1,
                        "critical": index < 2,
                    }
                )
                continue
            topic = topics[index % max(1, len(topics))] if topics else {}
            questions.append(question_from_topic(topic, index, "kt"))
        sections.append(
            {
                "id": f"sec-{section_index + 1}",
                "title": titre,
                "objective": OBJECTIFS_SECTION[section_index],
                "questions": questions,
            }
        )

    return {
        "method": EvaluationMethod.KNOWLEDGE_TEST.value,
        "title": f"Test de connaissances — {program['title']}",
        "instructions": [
            "Examen individuel, sans document externe.",
            "Les questions à choix multiples peuvent avoir plusieurs réponses.",
            "Les questions techniques demandent une réponse structurée : "
            "affirmation, justification, exemple.",
            "Toute réponse non justifiée sur une question technique ne rapporte aucun point.",
            "Seuil de réussite : défini par la formation (75/100 par défaut).",
        ],
        "durationMinutes": 60,
        "sections": sections,
    }


def build_technical_challenge(program: dict[str, Any]) -> dict[str, Any]:
    """2. ÉPREUVE TECHNIQUE — 3 tâches exécutables, critères vérifiables."""
    topics = program_topics(program)
    labs = program.get("labs", []) if program.get("format") == "PRACTICAL" else []

    tasks = []
    for index in range(3):
        topic = topics[index % max(1, len(topics))] if topics else {}
        lab = labs[index] if index < len(labs) else None
        tasks.append(
            {
                "id": f"tc-task-{index + 1}",
                "title": (
                    lab["title"]
                    if lab is not None
                    else (f"Tâche {index + 1} — {topic.get('title', program['skillLabel'])}")
                ),
                "brief": (
                    lab["brief"]
                    if lab is not None
                    else (
                        f"Réalisez la tâche complète sur "
                        f"« {topic.get('title', program['subject'])} » sans aide, "
                        "puis documentez vos décisions."
                    )
                ),
                "environment": (
                    lab["environment"]
                    if lab is not None
                    else "Environnement technique simulé, accès aux outils habituels"
                ),
                "deliverable": (
                    "Résultat du lab + journal des commandes"
                    if lab is not None
                    else "Résultat vérifiable + journal des décisions"
                ),
                "steps": (
                    lab["steps"]
                    if lab is not None
                    else [
                        "Lire la consigne et reformuler le résultat attendu",
                        "Réaliser la tâche de bout en bout",
                        "Vérifier le résultat selon les critères",
                        "Documenter les écarts et les décisions",
                    ]
                ),
                "successCriteria": (
                    lab["successCriteria"]
                    if lab is not None
                    else [
                        "Le résultat attendu est produit",
                        "La démarche est reproductible",
                        "Les décisions sont justifiées",
                    ]
                ),
                "points": 40 if index == 2 else 30,
                "hint": (
                    "Indice : "
                    + (
                        topic["notions"][0]
                        if topic.get("notions")
                        else "revenir à l’objectif de la formation"
                    )
                ),
                # Le premier critère est explicitement déclaré éliminatoire.
                # Cette information appartient au document, jamais à la position
                # supposée d'une réponse ou d'un autre critère.
                "blockingCriteria": [0],
            }
        )

    return {
        "method": EvaluationMethod.TECHNICAL_CHALLENGE.value,
        "title": f"Épreuve technique — {program['title']}",
        "instructions": [
            "Épreuve individuelle — durée indicative : 150 min.",
            "Les indices sont disponibles mais réduisent le score de la tâche.",
            "Chaque critère est vérifié ; un critère éliminatoire non satisfait invalide la tâche.",
            "Le journal des commandes et décisions fait partie de la preuve.",
            "Aucune aide externe non autorisée.",
        ],
        "durationMinutes": 150,
        "tasks": tasks,
    }


def build_case_analysis(program: dict[str, Any]) -> dict[str, Any]:
    """3. ANALYSE DE CAS — dossier réaliste, diagnostic et justification."""
    pack = knowledge_for(
        program["skillCode"], program["skillLabel"], program["subject"], program["domain"]
    )
    topics = program_topics(program)

    questions = [
        {
            "prompt": (
                "Quels faits retenez-vous en premier ? Distinguez observation et interprétation."
            ),
            "guidance": "Lister les faits, puis les hypothèses séparément.",
            "expectedThemes": ["faits observés", "hypothèses", "données manquantes"],
            "points": 15,
        },
        {
            "prompt": (
                "Quel est le diagnostic le plus probable ? Justifiez par les signaux du dossier."
            ),
            "guidance": "Une cause principale, deux causes écartées avec raison.",
            "expectedThemes": [
                "cause principale",
                "signaux concordants",
                "hypothèses écartées",
            ],
            "points": 20,
        },
        {
            "prompt": ("Quelles décisions prenez-vous à court terme ? Dans quel ordre ?"),
            "guidance": "Prioriser par risque et réversibilité.",
            "expectedThemes": ["priorisation", "mesures immédiates", "risques"],
            "points": 20,
        },
        {
            "prompt": "Quel plan d’action structurel proposez-vous ?",
            "guidance": "Mesures, responsables, indicateurs.",
            "expectedThemes": ["actions correctives", "prévention", "indicateurs"],
            "points": 20,
        },
        {
            "prompt": ("Quels risques votre plan introduit-il ? Comment les limitez-vous ?"),
            "guidance": "Identifier au moins deux risques et leurs parades.",
            "expectedThemes": ["risques", "parades", "réversibilité"],
            "points": 15,
        },
        {
            "prompt": ("Quelle information vous manque-t-il pour décider avec plus de certitude ?"),
            "guidance": "Formuler la question à poser et à qui.",
            "expectedThemes": ["données manquantes", "source", "décision conditionnelle"],
            "points": 10,
        },
    ]
    questions = [{"id": f"ca-q{index + 1}", **question} for index, question in enumerate(questions)]

    return {
        "method": EvaluationMethod.CASE_ANALYSIS.value,
        "title": f"Analyse de cas — {program['title']}",
        "instructions": [
            "Documents autorisés : le dossier de cas uniquement.",
            "Chaque réponse doit distinguer les faits, les hypothèses et les décisions.",
            "Une réponse sans justification ne rapporte pas la totalité des points.",
            "La qualité du raisonnement prime sur la longueur.",
        ],
        "durationMinutes": 90,
        "caseFile": {
            "context": pack["caseContext"],
            "role": (f"Vous intervenez comme référent {program['skillLabel']} sur ce dossier."),
            "symptoms": pack["caseSymptoms"],
            "data": [
                {"label": "Compétence visée", "value": program["skillLabel"]},
                {"label": "Niveau initial", "value": f"{program['levelFrom']} / 100"},
                {"label": "Niveau cible", "value": f"{program['levelTo']} / 100"},
                {
                    "label": "Sujets travaillés",
                    "value": " · ".join(topic["title"] for topic in topics[:4]),
                },
                {
                    "label": "Contrainte",
                    "value": ("Décision à prendre en 48 h, avec validation du superviseur"),
                },
            ],
            "constraints": [
                "Aucune décision disciplinaire ne peut être prise sur la base de ce dossier.",
                "Toute estimation doit être accompagnée d’un niveau de confiance.",
                "Les données personnelles ne sont pas accessibles.",
            ],
        },
        "questions": questions,
    }


def build_professional_dossier(program: dict[str, Any]) -> dict[str, Any]:
    """4. DOSSIER PROFESSIONNEL — livrable complet + entretien de vérification."""
    topics = program_topics(program)

    return {
        "method": EvaluationMethod.PROFESSIONAL_DOSSIER.value,
        "title": f"Dossier professionnel — {program['title']}",
        "instructions": [
            "Production individuelle — délai indicatif : 4 jours.",
            "Le dossier doit être autonome : une personne extérieure doit pouvoir le reprendre.",
            "Les sources, les décisions et les limites doivent être explicites.",
            "Un entretien court de vérification suit la remise pour confirmer la "
            "paternité du travail.",
            "Un dossier incomplet sur un critère éliminatoire est refusé.",
        ],
        "submissionDays": 4,
        "brief": (
            f"Produisez un dossier professionnel complet démontrant votre maîtrise "
            f"de « {program['subject']} ». Le dossier doit couvrir : "
            f"{', '.join(topic['title'] for topic in topics[:4])}."
        ),
        "requirements": [
            {
                "id": "req-1",
                "label": "Contexte et objectif",
                "description": "Problème traité, périmètre, contraintes.",
                "weight": 10,
                "mandatory": True,
            },
            {
                "id": "req-2",
                "label": "Démarche",
                "description": ("Étapes suivies, alternatives écartées et raisons."),
                "weight": 20,
                "mandatory": True,
            },
            {
                "id": "req-3",
                "label": "Réalisation",
                "description": "Livrable concret, reproductible, vérifiable.",
                "weight": 30,
                "mandatory": True,
            },
            {
                "id": "req-4",
                "label": "Qualité et contrôle",
                "description": "Critères de qualité, vérifications effectuées.",
                "weight": 15,
                "mandatory": True,
            },
            {
                "id": "req-5",
                "label": "Risques et limites",
                "description": "Ce qui peut échouer, ce qui reste fragile.",
                "weight": 10,
                "mandatory": False,
            },
            {
                "id": "req-6",
                "label": "Reprise par un pair",
                "description": ("Documentation suffisante pour continuer sans vous."),
                "weight": 15,
                "mandatory": True,
            },
        ],
        "defenseQuestions": [
            {
                "id": "pd-d1",
                "prompt": ("Sur quelle décision du dossier avez-vous hésité, et pourquoi ?"),
                "expectedThemes": [
                    "alternative",
                    "critère de décision",
                    "conséquence",
                ],
            },
            {
                "id": "pd-d2",
                "prompt": "Que se passerait-il si une contrainte changeait ?",
                "expectedThemes": ["robustesse", "adaptation", "limites"],
            },
            {
                "id": "pd-d3",
                "prompt": "Quelle partie du dossier referiez-vous autrement ?",
                "expectedThemes": ["auto-critique", "apprentissage", "amélioration"],
            },
        ],
    }


def build_defense_interview(program: dict[str, Any]) -> dict[str, Any]:
    """5. SOUTENANCE — entretien adaptatif, relances et contre-exemples."""
    topics = program_topics(program)
    kinds = [
        "FOND",
        "FOND",
        "RELANCE",
        "CONTRE_EXEMPLE",
        "SITUATION",
        "FOND",
        "RELANCE",
        "CONTRE_EXEMPLE",
        "SITUATION",
    ]

    questions = []
    for index, kind in enumerate(kinds):
        topic = topics[index % max(1, len(topics))] if topics else {}
        base = topic.get("title", program["skillLabel"])
        prompts = {
            "FOND": (
                f"Expliquez « {base} » et ce que cela change concrètement dans votre travail."
            ),
            "RELANCE": (
                f"Vous avez dit que « {base} » fonctionne. Sur quel mécanisme exact repose-t-il ?"
            ),
            "CONTRE_EXEMPLE": (
                f"Contre-exemple : dans quel cas « {base} » ne s’applique pas "
                "ou produit un mauvais résultat ?"
            ),
            "SITUATION": (
                f"Situation : {topic.get('objective', 'un cas dégradé survient')} "
                "Que faites-vous, dans quel ordre, et pourquoi ?"
            ),
        }
        notions = list(topic.get("notions") or [])[:3] or [
            "définition",
            "application",
            "limites",
        ]
        questions.append(
            {
                "id": f"di-q{index + 1}",
                "prompt": prompts[kind],
                "kind": kind,
                "blocking": kind == "FOND",
                "expectedThemes": notions,
                "redFlags": [
                    "Réponse récitée sans exemple",
                    "Aucune limite reconnue",
                    "Confusion entre observation et preuve",
                ],
                "points": 15 if index < 3 else 11,
            }
        )

    return {
        "method": EvaluationMethod.DEFENSE_INTERVIEW.value,
        "title": f"Soutenance professionnelle — {program['title']}",
        "instructions": [
            "Entretien individuel simulé — durée indicative : 30 minutes.",
            "Le jury enchaîne questions fondamentales, relances, contre-exemples et situations.",
            "Vous pouvez demander une reformulation, pas une réponse.",
            "Les contre-exemples font partie de l’évaluation.",
            "Une erreur critique sur une notion fondamentale invalide la soutenance.",
        ],
        "durationMinutes": 30,
        "opening": (
            "Bonjour. Nous allons vérifier ensemble votre maîtrise de "
            f"« {program['subject']} ». Commencez par expliquer ce que vous savez "
            "faire aujourd’hui que vous ne saviez pas faire avant cette formation."
        ),
        "questions": questions,
    }


BUILDERS = {
    EvaluationMethod.KNOWLEDGE_TEST: build_knowledge_test,
    EvaluationMethod.TECHNICAL_CHALLENGE: build_technical_challenge,
    EvaluationMethod.CASE_ANALYSIS: build_case_analysis,
    EvaluationMethod.PROFESSIONAL_DOSSIER: build_professional_dossier,
    EvaluationMethod.DEFENSE_INTERVIEW: build_defense_interview,
}


def build_evaluation_document(program: dict[str, Any], method: EvaluationMethod) -> dict[str, Any]:
    """Point d'entrée unique : choisit le constructeur, jamais un gabarit commun."""
    builder = BUILDERS.get(method, build_knowledge_test)
    return builder(program)

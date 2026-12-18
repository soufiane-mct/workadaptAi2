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
#: Référentiel des compétences professionnelles par domaine métier.
CHEMIN_METIER = Path(__file__).resolve().parent.parent / "data" / "competences_metier.json"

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
    "CUSTOMER_SERVICE": {
        "unit": "demande client",
        "actor": "conseiller client",
        "artefact": "réponse client tracée",
        "measure": "satisfaction client",
    },
    "ADMINISTRATION": {
        "unit": "dossier administratif",
        "actor": "gestionnaire administratif",
        "artefact": "dossier administratif complet",
        "measure": "qualité et conformité du dossier",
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
    """Packs de connaissance suivis, chargés une seule fois.

    Deux sources alimentent le socle :

    - `knowledge.json` : les six packs de développement, rédigés à la main ;
    - `competences_metier.json` : le référentiel des compétences
      professionnelles des dix domaines, dont les packs sont construits à
      partir des notions réellement rattachées à chaque compétence.

    Les deux sources produisent la **même forme** : l'analyse, la formation et
    l'évaluation ne distinguent pas un pack rédigé d'un pack construit.
    """
    with CHEMIN.open(encoding="utf-8") as fichier:
        developpement = tuple(json.load(fichier))
    return developpement + packs_metier()


@lru_cache(maxsize=1)
def referentiel() -> dict[str, Any]:
    """Référentiel des compétences professionnelles par domaine."""
    with CHEMIN_METIER.open(encoding="utf-8") as fichier:
        return json.load(fichier)


def _vocabulaire_de(domaine: str) -> dict[str, str]:
    """Vocabulaire métier d'un domaine du référentiel."""
    referentiel_ = referentiel()
    if domaine == "COMMUN":
        return dict(referentiel_["commun"]["vocabulaire"])
    entree = referentiel_["domaines"].get(domaine)
    if entree is None:
        return dict(VOCABULAIRE.get(domaine, VOCABULAIRE["OTHER"]))
    return dict(entree["vocabulaire"])


def pack_metier(entree: dict[str, Any], vocabulaire: dict[str, str]) -> dict[str, Any]:
    """Construit le pack d'une compétence professionnelle du référentiel.

    Le pack décrit **ce qui est attendu** de la compétence : notions,
    situations, critères de réussite. Il ne contient aucun fait sur un
    collaborateur : le contenu personnalisé, lui, est produit par le LLM au
    moment du parcours.
    """
    base = str(entree.get("subject") or entree.get("label") or "")
    notions = [str(notion) for notion in (entree.get("notions") or []) if notion]
    acteur = vocabulaire["actor"]
    artefact = vocabulaire["artefact"]
    unite = vocabulaire["unit"]
    mesure = vocabulaire["measure"]

    concepts = []
    for index, notion in enumerate(notions):
        concepts.append(
            {
                "title": notion.split(" : ")[0][:80] if " : " in notion else notion[:80],
                "objective": f"Comprendre et appliquer : {notion}.",
                "notions": [
                    notion,
                    f"Application au poste : {base} dans le contexte {unite}.",
                    f"Preuve attendue : un element rattache a {artefact}.",
                ],
                "example": (
                    f"Un {acteur} applique {base} sur un {unite} et documente "
                    f"le resultat dans {artefact}."
                ),
                "pitfall": (
                    f"Traiter {base} de facon isolee, sans mesurer {mesure} ni "
                    "laisser de trace exploitable."
                ),
            }
        )
    concepts.append(
        {
            "title": "Methode et qualite de realisation",
            "objective": f"Appliquer une demarche structuree sur {base} et controler le resultat.",
            "notions": [
                f"Analyser la demande avant d'agir sur {base}.",
                "Documenter les decisions et les hypotheses retenues.",
                f"Verifier le resultat au regard de {mesure}.",
            ],
            "example": (
                f"Le {acteur} formalise le besoin, realise la tache, controle "
                f"le resultat et le consigne dans {artefact}."
            ),
            "pitfall": "Avancer sans étape de contrôle explicite.",
        }
    )

    labs = []
    for index, notion in enumerate(notions[:4]):
        labs.append(
            {
                "title": f"Mise en pratique — {notion.split(' : ')[0][:60]}",
                "brief": (
                    f"Produisez un resultat verifiable : {notion}. "
                    f"Le travail est attendu sur {unite}."
                ),
                "environment": f"Poste de travail du {acteur} (donnees de la societe).",
                "steps": [
                    f"Reformuler l'objectif : {notion}",
                    f"Realiser la tache sur {base}",
                    f"Documenter les choix dans {artefact}",
                    f"Faire controler le resultat au regard de {mesure}",
                ],
                "criteria": [
                    "L'objectif demande est atteint",
                    f"Le {artefact} est complet et lisible par un tiers",
                    "Les hypotheses et les arbitrages sont traces",
                    f"Le resultat ameliore {mesure}",
                ],
                "commands": [
                    "analyser la demande",
                    "realiser",
                    "documenter",
                    "controler",
                ],
                "hints": [
                    f"Reprenez la notion : {notion}",
                    f"Comparez avec la pratique attendue d'un {acteur}",
                ],
            }
        )

    scenarios = [
        {
            "title": f"Derive sur {base}",
            "situation": (
                f"Une {unite} presente un dysfonctionnement lie a {base}. "
                f"Le {acteur} doit reagir sans interrompre le service."
            ),
            "signals": [
                "Resultat irregulier sur le dossier concerne",
                "Information manquante ou contradictoire",
                "Pression de delai",
            ],
            "console": [
                "$ demande",
                "element non conforme detecte",
                "$ historique",
                "aucune decision tracee",
            ],
            "decisions": [
                {
                    "prompt": "Premiere action ?",
                    "options": [
                        {
                            "label": "Collecter les faits et delimiter le probleme",
                            "outcome": "La cause est identifiee et le perimetre est clair.",
                            "score": 2,
                            "feedback": "Le diagnostic precede la correction.",
                        },
                        {
                            "label": "Corriger immediatement sans verifier",
                            "outcome": "Le probleme persiste et le risque augmente.",
                            "score": 0,
                            "feedback": "Action non fondee sur des faits.",
                        },
                    ],
                },
                {
                    "prompt": "Comment proteger la decision ?",
                    "options": [
                        {
                            "label": "Documenter, faire valider et tracer",
                            "outcome": "La decision est verifiable et opposable.",
                            "score": 2,
                            "feedback": "Tracabilite et validation humaine.",
                        },
                        {
                            "label": "Decider seul sans trace",
                            "outcome": "Aucune possibilite de revue ni de capitalisation.",
                            "score": 0,
                            "feedback": "Risque de decision non verifiable.",
                        },
                    ],
                },
            ],
        }
    ]

    notion_une = notions[0] if notions else base
    notion_deux = notions[1] if len(notions) > 1 else notion_une
    examen = [
        {
            "type": "QCM",
            "prompt": f"Quelle affirmation decrit correctement {base} ?",
            "options": [
                notion_une,
                "Il ne concerne que le developpement logiciel",
                "Il se pratique sans aucune trace",
                "Il depend uniquement du materiel",
            ],
            "correctIndexes": [0],
            "explanation": f"{notion_une}.",
        },
        {
            "type": "TRUE_FALSE",
            "prompt": (
                f"Une observation d'usage de {base} suffit a prouver la maitrise "
                "de cette competence."
            ),
            "options": ["Vrai", "Faux"],
            "correctIndexes": [1],
            "explanation": (
                "Une observation ne prouve pas la maitrise : une evaluation est "
                "necessaire."
            ),
        },
        {
            "type": "MULTI",
            "prompt": f"Quelles pratiques sont attendues sur {base} ?",
            "options": [
                notion_deux,
                "Documenter la realisation",
                "Revenir sur un cas degrade",
                "Agir sans verifier le resultat",
            ],
            "correctIndexes": [0, 1, 2],
            "explanation": "Agir sans verifier expose a un resultat non fiable.",
        },
        {
            "type": "SCENARIO",
            "prompt": f"Une {unite} derive. Que faites-vous en premier ?",
            "options": [
                "Collecter les faits",
                "Changer tout le processus",
                "Ignorer",
                "Attendre la fin du mois",
            ],
            "correctIndexes": [0],
            "explanation": "Le diagnostic factuel precede toute decision.",
        },
        {
            "type": "TECHNICAL",
            "prompt": (
                f"Decrivez une situation professionnelle ou vous avez applique "
                f"{base}, les decisions prises et le resultat obtenu."
            ),
            "options": ["Reponse libre"],
            "correctIndexes": [],
            "explanation": "La reponse est evaluee sur la structure et la preuve.",
        },
    ]

    return {
        "key": str(entree["key"]).lower(),
        "label": str(entree["label"]),
        "subject": base,
        "category": str(entree.get("category") or "Autres"),
        "target": int(entree.get("target") or 70),
        "concepts": concepts,
        "labs": labs,
        "scenarios": scenarios,
        "exam": examen,
        "tutorSeeds": [f"Comment appliquez-vous : {notion} ?" for notion in notions[:6]],
        "teamMission": (
            f"Produire un {artefact} collectif demontrant la maitrise de {base}"
        ),
        "caseContext": (
            f"Une organisation doit ameliorer {mesure} sur {unite}, avec des "
            "moyens limites et une contrainte de conformite."
        ),
        "caseSymptoms": [
            "Resultats irreguliers",
            "Processus non documente",
            "Decisions non tracees",
        ],
        "domain": str(entree.get("_domaine") or "COMMUN"),
    }


@lru_cache(maxsize=1)
def packs_metier() -> tuple[dict[str, Any], ...]:
    """Packs construits depuis le référentiel des compétences professionnelles."""
    contenu = referentiel()
    packs_: list[dict[str, Any]] = []
    for entree in contenu["commun"]["competences"]:
        packs_.append(pack_metier(dict(entree, _domaine="COMMUN"), _vocabulaire_de("COMMUN")))
    for domaine, bloc in contenu["domaines"].items():
        vocabulaire = _vocabulaire_de(domaine)
        for entree in bloc["competences"]:
            packs_.append(pack_metier(dict(entree, _domaine=domaine), vocabulaire))
    return tuple(packs_)


def competences_du_domaine(domaine: Domain | str) -> tuple[str, ...]:
    """Codes de compétences du référentiel pour un domaine donné.

    Le domaine transversal est toujours présent : la bureautique, le
    reporting et la relation client s'exercent dans tous les métiers.
    """
    contenu = referentiel()
    codes: list[str] = []
    for entree in contenu["commun"]["competences"]:
        codes.append(str(entree["key"]).lower())
    valeur = domaine.value if isinstance(domaine, Domain) else str(domaine)
    bloc = contenu["domaines"].get(valeur)
    if bloc:
        for entree in bloc["competences"]:
            codes.append(str(entree["key"]).lower())
    return tuple(codes)


def notions_du_domaine(domaine: Domain | str) -> tuple[str, ...]:
    """Notions professionnelles du domaine, pour le questionnaire d'entretien."""
    contenu = referentiel()
    notion: list[str] = []
    for entree in contenu["commun"]["competences"]:
        notion.extend(str(item) for item in (entree.get("notions") or []))
    valeur = domaine.value if isinstance(domaine, Domain) else str(domaine)
    bloc = contenu["domaines"].get(valeur)
    if bloc:
        for entree in bloc["competences"]:
            notion.extend(str(item) for item in (entree.get("notions") or []))
    return tuple(dict.fromkeys(notion))


def outils_du_domaine(domaine: Domain | str) -> tuple[str, ...]:
    """Outils réellement rattachés aux compétences du domaine."""
    contenu = referentiel()
    outils: list[str] = []
    for entree in contenu["commun"]["competences"]:
        outils.extend(str(item) for item in (entree.get("outils") or []))
    valeur = domaine.value if isinstance(domaine, Domain) else str(domaine)
    bloc = contenu["domaines"].get(valeur)
    if bloc:
        for entree in bloc["competences"]:
            outils.extend(str(item) for item in (entree.get("outils") or []))
    return tuple(dict.fromkeys(outils))


def outils_professionnels(domaine: Domain | str) -> tuple[str, ...]:
    """Outils **spécifiques** au métier, hors socle transversal.

    Le socle transversal (tableur, rédaction, messagerie) est commun à tous
    les métiers : il reste disponible, mais il ne doit pas noyer le
    vocabulaire propre à un métier dans les questions.
    """
    contenu = referentiel()
    valeur = domaine.value if isinstance(domaine, Domain) else str(domaine)
    bloc = contenu["domaines"].get(valeur)
    if not bloc:
        return ()
    outils: list[str] = []
    for entree in bloc["competences"]:
        outils.extend(str(item) for item in (entree.get("outils") or []))
    return tuple(dict.fromkeys(outils))


def notions_professionnelles(domaine: Domain | str) -> tuple[str, ...]:
    """Notions **spécifiques** au métier, hors socle transversal."""
    contenu = referentiel()
    valeur = domaine.value if isinstance(domaine, Domain) else str(domaine)
    bloc = contenu["domaines"].get(valeur)
    if not bloc:
        return ()
    notion: list[str] = []
    for entree in bloc["competences"]:
        notion.extend(str(item) for item in (entree.get("notions") or []))
    return tuple(dict.fromkeys(notion))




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
    # Une compétence du référentiel professionnel est servie par son pack,
    # même si le libellé du collaborateur diffère du libellé canonique.
    for pack in packs():
        if pack["key"] == skill_code.lower():
            return {**pack, "subject": subject or pack["subject"]}
    return pack_procedural(skill_code, skill_label, subject, domain)

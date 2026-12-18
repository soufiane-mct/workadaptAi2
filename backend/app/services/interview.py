"""Entretien de diagnostic : questionnaire serveur, réponses conservées.

L'entretien est une **source déclarative** de la même nature qu'un CV : les
réponses du collaborateur sont conservées, datées et sourcées, et alimentent
la boucle d'analyse comme des déclarations. Elles ne prouvent jamais une
maîtrise : seule une évaluation le peut.

Le serveur est l'autorité sur trois points :

- le **questionnaire** lui-même (les thèmes, les relances) : il est servi par
  le serveur et la page se contente de le poser ;
- le **diagnostic** : il est recalculé par le serveur à partir des réponses
  reçues. Un score transmis par le navigateur n'est jamais repris tel quel ;
- la **conservation** : les réponses, leurs statuts et le diagnostic sont
  écrits dans le fil de la collecte, avec leur propre source.

L'analyse reste **déterministe** : une réponse est jugée concrète lorsqu'elle
cite les mots-clés du thème. Aucun modèle, aucune inférence. L'entretien
adaptatif piloté par un modèle relève de l'architecture IA future.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AgentJob
from app.models.collection import CollectionEvent
from app.models.enums import CollectionEventType, CollectionSource, Domain
from app.services import analysis, collection, cv, knowledge

#: Longueur minimale d'une réponse exploitable.
LONGUEUR_MIN = 40

#: Nombre maximal de relances avant d'accepter la réponse telle quelle.
MAX_RELANCES = 2

#: Nombre de mots-clés à citer pour que la réponse soit jugée concrète.
COUVERTURE_MIN = 2

#: Questionnaire d'entretien. Les mots-clés servent à la relance : ils sont
#: affichés au collaborateur pour l'aider à répondre concrètement.
SCRIPT: list[dict[str, Any]] = [
    {
        "id": "daily",
        "theme": "Pratiques quotidiennes",
        "prompt": (
            "Décrivez une journée type : quelles tâches réalisez-vous seul, "
            "et lesquelles nécessitent l’aide d’un collègue ?"
        ),
        "hint": "Soyez concret : outils, gestes techniques, points de blocage.",
        "keywords": [
            "conteneur",
            "docker",
            "pipeline",
            "revue",
            "test",
            "déploiement",
            "api",
            "base",
        ],
    },
    {
        "id": "recent",
        "theme": "Résolution de problème",
        "prompt": (
            "Racontez un problème technique récent que vous avez résolu. "
            "Quelle était la cause réelle ?"
        ),
        "hint": "Structurez : symptôme, hypothèses, vérification, correctif.",
        "keywords": [
            "cause",
            "logs",
            "hypothèse",
            "diagnostic",
            "correctif",
            "test",
            "rollback",
            "mesure",
        ],
    },
    {
        "id": "learning",
        "theme": "Apprentissage",
        "prompt": (
            "Comment apprenez-vous une nouvelle technologie ? Donnez un exemple "
            "récent et ce qui a réellement changé dans votre pratique."
        ),
        "hint": "La réponse doit mentionner une pratique, pas seulement une lecture.",
        "keywords": [
            "projet",
            "exercice",
            "documentation",
            "lab",
            "pratique",
            "erreur",
            "mentor",
            "veille",
        ],
    },
    {
        "id": "collaboration",
        "theme": "Collaboration",
        "prompt": (
            "Comment vos choix techniques sont-ils revus par les autres ? "
            "Donnez un désaccord concret et sa résolution."
        ),
        "hint": "Un désaccord réel vaut mieux qu’une réponse idéalisée.",
        "keywords": [
            "revue",
            "pair",
            "désaccord",
            "argument",
            "décision",
            "équipe",
            "documentation",
            "arbitrage",
        ],
    },
    {
        "id": "target",
        "theme": "Objectif professionnel",
        "prompt": (
            "Quelle compétence voulez-vous maîtriser dans les six prochains mois, "
            "et à quoi verra-t-on que c’est acquis ?"
        ),
        "hint": "Un objectif sans preuve observable ne peut pas être évalué.",
        "keywords": [
            "objectif",
            "preuve",
            "mesure",
            "production",
            "autonomie",
            "référent",
            "qualité",
        ],
    },
]

#: Groupe de thèmes : le scénario (problème, collaboration) et les questions
#: de pratique (quotidien, apprentissage, objectif).
SCENARIO = ("recent", "collaboration")
PRATIQUE = ("daily", "learning", "target")

#: Vocabulaire générique des thèmes, indépendant du métier.
#:
#: Les **identifiants** des thèmes ne changent jamais : une réponse déjà
#: conservée reste rattachée à son thème, quel que soit le domaine. Le
#: contenu des questions, lui, dépend du métier du collaborateur.
_THEMES_COMMUNS: dict[str, dict[str, Any]] = {
    "daily": {
        "theme": "Pratiques quotidiennes",
        "prompt": (
            "Décrivez une journée type dans votre métier : quelles tâches "
            "réalisez-vous seul, et lesquelles nécessitent l’aide d’un collègue ?"
        ),
        "hint": "Soyez concret : outils utilisés, étapes suivies, points de blocage.",
    },
    "recent": {
        "theme": "Résolution de problème",
        "prompt": (
            "Racontez un incident, un dossier ou un client difficile que vous "
            "avez traité récemment. Quelle était la cause réelle ?"
        ),
        "hint": "Structurez : symptôme, hypothèses, vérification, correctif.",
    },
    "learning": {
        "theme": "Apprentissage",
        "prompt": (
            "Comment apprenez-vous une nouvelle pratique dans votre métier ? "
            "Donnez un exemple récent et ce qui a réellement changé."
        ),
        "hint": "La réponse doit mentionner une pratique, pas seulement une lecture.",
    },
    "collaboration": {
        "theme": "Collaboration",
        "prompt": (
            "Comment vos décisions et vos productions sont-elles relues par "
            "les autres ? Donnez un désaccord concret et sa résolution."
        ),
        "hint": "Un désaccord réel vaut mieux qu’une réponse idéalisée.",
    },
    "target": {
        "theme": "Objectif professionnel",
        "prompt": (
            "Quelle compétence voulez-vous maîtriser dans les six prochains mois, "
            "et à quoi verra-t-on que c’est acquis ?"
        ),
        "hint": "Un objectif sans preuve observable ne peut pas être évalué.",
    },
}


def _mots_du_domaine(domaine: Domain | None) -> list[str]:
    """Mots-clés professionnels du domaine : outils et notions du référentiel.

    Ils servent à la relance et à la lecture de la réponse : ils viennent du
    **référentiel du métier**, jamais d'une liste figée de développement.

    Le vocabulaire **spécifique** au métier passe d'abord : relancer sur
    « Sage, rapprochement bancaire, écritures » est utile à un comptable ;
    relancer sur « tableur, rédaction » ne l'est pas. Le socle transversal
    vient ensuite, puis quelques mots génériques de méthode.
    """
    if domaine is None:
        return []
    mots: list[str] = []

    def _ajouter(valeurs) -> None:
        for valeur in valeurs:
            mot = str(valeur).strip().lower()
            if mot and mot not in mots:
                mots.append(mot)

    _ajouter(knowledge.outils_professionnels(domaine))
    for notion in knowledge.notions_professionnelles(domaine):
        tete = str(notion).split(" : ")[0].strip().lower()
        for mot in tete.replace("(", " ").replace(")", " ").split():
            mot = mot.strip(".,;:'\u2019")
            if (
                len(mot) >= 5
                and mot not in mots
                and mot
                not in {"dans", "pour", "avec", "cette", "leur", "elle", "entre", "quand", "sur"}
            ):
                mots.append(mot)
    _ajouter(knowledge.outils_du_domaine(domaine))
    return mots[:14]


def script_pour(domaine: Domain | None = None) -> list[dict[str, Any]]:
    """Questionnaire d'entretien du domaine du collaborateur.

    Les thèmes sont les mêmes pour tous — les mêmes identifiants, les mêmes
    intentions — mais les questions et les mots-clés viennent du **métier** :
    un comptable et un développeur ne se posent pas les mêmes questions.
    """
    if domaine is None or domaine == Domain.DEV:
        return [dict(etape) for etape in SCRIPT]

    vocabulaire = knowledge._vocabulaire_de(domaine.value)
    acteur = vocabulaire["actor"]
    artefact = vocabulaire["artefact"]
    unite = vocabulaire["unit"]
    mots = _mots_du_domaine(domaine)
    generique = ["analyse", "controle", "verification", "trace", "decision"]
    mots_cles = (mots + generique)[:10]

    adaptations = {
        "daily": (
            f"Décrivez une journée type de {acteur} : quelles tâches "
            f"réalisez-vous seul sur {unite}, et lesquelles nécessitent l’aide "
            "d’un collègue ?"
        ),
        "recent": (
            f"Racontez un dossier, un client ou un incident récent lié à "
            f"{unite}. Quelle était la cause réelle, et comment l’avez-vous "
            "établie ?"
        ),
        "learning": (
            f"Comment apprenez-vous une nouvelle pratique de {acteur} ? "
            "Donnez un exemple récent et ce qui a réellement changé dans votre "
            "travail."
        ),
        "collaboration": (
            f"Comment vos décisions et vos productions sur {unite} sont-elles "
            "relues par les autres ? Donnez un désaccord concret et sa résolution."
        ),
        "target": (
            f"Quelle compétence de {acteur} voulez-vous maîtriser dans les six "
            f"prochains mois, et à quoi verra-t-on que c’est acquis ?"
        ),
    }

    script: list[dict[str, Any]] = []
    for identifiant, theme in _THEMES_COMMUNS.items():
        base = dict(theme)
        base["id"] = identifiant
        base["prompt"] = adaptations[identifiant]
        base["hint"] = (
            f"Soyez concret : l’{artefact} produit, les outils utilisés, "
            "les points de blocage."
        )
        base["keywords"] = list(mots_cles)
        script.append(base)
    return script


#: Statuts acceptés pour un thème.
STATUTS = ("EN_COURS", "RELANCE", "VALIDE", "PASSEE")

#: Relance proposée quand le thème est inconnu : le serveur a alors le
#: soin de poser une question, et il le dit sans laisser croire qu'il a
#: produit une analyse.
RELANCE_GENERIQUE = (
    "Donnez un exemple concret : quand, sur quoi, et ce qui a réellement "
    "changé dans votre pratique."
)

#: Nom de l'agent de relance, tel que déclaré au registre des agents.
AGENT_RELANCE = "interviewer"


def relances_par_theme(session: Session, employee_id: str) -> dict[str, int]:
    """Nombre de relances déjà adressées, par thème.

    Le décompte est **serveur** : il est lu dans la trace des travaux de
    relance déposés pour ce collaborateur. Le navigateur ne peut pas
    annoncer « je n'ai relancé qu'une fois » si le serveur en a compté
    deux : c'est la file qui fait foi, et la file est append-only.

    Un travail annulé compte quand même : la relance a bien été demandée,
    même si aucun appel n'est parti vers le fournisseur.
    """
    travaux = session.scalars(
        select(AgentJob).where(
            AgentJob.agent_name == AGENT_RELANCE,
            AgentJob.employee_id == employee_id,
        )
    ).all()
    compte: dict[str, int] = {}
    for travail in travaux:
        theme = str((travail.payload or {}).get("theme") or "").strip()
        if not theme:
            continue
        compte[theme] = compte.get(theme, 0) + 1
    return compte


def relance_deterministe(
    theme: str, reponse: str, domaine: Domain | None = None
) -> str:
    """Relance déterministe : rappel des mots-clés du thème.

    C'est le **filet de sécurité** du serveur. Elle est produite par une
    règle — les mots-clés du questionnaire — sans aucun modèle, et elle
    est **étiquetée** comme telle à l'écran : elle ne doit jamais être
    présentée comme une analyse.

    Les mots-clés sont ceux du **métier** du collaborateur : relancer sur
    « contrôle, vérification, trace » conviendrait à un comptable et pas à
    un designer.
    """
    etape = etape_par_id(theme, domaine)
    if etape is None:
        return RELANCE_GENERIQUE
    manquants = [mot for mot in etape["keywords"] if mot.lower() not in (reponse or "").lower()]
    if not manquants:
        manquants = list(etape["keywords"][:3])
    detail = ", ".join(manquants[:3])
    return (
        f"Précisez un exemple concret qui mobilise {detail} : "
        "quand, sur quoi, et ce qui a réellement changé."
    )


def script_public(domaine: Domain | None = None) -> list[dict[str, Any]]:
    """Questionnaire servi au collaborateur."""
    return [
        {
            "id": etape["id"],
            "theme": etape["theme"],
            "prompt": etape["prompt"],
            "hint": etape["hint"],
            "keywords": list(etape["keywords"]),
        }
        for etape in script_pour(domaine)
    ]


def etape_par_id(
    identifiant: str, domaine: Domain | None = None
) -> dict[str, Any] | None:
    """Étape du questionnaire correspondant à un identifiant.

    Les identifiants sont communs à tous les domaines : une réponse
    conservée reste rattachée à son thème, même si le collaborateur a
    changé de métier depuis.
    """
    for etape in script_pour(domaine):
        if etape["id"] == identifiant:
            return etape
    return None


def couverture(
    etape: dict[str, Any], reponse: str, domaine: Domain | None = None
) -> int:
    """Nombre de mots-clés du thème cités dans la réponse."""
    mots = etape.get("keywords") or []
    if not mots and domaine is not None:
        etape = etape_par_id(str(etape.get("id") or ""), domaine) or etape
        mots = etape.get("keywords") or []
    texte = reponse.lower()
    return sum(1 for mot in mots if str(mot).lower() in texte)


def reponses_valides(
    reponses: dict[str, Any], domaine: Domain | None = None
) -> dict[str, str]:
    """Ne conserve que les réponses des thèmes connus du questionnaire.

    Le navigateur n'est pas une autorité : une réponse portant sur un thème
    inconnu, ou sans texte, est ignorée plutôt que conservée.
    """
    retenues: dict[str, str] = {}
    for identifiant, texte in reponses.items():
        etape = etape_par_id(str(identifiant), domaine)
        if etape is None:
            continue
        valeur = str(texte or "").strip()
        if not valeur:
            continue
        retenues[etape["id"]] = valeur
    return retenues


def relances_retenus(relances: dict[str, Any] | None) -> dict[str, int]:
    """Ne conserve que les relances de thèmes connus, avec un nombre entier.

    Un nombre négatif ou aberrant est ramené à zéro : la trace ne doit
    jamais laisser croire à un nombre de relances impossible.
    """
    retenues: dict[str, int] = {}
    for identifiant, valeur in (relances or {}).items():
        etape = etape_par_id(str(identifiant))
        if etape is None:
            continue
        try:
            nombre = int(valeur)
        except (TypeError, ValueError):
            continue
        if nombre <= 0:
            continue
        retenues[etape["id"]] = min(nombre, MAX_RELANCES)
    return retenues


def statuts_valides(
    statuts: dict[str, Any], domaine: Domain | None = None
) -> dict[str, str]:
    """Ne conserve que les statuts connus, sur des thèmes connus."""
    retenus: dict[str, str] = {}
    for identifiant, statut in statuts.items():
        etape = etape_par_id(str(identifiant), domaine)
        if etape is None:
            continue
        valeur = str(statut or "").strip().upper()
        if valeur not in STATUTS:
            continue
        retenus[etape["id"]] = valeur
    return retenus


def diagnostic(
    reponses: dict[str, str],
    statuts: dict[str, str],
    domaine: Domain | None = None,
) -> dict[str, Any]:
    """Diagnostic conversationnel, recalculé par le serveur.

    Le score est une **estimation** : il mesure la densité de faits concrets
    dans les réponses, pas une maîtrise. Il ne produit jamais de preuve : seul
    un écart peut en découler, et une évaluation doit le confirmer.
    """
    notes: dict[str, int] = {}
    for etape in script_pour(domaine):
        reponse = reponses.get(etape["id"], "")
        cites = couverture(etape, reponse, domaine)
        longueur = min(60, round(len(reponse.strip()) / 4))
        notes[etape["id"]] = min(100, 30 + cites * 14 + longueur // 2)

    global_score = round(sum(notes.values()) / len(notes)) if notes else 0
    scenario = [notes[identifiant] for identifiant in SCENARIO if identifiant in notes]
    pratique = [notes[identifiant] for identifiant in PRATIQUE if identifiant in notes]

    points: list[str] = []
    vigilances: list[str] = []
    for etape in script_pour(domaine):
        identifiant = etape["id"]
        if statuts.get(identifiant) == "PASSEE":
            vigilances.append(
                f"{etape['theme']} : question passée sans réponse — zone à confirmer."
            )
            continue
        if couverture(etape, reponses.get(identifiant, ""), domaine) >= 3:
            points.append(f"{etape['theme']} : pratique décrite avec des faits vérifiables.")
        else:
            vigilances.append(
                f"{etape['theme']} : réponse encore déclarative, à confirmer par une évaluation."
            )
    if not points:
        points.append("Aucun point d’appui suffisamment étayé : le diagnostic reste prudent.")
    if not vigilances:
        vigilances.append("Aucune zone de vigilance majeure détectée dans les réponses.")

    return {
        "id": f"diag-{uuid.uuid4().hex[:12]}",
        "at": datetime.now(UTC).isoformat(),
        "quizScore": round(sum(pratique) / len(pratique)) if pratique else 0,
        "scenarioScore": round(sum(scenario) / len(scenario)) if scenario else 0,
        "globalScore": global_score,
        "strengths": points,
        "watchpoints": vigilances,
        "actions": [
            {
                "title": "Vérifier les écarts détectés",
                "description": (
                    "Les écarts reposent sur des déclarations : une évaluation confirmera "
                    "ou infirmera le niveau réel."
                ),
                "link": "/app/ecarts",
                "action": "Ouvrir les écarts",
                "tone": "primary",
            },
            {
                "title": "Compléter la collecte technique",
                "description": (
                    "Les événements du Collecteur local et des applications connectées restent "
                    "la source la plus fiable."
                ),
                "link": "/app/collecte",
                "action": "Voir la collecte",
                "tone": "success",
            },
        ],
    }


def outils_cites(
    reponses: dict[str, str], domaine: Domain | None = None
) -> list[dict[str, Any]]:
    """Outils connus cités dans les réponses.

    La règle est celle du CV : une recherche **exacte** des termes du
    référentiel, dans chaque réponse. Le thème et la ligne de la réponse sont
    conservés : la citation est vérifiable par le collaborateur.

    Le questionnaire parcouru est celui du **métier** du collaborateur : une
    réponse à un thème de développement n'est pas analysée comme une
    réponse à un thème de gestion administrative.
    """
    cites: dict[str, dict[str, Any]] = {}
    for etape in script_pour(domaine):
        reponse = reponses.get(etape["id"], "")
        if not reponse:
            continue
        for mention in cv.mentions(reponse):
            entree = cites.setdefault(
                mention.code,
                {
                    "terme": mention.terme,
                    "code": mention.code,
                    "libelle": mention.libelle,
                    "themes": [],
                    "lignes": [],
                },
            )
            if etape["id"] not in entree["themes"]:
                entree["themes"].append(etape["id"])
            entree["lignes"].extend(mention.lignes)
    return sorted(cites.values(), key=lambda entree: entree["code"])


def enregistrer(
    session: Session,
    employee_id: str,
    reponses: dict[str, Any],
    statuts: dict[str, Any],
    relances: dict[str, Any] | None = None,
    domaine: Domain | None = None,
) -> tuple[CollectionEvent, dict[str, Any]]:
    """Conserve l'entretien et produit son diagnostic côté serveur.

    `relances` est une **trace** : le nombre de relances demandées, par
    thème, tel que l'entretien les a comptées. Elle est conservée avec
    l'entretien, pour que la lecture d'un entretien montre ce qui s'est
    passé. Elle ne fait pas foi : le décompte qui fait foi est celui du
    serveur, dans la trace des travaux.

    `domaine` est le métier du collaborateur : il détermine le
    questionnaire appliqué, les mots-clés lus dans les réponses et les
    outils cités. Sans lui, le serveur retomberait sur le questionnaire de
    développement.
    """
    reponses_retenues = reponses_valides(reponses, domaine)
    statuts_retenus = statuts_valides(statuts, domaine)
    compte = diagnostic(reponses_retenues, statuts_retenus, domaine)
    cites = outils_cites(reponses_retenues, domaine)
    codes = [str(citation["code"]) for citation in cites]
    themes = script_pour(domaine)

    evenement = collection.enregistrer_source_documentaire(
        session,
        employee_id,
        code=CollectionSource.INTERVIEW,
        label="Entretien",
        description="Réponses au diagnostic conversationnel",
        event_type=CollectionEventType.PROFILE_UPDATE,
        titre=f"Entretien de diagnostic — {len(reponses_retenues)} réponse(s)",
        detail=(
            f"{len(reponses_retenues)} réponse(s) exploitée(s) sur {len(themes)} thèmes. "
            f"Compétences citées : {', '.join(codes) if codes else 'aucune'}."
        ),
        preuve=(
            f"Diagnostic conversationnel du {compte['at']} "
            f"(score {compte['globalScore']}/100), conservé par le serveur"
        ),
        skill_codes=codes,
        confiance=0.6,
        payload={
            "answers": reponses_retenues,
            "statuses": statuts_retenus,
            "diagnostic": compte,
            "citations": cites,
            "relances": relances_retenus(relances),
            "longueurMin": LONGUEUR_MIN,
            "maxRelances": MAX_RELANCES,
            "domain": domaine.value if isinstance(domaine, Domain) else str(domaine or ""),
        },
    )
    # Les réponses sont des déclarations : elles produisent une estimation
    # prudente et un écart vérifié, jamais un niveau évalué.
    analysis.declarer(
        session,
        employee_id,
        [str(citation["terme"]) for citation in cites],
        source=CollectionSource.INTERVIEW.value,
    )
    return evenement, compte


def derniere_session(
    session: Session, employee_id: str, domaine: Domain | None = None
) -> dict[str, Any] | None:
    """Dernière entretien conservé, pour le relire après un rechargement.

    Les statuts sont revalidés par le serveur au moment de la relecture :
    un statut portant sur un thème qui n'existe pas dans le questionnaire du
    métier du collaborateur n'est pas resservi.
    """
    evenement = session.scalar(
        select(CollectionEvent)
        .where(
            CollectionEvent.employee_id == employee_id,
            CollectionEvent.source == CollectionSource.INTERVIEW,
        )
        .order_by(CollectionEvent.occurred_at.desc())
        .limit(1)
    )
    if evenement is None:
        return None
    charge = dict(evenement.payload or {})
    return {
        "id": str(evenement.id),
        "at": evenement.occurred_at.isoformat(),
        "answers": dict(charge.get("answers") or {}),
        "statuses": statuts_valides(dict(charge.get("statuses") or {}), domaine),
        "diagnostic": charge.get("diagnostic"),
        "citations": list(charge.get("citations") or []),
        "relances": dict(charge.get("relances") or {}),
        "domain": str(charge.get("domain") or ""),
    }

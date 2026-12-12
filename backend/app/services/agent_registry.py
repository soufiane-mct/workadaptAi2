"""Catalogue des agents : prompt, version, schéma de sortie.

Un agent n'est pas une fonction libre : c'est une **déclaration** qui
nomme son prompt, la version de ce prompt et le schéma que sa sortie doit
respecter. Cette déclaration est ce qui permet de tracer une production :

- le **nom** de l'agent ;
- la **version** de son prompt ;
- l'**empreinte SHA-256** du fichier de prompt ;
- le **schéma** de sortie, vérifié strict-compatible à la construction.

Les prompts sont des fichiers `.md` versionnés dans le dépôt. Le contenu
n'est jamais figé dans le code : un fichier, un hash, une version. Deux
exécutions avec la même version de prompt produisent la même trace.

Le registre est **strictement croissant** : un agent déclaré ici ne décide
rien. Il produit un **contenu**. Les seuils, la correction, l'attestation,
le consentement, le périmètre et la suppression restent des décisions du
serveur.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from app.services.llm.schema_generator import SchemaNonStrict, schema_strict

#: Dossier des prompts versionnés.
CHEMIN_PROMPTS = Path(__file__).resolve().parent / "prompts"


class AgentInconnu(Exception):
    """Aucun agent n'est déclaré sous ce nom."""


class SchemaIncompatible(Exception):
    """Le schéma de sortie d'un agent n'est pas strict-compatible."""


@dataclass(frozen=True)
class Agent:
    """Déclaration d'un agent."""

    #: Nom technique de l'agent, stable et explicite.
    nom: str
    #: Version du prompt : elle change quand le prompt change.
    version: int
    #: Nom du fichier de prompt, dans `app/services/prompts/`.
    fichier_prompt: str
    #: Modèle Pydantic de la sortie attendue.
    schema_sortie: type[BaseModel]
    #: Clé de rôle du modèle (`principal`, `quotidien`, `repli`).
    cle_modele: str = "quotidien"
    #: Ce que l'agent produit, en une phrase. Sert de rappel au lecteur.
    description: str = ""
    #: Plafond de tokens de sortie. Il est **propre à l'agent** : un
    #: curriculum est plus long qu'une question de relance, et la limite
    #: globale ne conviendrait ni à l'un ni à l'autre.
    max_tokens: int = 2_048
    #: Politique de sourcing de la sortie.
    #:
    #: - `DOCUMENT` : chaque élément produit doit citer une ligne du
    #:   document source, et le serveur recalcule le numéro de ligne ;
    #: - `ANCRE` : chaque élément produit doit s'ancrer sur une unité du
    #:   catalogue d'ancres fourni par le serveur, et le serveur refuse
    #:   toute ancre inconnue ;
    #: - `ELEMENT` : chaque élément produit doit désigner un item du
    #:   catalogue d'épreuve fourni par le serveur ;
    #: - `PREUVE` : chaque élément produit doit citer une preuve du
    #:   dossier fourni par le serveur ;
    #: - `FAIT` : chaque inférence produite doit citer au moins un fait du
    #:   fil permanent fourni par le serveur, et la cible qu'elle annonce
    #:   doit être celle du serveur ;
    #: - `SOURCE` : chaque proposition produite doit désigner un candidat
    #:   reçu du serveur et citer au moins une source reçue, dont la date
    #:   est celle du serveur.
    #:
    #: Un curriculum n'est pas extrait d'un document : il est **composé**
    #: à partir d'un catalogue d'unités déjà écrit par le serveur. Lui
    #: demander une citation de ligne serait faux ; lui demander une ancre
    #: vérifiable est exact.
    #:
    #: De même, une épreuve n'est pas rédigée à partir de rien : elle est
    #: composée à partir des items que le serveur a construits, et son
    #: dossier de certification ne cite que des preuves qui existent.
    #:
    #: Une proposition de veille, enfin, ne s'invente pas : elle porte un
    #: outil que le serveur a observé et cite des sources qu'il a fournies.
    politique_citations: str = "DOCUMENT"
    #: Vrai si l'agent doit produire **la même sortie** pour **la même
    #: entrée**.
    #:
    #: L'appel est alors effectué avec une graine dérivée de l'empreinte de
    #: l'entrée et une température nulle. C'est ce qui rend un curriculum
    #: rejouable : on peut le refaire, et il est le même. Cela ne dit rien
    #: du contenu produit — le serveur reste seul juge de sa validité.
    rejouable: bool = False

    # -- Prompt ----------------------------------------------------------

    @property
    def chemin_prompt(self) -> Path:
        """Chemin absolu du fichier de prompt."""
        return CHEMIN_PROMPTS / self.fichier_prompt

    def lire_prompt(self) -> str:
        """Contenu du prompt, versionné et vérifiable."""
        try:
            return self.chemin_prompt.read_text(encoding="utf-8")
        except OSError as erreur:
            raise AgentInconnu(
                f"Le prompt « {self.fichier_prompt} » de l'agent « {self.nom} » est illisible."
            ) from erreur

    def empreinte_prompt(self) -> str:
        """SHA-256 du fichier de prompt.

        L'empreinte prouve qu'une sortie a été produite avec **ce**
        prompt, sans avoir à conserver son contenu dans les journaux.
        """
        return hashlib.sha256(self.lire_prompt().encode("utf-8")).hexdigest()

    # -- Schéma ----------------------------------------------------------

    def schema_strict(self) -> dict:
        """Schéma JSON strict de la sortie.

        Lève `SchemaIncompatible` si le schéma ne respecte pas les
        contraintes du décodage contraint : un agent non conforme ne peut
        pas être exécuté.
        """
        try:
            return schema_strict(self.schema_sortie)
        except SchemaNonStrict as erreur:
            raise SchemaIncompatible(
                f"Le schéma de l'agent « {self.nom} » n'est pas strict-compatible : {erreur}"
            ) from erreur


#: Registre des agents, par nom.
_AGENTS: dict[str, Agent] = {}


def declarer(agent: Agent) -> Agent:
    """Déclare un agent dans le registre.

    Le schéma de sortie est vérifié **au moment de la déclaration** : un
    agent dont le schéma n'est pas strict-compatible est refusé ici, pas
    au premier appel en production.
    """
    agent.schema_strict()
    _AGENTS[agent.nom] = agent
    return agent


def obtenir(nom: str) -> Agent:
    """Agent déclaré sous ce nom."""
    agent = _AGENTS.get(nom)
    if agent is None:
        raise AgentInconnu(f"Aucun agent n'est déclaré sous le nom « {nom} ».")
    return agent


def lister() -> list[Agent]:
    """Tous les agents déclarés, triés par nom."""
    return sorted(_AGENTS.values(), key=lambda agent: agent.nom)


def noms() -> list[str]:
    """Noms des agents déclarés."""
    return sorted(_AGENTS)


@lru_cache(maxsize=1)
def empreintes() -> dict[str, str]:
    """Empreinte de chaque prompt déclaré.

    Sert au smoke test de démarrage : un prompt modifié en production sans
    changer sa version doit se voir.
    """
    resultat: dict[str, str] = {}
    for agent in lister():
        resultat[agent.nom] = agent.empreinte_prompt()
    return resultat


# --------------------------------------------------------------------------
# Déclarations des agents du produit
# --------------------------------------------------------------------------
#
# Les déclarations vivent dans ce module, et non dans un fichier séparé :
# le registre et ce qu'il contient ne peuvent pas diverger. Un agent
# déclaré ailleurs serait absent du registre au premier appel — le défaut
# n'apparaîtrait qu'en production.


class ElementLU(BaseModel):
    """Un élément extrait d'un document, avec sa citation.

    `citation` et `ligne` ne sont jamais vides : un élément qui ne peut
    pas être cité est rejeté par le serveur, avant d'être stocké.

    Le numéro de ligne n'est pas contraint par le schéma : le décodage
    contraint de Groq n'accepte pas les bornes numériques. C'est le
    serveur qui vérifie `ligne >= 1` à la réception — la validation d'une
    sortie reste une décision du serveur, pas du modèle.

    `extra="forbid"` : un champ imprévu dans la sortie est **refusé**.
    Pydantic ignore par défaut les champs inconnus, ce qui laisserait
    passer une production hors contrat. Le décodage contraint ne peut
    pas produire un tel champ, mais la défense est ici, pas là.
    """

    model_config = ConfigDict(extra="forbid")

    intitule: str = Field(min_length=1, max_length=200)
    organisation: str | None = Field(default=None, max_length=200)
    debut: str | None = Field(default=None, max_length=40)
    fin: str | None = Field(default=None, max_length=40)
    competence_code: str | None = Field(default=None, max_length=60)
    citation: str = Field(min_length=1, max_length=1000)
    ligne: int


class ElementOutilLU(BaseModel):
    """Un outil cité dans le document, avec sa citation.

    Le modèle ne fournit **que** le nom de l'outil et sa citation. Il ne
    fournit **aucun code de compétence** : le rattachement d'un outil à une
    compétence suivie est une décision du **serveur**, prise dans le
    catalogue versionné. Un agent qui rattache lui-même un outil à une
    compétence prendrait une décision qui n'est pas la sienne.
    """

    model_config = ConfigDict(extra="forbid")

    intitule: str = Field(min_length=1, max_length=120)
    citation: str = Field(min_length=1, max_length=1000)
    ligne: int


class LectureDocumentOut(BaseModel):
    """Sortie de l'agent « lecture de document ».

    Quatre listes, toutes vides si le document ne contient rien
    d'exploitable : mieux vaut un vide qu'une invention.

    Les quatre listes sont **requises** : l'agent répond toujours le schéma
    complet. Une liste vide est une réponse valide, une liste absente
    n'en est pas une — le mode strict l'interdit, et l'ambiguïté n'a pas
    sa place dans un contrat.
    """

    model_config = ConfigDict(extra="forbid")

    experiences: list[ElementLU]
    certifications: list[ElementLU]
    projects: list[ElementLU]
    tools: list[ElementOutilLU]


class RelanceInterviewOut(BaseModel):
    """Sortie de l'agent « entretien » : une question de relance.

    L'agent produit **une question**, rien d'autre. Il ne note pas, ne
    juge pas, ne modifie aucun niveau et ne modifie jamais la réponse du
    collaborateur : sa production est un *produit*, pas une correction.
    """

    model_config = ConfigDict(extra="forbid")

    #: La question posée au collaborateur.
    question: str = Field(min_length=1, max_length=600)
    #: Le thème concerné, repris tel que le serveur l'a nommé.
    theme: str = Field(min_length=1, max_length=120)
    #: Les éléments à faire préciser, pour que la relance reste concrète.
    elements_attendus: list[str] = Field(default_factory=list)


#: Agent « lecture de document ». Il extrait les faits sourcés d'un CV ;
#: il ne conclut rien sur la maîtrise.
AGENT_LECTURE_DOCUMENT = declarer(
    Agent(
        nom="lecture_document",
        version=3,
        fichier_prompt="lecture_document_v3.md",
        schema_sortie=LectureDocumentOut,
        cle_modele="principal",
        description=(
            "Extraction sourcée des expériences, certifications, projets et "
            "outils d'un document professionnel. Chaque élément porte sa "
            "citation et son numéro de ligne."
        ),
    )
)

#: Agent « entretien ». Il formule une question de relance à partir d'une
#: réponse déclarative ; il ne modifie ni la réponse ni le diagnostic.
AGENT_ENTRETIEN = declarer(
    Agent(
        nom="interviewer",
        version=1,
        fichier_prompt="interviewer_v1.md",
        schema_sortie=RelanceInterviewOut,
        cle_modele="quotidien",
        description=(
            "Question de relance, contextualisée sur la réponse donnée et le "
            "thème du questionnaire. Une question, jamais une décision."
        ),
    )
)


class UniteGeneree(BaseModel):
    """Une unité de curriculum proposée par l'agent « formateur ».

    L'agent ne crée pas une unité : il **choisit** une unité du catalogue
    d'ancres que le serveur lui a proposé, et il dit comment elle doit être
    cadrée. `ancre` est donc une **référence** à vérifier, jamais un contenu.

    `raison` est obligatoire : une unité sans raison n'est pas acceptée.
    C'est ce qui distingue un curriculum personnalisé d'un curriculum
    simplement réordonné — et c'est ce que le collaborateur lit à l'écran.
    """

    model_config = ConfigDict(extra="forbid")

    #: Identifiant de l'ancre choisie dans le catalogue du serveur.
    ancre: str = Field(min_length=1, max_length=64)
    #: Intitulé de l'unité, pour ce collaborateur et ce parcours.
    titre: str = Field(min_length=3, max_length=160)
    #: Objectif visé par cette unité, formulé pour ce collaborateur.
    objectif: str = Field(min_length=3, max_length=400)
    #: Durée estimée, en minutes. Le serveur en vérifie le total.
    minutes: int = Field(ge=10, le=240)
    #: Pourquoi cette unité, pour ce profil et cet écart.
    raison: str = Field(min_length=10, max_length=600)


class TrainerOutput(BaseModel):
    """Sortie de l'agent « formateur » : un plan de curriculum.

    Le plan ne contient **aucun** contenu d'évaluation : ni question, ni
    barème, ni critère de validation, ni seuil. Ces éléments restent
    l'affaire du serveur. Le plan dit **quelles** unités, dans **quel
    ordre**, avec **quel objectif** et **quelle raison**.
    """

    model_config = ConfigDict(extra="forbid")

    #: Intitulé du parcours proposé.
    titre: str = Field(min_length=3, max_length=200)
    #: Résumé du parcours, en deux ou trois phrases.
    resume: str = Field(min_length=10, max_length=800)
    #: Objectifs du parcours, formulés pour ce collaborateur.
    objectifs: list[str] = Field(min_length=1, max_length=8)
    #: Unités retenues, ordonnées.
    unites: list[UniteGeneree] = Field(min_length=1, max_length=20)


#: Agent « formateur ». Il compose un curriculum à partir du catalogue
#: d'unités que le serveur lui propose ; il ne décide ni du volume, ni du
#: seuil, ni de la validité du parcours.
AGENT_FORMATEUR = declarer(
    Agent(
        nom="trainer",
        version=1,
        fichier_prompt="trainer_v1.md",
        schema_sortie=TrainerOutput,
        cle_modele="quotidien",
        max_tokens=4_096,
        politique_citations="ANCRE",
        rejouable=True,
        description=(
            "Plan de curriculum personnalisé : choix et ordonnancement des "
            "unités du catalogue, avec objectif et raison par unité."
        ),
    )
)


class ElementExamen(BaseModel):
    """Un item d'épreuve composé par l'agent « évaluateur ».

    L'agent ne crée pas d'item : il compose un item **que le serveur lui a
    proposé**, et il le désigne par son chemin exact. Un item qui ne fait
    pas partie du catalogue fait rejeter la composition entière.

    L'agent ne fournit **aucun** élément de barème : ni clé de correction,
    ni points, ni thème attendu. Le barème reste au serveur — c'est une
    décision, et l'agent ne décide de rien.
    """

    model_config = ConfigDict(extra="forbid")

    #: Chemin de l'item dans le document d'épreuve, repris tel quel.
    element: str = Field(
        min_length=1,
        max_length=120,
        description=(
            "Chemin de l'item dans le document d'épreuve, repris **exactement** "
            "tel qu'il figure dans le catalogue reçu (par exemple "
            "« sections.1.questions.3 »). Toute autre valeur fait rejeter "
            "la composition entière."
        ),
    )
    #: Contexte professionnel dans lequel la question se pose.
    situation: str = Field(
        min_length=20,
        max_length=1_200,
        description=(
            "Contexte professionnel concret dans lequel la question se pose : "
            "un poste, une situation de travail, une contrainte réelle."
        ),
    )
    #: Ce qu'une bonne réponse contient.
    reponse_attendue: str = Field(
        min_length=20,
        max_length=2_000,
        description=(
            "Ce qu'une bonne réponse contient : les notions attendues, "
            "explicitement, sans donner la réponse toute faite."
        ),
    )
    #: Pourquoi cette réponse est celle qui est attendue.
    justification: str = Field(
        min_length=20,
        max_length=1_200,
        description=(
            "Pourquoi cette réponse est celle qui est attendue : le critère "
            "de réussite, en une phrase."
        ),
    )


class ExaminerOutput(BaseModel):
    """Sortie de l'agent « évaluateur » : la composition de l'épreuve.

    La liste porte **exactement** les items que le serveur a proposés : le
    serveur vérifie la couverture, et une composition incomplète ou
    redondante est refusée dans son intégralité.
    """

    model_config = ConfigDict(extra="forbid")

    #: Items composés, dans l'ordre du catalogue du serveur.
    items: list[ElementExamen] = Field(
        min_length=1,
        max_length=40,
        description=(
            "Un item par item composable reçu, dans l'ordre du catalogue, "
            "sans doublon et sans oubli."
        ),
    )


#: Agent « évaluateur ». Il compose les mises en situation et les corrigés
#: des questions ouvertes ; il ne rédige ni la clé, ni le barème, et ne
#: corrige rien.
AGENT_EXAMINATEUR = declarer(
    Agent(
        nom="examiner",
        version=1,
        fichier_prompt="examiner_v1.md",
        schema_sortie=ExaminerOutput,
        cle_modele="quotidien",
        max_tokens=4_096,
        politique_citations="ELEMENT",
        rejouable=True,
        description=(
            "Composition des mises en situation et des corrigés des questions "
            "ouvertes d'une épreuve. Le barème et la correction restent au "
            "serveur."
        ),
    )
)


class PreuveDossier(BaseModel):
    """Une preuve mobilisée dans le dossier de certification.

    `preuve` désigne une preuve **fournie par le serveur** : le dossier ne
    peut pas mentionner une preuve qui n'existe pas dans l'évaluation.
    """

    model_config = ConfigDict(extra="forbid")

    #: Identifiant de la preuve, repris tel quel.
    preuve: str = Field(
        min_length=1,
        max_length=120,
        description=(
            "Identifiant de la preuve, repris **exactement** tel qu'il "
            "figure dans la liste des preuves reçues (par exemple « p1 »). "
            "Toute autre valeur fait rejeter le dossier."
        ),
    )
    #: Ce que cette preuve atteste, dans le dossier.
    portee: str = Field(
        min_length=10,
        max_length=800,
        description=(
            "Ce que cette preuve atteste, en une phrase : la compétence "
            "concernée et ce qui a été vérifié."
        ),
    )


class CertifierOutput(BaseModel):
    """Sortie de l'agent « certificateur » : le dossier de certification.

    Le dossier **décrit** ce qui est attesté. Il ne délivre rien : le
    numéro de série, l'horodatage et l'audit sont produits par le serveur,
    et le certificat n'existe qu'après une réussite.
    """

    model_config = ConfigDict(extra="forbid")

    #: Résumé du dossier, en quelques phrases.
    resume: str = Field(
        min_length=20,
        max_length=1_200,
        description=(
            "En quelques phrases : ce que le collaborateur a démontré, sur "
            "quoi cela s'appuie, et par quelle évaluation."
        ),
    )
    #: Périmètre attesté : compétence, méthode, niveau.
    perimetre: str = Field(
        min_length=20,
        max_length=1_200,
        description=(
            "Le périmètre **borné** de l'attestation : la compétence, la "
            "méthode d'évaluation, la formation concernée et le niveau "
            "atteint. N'annonce rien qui ne soit dans les faits reçus."
        ),
    )
    #: Niveau atteint, tel que le serveur l'a calculé.
    niveau: str = Field(
        min_length=2,
        max_length=600,
        description=(
            "Le niveau atteint, tel que le serveur l'a calculé, **formulé "
            "en une phrase complète** qui rappelle l'échelle "
            "(par exemple : « Niveau 70 sur 100, soit une maîtrise "
            "partielle du domaine »). N'écris pas le seul nombre : "
            "« 70 » seul ne dit pas sur quoi il porte."
        ),
    )
    #: Preuves mobilisées, chacune citant une preuve du serveur.
    preuves: list[PreuveDossier] = Field(
        min_length=1,
        max_length=20,
        description=(
            "Une entrée par preuve reçue, **chacune citée une fois**, dans "
            "l'ordre de la liste reçue. Ne cite aucune preuve qui n'a pas "
            "été reçue."
        ),
    )
    #: Limites de l'attestation : ce que le certificat ne dit pas.
    limites: list[str] = Field(
        min_length=1,
        max_length=8,
        description=(
            "Ce que cette attestation **ne dit pas** : compétences non "
            "couvertes, contextes non testés, portée du certificat. Les "
            "limites sont obligatoires."
        ),
    )


#: Agent « certificateur ». Il rédige le dossier de certification à partir
#: des preuves de l'évaluation ; le serveur délivre le certificat.
AGENT_CERTIFICATEUR = declarer(
    Agent(
        nom="certifier",
        version=1,
        fichier_prompt="certifier_v1.md",
        schema_sortie=CertifierOutput,
        cle_modele="quotidien",
        max_tokens=2_048,
        politique_citations="PREUVE",
        rejouable=True,
        description=(
            "Dossier de certification : périmètre attesté, niveau, preuves "
            "mobilisées et limites. La délivrance reste au serveur."
        ),
    )
)


class FaitCite(BaseModel):
    """Un fait cité par l'inférence d'un écart.

    `fait` désigne un fait **fourni par le serveur** : il est repris tel
    quel, et le serveur refuse toute citation qui n'appartient pas à l'écart
    concerné.
    """

    model_config = ConfigDict(extra="forbid")

    #: Identifiant du fait, repris **exactement** tel qu'il figure dans la
    #: liste des faits reçus.
    fait: str = Field(
        min_length=1,
        max_length=64,
        description=(
            "Identifiant du fait, repris **exactement** tel qu'il figure dans "
            "la liste des faits reçus. Toute autre valeur fait rejeter "
            "l'inférence entière."
        ),
    )
    #: Ce que ce fait appuie, dans l'inférence.
    portee: str = Field(
        min_length=10,
        max_length=400,
        description=(
            "Ce que ce fait appuie, en une phrase : ce que le fait montre et "
            "pourquoi il fonde l'inférence."
        ),
    )


class InferenceEcart(BaseModel):
    """L'inférence d'un écart, rédigée par l'agent « analyste ».

    Elle **cite** la cible et les faits : elle ne les recalcule pas. Elle ne
    modifie aucun niveau : c'est le serveur qui reste l'autorité.
    """

    model_config = ConfigDict(extra="forbid")

    #: Identifiant de l'écart, repris tel quel depuis le catalogue reçu.
    ecart: str = Field(
        min_length=8,
        max_length=64,
        description=(
            "Identifiant de l'écart, repris **exactement** tel qu'il figure "
            "dans le catalogue reçu. Toute autre valeur fait rejeter "
            "l'inférence entière."
        ),
    )
    #: Le texte de l'inférence, en deux à quatre phrases.
    texte: str = Field(
        min_length=20,
        max_length=800,
        description=(
            "L'inférence en deux à quatre phrases : ce que les faits montrent, "
            "ce qui reste non évalué, et ce qui est proposé. Ne prononce "
            "jamais de verdict sur la maîtrise."
        ),
    )
    #: La cible visée, **citée** et non recalculée.
    cible: int = Field(
        description=(
            "La cible visée, reprise **exactement** depuis le catalogue "
            "reçu. Ne la recalcule pas et ne l'arrondis pas."
        ),
    )
    #: Les faits cités : au moins un, et tous appartenant à cet écart.
    faits: list[FaitCite] = Field(
        min_length=1,
        max_length=20,
        description=(
            "Au moins un fait cité, pris **uniquement** dans la liste des "
            "faits reçus pour cet écart. Un fait inventé fait rejeter "
            "l'inférence entière."
        ),
    )
    #: La divergence entre l'entretien et le poste, quand elle existe.
    divergence: str | None = Field(
        default=None,
        max_length=400,
        description=(
            "La divergence entre ce que le collaborateur déclare et ce que "
            "son poste montre, **seulement** si le catalogue en porte une. "
            "Ne signale aucune divergence qui n'est pas dans le catalogue : "
            "null sinon."
        ),
    )


class AnalystOutput(BaseModel):
    """Sortie de l'agent « analyste » : les inférences d'écart du jour.

    La liste porte **exactement** les écarts du catalogue reçu : le serveur
    vérifie la couverture, et une inférence redondante ou manquante est
    refusée dans son intégralité.
    """

    model_config = ConfigDict(extra="forbid")

    #: Inférences produites, dans l'ordre du catalogue du serveur.
    inferences: list[InferenceEcart] = Field(
        min_length=1,
        max_length=30,
        description=(
            "Une inférence par écart reçu, dans l'ordre du catalogue, sans "
            "doublon et sans oubli."
        ),
    )


#: Agent « analyste ». Il rédige l'inférence d'un écart à partir des faits
#: que le serveur lui fournit ; il ne modifie aucun niveau et ne décide de
#: rien.
AGENT_ANALYSTE = declarer(
    Agent(
        nom="analyst",
        version=1,
        fichier_prompt="analyst_v1.md",
        schema_sortie=AnalystOutput,
        cle_modele="quotidien",
        max_tokens=4_096,
        politique_citations="FAIT",
        rejouable=True,
        description=(
            "Inférence d'écart rédigée à partir des faits datés du "
            "collaborateur : elle cite ses faits, la cible reste celle du "
            "serveur, aucun niveau n'est modifié."
        ),
    )
)


class SourceCite(BaseModel):
    """Une source citée par une proposition de catalogue.

    `url` est l'adresse **exacte** de la source reçue : pour une source
    web, c'est l'URL du résultat ; pour un signal local, c'est la
    référence pseudonyme de l'observation. Toute autre valeur fait
    rejeter la proposition entière.
    """

    model_config = ConfigDict(extra="forbid")

    #: Adresse de la source, reprise **exactement** telle qu'elle figure
    #: dans la liste des sources reçues.
    url: str = Field(
        min_length=8,
        max_length=512,
        description=(
            "Adresse de la source, reprise **exactement** telle qu'elle "
            "figure dans la liste des sources reçues : l'URL d'un résultat "
            "web, ou la référence d'une observation. Toute autre valeur "
            "fait rejeter la proposition entière."
        ),
    )
    #: Date de la source, reprise telle quelle.
    date: str = Field(
        min_length=8,
        max_length=32,
        description=(
            "Date de la source, reprise telle quelle : la date de "
            "publication quand elle est connue, la date de consultation "
            "sinon."
        ),
    )
    #: Titre de la source.
    titre: str = Field(
        min_length=1,
        max_length=255,
        description="Titre de la source, tel qu'il figure dans la liste reçue.",
    )


class PropositionVeille(BaseModel):
    """Une proposition d'outil à revoir, rédigée par l'agent de veille.

    La proposition **ne publie rien** : elle attend une décision humaine.
    Elle cite ses sources, et le serveur refuse toute source inconnue.
    """

    model_config = ConfigDict(extra="forbid")

    #: Outil proposé, repris tel quel parmi les candidats reçus.
    outil: str = Field(
        min_length=2,
        max_length=160,
        description=(
            "Outil proposé, repris **exactement** tel qu'il figure dans la "
            "liste des candidats reçus. Tout autre outil fait rejeter la "
            "proposition."
        ),
    )
    #: Libellé lisible proposé pour l'outil.
    libelle: str = Field(
        min_length=2,
        max_length=160,
        description="Libellé lisible de l'outil, en français.",
    )
    #: Famille de l'outil, dans la langue du catalogue.
    famille: str = Field(
        min_length=2,
        max_length=160,
        description="Famille de l'outil, par exemple « Infrastructure ».",
    )
    #: Justification : ce que les sources établissent.
    justification: str = Field(
        min_length=20,
        max_length=1_200,
        description=(
            "Justification de la proposition, en une phrase : ce que les "
            "sources établissent sur cet outil, et pourquoi il mérite "
            "d'entrer au catalogue."
        ),
    )
    #: Sources citées : au moins une.
    sources: list[SourceCite] = Field(
        min_length=1,
        max_length=10,
        description=(
            "Sources qui appuient la proposition, reprises de la liste "
            "reçue. Au moins une source, et aucune source inventée."
        ),
    )


class WatchOutput(BaseModel):
    """Sortie de l'agent de veille : des propositions à faire revoir.

    Chaque proposition porte **exactement** un outil candidat reçu du
    serveur, et cite **au moins une** source reçue. Le serveur refuse la
    production entière si une proposition invente un outil ou une source.
    """

    model_config = ConfigDict(extra="forbid")

    #: Propositions produites, dans l'ordre des candidats reçus.
    propositions: list[PropositionVeille] = Field(
        min_length=1,
        max_length=15,
        description=(
            "Propositions produites, dans l'ordre des candidats reçus, sans "
            "doublon. Tu peux ne pas proposer un candidat : il sera "
            "représenté à une veille ultérieure. Tout outil absent de la "
            "liste des candidats fait rejeter la production entière."
        ),
    )


#: Agent « veille ». Il **rédige** des propositions d'outils à revoir, à
#: partir d'observations et de sources citées ; il ne publie rien, et la
#: décision reste humaine.
AGENT_VEILLE = declarer(
    Agent(
        nom="watch",
        version=1,
        fichier_prompt="watch_v1.md",
        schema_sortie=WatchOutput,
        cle_modele="quotidien",
        max_tokens=4_096,
        politique_citations="SOURCE",
        rejouable=True,
        description=(
            "Propositions d'outils à revoir, rédigées à partir des "
            "observations réelles et des sources citées : l'agent ne "
            "publie jamais, un humain décide."
        ),
    )
)

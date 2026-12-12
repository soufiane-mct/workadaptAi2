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
    #:   toute ancre inconnue.
    #:
    #: Un curriculum n'est pas extrait d'un document : il est **composé**
    #: à partir d'un catalogue d'unités déjà écrit par le serveur. Lui
    #: demander une citation de ligne serait faux ; lui demander une ancre
    #: vérifiable est exact.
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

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

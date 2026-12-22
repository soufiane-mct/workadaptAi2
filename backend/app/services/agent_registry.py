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
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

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
    #: - `ITEM` : chaque élément produit doit désigner un item du
    #:   catalogue de relecture fourni par le serveur (clé « item ») ;
    #: - `PREUVE` : chaque élément produit doit citer une preuve du
    #:   dossier fourni par le serveur ;
    #: - `FAIT` : chaque inférence produite doit citer au moins un fait du
    #:   fil permanent fourni par le serveur, et la cible qu'elle annonce
    #:   doit être celle du serveur ;
    #: - `SOURCE` : chaque proposition produite doit désigner un candidat
    #:   reçu du serveur et citer au moins une source reçue, dont la date
    #:   est celle du serveur.
    #: - `ENTRETIEN` : une question d'entretien n'est pas extraite d'un
    #:   document ; chaque ancrage éventuel désigne une source reçue et un
    #:   extrait verbatim de cette source, vérifié par le serveur.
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
    #: Vrai si la charge utile de l'agent est **publique** : construite à
    #: partir du référentiel global des compétences et de sources publiques,
    #: sans aucune donnée de collaborateur ni d'organisation.
    #:
    #: Une telle charge utile est toujours déclarée synthétique, et elle
    #: n'est donc **pas** soumise au garde-fou « organisation déclarée
    #: synthétique » : ce garde-fou protège des données d'entreprise, et il
    #: n'y a rien à protéger ici. C'est une **déclaration** : l'agent
    #: l'énonce, et le worker la revérifie avant tout appel.
    charge_publique: bool = False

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


#: Clés de la charge utile qui ne sont **jamais** transmises au modèle.
#:
#: Le collaborateur visé et la nature du travail sont des informations de
#: **gouvernance** : elles servent au routage, au décompte et à la traçabilité
#: côté serveur. Les transmettre au fournisseur n'ajouterait rien à la
#: production, et retirerait une donnée personnelle du périmètre minimisé.
#:
#: La même liste sert au worker (qui construit la requête) et aux agents qui
#: découpent leurs lots : la charge transmise y est **exactement** la même,
#: donc le budget estimé y est le même que celui que le fournisseur vérifie.
CLES_PRIVEES = ("employee_id", "kind")


def charge_transmissible(payload: dict[str, Any]) -> dict[str, Any]:
    """Partie de la charge utile qui part réellement vers le fournisseur.

    Sont retirés :

    - le marqueur `donnees_reelles` — une information de gouvernance ;
    - les clés **privées** (`employee_id`, `kind`) — routage et traçabilité ;
    - toute clé commençant par « _ » — tables de correspondance du serveur.

    Le résultat est la charge **exacte** que le modèle reçoit : c'est elle
    qui est sérialisée, et c'est donc elle qui doit tenir dans le budget.
    """
    return {
        cle: valeur
        for cle, valeur in payload.items()
        if cle != "donnees_reelles" and cle not in CLES_PRIVEES and not cle.startswith("_")
    }


def requete_tient_dans_le_budget(agent: Agent, payload: dict[str, Any]) -> bool:
    """Vrai si l'entrée estimée et la sortie maximale tiennent sous le plafond.

    Le fournisseur refuse une requête dont l'entrée estimée **et** le plafond
    de sortie dépassent le budget de tokens par minute du compte. Les agents
    qui découpent leurs lots appliquent ici la **même** règle, avant l'appel :
    un lot refusé par la vérification de taille échouerait définitivement,
    alors qu'un lot réduit passe.

    L'estimation est celle du socle LLM (`estimer_tokens_entree`), et le
    plafond de sortie est celui de l'agent : deux lots qui passent ici passent
    chez le fournisseur.
    """
    from app.core.config import settings
    from app.services.llm.base import estimer_tokens_entree

    charge = charge_transmissible(payload)
    messages = [
        {"role": "system", "content": agent.lire_prompt()},
        {
            "role": "user",
            "content": json.dumps(charge, ensure_ascii=False, sort_keys=True),
        },
    ]
    estimes = estimer_tokens_entree(messages, agent.schema_strict())
    return estimes + int(agent.max_tokens) <= int(settings.llm_minute_token_budget)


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
    elements_attendus: list[str]

    @model_validator(mode="before")
    @classmethod
    def _normaliser_elements_attendus(cls, donnees: Any) -> Any:
        """Une liste nulle vaut liste vide.

        Le schéma strict exige un tableau : le modèle doit toujours fournir
        la liste. Si une sortie fournit `null`, la relance n'a simplement
        aucun élément à préciser.
        """
        if isinstance(donnees, dict):
            resultat = dict(donnees)
            if resultat.get("elements_attendus") is None:
                resultat["elements_attendus"] = []
            return resultat
        return donnees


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

class AncrageQuestion(BaseModel):
    """Un élément de contexte utilisé par l'agent pour formuler sa question.

    L'agent ne décide pas de ce qui est vrai : il **cite**. `source` est le
    nom exact d'une source que le serveur lui a remise, `extrait` en est un
    fragment **verbatim**. Le serveur revérifie chaque extrait avant de
    servir la question : une référence absente de la source fait retomber
    la question sur la formulation déterministe du serveur.
    """

    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1, max_length=60)
    extrait: str = Field(min_length=1, max_length=300)


class QuestionEntretienOut(BaseModel):
    """Sortie de l'agent « question d'entretien ».

    Une question, et rien d'autre. Comme pour la relance, l'agent ne note
    pas et ne modifie aucun niveau : sa production est un *produit*, pas
    une correction.
    """

    model_config = ConfigDict(extra="forbid")

    #: La question posée au collaborateur.
    question: str = Field(min_length=1, max_length=600)
    #: Le thème concerné, repris tel que le serveur l'a nommé.
    theme: str = Field(min_length=1, max_length=120)
    #: Les éléments à faire préciser, pour que la question reste concrète.
    elements_attendus: list[str]
    #: Les sources réellement utilisées, avec leur fragment verbatim.
    ancrages: list[AncrageQuestion]

    @model_validator(mode="before")
    @classmethod
    def _normaliser_listes(cls, donnees: Any) -> Any:
        """Une liste nulle vaut liste vide.

        Le schéma strict demande des tableaux, jamais `null`. Une question
        sans élément attendu ou sans ancrage reste une question ouverte,
        jamais une affirmation sur le parcours.
        """
        if isinstance(donnees, dict):
            resultat = dict(donnees)
            for champ in ("elements_attendus", "ancrages"):
                if resultat.get(champ) is None:
                    resultat[champ] = []
            return resultat
        return donnees


#: Agent « entretien ». Il formule une question de relance à partir d'une
#: réponse déclarative ; il ne modifie ni la réponse ni le diagnostic.
AGENT_ENTRETIEN = declarer(
    Agent(
        nom="interviewer",
        version=1,
        fichier_prompt="interviewer_v1.md",
        schema_sortie=RelanceInterviewOut,
        cle_modele="quotidien",
        politique_citations="ENTRETIEN",
        description=(
            "Question de relance, contextualisée sur la réponse donnée et le "
            "thème du questionnaire. Une question, jamais une décision."
        ),
    )
)


#: Agent « question d'entretien ». Il formule la question **initiale** d'un
#: thème, à partir du métier, des objectifs et des éléments déjà connus du
#: parcours. Toute référence à ce parcours doit être ancrée sur une source
#: reçue : c'est le serveur qui vérifie, et qui refuse la question si la
#: référence n'est pas vérifiable.
AGENT_QUESTION_ENTRETIEN = declarer(
    Agent(
        nom="interviewer_questions",
        version=1,
        fichier_prompt="interviewer_questions_v1.md",
        schema_sortie=QuestionEntretienOut,
        cle_modele="quotidien",
        max_tokens=1_024,
        politique_citations="ENTRETIEN",
        description=(
            "Question d'entretien contextuelle, ancrée sur le métier, les "
            "objectifs et les éléments vérifiés du parcours. Une question, "
            "jamais une affirmation."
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


class CitationReponse(BaseModel):
    """Un extrait de la réponse du collaborateur, cité **verbatim**.

    Le serveur refuse tout extrait qui ne se retrouve pas mot pour mot dans
    la réponse reçue : une citation fausse invalide la relecture entière.
    """

    model_config = ConfigDict(extra="forbid")

    #: Extrait cité, repris **tel quel** de la réponse du collaborateur.
    extrait: str = Field(
        min_length=3,
        max_length=400,
        description=(
            "Extrait **verbatim** de la réponse reçue, qui appuie "
            "l'appréciation. Il doit s'y retrouver mot pour mot, sans "
            "reformulation, sans ponctuation ajoutée et sans coupe."
        ),
    )


class RelectureItem(BaseModel):
    """L'appréciation qualitative d'une réponse libre.

    L'agent lit la réponse et la commente : il ne la note pas. Le schéma ne
    contient **aucun** champ de score, de niveau ou de décision : le serveur
    reste seul juge de la maîtrise, et il a déjà calculé sa note avant
    d'écrire à l'agent.
    """

    model_config = ConfigDict(extra="forbid")

    #: Identifiant de l'item, repris tel quel du catalogue reçu.
    item: str = Field(
        min_length=1,
        max_length=120,
        description=(
            "Identifiant de l'item, repris **exactement** tel qu'il figure "
            "dans le catalogue reçu (par exemple « questions.2 »). Toute "
            "autre valeur fait rejeter la relecture entière."
        ),
    )
    #: Appréciation qualitative — une lecture, pas une note.
    verdict: Literal["SOLIDE", "PARTIEL", "INSUFFISANT"] = Field(
        description=(
            "Appréciation qualitative de la réponse : « SOLIDE », "
            "« PARTIEL » ou « INSUFFISANT ». Cette valeur ne modifie pas la "
            "note du serveur."
        ),
    )
    #: Ce que la réponse démontre effectivement.
    resume: str = Field(
        min_length=20,
        max_length=1_200,
        description=(
            "En une à trois phrases : ce que la réponse démontre "
            "effectivement — le raisonnement, les faits mobilisés, les "
            "exemples cités. Décris ce qui est écrit, pas ce qui aurait dû "
            "être écrit."
        ),
    )
    #: Ce qui est acquis dans cette réponse.
    points_forts: list[str] = Field(
        max_length=8,
        description=(
            "Ce qui est acquis dans cette réponse, en formulations courtes "
            "et vérifiables."
        ),
    )
    #: Ce qui reste à préciser ou à justifier.
    points_a_ameliorer: list[str] = Field(
        max_length=8,
        description=(
            "Ce qui manque : ce qui reste à préciser, ce qui est affirmé "
            "sans justification. Vide si rien ne manque."
        ),
    )
    #: Extraits verbatim qui appuient l'appréciation.
    citations: list[CitationReponse] = Field(
        max_length=6,
        description=(
            "Extraits **verbatim** de la réponse reçue, qui appuient "
            "l'appréciation. Chaque extrait doit s'y retrouver mot pour "
            "mot."
        ),
    )


class RelectureOutput(BaseModel):
    """Sortie de l'agent « relecteur » : la relecture des réponses libres.

    La liste porte **exactement** les items que le serveur a proposés : le
    serveur vérifie la couverture et les citations, et une relecture
    incomplète, redondante ou mal citée est refusée dans son intégralité.
    """

    model_config = ConfigDict(extra="forbid")

    #: Items relus, dans l'ordre du catalogue du serveur.
    items: list[RelectureItem] = Field(
        min_length=1,
        max_length=40,
        description=(
            "Un item par item reçu, dans l'ordre du catalogue, sans doublon "
            "et sans oubli."
        ),
    )


#: Agent « relecteur ». Il relit les réponses libres et rend un retour
#: qualitatif ; il ne note rien, et la note du serveur reste la seule.
AGENT_RELECTEUR = declarer(
    Agent(
        nom="relecteur",
        version=1,
        fichier_prompt="relecteur_v1.md",
        schema_sortie=RelectureOutput,
        cle_modele="quotidien",
        max_tokens=4_096,
        politique_citations="ITEM",
        rejouable=False,
        description=(
            "Relecture qualitative des réponses libres : ce que la réponse "
            "démontre, ce qui est acquis, ce qui reste à préciser. La note, "
            "le seuil et la décision restent au serveur."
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


class ExigenceCitee(BaseModel):
    """Une exigence du marché citée par l'inférence d'un écart.

    L'exigence est **citée**, pas reformulée : l'agent reprend l'identifiant
    de l'exigence que le serveur lui a donnée, et dit ce qu'elle implique
    pour cet écart. Le serveur refuse toute exigence inconnue : une
    exigence inventée est une invention, et une exigence reformulée est une
    exigence qui n'existe plus.
    """

    model_config = ConfigDict(extra="forbid")

    #: Identifiant de l'exigence, repris **exactement** tel qu'il figure
    #: dans la liste des exigences reçues. Le texte exact de l'exigence
    #: est également accepté : le serveur le résout vers son identifiant
    #: quand il désigne une seule exigence reçue.
    exigence: str = Field(
        min_length=8,
        max_length=600,
        description=(
            "Identifiant `id` de l'exigence (empreinte hexadécimale de 64 "
            "caractères), repris **exactement** depuis la liste "
            "`exigences_marche` reçue pour cet écart. Ne recopiez pas le "
            "champ `exigence` (le texte) : citez son `id`. Le texte exact "
            "de l'exigence est toléré et résolu vers son identifiant ; "
            "toute reformulation ou exigence inconnue fait rejeter "
            "l'inférence entière."
        ),
    )
    #: Ce que cette exigence implique pour cet écart, en une phrase.
    portee: str = Field(
        min_length=10,
        max_length=400,
        description=(
            "Ce que cette exigence implique pour cet écart : ce qu'elle "
            "demande et ce que le collaborateur en perd s'il l'ignore."
        ),
    )


class InferenceEcart(BaseModel):
    """L'inférence d'un écart, rédigée par l'agent « analyste ».

    Elle **cite** la cible et les faits : elle ne les recalcule pas. Elle ne
    modifie aucun niveau : c'est le serveur qui reste l'autorité.

    Elle porte en outre la **comparaison avec le marché** : les exigences
    professionnelles courantes que le collaborateur ne satisfait pas
    encore, avec la source qui les établit. C'est ce qui distingue un écart
    « il progresse » d'un écart « le métier a changé » — et la différence
    est décisive pour le collaborateur.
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
    #: Les exigences du marché que le collaborateur ne satisfait pas.
    #:
    #: Chaque exigence est **citée** : elle doit figurer dans la liste des
    #: exigences reçues, et sa source doit être celle du serveur. Une
    #: exigence inventée fait rejeter l'inférence entière.
    exigences_marche: list[ExigenceCitee] | None = Field(
        default=None,
        max_length=10,
        description=(
            "Les exigences professionnelles courantes que le collaborateur "
            "ne satisfait pas encore, prises **uniquement** dans la liste "
            "reçue, avec la source qui les établit. Liste vide ou null si "
            "aucune exigence reçue n'est en cause."
        ),
    )
    #: Les outils ou technologies nouveaux que le marché attend.
    nouveaux_outils: list[str] | None = Field(
        default=None,
        max_length=10,
        description=(
            "Les outils ou technologies que le marché attend et que le "
            "collaborateur n'a pas encore rencontrés, pris **uniquement** "
            "dans la liste reçue. Liste vide ou null si aucun."
        ),
    )
    #: Ce qui du savoir du collaborateur est devenu daté.
    obsolescence: str | None = Field(
        default=None,
        max_length=600,
        description=(
            "Ce que les sources montrent comme désormais dépassé pour cette "
            "compétence — une pratique, une version, une technologie "
            "remplacée. Null si rien n'est dépassé."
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
            "Une inférence par écart reçu, dans l'ordre du catalogue, sans doublon et sans oubli."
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
        # Le plafond de sortie est compris dans le budget de tokens par
        # minute du compte. À 2 048 tokens, un lot de plusieurs écarts
        # (avec leurs exigences de marché) tient sous le plafond ; à
        # 4 096, même un écart seul dépassait 8 000 tokens et le job
        # échouait avant l'appel (DEMANDE_TROP_LARGE).
        max_tokens=2_048,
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
        max_tokens=2_048,
        politique_citations="SOURCE",
        rejouable=True,
        description=(
            "Propositions d'outils à revoir, rédigées à partir des "
            "observations réelles et des sources citées : l'agent ne "
            "publie jamais, un humain décide."
        ),
    )
)


# --------------------------------------------------------------------------
# Veille métier : le marché réel, confronté aux compétences suivies
# --------------------------------------------------------------------------
#
# L'agent de veille (`watch`) observe le **poste** : il propose de revoir
# un outil parce qu'il l'a vu. L'agent de veille métier (`veille_metier`)
# observe le **marché** : il énonce ce que le monde attend aujourd'hui
# d'une compétence, à partir de sources réellement consultées.
#
# Les deux ne se confondent pas, et ne se remplacent pas : l'un produit une
# proposition à valider, l'autre produit une exigence sourcée, datée, et
# rattachée à une compétence.


class ExigenceMarche(BaseModel):
    """Une exigence professionnelle du marché, établie sur une source réelle.

    L'exigence **désigne** la compétence qu'elle concerne et **cite** ses
    sources : le serveur refuse toute exigence qui porte une compétence
    inconnue ou une source inventée. Une exigence sans source n'est pas
    enregistrée.
    """

    model_config = ConfigDict(extra="forbid")

    #: Code de la compétence concernée, repris tel qu'il figure dans la
    #: liste des compétences reçues.
    competence: str = Field(
        min_length=1,
        max_length=64,
        description=(
            "Code de la compétence concernée, repris **exactement** tel qu'il "
            "figure dans la liste des compétences reçues. Toute autre valeur "
            "fait rejeter la production entière."
        ),
    )
    #: L'exigence elle-même, formulée en une phrase.
    exigence: str = Field(
        min_length=15,
        max_length=600,
        description=(
            "L'exigence du marché, en une phrase : ce que le monde attend "
            "aujourd'hui de cette compétence. Ne cite aucune source : elle "
            "est portée par le champ « sources »."
        ),
    )
    #: Nature de l'exigence.
    nature: str = Field(
        min_length=3,
        max_length=20,
        description=(
            "Nature de l'exigence, exactement l'une de : TECHNOLOGIE, CADRE, "
            "OUTIL, PRATIQUE, EXIGENCE."
        ),
    )
    #: Degré d'importance selon le marché.
    importance: str = Field(
        min_length=3,
        max_length=20,
        description=(
            "Degré d'importance, exactement l'un de : CRITIQUE, IMPORTANTE, "
            "EMERGENTE."
        ),
    )
    #: Pourquoi cette exigence compte : ce que le collaborateur perd à
    #: l'ignorer.
    explicite: str = Field(
        min_length=15,
        max_length=600,
        description=(
            "Pourquoi cette exigence compte pour un collaborateur : ce qu'il "
            "risque de perdre sur son poste s'il ne la satisfait pas."
        ),
    )
    #: Sources qui établissent l'exigence : au moins une.
    sources: list[SourceCite] = Field(
        min_length=1,
        max_length=5,
        description=(
            "Sources qui établissent l'exigence, reprises de la liste "
            "reçue, avec la date du serveur. Au moins une source, et aucune "
            "source inventée."
        ),
    )


class OutilMarche(BaseModel):
    """Un outil ou une technologie que le marché attend et qui est nouveau.

    L'outil est **observé dans les sources reçues** : il est cité, et le
    serveur vérifie que la source citée existe. Le serveur reste seul juge
    de l'entrée au catalogue : l'agent ne publie rien.
    """

    model_config = ConfigDict(extra="forbid")

    #: Nom de l'outil, pris dans les sources reçues.
    nom: str = Field(
        min_length=2,
        max_length=160,
        description="Nom de l'outil ou de la technologie, tel qu'il figure dans les sources.",
    )
    #: Compétence concernée, reprise telle qu'elle a été proposée.
    competence: str = Field(
        min_length=1,
        max_length=64,
        description=(
            "Code de la compétence concernée, repris **exactement** tel qu'il "
            "figure dans la liste des compétences reçues."
        ),
    )
    #: Source qui établit cet outil.
    source: SourceCite = Field(
        description=(
            "Source qui établit cet outil, reprise **exactement** de la "
            "liste des sources reçues."
        )
    )


class VeilleMetierOut(BaseModel):
    """Sortie de l'agent de veille métier : les exigences du marché.

    Chaque exigence porte au moins une **source reçue**, et le serveur
    refuse la production entière si une exigence porte une source
    inventée ou une compétence inconnue.
    """

    model_config = ConfigDict(extra="forbid")

    #: Résumé de l'état du marché, en deux ou trois phrases.
    resume: str = Field(
        min_length=20,
        max_length=1_200,
        description=(
            "En deux ou trois phrases : ce que les sources montrent du marché "
            "pour les compétences concernées. Ne cite aucune source : elle "
            "est portée par les exigences."
        ),
    )
    #: Exigences établies, une par compétence concernée.
    exigences: list[ExigenceMarche] = Field(
        min_length=1,
        max_length=30,
        description=(
            "Les exigences établies par les sources, avec au moins une "
            "source reçue chacune. Ne produis aucune exigence qui ne soit "
            "établie par une source reçue."
        ),
    )
    #: Outils ou technologies nouveaux que le marché attend.
    nouveaux_outils: list[OutilMarche] | None = Field(
        default=None,
        max_length=20,
        description=(
            "Les outils ou technologies nouveaux que les sources montrent, "
            "chacun avec la source qui l'établit. Liste vide ou null si "
            "aucun."
        ),
    )


#: Agent « veille métier ». Il énonce les exigences professionnelles
#: courantes à partir de sources **réellement consultées** ; il ne décide
#: ni du niveau du collaborateur, ni de son parcours.
AGENT_VEILLE_METIER = declarer(
    Agent(
        nom="veille_metier",
        version=1,
        fichier_prompt="veille_metier_v1.md",
        schema_sortie=VeilleMetierOut,
        cle_modele="quotidien",
        max_tokens=2_048,
        politique_citations="MARCHE",
        rejouable=False,
        charge_publique=True,
        description=(
            "Exigences professionnelles du marché, établies sur des sources "
            "réelles et datées : chaque exigence cite la source qui "
            "l'établit, et le serveur refuse toute source inventée."
        ),
    )
)


# --------------------------------------------------------------------------
# Formateur : le contenu pédagogique, pour les sept formats
# --------------------------------------------------------------------------
#
# L'agent « trainer » compose un **plan** : il choisit des unités déjà
# rédigées par le serveur. L'agent « formateur » écrit le **contenu** de
# ces unités, pour le collaborateur et le format concernés.
#
# Un seul schéma couvre les sept formats : le format est une donnée du
# serveur, pas une variante de contrat. Le serveur garde la structure, les
# durées, les seuils et les critères ; l'agent écrit le texte.


def _tronquer(valeur: str, maximum: int) -> str:
    """Texte ramené à la borne, sans couper un mot au milieu.

    La coupe se fait sur le dernier espace utile : le collaborateur lit
    une phrase entière, pas une phrase tronquée au milieu d'un mot.
    """
    coupe = valeur[:maximum]
    espace = coupe.rfind(" ")
    if espace > maximum // 2:
        coupe = coupe[:espace]
    return coupe.rstrip(" ,;:.…") + "…"


def _borner(
    donnees: Any,
    bornes_texte: dict[str, int],
    bornes_liste: dict[str, int],
) -> Any:
    """Ramenе les champs trop longs à leur borne.

    Le **schéma** reste strict : un champ inconnu, un champ manquant ou
    un champ du mauvais type fait toujours rejeter la production. Seule la
    **longueur** est bornée par le serveur, et elle l'est de façon
    déterministe : une liste trop longue est ramenée à sa borne, un texte
    trop long est coupé sur un mot.

    Pourquoi une borne plutôt qu'un refus ? Parce qu'un contenu est
    **écrit pour le collaborateur**, et qu'une notion de plus — ou une
    phrase de plus — ne le rend pas faux : cela le rend seulement plus
    long. Refuser un lot entier pour un élément de trop reviendrait à
    faire perdre au collaborateur les trois autres unités du lot. Le
    serveur tranche donc : il garde ce qui tient dans la borne, et il
    garde le reste du contenu intact.
    """
    if not isinstance(donnees, dict):
        return donnees
    resultat = dict(donnees)
    for champ, maximum in bornes_texte.items():
        valeur = resultat.get(champ)
        if isinstance(valeur, str) and len(valeur) > maximum:
            resultat[champ] = _tronquer(valeur, maximum)
    for champ, maximum in bornes_liste.items():
        valeur = resultat.get(champ)
        if isinstance(valeur, list) and len(valeur) > maximum:
            resultat[champ] = list(valeur)[:maximum]
    return resultat


class ContenuUnite(BaseModel):
    """Le contenu pédagogique personnalisé d'une unité, quel que soit le format.

    Les champs sont **tous** présents dans la sortie : ceux qui ne
    concernent pas le format demandé sont `null`. C'est ce qui permet
    d'avoir un schéma unique pour les sept formats, sans que le modèle
    ait à deviner ce qui est attendu.

    Le serveur garde la main sur tout ce qui est **décision** : durée,
    seuil de maîtrise, critères de validation, volume. Les champs de ce
    modèle portent du **contenu** : formulations, consignes, exemples,
    questions, corrections attendues.

    Les descriptions sont **courtes**, et les listes **bornées** : le
    schéma est transmis au fournisseur à chaque appel, et la sortie doit
    tenir dans le budget de tokens du compte. Un contenu lisible tient en
    quelques lignes par champ — c'est ce que le prompt demande, et c'est
    ce que ces bornes garantissent.
    """

    model_config = ConfigDict(extra="forbid")

    #: Résumé de l'unité, en une phrase, pour ce collaborateur.
    resume: str = Field(
        min_length=10,
        max_length=300,
        description="Une phrase : ce que le collaborateur va y faire.",
    )
    #: Notions clés de l'unité, reformulées.
    notions: list[str] | None = Field(
        default=None,
        max_length=8,
        description="Les notions clés, reformulées pour lui.",
    )
    #: Consignes ou étapes à suivre.
    consignes: list[str] | None = Field(
        default=None,
        max_length=8,
        description="Les consignes ou étapes, à l'impératif.",
    )
    #: Exemples concrets tirés du métier.
    exemples: list[str] | None = Field(
        default=None,
        max_length=4,
        description="Des exemples concrets, tirés de son métier.",
    )
    #: Questions à poser au collaborateur.
    questions: list[str] | None = Field(
        default=None,
        max_length=6,
        description="Les questions à poser au collaborateur.",
    )
    #: Indices ou aides.
    indices: list[str] | None = Field(
        default=None,
        max_length=5,
        description="Les aides, progressives.",
    )
    #: Critères de réussite attendus.
    criteres: list[str] | None = Field(
        default=None,
        max_length=6,
        description="Les critères de réussite, formulés comme des critères.",
    )
    #: Signaux observables dans une situation.
    signaux: list[str] | None = Field(
        default=None,
        max_length=5,
        description="Les signaux observables dans une situation.",
    )
    #: Relances socratiques ou questions d'approfondissement.
    prompts: list[str] | None = Field(
        default=None,
        max_length=6,
        description="Les relances socratiques, une par échange.",
    )
    #: Explications graduées, du plus simple au plus exigeant.
    niveaux_explication: list[str] | None = Field(
        default=None,
        max_length=5,
        description="Les explications graduées, de la plus simple à la plus exigeante.",
    )
    #: Énoncé de l'exercice.
    exercice: str | None = Field(
        default=None,
        max_length=500,
        description="L'énoncé de l'exercice, prêt à être lu.",
    )
    #: Ce qui est attendu dans la réponse à l'exercice.
    attentes_exercice: list[str] | None = Field(
        default=None,
        max_length=6,
        description="Ce qui est attendu dans la réponse à l'exercice.",
    )
    #: Objectif collectif de l'itération.
    objectif_equipe: str | None = Field(
        default=None,
        max_length=300,
        description="L'objectif collectif de l'itération, en une phrase.",
    )
    #: Contribution individuelle attendue.
    tache_individuelle: str | None = Field(
        default=None,
        max_length=400,
        description="La contribution individuelle attendue, en une phrase.",
    )
    #: Livrable à produire.
    livrable: str | None = Field(
        default=None,
        max_length=400,
        description="Le livrable à produire, en une phrase.",
    )

    #: Bornes de longueur des textes, appliquées par le serveur.
    _BORNES_TEXTE: ClassVar[dict[str, int]] = {
        "resume": 300,
        "exercice": 500,
        "objectif_equipe": 300,
        "tache_individuelle": 400,
        "livrable": 400,
    }
    #: Bornes de longueur des listes, appliquées par le serveur.
    _BORNES_LISTE: ClassVar[dict[str, int]] = {
        "notions": 8,
        "consignes": 8,
        "exemples": 4,
        "questions": 6,
        "indices": 5,
        "criteres": 6,
        "signaux": 5,
        "prompts": 6,
        "niveaux_explication": 5,
        "attentes_exercice": 6,
    }

    @model_validator(mode="before")
    @classmethod
    def _ramener_aux_bornes(cls, donnees: Any) -> Any:
        """Ramène les champs trop longs à leur borne, avant validation."""
        return _borner(donnees, cls._BORNES_TEXTE, cls._BORNES_LISTE)


class UnitePersonnalisee(BaseModel):
    """Une unité du parcours, personnalisée par l'agent « formateur ».

    L'unité est **désignée** : elle porte l'identifiant que le serveur lui
    a donné. Le serveur refuse toute unité inconnue : l'agent ne crée
    pas d'unité, il la personnalise.
    """

    model_config = ConfigDict(extra="forbid")

    #: Identifiant de l'unité, repris **exactement** du catalogue reçu.
    unite: str = Field(
        min_length=1,
        max_length=64,
        description="Identifiant de l'unité, repris tel quel dans le catalogue reçu.",
    )
    #: Pourquoi cette unité est là, pour ce collaborateur.
    raison: str = Field(
        min_length=10,
        max_length=400,
        description="Pourquoi cette unité est là, pour ce collaborateur.",
    )
    #: Le contenu pédagogique de l'unité.
    contenu: ContenuUnite

    #: Bornes de longueur des textes, appliquées par le serveur.
    #:
    #: L'identifiant de l'unité n'y figure **pas** : il doit être repris
    #: exactement, et une coupure le ferait pointer vers une unité
    #: inconnue.
    _BORNES_TEXTE: ClassVar[dict[str, int]] = {"raison": 400}

    @model_validator(mode="before")
    @classmethod
    def _ramener_aux_bornes(cls, donnees: Any) -> Any:
        """Ramène la raison à sa borne, avant validation."""
        return _borner(donnees, cls._BORNES_TEXTE, {})


class FormateurOut(BaseModel):
    """Sortie de l'agent « formateur » : le contenu personnalisé d'un lot.

    Le contenu porte **exactement** les unités que le serveur a proposées
    dans ce lot : le serveur vérifie la couverture, et un contenu redondant
    ou manquant est refusé dans son intégralité.

    Le lot est la unité de travail de l'agent : un parcours compte six à
    douze unités, et le palier gratuit du fournisseur compte les tokens
    d'entrée **et** de sortie dans un plafond de tokens par minute. Le
    serveur découpe donc le parcours en lots, et l'agent ne produit que
    le contenu des unités du lot qu'il reçoit.

    Le parcours lui-même — son intitulé, son résumé, ses objectifs — reste
    celui du serveur : l'agent personalize le **contenu**, il ne renomme
    pas le chemin.
    """

    model_config = ConfigDict(extra="forbid")

    #: Contenu des unités du lot, dans l'ordre du catalogue reçu.
    unites: list[UnitePersonnalisee] = Field(
        min_length=1,
        max_length=20,
        description=(
            "Une entrée par unité reçue, dans l'ordre du catalogue, sans "
            "doublon et sans oubli."
        ),
    )


#: Agent « formateur ». Il écrit le **contenu** pédagogique d'un parcours,
#: pour le collaborateur et le format concernés ; il ne décide ni du
#: volume, ni du seuil, ni de la validité du parcours.
#:
#: Il travaille **par lots** : un lot d'unités, un appel. Le nombre de
#: tokens de sortie demandés est donc dimensionné pour un lot, et non pour
#: un parcours entier — le palier gratuit du fournisseur compte les tokens
#: d'entrée et de sortie dans un plafond de tokens par minute, et une
#: requête qui dépasse ce plafond est refusée avant même de partir.
AGENT_FORMATEUR_CONTENU = declarer(
    Agent(
        nom="formateur",
        version=1,
        fichier_prompt="formateur_v1.md",
        schema_sortie=FormateurOut,
        cle_modele="quotidien",
        max_tokens=2_560,
        politique_citations="UNITE",
        rejouable=True,
        description=(
            "Contenu pédagogique personnalisé d'un parcours, pour les sept "
            "formats : consignes, exemples, questions, exercices et "
            "corrections attendues, ancrés sur les unités du serveur."
        ),
    )
)


# --------------------------------------------------------------------------
# Tuteur : la conversation réelle
# --------------------------------------------------------------------------


class ExerciceTuteur(BaseModel):
    """Un exercice supplémentaire proposé par le tuteur.

    L'exercice est **nouveau** : il ne reprend pas celui du parcours, il
    en découle. Ce qu'on attend de la réponse est explicite : c'est ce qui
    permet au collaborateur de savoir s'il a réussi.
    """

    model_config = ConfigDict(extra="forbid")

    #: Énoncé de l'exercice.
    prompt: str = Field(
        min_length=15,
        max_length=800,
        description="L'énoncé de l'exercice, prêt à être lu.",
    )
    #: Ce qui est attendu dans la réponse.
    attendus: list[str] = Field(
        min_length=1,
        max_length=10,
        description=(
            "Ce qui est attendu dans la réponse : les points à faire "
            "apparaître."
        ),
    )
    #: Indices progressifs, si l'exercice en porte.
    indices: list[str] | None = Field(
        default=None,
        max_length=5,
        description=(
            "Les indices progressifs. Liste vide ou null si l'exercice est "
            "déjà guidé."
        ),
    )


class TuteurOut(BaseModel):
    """Sortie de l'agent « tuteur » : un tour de conversation.

    Le tuteur **répond** : il explique, relance, et propose un exercice
    nouveau quand c'est utile. Il ne prononce **jamais** de niveau : le
    signal de compréhension sert à piloter la progression, et le serveur
    reste seul juge de la maîtrise.
    """

    model_config = ConfigDict(extra="forbid")

    #: La réponse du tuteur, en deux à six phrases.
    reponse: str = Field(
        min_length=20,
        max_length=2_000,
        description=(
            "La réponse du tuteur, en deux à six phrases : ce qu'il a compris "
            "de la réponse du collaborateur, ce qui reste à préciser, et la "
            "prochaine étape."
        ),
    )
    #: Indices révélables si le collaborateur demande de l'aide.
    indices: list[str] | None = Field(
        default=None,
        max_length=5,
        description=(
            "Les indices à révéler, du plus général au plus précis. Liste "
            "vide ou null si aucun."
        ),
    )
    #: Exercice supplémentaire, proposé quand c'est utile.
    exercice_supplementaire: ExerciceTuteur | None = Field(
        default=None,
        description=(
            "Un exercice supplémentaire, lorsqu'un exercice aide à "
            "progresser. Null sinon."
        ),
    )
    #: Signal de compréhension, jamais un niveau.
    comprehension: str | None = Field(
        default=None,
        max_length=20,
        description=(
            "Le signal de compréhension, exactement l'un de : FAIBLE, "
            "PARTIELLE, SOLIDE. Ce signal ne dit **jamais** le niveau de "
            "maîtrise du collaborateur. Null si tu ne peux pas l'évaluer."
        ),
    )
    #: Question suivante, pour relancer la conversation.
    question_suivante: str | None = Field(
        default=None,
        max_length=600,
        description=(
            "La question à poser ensuite pour faire avancer le collaborateur. "
            "Null si la session est terminée."
        ),
    )


#: Agent « tuteur ». Il tient une **conversation** avec le collaborateur,
#: sur l'unité en cours ; il n'évalue pas la maîtrise et ne modifie aucun
#: niveau.
AGENT_TUTEUR = declarer(
    Agent(
        nom="tuteur",
        version=1,
        fichier_prompt="tuteur_v1.md",
        schema_sortie=TuteurOut,
        cle_modele="principal",
        max_tokens=2_048,
        politique_citations="CONVERSATION",
        rejouable=False,
        description=(
            "Tour de conversation avec le collaborateur sur l'unité en cours : "
            "réponse, relances, indices et exercice supplémentaire. Le "
            "tuteur ne prononce jamais de niveau."
        ),
    )
)

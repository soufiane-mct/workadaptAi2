"""Agent « lecture de document » : extraction sourcée d'un CV.

Le CV transmis par le collaborateur est **lu** par un agent, mais l'agent
ne décide de rien : il extrait des **faits**, chacun assorti de sa
citation et de son numéro de ligne. Le serveur vérifie la citation,
recalcule le numéro de ligne, et le statut d'observation reste inchangé.

Trois règles gouvernent cet agent :

1. **minimisation avant envoi** — le document entier ne part jamais. Seules
   les lignes qui portent un terme du référentiel sont retenues, et le
   nom du collaborateur, son employeur et ses contacts sont pseudonymisés
   avant tout passage par le réseau ;
2. **asynchrone par construction** — la fonction HTTP ne fait qu'échanger
   le fichier et renvoyer un statut. L'appel au modèle se fait dans le
   worker, dans un processus dédié ;
3. **jamais de contenu statique présenté comme une inférence** — si le
   travail n'a pas abouti, l'interface affiche l'indisponibilité ; elle
   ne comble jamais le vide avec une analyse déterministe présentée comme
   une lecture.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import (
    ResultatAgent,
    StatutAgent,
    dernier_travail,
    resultat_de,
)
from app.core.config import settings
from app.models import Consent, EmployeeProfile
from app.services import catalogue, redaction
from app.worker import deposer

#: Nom de l'agent, tel que déclaré au registre.
AGENT = "lecture_document"

#: Nature de l'artefact produit.
KIND = "extraction_document"

#: Listes produites par l'agent, dans l'ordre du contrat.
LISTES = ("experiences", "certifications", "projects", "tools")


def _termes_du_referentiel(session: Session) -> list[str]:
    """Termes du catalogue qui retiennent les lignes d'un document.

    Les termes sont ceux du **référentiel produit** : outils suivis et
    outils connus du catalogue, plus les libellés des compétences suivies.
    Une ligne qui ne porte aucun de ces termes n'apporte rien à la lecture
    d'un parcours professionnel — et ne sort pas du serveur.
    """
    termes: set[str] = set()
    for terme in catalogue.correspondances():
        termes.add(terme)
    for terme in catalogue.propositions():
        termes.add(terme)
    for pack in _packs_de_connaissance():
        libelle = str(pack.get("label") or "").strip()
        if libelle:
            termes.add(libelle.lower())
    return sorted(termes)


def _packs_de_connaissance() -> list[dict[str, Any]]:
    """Packs de connaissance du produit (libellés de compétences)."""
    from app.services import knowledge

    return [dict(pack) for pack in knowledge.packs()]


def _valeurs_a_pseudonymiser(profil: EmployeeProfile) -> dict[str, list[str]]:
    """Valeurs personnelles déclarées, à remplacer par des jetons.

    La pseudonymisation fonctionne par **déclaration** : le serveur connaît
    le nom et le prénom du collaborateur, il les déclare. Une détection
    automatique des noms propres serait peu fiable — « Docker » serait pris
    pour un prénom.
    """
    personne = [profil.first_name, profil.last_name, profil.email]
    entreprise = [profil.department] if profil.department else []
    return {
        "personne": [valeur for valeur in personne if valeur],
        "entreprise": [valeur for valeur in entreprise if valeur],
        "projet": [],
    }


def preparer_charge(
    session: Session,
    profil: EmployeeProfile,
    texte: str,
    *,
    donnees_reelles: bool = True,
) -> dict[str, Any]:
    """Charge utile de l'agent, minimisée et pseudonymisée.

    La charge utile contient :

    - `document.lignes` : les lignes retenues, avec leur **numéro
      absolu** — c'est ce qui permet au serveur de retrouver une citation
      et de recalculer son numéro de ligne ;
    - `document.nombre_lignes` : le nombre de lignes du document d'origine,
      pour que l'agent comprenne l'étendue de ce qu'il n'a pas vu ;
    - `donnees_reelles` : le marqueur de gouvernance. Il vaut `True` par
      défaut : une charge utile est présumée contenir des données
      personnelles tant qu'elle ne déclare pas le contraire.

    Le texte pseudonymisé est-il réversible ? Oui, mais **par le
    serveur** : la table de correspondance ne quitte jamais la machine.
    L'artefact produit reste pseudonymisé ; c'est la lecture qui restitue
    les valeurs réelles.
    """
    valeurs = _valeurs_a_pseudonymiser(profil)
    table = redaction.TablePseudonymisation()
    lignes: list[dict[str, Any]] = []
    for ligne in redaction.lignes_relevantes(texte, _termes_du_referentiel(session)):
        transforme, table = redaction.pseudonymiser(
            ligne.texte,
            personne=valeurs["personne"],
            entreprise=valeurs["entreprise"],
            projet=valeurs["projet"],
            table=table,
        )
        lignes.append({"numero": ligne.numero, "texte": transforme})

    return {
        "kind": KIND,
        "employee_id": profil.employee_id,
        "document": {
            "lignes": lignes,
            "nombre_lignes": len(texte.splitlines()),
        },
        # La table de pseudonymisation ne part **jamais** vers le
        # fournisseur : le worker retire les clés privées avant l'appel.
        # Elle sert à relire l'artefact côté serveur.
        "_pseudonymisation": table.remplacements,
        "donnees_reelles": donnees_reelles,
    }


def deposer_lecture(
    session: Session,
    profil: EmployeeProfile,
    texte: str,
    *,
    donnees_reelles: bool = True,
) -> Any:
    """Dépose le travail de lecture du document dans la file.

    Le travail est **idempotent** : relire le même document ne déclenche
    pas un second appel.
    """
    charge = preparer_charge(
        session,
        profil,
        texte,
        donnees_reelles=donnees_reelles,
    )
    return deposer(
        session,
        agent=AGENT,
        payload=charge,
        employee_id=profil.employee_id,
    )


def statut(session: Session, employee_id: str) -> ResultatAgent:
    """État de l'agent de lecture pour un collaborateur."""
    travail = dernier_travail(
        session,
        agent=AGENT,
        employee_id=employee_id,
        kind=KIND,
    )
    return resultat_de(session, travail)


def _table_de_restauration(payload: dict[str, Any]) -> redaction.TablePseudonymisation:
    """Table de pseudonymisation, reconstruite depuis la charge utile."""
    table = redaction.TablePseudonymisation()
    for valeur, jeton in dict((payload or {}).get("_pseudonymisation") or {}).items():
        table.enregistrer(str(valeur), str(jeton))
    return table


def _restaurer(contenu: dict[str, Any], table: redaction.TablePseudonymisation) -> dict[str, Any]:
    """Restitue les valeurs réelles dans un artefact pseudonymisé.

    Les citations sont **retrouvées** dans le document pseudonymisé avant
    cette étape : la vérification a déjà eu lieu. La restitution ne fait
    que replacer les jetons par les valeurs réelles, pour que le
    collaborateur relise **son** document.
    """
    if not table.inverses:
        return contenu
    for nom in LISTES:
        elements = contenu.get(nom)
        if not isinstance(elements, list):
            continue
        for element in elements:
            if not isinstance(element, dict):
                continue
            for champ in ("intitule", "organisation", "citation"):
                valeur = element.get(champ)
                if isinstance(valeur, str) and valeur:
                    element[champ] = table.restaurer(valeur)
    return contenu


def _coder_les_outils(contenu: dict[str, Any]) -> dict[str, Any]:
    """Recalcule, côté serveur, le rattachement catalogue des outils.

    Le modèle ne fournit **que** le nom de l'outil et sa citation. C'est le
    serveur qui décide, à partir du catalogue versionné, si cet outil
    correspond à une compétence suivie, s'il n'est qu'une proposition de
    catalogue, ou s'il est inconnu du produit.
    """
    elements = contenu.get("tools")
    if not isinstance(elements, list):
        return contenu
    for element in elements:
        if not isinstance(element, dict):
            continue
        intitule = str(element.get("intitule") or "").strip()
        code = catalogue.code_pour(intitule)
        proposition = catalogue.proposition_pour(intitule)
        element["competence_code"] = code
        if code is not None:
            element["statut_catalogue"] = "suivie"
        elif proposition is not None:
            element["statut_catalogue"] = "proposition"
            element["famille"] = proposition.famille
        else:
            element["statut_catalogue"] = "inconnu"
    return contenu


def extraction(
    session: Session, employee_id: str, *, pseudonymiser: bool = True
) -> dict[str, Any] | None:
    """Extraction produite par l'agent, restaurée et codée par le serveur.

    Renvoie `None` tant que l'agent n'a rien produit : mieux vaut pas de
    contenu qu'un contenu vide présenté comme une lecture.

    `pseudonymiser` vaut `True` par défaut : les valeurs réelles sont
    restaurées, pour que le collaborateur relise **son** document. Un agent
    qui doit transmettre ce contenu à un fournisseur externe demande
    `pseudonymiser=False` : les jetons `[PERSONNE_1]` restent en place, et
    aucun nom ne sort du serveur.
    """
    travail = dernier_travail(
        session,
        agent=AGENT,
        employee_id=employee_id,
        kind=KIND,
    )
    if travail is None or travail.run_id is None:
        return None
    resultat = resultat_de(session, travail)
    if resultat.contenu is None:
        return None
    contenu = dict(resultat.contenu)
    if pseudonymiser:
        table = _table_de_restauration(dict(travail.payload or {}))
        contenu = _restaurer(contenu, table)
    contenu = _coder_les_outils(contenu)
    return {
        "experiences": list(contenu.get("experiences") or []),
        "certifications": list(contenu.get("certifications") or []),
        "projects": list(contenu.get("projects") or []),
        "tools": list(contenu.get("tools") or []),
    }


def statut_lisible(resultat: ResultatAgent) -> str:
    """Statut de l'agent, en clair, pour l'interface."""
    if resultat.statut == StatutAgent.NON_DEMANDE:
        return "Aucun document n'a encore été lu par l'agent."
    if resultat.statut == StatutAgent.EN_ATTENTE:
        return "Lecture du document en attente."
    if resultat.statut == StatutAgent.EN_COURS:
        return "Lecture du document en cours."
    if resultat.statut == StatutAgent.PRET:
        return "Document lu : chaque élément est sourcé par sa citation."
    return (
        "Lecture du document indisponible. Les éléments déterministes du profil restent valables."
    )


#: Messages d'indisponibilité, par cause. Aucun n'est présenté comme un
#: résultat : le collaborateur doit savoir **pourquoi** l'agent n'a rien
#: produit.
MESSAGES_BLOCAGE = {
    "DONNEES_REELLES_BLOQUEES": (
        "Lecture du document par l'agent indisponible : le transfert de "
        "données vers le fournisseur IA (Groq, hors UE) reste bloqué tant "
        "que la rétention zéro du compte n'est pas prouvée. L'analyse "
        "déterministe du profil reste valable."
    ),
    "CONSENTEMENT_IA_RETIRE": (
        "Lecture du document par l'agent indisponible : le transfert de "
        "données vers le fournisseur IA (Groq, hors UE) n'est pas autorisé "
        "par le collaborateur. L'analyse déterministe du profil reste "
        "valable."
    ),
}


def etat(session: Session, employee_id: str, *, document_depose: bool) -> dict[str, Any]:
    """État complet de l'agent de lecture, avec la cause d'un blocage.

    Quand un document a été transmis mais que l'agent n'a rien produit,
    le serveur cherche **pourquoi** : un transfert non autorisé, ou une
    rétention zéro non prouvée. Le collaborateur voit la cause, il ne voit
    jamais un silence.
    """
    resultat = statut(session, employee_id)
    code = resultat.code_erreur
    if resultat.statut == StatutAgent.NON_DEMANDE and document_depose:
        if not settings.llm_allow_real_data:
            code = "DONNEES_REELLES_BLOQUEES"
        else:
            consentement = session.scalar(select(Consent).where(Consent.employee_id == employee_id))
            if consentement is None or not consentement.ai_transfer:
                code = "CONSENTEMENT_IA_RETIRE"
    message = MESSAGES_BLOCAGE.get(code or "") or statut_lisible(resultat)
    return {
        "statut": resultat.statut.value,
        "message": message,
        "code_erreur": code,
        "job_id": resultat.job_id,
        "termine_le": resultat.termine_le,
        "extraction": extraction(session, employee_id),
    }

"""Worker d'agents : la file de travail, sérialisée et traçable.

Le worker est le seul composant autorisé à appeler un fournisseur LLM. Il
respecte quatre règles, sans exception :

1. **Un seul appel à la fois.** Le palier gratuit de Groq plafonne à
   8 000 tokens par minute : la concurrence est fixée à 1 par un verrou
   d'exécution, et le plan est dimensionné pour 100 requêtes par jour ;
2. **Le consentement est revérifié avant chaque job.** Un collaborateur
   qui a retiré son consentement de collecte voit ses travaux annulés :
   aucun appel sortant n'est alors tenté ;
3. **Un quota atteint ne casse rien.** Le job repasse en attente — au
   lendemain pour le quota quotidien du produit, au délai demandé par le
   fournisseur pour sa fenêtre par minute — sans erreur visible et sans
   contenu statique de repli ;
4. **Une sortie non conforme au schéma est rejetée.** Elle n'est jamais
   stockée, jamais présentée comme le résultat d'un agent.

La file vit dans PostgreSQL (`FOR UPDATE SKIP LOCKED`) : pas de broker
externe, reprise immédiate après redémarrage, et compatibilité on-premise.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import applicateurs
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.production_guard import verifier as verifier_configuration
from app.core.tenant import contexte_organization, exiger_organization, portee_plateforme
from app.models import AgentArtifact, AgentJob, AgentPrompt, AgentRun, Consent
from app.models.enums import AgentJobStatus, AgentRunStatus
from app.services import agent_registry
from app.services.activitywatch import synchroniser_collecteurs_actifs
from app.services.citations import verifier_et_corriger
from app.services.llm import (
    CircuitOuvert,
    ErreurLLM,
    QuotaDepasse,
    RequeteLLM,
    SortieInvalide,
    catalogue,
    quota,
)
from app.services.llm import fournisseur as construire_fournisseur

#: Journal du worker : traces techniques, jamais de contenu ni de secret.
journal = logging.getLogger("workadapt.worker")


@dataclass(frozen=True)
class ResultatJob:
    """Issue d'un job traité par le worker."""

    #: Job traité.
    job_id: uuid.UUID
    #: État final du job.
    status: AgentJobStatus
    #: Exécution produite, s'il y en a une.
    run_id: uuid.UUID | None = None
    #: Code d'erreur, sans contenu ni donnée personnelle.
    error_code: str | None = None


def empreinte_dedup(agent: str, payload: dict[str, Any]) -> str:
    """Clé d'idempotence d'un travail.

    Deux deposits du même travail produisent la même clé : le second est
    absorbé par la contrainte d'unicité, et l'appel n'a lieu qu'une fois.
    """
    charge = json.dumps(
        {"agent": agent, "payload": payload},
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(charge.encode("utf-8")).hexdigest()


def deposer(
    session: Session,
    *,
    agent: str,
    payload: dict[str, Any],
    employee_id: str | None = None,
    disponible_a: datetime | None = None,
) -> AgentJob:
    """Dépose un travail dans la file.

    Le travail est **idempotent** : si un travail identique est déjà en
    file ou déjà terminé, le job existant est renvoyé et aucun appel n'est
    déclenché deux fois.

    L'idempotence est **propre à l'entreprise** : la recherche porte sur
    l'organisation courante, et la contrainte unique porte sur le couple
    (organisation, clé). Deux entreprises qui produisent la même charge
    utile ont donc chacune leur travail, et chacune ne déclenche qu'un
    appel.
    """
    cle = empreinte_dedup(agent, payload)
    organisation = exiger_organization()
    existant = session.scalar(
        select(AgentJob).where(
            AgentJob.dedup_key == cle,
            AgentJob.organization_id == organisation,
        )
    )
    if existant is not None:
        return existant

    job = AgentJob(
        agent_name=agent,
        employee_id=employee_id,
        dedup_key=cle,
        payload=payload,
        status=AgentJobStatus.PENDING,
        attempts=0,
        available_at=disponible_a or datetime.now(UTC),
    )
    session.add(job)
    session.flush()
    return job


def _consentement_valide(session: Session, employee_id: str | None) -> bool:
    """Vrai si le collaborateur a consenti à la collecte.

    Sans collaborateur identifié (travail d'organisation, par exemple), le
    consentement individuel n'est pas vérifiable : le job est alors
    traité, car il ne porte aucune donnée personnelle. Le worker ne le
    confie qu'à des travaux agrégés.
    """
    if not employee_id:
        return True
    consentement = session.scalar(select(Consent).where(Consent.employee_id == employee_id))
    if consentement is None:
        return False
    return bool(consentement.collect)


def _consentement_ia_valide(session: Session, employee_id: str | None) -> bool:
    """Vrai si le collaborateur a consenti au transfert vers le fournisseur IA.

    Le transfert IA est un consentement **distinct** de la collecte : un
    collaborateur peut accepter la collecte et refuser le transfert vers
    Groq (hors Union européenne). Le worker applique ce refus **avant**
    tout appel sortant : aucun octet ne part si l'accord n'est pas là.

    Comme pour la collecte, un travail sans collaborateur identifié ne
    porte aucune donnée personnelle : il n'est pas soumis à ce contrôle.
    """
    if not employee_id:
        return True
    consentement = session.scalar(select(Consent).where(Consent.employee_id == employee_id))
    if consentement is None:
        return False
    return bool(consentement.ai_transfer)


def _chemin_transfert_valide(
    session: Session,
    job: AgentJob,
    agent: agent_registry.Agent,
) -> tuple[bool, str | None]:
    """Vérifie, **avant tout appel**, le chemin de transfert d'un travail.

    Renvoie un couple `(autorisé, code_erreur)` : le code d'erreur est
    `None` quand le transfert est autorisé.

    Le chemin dépend de ce que **la charge utile déclare** :

    1. **charge synthétique** (`donnees_reelles=False`) — elle n'est
       admise que si l'organisation est **explicitement déclarée
       synthétique** (`LLM_SYNTHETIC_ORGANIZATION_SLUGS`), ou si la charge
       utile est **publique** : un agent déclaré `charge_publique` ne
       travaille que sur le référentiel global des compétences et sur des
       sources publiques, sans aucune donnée de collaborateur ni
       d'organisation. Sinon, la déclaration est une **déclaration
       abusive** : le travail est annulé, avec le code
       `CHARGE_SYNTHETIQUE_REFUSEE` ;
    2. **charge réelle** (`donnees_reelles=True`, ou absence de
       déclaration) — le consentement explicite au transfert vers le
       fournisseur IA est exigé, sinon le travail est annulé avec le code
       `CONSENTEMENT_IA_RETIRE`.

    Le **consentement du collaborateur** est exigé dans les deux cas, dès
    qu'un collaborateur est rattaché au travail : il porte sur le
    transfert lui-même, vers un tiers identifiable, et son retrait doit
    toujours être respecté — y compris sur une installation synthétique.

    C'est le **fail-closed** du garde-fou de confidentialité : une charge
    utile ne peut pas s'auto-déclarer synthétique pour contourner le
    consentement, et la re-vérification est faite **ici**, au dernier
    moment, sur le travail réellement déposé.
    """
    payload = job.payload or {}
    donnees_reelles = bool(payload.get("donnees_reelles", True))

    if not donnees_reelles and not agent.charge_publique:
        from app.core.tenant import organisation_synthetique

        if not organisation_synthetique(session):
            return False, "CHARGE_SYNTHETIQUE_REFUSEE"

    if job.employee_id and not _consentement_ia_valide(session, job.employee_id):
        return False, "CONSENTEMENT_IA_RETIRE"
    return True, None


def _reprendre_jobs_orphelins(session: Session, avant: datetime) -> int:
    """Remet en attente les jobs laissés en cours par un worker disparu.

    Un worker mort laisse ses jobs en `RUNNING`. Après le délai de garde,
    ils redeviennent disponibles : c'est la reprise après redémarrage, sans
    intervention humaine.

    La reprise traverse les organisations, comme la sélection : elle porte
    sur la file entière de la plateforme.
    """
    with portee_plateforme():
        jobs = session.scalars(
            select(AgentJob).where(
                AgentJob.status == AgentJobStatus.RUNNING,
                AgentJob.locked_at.is_not(None),
                AgentJob.locked_at < avant,
            )
        ).all()
        for job in jobs:
            job.status = AgentJobStatus.PENDING
            job.locked_by = None
            job.locked_at = None
            job.available_at = datetime.now(UTC)
    return len(jobs)


def _prompter_conservée(session: Session, agent: agent_registry.Agent) -> AgentPrompt:
    """Conserve la version de prompt utilisée, une seule fois.

    La conservation est idempotente : un prompt déjà enregistré sous le
    même nom et la même version n'est pas dupliqué.
    """
    empreinte = agent.empreinte_prompt()
    existant = session.scalar(
        select(AgentPrompt).where(
            AgentPrompt.agent_name == agent.nom,
            AgentPrompt.version == agent.version,
        )
    )
    if existant is not None:
        return existant
    conserve = AgentPrompt(
        agent_name=agent.nom,
        version=agent.version,
        file_name=agent.fichier_prompt,
        sha256=empreinte,
        content=agent.lire_prompt(),
    )
    session.add(conserve)
    session.flush()
    return conserve


def _valider(contenu: str, agent: agent_registry.Agent) -> dict[str, Any]:
    """Valide la sortie brute contre le schéma de l'agent.

    La sortie est rejetée si elle n'est pas du JSON, si elle ne respecte
    pas le schéma, ou si elle contient un élément sans citation. Un agent
    qui invente une source voit donc sa sortie refusée, pas stockée.
    """
    try:
        charge = json.loads(contenu)
    except json.JSONDecodeError as erreur:
        raise SortieInvalide("La sortie de l'agent n'est pas du JSON valide.") from erreur

    if not isinstance(charge, dict):
        raise SortieInvalide("La sortie de l'agent n'est pas un objet JSON.")

    try:
        instance = agent.schema_sortie.model_validate(charge)
    except ValidationError as erreur:
        # Le détail porte le **chemin** du champ fautif et le **type**
        # d'écart — jamais la valeur produite : celle-ci est le contenu
        # rédigé, et elle n'a rien à faire dans un journal.
        details = "; ".join(
            f"{'.'.join(str(part) for part in item.get('loc', ()))} : {item.get('type')}"
            for item in erreur.errors()[:5]
        )
        raise SortieInvalide(
            f"La sortie de l'agent ne respecte pas le schéma « {agent.nom} »"
            + (f" ({details})" if details else ".")
        ) from erreur

    return instance.model_dump(mode="json")


def _controler_citations(charge: dict[str, Any]) -> None:
    """Refuse une sortie dont un élément n'est pas sourcé.

    C'est la garantie centrale des agents de lecture : un élément sans
    citation ni numéro de ligne est **rejeté**. La citation est vérifiée
    **ici**, côté serveur, sur la sortie : elle ne peut pas être acceptée
    sur la seule foi du modèle.
    """
    for nom, elements in charge.items():
        if not isinstance(elements, list):
            continue
        for element in elements:
            if not isinstance(element, dict):
                continue
            citation = str(element.get("citation") or "").strip()
            ligne = element.get("ligne")
            if not citation or not isinstance(ligne, int) or ligne < 1:
                raise SortieInvalide(
                    f"Un élément de « {nom} » n'est pas sourcé : citation et "
                    "numéro de ligne sont obligatoires."
                )


def _normaliser_ancre(texte: str) -> str:
    """Forme de comparaison d'un extrait d'entretien : casse, accents et espaces."""
    sans_accents = unicodedata.normalize("NFKD", texte or "")
    sans_accents = "".join(c for c in sans_accents if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sans_accents).strip().lower()


def _controler_ancrages_entretien(charge: dict[str, Any], payload: dict[str, Any]) -> None:
    """Refuse une question d'entretien dont un ancrage n'est pas vérifiable.

    Une question d'entretien n'est pas extraite d'un document : elle ne cite
    donc pas de numéro de ligne. Quand elle évoque un élément du parcours,
    elle le déclare dans `ancrages` : la source doit être l'une de celles que
    le serveur a fournies, et l'extrait doit être **verbatim** dans cette
    source. Un extrait absent ou une source inconnue fait rejeter la sortie.
    """
    sources = payload.get("sources")
    index = {
        str(source.get("source")): source
        for source in (sources if isinstance(sources, list) else [])
        if isinstance(source, dict) and source.get("source")
    }
    ancrages = charge.get("ancrages")
    if "ancrages" not in charge:
        # La relance d'entretien ne dǸclare pas d'ancrage : son schǸma ne
        # contient que la question, le th��me et les ǸlǸments attendus. Elle
        # s'appuie sur la rǸponse du collaborateur, pas sur le parcours.
        # Un champ `ancrages` hors schǸma est dǸj�� refusǸ par Pydantic.
        return
    if not isinstance(ancrages, list):
        raise SortieInvalide("La question d'entretien ne porte aucune liste d'ancrages.")
    for ancre in ancrages:
        if not isinstance(ancre, dict):
            raise SortieInvalide("Un ancrage de la question d'entretien n'est pas lisible.")
        source = index.get(str(ancre.get("source") or ""))
        if source is None:
            raise SortieInvalide(
                "Un ancrage de la question d'entretien désigne une source que le "
                "serveur n'a pas proposée."
            )
        extrait = str(ancre.get("extrait") or "").strip()
        if not extrait:
            raise SortieInvalide("Un ancrage de la question d'entretien ne cite aucun extrait.")
        haystacks = [str(source.get("texte") or ""), str(source.get("citation") or "")]
        aiguille = _normaliser_ancre(extrait)
        if not any(aiguille in _normaliser_ancre(texte) for texte in haystacks):
            raise SortieInvalide(
                "Un ancrage de la question d'entretien cite un extrait absent de la source."
            )


#: Ancrage exigé de la sortie, par politique : (clé du catalogue dans la
#: charge utile, clé de l'élément dans la sortie).
#:
#: Un agent qui compose un contenu doit **désigner** ce sur quoi il
#: compose : une ancre du catalogue d'unités, une unité du parcours, un
#: item du catalogue d'épreuve, une preuve du dossier. Le serveur refuse
#: toute désignation qu'il n'a pas proposée lui-même.
POLITIQUES_ANCRAGE: dict[str, tuple[str, str]] = {
    "ANCRE": ("ancres", "ancre"),
    "UNITE": ("unites", "unite"),
    "ELEMENT": ("items", "element"),
    "ITEM": ("items", "item"),
    "PREUVE": ("preuves", "preuve"),
}


def _controler_ancrages(
    charge: dict[str, Any],
    payload: dict[str, Any],
    politique: str = "ANCRE",
) -> None:
    """Refuse une sortie dont un élément n'est pas ancré sur le catalogue.

    Un curriculum n'est pas extrait d'un document : il est **composé** à
    partir d'un catalogue d'unités déjà écrites par le serveur. L'agent
    cite donc une ancre, et le serveur vérifie que cette ancre existe.

    Le catalogue est celui de la charge utile déposée : il est donc
    impossible à l'agent de s'ancrer sur une unité qui n'a pas été
    proposée. La même règle vaut pour les items d'épreuve (agent
    « évaluateur ») et pour les preuves de certification (agent
    « certificateur ») : chacun cite ce que le serveur lui a proposé, et
    rien d'autre.
    """
    cle_catalogue, cle_element = POLITIQUES_ANCRAGE.get(politique, POLITIQUES_ANCRAGE["ANCRE"])
    catalogue = payload.get(cle_catalogue)
    connus = {
        str(element.get("id"))
        for element in (catalogue if isinstance(catalogue, list) else [])
        if isinstance(element, dict) and element.get("id")
    }
    if not connus:
        raise SortieInvalide(
            f"Le travail ne porte aucun catalogue « {cle_catalogue} » : impossible de "
            "vérifier l’ancrage de la sortie."
        )
    for nom, elements in charge.items():
        if not isinstance(elements, list):
            continue
        for element in elements:
            if not isinstance(element, dict):
                continue
            ancre = str(element.get(cle_element) or "").strip()
            if ancre not in connus:
                raise SortieInvalide(
                    f"Un élément de « {nom} » ne désigne rien de ce que le serveur a proposé."
                )


#: Clés de la charge utile qui ne sont **jamais** transmises au modèle.
#:
#: La liste vit dans le registre des agents : le worker et les agents qui
#: découpent leurs lots doivent appliquer **exactement** la même règle, sinon
#: le budget estimé au dépôt ne serait pas celui vérifié au départ.
CLES_PRIVEES = agent_registry.CLES_PRIVEES


def _controler_faits(charge: dict[str, Any], payload: dict[str, Any]) -> None:
    """Refuse une inférence qui ne s'appuie pas sur le catalogue reçu.

    L'agent « analyste » rédige une inférence **par écart**. Il doit
    reprendre l'identifiant de l'écart tel qu'il lui a été donné, y citer
    des faits qui appartiennent à cet écart, et y annoncer la cible du
    serveur. Toute autre production est refusée **entière** : une inférence
    qui s'appuie sur un fait inventé, ou qui annonce une autre cible, n'est
    pas une inférence.

    La divergence, elle, est **détectée par le serveur** : l'agent peut la
    redécliner, il ne peut pas en inventer une.
    """
    catalogue = payload.get("ecarts")
    if not isinstance(catalogue, list) or not catalogue:
        raise SortieInvalide(
            "Le travail ne porte aucun catalogue « ecarts » : impossible de "
            "vérifier l’ancrage de la sortie."
        )

    cibles = {
        str(entree.get("id")): entree
        for entree in catalogue
        if isinstance(entree, dict) and entree.get("id")
    }
    inferences = charge.get("inferences")
    if not isinstance(inferences, list):
        raise SortieInvalide("La sortie de l’agent « analyste » ne porte aucune inférence.")

    for inference in inferences:
        if not isinstance(inference, dict):
            continue
        identifiant = str(inference.get("ecart") or "").strip()
        cible = cibles.get(identifiant)
        if cible is None:
            raise SortieInvalide(
                "Une inférence ne désigne aucun écart de ce que le serveur a proposé."
            )
        if int(inference.get("cible") or 0) != int(cible.get("cible") or 0):
            raise SortieInvalide("Une inférence annonce une cible différente de celle du serveur.")
        faits = inference.get("faits")
        if not isinstance(faits, list) or not faits:
            raise SortieInvalide("Une inférence ne cite aucun fait : elle ne repose sur rien.")
        connus = {
            str(fait.get("id")) for fait in (cible.get("faits") or []) if isinstance(fait, dict)
        }
        for cite in faits:
            if not isinstance(cite, dict):
                continue
            if str(cite.get("fait") or "").strip() not in connus:
                raise SortieInvalide("Une inférence cite un fait qui n’appartient pas à son écart.")
        if inference.get("divergence") and not cible.get("divergence"):
            raise SortieInvalide(
                "Une inférence annonce une divergence que le serveur n’a pas détectée."
            )


def _controler_veille(charge: dict[str, Any], payload: dict[str, Any]) -> None:
    """Refuse une proposition qui n'est pas ancrée sur ce que le serveur a vu.

    L'agent de veille propose un outil **observé** et le justifie par des
    **sources reçues**. Le serveur est l'autorité sur les deux :

    - l'outil proposé doit être l'un des candidats observés ;
    - chaque source citée doit être l'une des sources reçues, et sa date
      doit être **celle du serveur** — une date réécrite est une source
    inventée.

    Une proposition qui viole une de ces règles fait rejeter **toute** la
    production : c'est la production entière qui est douteuse, pas une
    ligne.
    """
    candidats = payload.get("candidats")
    if not isinstance(candidats, list) or not candidats:
        raise SortieInvalide(
            "Le travail ne porte aucun catalogue « candidats » : impossible de "
            "vérifier l’ancrage de la sortie."
        )
    connus = {
        str(candidat.get("outil") or "").strip().lower()
        for candidat in candidats
        if isinstance(candidat, dict)
    }

    sources = payload.get("sources")
    if not isinstance(sources, list) or not sources:
        raise SortieInvalide(
            "Le travail ne porte aucune source : impossible de vérifier l’ancrage de la sortie."
        )
    par_url = {
        str(source.get("url") or "").strip(): source
        for source in sources
        if isinstance(source, dict) and source.get("url")
    }

    propositions = charge.get("propositions")
    if not isinstance(propositions, list) or not propositions:
        raise SortieInvalide("La sortie de l’agent « veille » ne porte aucune proposition.")

    vues: set[str] = set()
    for proposition in propositions:
        if not isinstance(proposition, dict):
            continue
        outil = str(proposition.get("outil") or "").strip().lower()
        if outil not in connus:
            raise SortieInvalide("Une proposition désigne un outil que le serveur n’a pas observé.")
        if outil in vues:
            raise SortieInvalide("Un outil est proposé deux fois dans la même production.")
        vues.add(outil)

        citees = proposition.get("sources")
        if not isinstance(citees, list) or not citees:
            raise SortieInvalide("Une proposition ne cite aucune source : elle ne repose sur rien.")
        for cite in citees:
            if not isinstance(cite, dict):
                continue
            url = str(cite.get("url") or "").strip()
            source = par_url.get(url)
            if source is None:
                raise SortieInvalide(
                    "Une proposition cite une source que le serveur n’a pas fournie."
                )
            if str(cite.get("date") or "").strip() != str(source.get("date") or "").strip():
                raise SortieInvalide(
                    "Une proposition annonce une date différente de celle de sa source."
                )


def _controler_veille_metier(charge: dict[str, Any], payload: dict[str, Any]) -> None:
    """Refuse une exigence de marché qui n'est pas ancrée sur les sources reçues.

    L'agent de veille métier énonce ce que le marché attend d'une
    compétence. Le serveur est l'autorité sur les trois :

    - la compétence visée doit être l'une des compétences **reçues** ;
    - chaque source citée doit être l'une des sources **recevues**, et sa
      date doit être **celle du serveur** — une date réécrite est une
      source inventée ;
    - chaque exigence doit porter **au moins une** source : une exigence
      sans source n'est pas une exigence, c'est une opinion.

    Une exigence qui viole une de ces règles fait rejeter **toute** la
    production : c'est la production entière qui est douteuse, pas une
    ligne.
    """
    competences = payload.get("competences")
    if not isinstance(competences, list) or not competences:
        raise SortieInvalide(
            "Le travail ne porte aucun catalogue « competences » : impossible de "
            "vérifier l’ancrage de la sortie."
        )
    connus = {
        str(competence.get("code") or "").strip()
        for competence in competences
        if isinstance(competence, dict)
    }

    sources = payload.get("sources")
    if not isinstance(sources, list) or not sources:
        raise SortieInvalide(
            "Le travail ne porte aucune source : impossible de vérifier l’ancrage de la sortie."
        )
    par_url = {
        str(source.get("url") or "").strip(): source
        for source in sources
        if isinstance(source, dict) and source.get("url")
    }

    exigences = charge.get("exigences")
    if not isinstance(exigences, list) or not exigences:
        raise SortieInvalide("La sortie de l’agent « veille métier » ne porte aucune exigence.")

    for exigence in exigences:
        if not isinstance(exigence, dict):
            continue
        code = str(exigence.get("competence") or "").strip()
        if code not in connus:
            raise SortieInvalide(
                "Une exigence désigne une compétence que le serveur n’a pas proposée."
            )
        citees = exigence.get("sources")
        if not isinstance(citees, list) or not citees:
            raise SortieInvalide(
                "Une exigence ne cite aucune source : elle ne repose sur rien."
            )
        for cite in citees:
            if not isinstance(cite, dict):
                continue
            url = str(cite.get("url") or "").strip()
            source = par_url.get(url)
            if source is None:
                raise SortieInvalide(
                    "Une exigence cite une source que le serveur n’a pas fournie."
                )
            if str(cite.get("date") or "").strip() != str(source.get("date") or "").strip():
                raise SortieInvalide(
                    "Une exigence annonce une date différente de celle de sa source."
                )


def _controler_exigences_marche(charge: dict[str, Any], payload: dict[str, Any]) -> None:
    """Refuse une inférence qui cite une exigence de marché inconnue.

    L'agent « analyste » peut comparer un écart aux exigences du marché.
    Le serveur est l'autorité sur ce qu'est une exigence : chaque exigence
    citée doit appartenir à la liste reçue pour cet écart.

    Une exigence inventée — ou une exigence d'un autre écart — fait
    rejeter l'inférence entière.
    """
    catalogue = payload.get("ecarts")
    if not isinstance(catalogue, list) or not catalogue:
        raise SortieInvalide(
            "Le travail ne porte aucun catalogue « ecarts » : impossible de "
            "vérifier l’ancrage de la sortie."
        )
    par_ecart = {
        str(entree.get("id")): {
            str(exigence.get("id")): exigence
            for exigence in (entree.get("exigences_marche") or [])
            if isinstance(exigence, dict)
        }
        for entree in catalogue
        if isinstance(entree, dict)
    }
    inferences = charge.get("inferences")
    if not isinstance(inferences, list):
        return
    for inference in inferences:
        if not isinstance(inference, dict):
            continue
        identifiant = str(inference.get("ecart") or "").strip()
        connues = par_ecart.get(identifiant)
        if connues is None:
            continue
        citees = inference.get("exigences_marche")
        citees_ids: set[str] = set()
        if isinstance(citees, list):
            from app.services.inference import resoudre_exigence_marche

            for cite in citees:
                if not isinstance(cite, dict):
                    continue
                exigence = resoudre_exigence_marche(
                    str(cite.get("exigence") or "").strip(), connues
                )
                if exigence is None:
                    raise SortieInvalide(
                        "Une inférence cite une exigence de marché que le serveur "
                        "n’a pas proposée pour cet écart."
                    )
                citees_ids.add(exigence)
        outils_connus = {
            str(exigence.get("exigence") or "").strip()
            for exigence in connues.values()
            if str(exigence.get("nature") or "") == "OUTIL"
        }
        outils = inference.get("nouveaux_outils")
        if isinstance(outils, list):
            for outil in outils:
                if str(outil or "").strip() not in outils_connus:
                    raise SortieInvalide(
                        "Une inférence annonce un outil que le marché n’a pas signalé."
                    )
        if inference.get("obsolescence") and not citees_ids:
            raise SortieInvalide(
                "Une inférence annonce une obsolescence sans citer l’exigence "
                "qui l’établit."
            )


def _preparer_recherche_web(session: Session, job: AgentJob) -> None:
    """Exécute la **première passe** de la veille : la recherche web.

    La veille est un flux en **deux temps** : la recherche est faite
    d'abord, **sans modèle**, et le modèle ne reçoit qu'un lot de
    résultats déjà collectés. Cette passe a donc lieu ici, dans le
    worker — le service HTTP ne contacte jamais un fournisseur.

    Les résultats trouvés sont **conservés dans le travail** : ce sont eux
    que le serveur vérifiera, après coup, contre les sources citées par la
    production. Une recherche impossible n'interrompt pas la veille : elle
    est notée, et la passe continue sur les sources locales.
    """
    payload = job.payload or {}
    if job.agent_name not in ("watch", "veille_metier"):
        return
    requetes = [str(r).strip() for r in (payload.get("requetes_web") or []) if str(r).strip()]
    if not requetes:
        return

    from app.services import websearch

    try:
        trouves = websearch.chercher(session, requetes)
    except websearch.RechercheBloquee as erreur:
        payload["recherche_web"] = {"bloque": erreur.code, "message": str(erreur)}
        job.payload = payload
        session.flush()
        journal.info("veille : recherche web bloquee (%s)", erreur.code)
        return
    sources = list(payload.get("sources") or [])
    for resultat in trouves:
        source = resultat.en_source()
        if source["url"] not in {str(s.get("url")) for s in sources}:
            sources.append(source)
    payload["sources"] = sources
    payload["recherche_web"] = {
        "resultats": len(trouves),
        "fournisseurs": sorted({resultat.fournisseur for resultat in trouves}),
    }
    job.payload = payload
    session.flush()


def _applicateur_de(nom_agent: str) -> applicateurs.Applicateur | None:
    """Applicateur d'un agent, s'il en a un.

    Les applicateurs sont enregistrés par les modules d'agents eux-mêmes :
    le registre est donc la source de vérité, et le worker ne connaît que
    le contrat. Le chargement est **local** : les modules d'agents
    dépendent du worker pour le dépôt des travaux.
    """
    applicateurs.charger()
    return applicateurs.obtenir(nom_agent)


def _signaler_incident(session: Session, job: AgentJob, code: str) -> None:
    """Prévient le domaine que l'agent n'a rien produit.

    Un agent sans production laisse le domaine dans le vide : une épreuve
    resterait « en préparation » sans fin. Le gestionnaire d'incident du
    domaine répond donc, **explicitement** : l'épreuve est servie selon les
    règles du serveur, et le collaborateur en est informé.

    L'incident ne fait jamais échouer le worker : c'est un **avis**, pas une
    erreur de traitement.
    """
    incident = applicateurs.obtenir_incident(job.agent_name)
    if incident is None:
        return
    try:
        incident(session, job, code)
        session.flush()
    except Exception:  # pragma: no cover - l'avis ne doit jamais casser le job
        journal.exception("incident non signalé pour le job %s", job.id)
        session.rollback()


def _construire_requete(
    agent: agent_registry.Agent,
    payload: dict[str, Any],
) -> RequeteLLM:
    """Construit la requête sortante, depuis la configuration des modèles.

    Le marqueur `donnees_reelles` est **retiré** de la charge utile
    transmise : c'est une information de **gouvernance**, pas de contenu.
    Le modèle ne doit pas la voir, et elle ne doit pas non plus entrer
    dans l'empreinte d'entrée — celle-ci ne décrit que ce qui a été
    réellement envoyé.

    Il en va de même des clés **privées** — celles qui commencent par « _ »
    — qui portent, côté serveur, la table de pseudonymisation. Cette table
    ne part **jamais** vers le fournisseur : elle sert à relire l'artefact
    une fois la citation vérifiée.

    Son absence vaut `True` : une charge utile est présumée contenir des
    données personnelles tant qu'elle ne déclare pas le contraire. C'est
    un garde-fou « fail-closed » : un agent oublié de se déclarer
    synthétique voit son envoi bloqué.
    """
    modele = catalogue().obtenir(agent.cle_modele)
    systeme = agent.lire_prompt()
    donnees_reelles = bool(payload.get("donnees_reelles", True))
    charge = agent_registry.charge_transmissible(payload)
    utilisateur = json.dumps(charge, ensure_ascii=False, sort_keys=True)
    #: Un agent **rejouable** doit produire la même sortie pour la même
    #: entrée : l'appel est effectué avec une graine dérivée de l'empreinte
    #: de ce qui part réellement, et une température nulle. La graine est
    #: calculée sur le contenu **transmis** : deux charges utiles identiques
    #: donnent la même graine, et deux charges différentes donnent deux
    #: graines différentes.
    graine: int | None = None
    temperature = 0.1
    if agent.rejouable:
        empreinte = hashlib.sha256(utilisateur.encode("utf-8")).hexdigest()
        graine = int(empreinte[:8], 16) % (2**31 - 1)
        temperature = 0.0
    return RequeteLLM(
        modele=modele.identifiant,
        messages=[
            {"role": "system", "content": systeme},
            {"role": "user", "content": utilisateur},
        ],
        schema=agent.schema_strict(),
        nom_schema=f"{agent.nom}_v{agent.version}",
        temperature=temperature,
        max_tokens=agent.max_tokens,
        agent=agent.nom,
        seed=graine,
        donnees_reelles=donnees_reelles,
    )


def traiter_job(
    session: Session,
    job: AgentJob,
    *,
    fournisseur_llm: Any = None,
) -> ResultatJob:
    """Traite un job : appel, validation, traçabilité.

    Le job est marqué `RUNNING` avant l'appel : une interruption laisse un
    job repris par la règle de reprise, pas un travail perdu.
    """
    agent = agent_registry.obtenir(job.agent_name)

    # 1. Le consentement de collecte est revérifié **avant** tout appel
    #    sortant.
    if not _consentement_valide(session, job.employee_id):
        job.status = AgentJobStatus.CANCELLED
        job.error_code = "CONSENTEMENT_RETIRE"
        session.flush()
        _signaler_incident(session, job, job.error_code)
        journal.info("job %s annule : consentement de collecte retire", job.id)
        return ResultatJob(job_id=job.id, status=job.status, error_code=job.error_code)

    # 2. Le chemin de transfert est revérifié **de son côté** : c'est un
    #    accord distinct, sur un transfert distinct, vers un tiers distinct
    #    (Groq, hors UE). Un collaborateur qui collecte mais refuse le
    #    transfert ne voit aucun appel partir ; et une charge utile qui se
    #    déclare synthétique sur une organisation qui ne l'est pas est
    #    refusée : la déclaration est vérifiée ici, sur le travail
    #    réellement déposé.
    autorise_transfert, code_transfert = _chemin_transfert_valide(session, job, agent)
    if not autorise_transfert:
        job.status = AgentJobStatus.CANCELLED
        job.error_code = code_transfert or "TRANSFERT_IA_REFUSE"
        session.flush()
        _signaler_incident(session, job, job.error_code)
        journal.info("job %s annule : %s", job.id, job.error_code)
        return ResultatJob(job_id=job.id, status=job.status, error_code=job.error_code)

    # 3. Le quota du jour est vérifié **avant** l'appel : un quota atteint
    #    ne doit pas coûter une requête au fournisseur. Deux plafonds
    #    s'appliquent : celui de l'organisation, qui protège le compte du
    #    fournisseur, et celui du collaborateur, qui empêche qu'une seule
    #    personne consomme tout le budget de l'entreprise.
    autorise, raison = quota.peut_appeler_collaborateur(session, job.employee_id)
    if not autorise:
        job.status = AgentJobStatus.PENDING
        job.available_at = quota.prochaine_reprise()
        job.error_code = raison
        session.flush()
        # `raison` est renseignée dès que l'appel est refusé ; le repli
        # évite un incident sans code, qui serait impossible à diagnostiquer.
        _signaler_incident(session, job, raison or "quota_indisponible")
        journal.info("job %s mis en attente : %s", job.id, raison)
        return ResultatJob(job_id=job.id, status=job.status, error_code=raison)

    job.status = AgentJobStatus.RUNNING
    job.locked_by = "worker-1"
    job.locked_at = datetime.now(UTC)
    job.attempts += 1
    session.flush()

    _prompter_conservée(session, agent)
    _preparer_recherche_web(session, job)

    # Un travail de veille **sans source** n'a rien à faire demander au
    # modèle : aucune production conforme ne peut sortir d'un lot vide,
    # et l'appel serait un jeton dépensé pour rien. Le travail est clos,
    # avec un motif explicite.
    if agent.politique_citations == "MARCHE" and not (job.payload or {}).get("sources"):
        job.status = AgentJobStatus.FAILED
        job.error_code = "SOURCES_AUCUNE"
        job.locked_by = None
        job.locked_at = None
        session.flush()
        _signaler_incident(session, job, job.error_code)
        journal.info(
            "job %s clos : aucune source consultée, aucun appel au modèle",
            job.id,
        )
        return ResultatJob(job_id=job.id, status=job.status, error_code=job.error_code)

    requete = _construire_requete(agent, job.payload)

    run = AgentRun(
        job_id=job.id,
        agent_name=agent.nom,
        model=requete.modele,
        prompt_version=agent.version,
        prompt_sha256=agent.empreinte_prompt(),
        input_sha256=requete.empreinte_entree(),
        tokens_in=0,
        tokens_out=0,
        cost_usd=0.0,
        latency_ms=0,
        status=AgentRunStatus.RUNNING,
        started_at=datetime.now(UTC),
    )
    session.add(run)
    session.flush()

    fournisseur = fournisseur_llm or construire_fournisseur()

    try:
        reponse = fournisseur.completer(requete)
    except QuotaDepasse as erreur:
        # Le fournisseur a refusé l'appel : sa fenêtre de quota (par
        # minute) est saturée. Le travail repart au délai qu'il a demandé
        # — `retry-after` — et **pas** au lendemain : ce serait perdre une
        # journée de production pour quelques secondes d'attente.
        reprise = quota.reprise_apres_refus_fournisseur(erreur.delai_s)
        run.status = AgentRunStatus.FAILED
        run.error_code = erreur.code
        run.finished_at = datetime.now(UTC)
        job.status = AgentJobStatus.PENDING
        job.available_at = reprise
        job.error_code = erreur.code
        job.locked_by = None
        job.locked_at = None
        session.flush()
        _signaler_incident(session, job, erreur.code)
        journal.warning(
            "job %s mis en attente : quota fournisseur atteint, reprise dans %.0fs",
            job.id,
            (reprise - datetime.now(UTC)).total_seconds(),
        )
        return ResultatJob(job_id=job.id, status=job.status, error_code=erreur.code)
    except CircuitOuvert as erreur:
        run.status = AgentRunStatus.FAILED
        run.error_code = erreur.code
        run.finished_at = datetime.now(UTC)
        job.status = AgentJobStatus.PENDING
        job.available_at = datetime.now(UTC) + timedelta(seconds=settings.llm_breaker_open_s)
        job.error_code = erreur.code
        job.locked_by = None
        job.locked_at = None
        session.flush()
        _signaler_incident(session, job, erreur.code)
        return ResultatJob(job_id=job.id, status=job.status, error_code=erreur.code)
    except ErreurLLM as erreur:
        run.status = AgentRunStatus.FAILED
        run.error_code = erreur.code
        run.finished_at = datetime.now(UTC)
        job.status = AgentJobStatus.FAILED
        job.error_code = erreur.code
        job.locked_by = None
        job.locked_at = None
        session.flush()
        _signaler_incident(session, job, erreur.code)
        journal.warning(
            "job %s en echec : %s (%s)",
            job.id,
            erreur.code,
            erreur,
        )
        return ResultatJob(job_id=job.id, status=job.status, error_code=erreur.code)

    run.model = reponse.modele
    run.tokens_in = reponse.tokens_entree
    run.tokens_out = reponse.tokens_sortie
    run.cost_usd = reponse.cout_usd
    run.latency_ms = reponse.latence_ms

    try:
        charge = _valider(reponse.contenu, agent)
        # Le contrôle de sourcing dépend de la **nature** de la production :
        # un agent de lecture cite des **lignes de document**, un agent de
        # composition cite les **ancres**, les **items** ou les **preuves**
        # que le serveur lui a proposés. Dans les deux cas, le serveur est
        # l'autorité.
        if agent.politique_citations == "DOCUMENT":
            # Les citations sont **retrouvées dans le document source**, et le
            # numéro de ligne est **recalculé par le serveur**. Le numéro
            # annoncé par le modèle n'est jamais recopié : un agent qui cite
            # une source absente voit sa sortie entière rejetée.
            charge = verifier_et_corriger(charge, job.payload)
            _controler_citations(charge)
        elif agent.politique_citations == "FAIT":
            # L'inférence d'écart doit s'appuyer sur les **faits** que le
            # serveur a proposés, annoncer la cible du serveur, et ne
            # citer que les exigences de marché reçues pour cet écart.
            _controler_faits(charge, job.payload)
            _controler_exigences_marche(charge, job.payload)
        elif agent.politique_citations == "SOURCE":
            # Une proposition de veille doit désigner un **candidat** observé
            # par le serveur et citer des **sources** reçues : ni outil
            # inventé, ni source inventée, ni date réécrite.
            _controler_veille(charge, job.payload)
        elif agent.politique_citations == "MARCHE":
            # Une exigence de marché doit désigner une compétence **reçue**
            # et citer des **sources** reçues : ni compétence inventée, ni
            # source inventée, ni exigence sans source.
            _controler_veille_metier(charge, job.payload)
        elif agent.politique_citations == "CONVERSATION":
            # Une conversation ne s'ancre pas sur un catalogue : elle porte
            # la question du collaborateur et la réponse du tuteur. Son
            # ancrage est contrôlé ailleurs : l'unité visée doit exister
            # dans le parcours, et c'est le service qui l'écrit.
            pass
        elif agent.politique_citations == "ENTRETIEN":
            # Une question d'entretien ne cite pas de ligne de document :
            # ses ancrages éventuels sont des extraits verbatim des sources
            # fournies par le serveur, vérifiés ici.
            _controler_ancrages_entretien(charge, job.payload)
        else:
            _controler_ancrages(charge, job.payload, agent.politique_citations)
    except SortieInvalide as erreur:
        run.status = AgentRunStatus.REJECTED
        run.error_code = erreur.code
        run.output_sha256 = reponse.empreinte_sortie()
        run.finished_at = datetime.now(UTC)
        job.status = AgentJobStatus.FAILED
        job.error_code = erreur.code
        job.locked_by = None
        job.locked_at = None
        session.flush()
        _signaler_incident(session, job, erreur.code)
        # Le motif est journalisé : un travail rejeté doit pouvoir être
        # diagnostiqué sans relire la production du modèle. Le message ne
        # contient ni contenu envoyé, ni secret : il décrit la **situation**.
        journal.warning(
            "job %s rejete : sortie non conforme (%s) : %s",
            job.id,
            erreur.code,
            erreur,
        )
        return ResultatJob(job_id=job.id, status=job.status, error_code=erreur.code)

    run.status = AgentRunStatus.SUCCEEDED
    run.output_sha256 = reponse.empreinte_sortie()
    run.finished_at = datetime.now(UTC)

    artefact = AgentArtifact(
        run_id=run.id,
        agent_name=agent.nom,
        employee_id=job.employee_id,
        kind=job.payload.get("kind", "sortie"),
        content=charge,
        sha256=reponse.empreinte_sortie(),
    )
    session.add(artefact)
    session.flush()

    # L'applicateur fait le lien entre l'artefact et le **domaine**. Il
    # s'exécute dans la **même** transaction que le traitement : si le
    # domaine refuse le contenu, le travail est en échec et le parcours
    # déterministe reste en place. Rien n'est jamais appliqué à moitié.
    applicateur = _applicateur_de(agent.nom)
    if applicateur is not None:
        try:
            applicateur(session, job, charge, run.id)
        except applicateurs.ApplicationRefusee as erreur:
            run.status = AgentRunStatus.FAILED
            run.error_code = erreur.code
            run.finished_at = datetime.now(UTC)
            job.status = AgentJobStatus.FAILED
            job.error_code = erreur.code
            job.locked_by = None
            job.locked_at = None
            session.flush()
            _signaler_incident(session, job, erreur.code)
            journal.warning("job %s refuse par le domaine : %s", job.id, erreur.code)
            return ResultatJob(job_id=job.id, status=job.status, error_code=erreur.code)

    job.status = AgentJobStatus.SUCCEEDED
    job.run_id = run.id
    job.error_code = None
    job.locked_by = None
    job.locked_at = None
    session.flush()

    journal.info(
        "job %s termine : modele=%s tokens=%d latence=%dms",
        job.id,
        reponse.modele,
        reponse.tokens_entree + reponse.tokens_sortie,
        reponse.latence_ms,
    )
    return ResultatJob(job_id=job.id, status=job.status, run_id=run.id)


def _prochain_job(session: Session) -> AgentJob | None:
    """Prend le prochain job disponible, en verrou exclusive.

    `FOR UPDATE SKIP LOCKED` permet à plusieurs workers de tourner sans
    jamais traiter le même job : le second passe simplement au suivant.

    La **sélection** traverse les organisations : le worker est une
    opération de plateforme, pas un lecteur d'une entreprise. C'est le
    traitement du job qui revient dans le périmètre de son organisation.
    """
    with portee_plateforme():
        job = session.scalar(
            select(AgentJob)
            .where(
                AgentJob.status == AgentJobStatus.PENDING,
                AgentJob.available_at <= datetime.now(UTC),
            )
            .order_by(AgentJob.available_at, AgentJob.created_at)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
    return job


def traiter_un_job(session: Session, *, fournisseur_llm: Any = None) -> ResultatJob | None:
    """Traite **un** job disponible. Renvoie `None` si la file est vide.

    C'est le point d'entrée du worker : la sérialisation vient du fait
    qu'un seul job est pris à la fois, et que le verrou d'exécution
    (`VERROU_EXECUTION`) sérialise les appels.

    Le traitement se déroule dans l'**organisation du job** : les traces,
    les artefacts et le quota sont donc imputés à la bonne entreprise.
    """
    job = _prochain_job(session)
    if job is None:
        return None
    with contexte_organization(job.organization_id):
        resultat = traiter_job(session, job, fournisseur_llm=fournisseur_llm)
        session.commit()
    return resultat


#: Verrou d'exécution : **un seul appel LLM à la fois**, quelle que soit
#: la ligne qui lance le worker. C'est la garantie du plafond de tokens
#: par minute.
VERROU_EXECUTION = threading.Lock()


def executer(
    session: Session,
    *,
    fournisseur_llm: Any = None,
    max_jobs: int = 10,
) -> list[ResultatJob]:
    """Traite jusqu'à `max_jobs` travaux, un par un.

    Les appels sont sérialisés par le verrou : le worker ne lance jamais
    deux requêtes LLM en parallèle.
    """
    resultats: list[ResultatJob] = []
    for _ in range(max_jobs):
        with VERROU_EXECUTION:
            resultat = traiter_un_job(session, fournisseur_llm=fournisseur_llm)
        if resultat is None:
            break
        resultats.append(resultat)
    return resultats


def reprendre(session: Session) -> int:
    """Reprise après redémarrage : les jobs orphelins redeviennent disponibles.

    Un job `RUNNING` dont le verrou est vieux de plus de 5 minutes est
    considéré comme abandonné : le worker qui le tenait est mort.
    """
    avant = datetime.now(UTC) - timedelta(minutes=5)
    nombre = _reprendre_jobs_orphelins(session, avant)
    session.commit()
    if nombre:
        journal.info("%d job(s) repris apres redemarrage", nombre)
    return nombre


#: Horodatage du **dernier** déclenchement de l'analyse quotidienne.
#:
#: Il ne sert qu'à limiter la fréquence des lectures : le dépôt, lui, est
#: idempotent, et le cache par contenu évite tout appel inutile.
DERNIER_ANALYSE: datetime | None = None

#: Intervalle minimal entre deux déclenchements de l'analyse quotidienne.
INTERVALLE_ANALYSE_S = 3_600

#: Horodatage de la **dernière purge** des compteurs de limitation de débit.
#:
#: Elle est faite une fois par jour : au-delà, les compteurs ne servent plus
#: à rien, et les garder ne ferait que grossir la table.
DERNIERE_PURGE_COMPTEURS: datetime | None = None

#: Horodatage de la **dernière purge de conservation**.
#:
#: Elle est faite une fois par jour, au premier tour de boucle : les durées
#: annoncées dans `POLITIQUE_DE_CONSERVATION.md` sont ainsi appliquées
#: sans attendre une intervention, et sans écrire en base à chaque tour.
DERNIERE_PURGE_CONSERVATION: datetime | None = None


def declencher_analyse_quotidienne(session: Session, *, jour: date | None = None) -> int:
    """Dépose l'analyse quotidienne, pour chaque organisation de la plateforme.

    Le déclenchement est **idempotent** : le dépôt est absorbé par la clé
    d'idempotence de la file, et le cache par contenu évite de renvoyer au
    modèle un écart déjà pourvu. La fonction peut donc être appelée à
    chaque tour de boucle : elle ne coûte un appel que lorsqu'il y a
    réellement quelque chose de nouveau à produire.

    Elle renvoie le nombre de lots déposés.
    """
    global DERNIER_ANALYSE

    maintenant = datetime.now(UTC)
    if (
        DERNIER_ANALYSE is not None
        and (maintenant - DERNIER_ANALYSE).total_seconds() < INTERVALLE_ANALYSE_S
    ):
        return 0
    DERNIER_ANALYSE = maintenant

    from app.agents import analyst
    from app.core.tenant import (
        contexte_organization,
        organisation_synthetique,
        portee_plateforme,
    )
    from app.models import Organization

    jour = jour or maintenant.date()
    with portee_plateforme():
        organisations = list(session.scalars(select(Organization.id)).all())

    total = 0
    for organisation_id in organisations:
        with contexte_organization(organisation_id):
            resultat = analyst.deposer_analyse_quotidienne(
                session,
                jour=jour,
                donnees_reelles=not organisation_synthetique(session),
            )
            total += resultat.lots
    session.commit()
    if total:
        journal.info("%d lot(s) d'analyse quotidienne deposes", total)
    return total


#: Horodatage de la **dernière** veille métier déposée.
DERNIERE_VEILLE_METIER: datetime | None = None

#: Intervalle minimal entre deux dépôts de veille métier, en secondes.
#:
#: La veille métier consulte des registres publics : chaque dépôt consomme
#: des requêtes du budget de recherche. Le dépôt est donc **borné**, même
#: si la boucle tourne toutes les secondes.
INTERVALLE_VEILLE_METIER_S = 86_400


def declencher_veille_metier(session: Session, *, jour: datetime | None = None) -> int:
    """Dépose la veille métier, pour chaque organisation de la plateforme.

    La veille métier est **distincte** de l'analyse quotidienne des écarts :
    elle porte sur le **marché**, pas sur les personnes. Elle consulte les
    registres publics, puis énonce les exigences professionnelles
    courantes, compétence par compétence.

    Elle est **bornée** : un dépôt par jour et par organisation. Le dépôt
    lui-même est idempotent — la clé d'idempotence de la file absorbe un
    second dépôt du même jour.

    Elle renvoie le nombre de lots déposés.
    """
    global DERNIERE_VEILLE_METIER

    maintenant = datetime.now(UTC)
    if (
        DERNIERE_VEILLE_METIER is not None
        and (maintenant - DERNIERE_VEILLE_METIER).total_seconds() < INTERVALLE_VEILLE_METIER_S
    ):
        return 0
    DERNIERE_VEILLE_METIER = maintenant

    from app.agents import veille_metier
    from app.core.tenant import contexte_organization, portee_plateforme
    from app.models import Organization

    moment = jour or maintenant
    with portee_plateforme():
        organisations = list(session.scalars(select(Organization.id)).all())

    total = 0
    for organisation_id in organisations:
        with contexte_organization(organisation_id):
            resultat = veille_metier.deposer_veille(session, jour=moment)
            total += resultat.lots
    session.commit()
    if total:
        journal.info("%d lot(s) de veille metier deposes", total)
    return total


def _rafraichir_catalogue(session: Session) -> None:
    """Relit le catalogue en base, sans jamais faire échouer la boucle.

    Le catalogue est versionné : une approbation décidée dans l'interface
    doit être visible du worker au tour suivant.
    """
    from app.services import catalogue

    try:
        catalogue.rafraichir(session, force=True)
    except Exception:  # pragma: no cover - jamais une boucle cassée
        journal.exception("catalogue illisible")


def _purger_compteurs_de_debit(session: Session) -> None:
    """Retire les compteurs de débit hors de leur durée de conservation.

    Un compteur de plus de sept jours ne peut plus bloquer qui que ce soit :
    sa fenêtre est depuis longtemps refermée. Le garder ne servirait qu'à
    gonfler la table.

    La purge est faite **une fois par jour**, au premier tour de boucle :
    la limiter évite d'écrire en base à chaque tour.
    """
    global DERNIERE_PURGE_COMPTEURS

    maintenant = datetime.now(UTC)
    if (
        DERNIERE_PURGE_COMPTEURS is not None
        and (maintenant - DERNIERE_PURGE_COMPTEURS).total_seconds() < 86_400
    ):
        return
    DERNIERE_PURGE_COMPTEURS = maintenant

    from app.services import rate_limit

    try:
        supprimes = rate_limit.purger(session)
        session.commit()
        if supprimes:
            journal.info("%d compteur(s) de debit purge(s)", supprimes)
    except Exception:  # pragma: no cover - jamais une boucle cassée
        journal.exception("purge des compteurs de debit impossible")
        session.rollback()


def _purger_conservation(session: Session) -> None:
    """Applique les durées de conservation, une fois par jour.

    Une politique de conservation qui n'est pas appliquée est une
    déclaration sans valeur : c'est donc le worker qui la met en œuvre,
    sur le même rythme que la purge des compteurs de débit.

    Ce qui porte une preuve n'est **jamais** effacé : la purge ne touche
    que les données brutes et les traces sans portée probante. Chaque
    entreprise concernée reçoit une entrée de journal d'audit détaillant
    ce qui a été retiré.
    """
    global DERNIERE_PURGE_CONSERVATION

    maintenant = datetime.now(UTC)
    if (
        DERNIERE_PURGE_CONSERVATION is not None
        and (maintenant - DERNIERE_PURGE_CONSERVATION).total_seconds() < 86_400
    ):
        return
    DERNIERE_PURGE_CONSERVATION = maintenant

    from app.services.retention import purger

    try:
        rapport = purger(session)
        session.commit()
        if rapport.total:
            journal.info("purge de conservation : %s", rapport.resume())
    except Exception:  # pragma: no cover - jamais une boucle cassée
        journal.exception("purge de conservation impossible")
        session.rollback()


def boucle(session: Session, *, intervalle_s: float = 30.0, max_jobs: int = 10) -> None:
    """Boucle continue du worker.

    Elle est prévue pour un processus dédié (`python -m app.worker`). Le
    service HTTP ne traite aucun job : la séparation évite qu'un pic de
    traffic HTTP retarde une génération.

    L'analyse quotidienne des écarts y est **déclenchée** : une fois par
    jour, l'analyse est déposée pour chaque organisation, puis c'est la
    file qui la traite — jamais le service HTTP.
    """
    import time

    journal.info("worker demarre")
    while True:
        try:
            reprise = reprendre(session)
            if reprise:
                journal.info("%d job(s) repris", reprise)
            _rafraichir_catalogue(session)
            _purger_compteurs_de_debit(session)
            _purger_conservation(session)
            declencher_analyse_quotidienne(session)
            declencher_veille_metier(session)
            try:
                synchroniser_collecteurs_actifs(session)
            except Exception:  # pragma: no cover - un collecteur ne bloque pas la file
                journal.exception("synchronisation des collecteurs impossible")
                session.rollback()
            resultats = executer(session, max_jobs=max_jobs)
            if not resultats:
                time.sleep(intervalle_s)
        except Exception:  # pragma: no cover - le worker ne doit pas mourir
            journal.exception("erreur dans la boucle du worker")
            session.rollback()
            time.sleep(intervalle_s)


def main() -> int:  # pragma: no cover - point d'entrée du processus
    """Point d'entrée du worker dédié."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    session = SessionLocal()
    try:
        # Le worker est un **processus** à part entière : il applique la
        # même garde de démarrage que l'API. Un worker mal configuré qui
        # appelle Groq avec une clé absente, ou qui laisse passer une
        # session en jetons lisibles, serait une faille invisible depuis
        # l'API.
        verifier_configuration()
        boucle(session)
    except KeyboardInterrupt:
        journal.info("worker arrete")
    finally:
        session.close()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

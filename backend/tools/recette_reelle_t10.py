"""Recette finale T10 : agents réels, mesures réelles, réversibilité prouvée.

Cette recette ne réécrit pas les preuves des lots T4 à T8 : elle les
**exécute**, puis elle mesure ce qu'ils ont produit et elle comble les
cinq preuves que le plan Phase 3 rend obligatoires.

Ce que la recette fait, dans l'ordre :

1. **les preuves existantes** (`preuve_groq_t4` à `preuve_groq_t8`) sont
   lancées dans des processus séparés, avec leur journal applicatif
   capturé dans un fichier ;
2. **les mesures réelles** de la journée sont relevées dans les exécutions :
   requêtes, tokens, coût, latence p50/p95, taux de rejet de sortie, taux
   de reprise humaine, quota ;
3. **la réversibilité** est prouvée : le retrait du consentement de
   transfert IA annule le travail en file *avant* tout appel réseau ;
4. **le mode dégradé** est prouvé : sans clé, l'appel échoue proprement et
   le repli déterministe du serveur continue de fonctionner ;
5. **l'hygiène des journaux** est contrôlée : le journal capturé ne
   contient aucun identifiant de collaborateur ;
6. **le contenu produit n'est pas une relecture** du référentiel statique :
   l'empreinte du contenu conservé est absente de `knowledge.json` et de
   `outils.json`, et un contrôle négatif (le référentiel lui-même) est
   détecté comme une relecture.

Un rapport JSON est écrit à la racine du dépôt :
`RECETTE_REELLE_T10_RAPPORT.json`.

Usage :

    python -m tools.recette_reelle_t10

L'outil consomme de la **vraie** API Groq. Les appels sont espacés : le
palier gratuit de Groq passe à 10 requêtes par minute le 14 décembre 2026,
et la recette doit tenir dans les deux paliers.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

#: Racine du dépôt (le parent de `backend`).
RACINE = Path(__file__).resolve().parents[2]

#: Racine du backend, pour lancer les preuves dans le bon contexte.
BACKEND = Path(__file__).resolve().parents[1]

#: Rapport écrit à la racine du dépôt.
RAPPORT = RACINE / "RECETTE_REELLE_T10_RAPPORT.json"

#: Dossier des journaux capturés.
JOURNAUX = BACKEND / "logs" / "recette_t10"

#: Organisation synthétique **dédiée** à la recette finale.
#:
#: Elle est isolée du jeu de démonstration : rien de ce que la recette
#: écrit ne touche les données de l'entreprise de démonstration, et le
#: quota de l'organisation de la recette est distinct.
ORGANISATION = "recette-t10"

#: Collaborateur synthétique de la recette.
EMPLOYEE = "emp-t10-recette"
EMAIL = "recette.t10@exemple.invalid"
NOM = "ALPHA BETA"
SERVICE = "GAMMA"

#: Intervalle minimum entre deux preuves, en secondes.
#:
#: Le palier gratuit de Groq plafonne à 8 000 tokens **par minute**, et un
#: appel réel consomme 2 000 à 5 200 tokens : deux preuves consécutives
#: peuvent donc dépasser la fenêtre. On attend une minute entière entre
#: deux preuves — ce qui vide la fenêtre — et on rejoue automatiquement
#: une preuve qui s'est heurtée à un 429.
PAUSE_APPELS_S = 60.0

#: Nombre de rejeux automatiques d'une preuve arrêtée par un quota.
REJEUX_QUOTA = 2

#: Signature des exécutions produites par les **fournisseurs doubles** des
#: preuves T7 et T8.
#:
#: Ces appels ne touchent **pas** le réseau : ils servent à mesurer le
#: nombre d'appels d'un lot sans consommer de quota. Leur compteurs de
#: tokens sont donc factices, et les mélanger avec la consommation réelle
#: de Groq rendrait le rapport faux. La recette les sépare, et vérifie
#: que leur nombre correspond à celui que les preuves annoncent.
SIGNATURE_DOUBLE = {"tokens_in": 500, "tokens_out": 300, "latency_ms": 300}

#: Organisations **synthétiques** dont la file peut être purgée par la
#: recette.
#:
#: Ce sont les organisations des preuves, plus celle de la recette
#: elle-même. L'organisation d'installation s'y ajoute : les preuves T4 à
#: T6 s'y exécutent. Aucune donnée d'entreprise n'est concernée.
ORGANISATIONS_PURGEABLES = (
    "preuve-t7",
    "preuve-t7-lot",
    "preuve-t8",
    ORGANISATION,
)

#: Preuves existantes, dans l'ordre des lots.
PREUVES = (
    "preuve_groq_t4",
    "preuve_groq_t5",
    "preuve_groq_t6",
    "preuve_groq_t7",
    "preuve_groq_t8",
)

#: Identifiants de collaborateur qui ne doivent **jamais** apparaître dans
#: le journal du service.
#:
#: Ce sont les identifiants des collaborateurs synthétiques des preuves :
#: l'identifiant métier, l'adresse e-mail et le nom affiché.
IDENTIFIANTS_NOMINATIFS = (
    "emp-t4-preuve",
    "preuve.t4@exemple.invalid",
    "emp-t5-preuve",
    "preuve.t5@exemple.invalid",
    "emp-t6-preuve",
    "preuve.t6@exemple.invalid",
    "emp-t7-preuve",
    "emp-t7-divergence",
    "emp-t7-lot-",
    "preuve.t7@exemple.invalid",
    "emp-t8-preuve",
    "emp-t8-admin",
    "preuve.t8@exemple.invalid",
    "admin.preuve.t8@exemple.invalid",
    EMPLOYEE,
    EMAIL,
    NOM,
    SERVICE,
)

#: Plafond gratuit de Groq retenu pour le dimensionnement.
#:
#: Les valeurs ont été mesurées sur l'API le 11 décembre 2026. Le
#: resserrement annoncé au 14 décembre 2026 (10 requêtes par minute,
#: 100 requêtes par jour) n'est pas encore en vigueur, mais il est la
#: cible de dimensionnement : c'est à 100 requêtes par jour que le
#: système est censé tenir.
PLAFOND_FREE_TIER = {
    "requetes_jour": 1_000,
    "tokens_jour": 200_000,
    "tokens_minute": 8_000,
    "requetes_jour_annonce_2026_12_14": 100,
    "requetes_minute_annonce_2026_12_14": 10,
}


# ---------------------------------------------------------------------------
# Sortie console
# ---------------------------------------------------------------------------


def _titre(texte: str) -> None:
    """Affiche un titre de section."""
    print()
    print("=" * 76)
    print(texte)
    print("=" * 76)


def _ligne(nom: str, valeur: Any) -> None:
    """Affiche une ligne « nom : valeur »."""
    print(f"  {nom:<44}: {valeur}")


# ---------------------------------------------------------------------------
# Référentiel statique : ce que le produit sait déjà
# ---------------------------------------------------------------------------


def _canonique(valeur: Any) -> str:
    """Forme canonique d'un contenu JSON, pour l'empreinte."""
    return json.dumps(valeur, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _empreinte(valeur: Any) -> str:
    """Empreinte SHA-256 d'un contenu JSON."""
    return hashlib.sha256(_canonique(valeur).encode("utf-8")).hexdigest()


def _chaines(contenu: Any) -> list[str]:
    """Toutes les chaînes significatives d'un contenu JSON.

    Les clés ne sont pas retenues : ce sont des noms de champs, pas du
    contenu produit.
    """
    trouvees: list[str] = []

    def _parcourir(valeur: Any) -> None:
        if isinstance(valeur, str):
            texte = valeur.strip()
            if texte:
                trouvees.append(texte)
        elif isinstance(valeur, dict):
            for _cle, sous in valeur.items():
                _parcourir(sous)
        elif isinstance(valeur, (list, tuple)):
            for element in valeur:
                _parcourir(element)

    _parcourir(contenu)
    return trouvees


@dataclass(frozen=True)
class Referentiel:
    """Le référentiel statique du produit, et ses empreintes.

    C'est ce que la recette oppose aux productions des agents : si le
    contenu produit par un agent était une relecture de ce référentiel,
    l'empreinte serait identique et la recette le détecterait.
    """

    #: Les six entrées de `knowledge.json`.
    knowledge: list[Any]
    #: Le catalogue des outils.
    outils: dict[str, Any]
    #: Empreinte de chaque entrée du référentiel.
    empreintes: frozenset[str]
    #: Chaînes du référentiel, normalisées.
    chaines: frozenset[str]
    #: Outils déjà connus du catalogue.
    outils_connus: frozenset[str]

    @classmethod
    def charger(cls) -> Referentiel:
        """Charge le référentiel depuis le disque."""
        data = BACKEND / "app" / "data"
        knowledge = json.loads((data / "knowledge.json").read_text(encoding="utf-8"))
        outils = json.loads((data / "outils.json").read_text(encoding="utf-8"))

        empreintes: set[str] = set()
        chaines: set[str] = set()
        for entree in knowledge:
            empreintes.add(_empreinte(entree))
            chaines.update(_normaliser(c) for c in _chaines(entree))
        for valeur in outils.values():
            empreintes.add(_empreinte(valeur))
            chaines.update(_normaliser(c) for c in _chaines(valeur))

        connus: set[str] = set()
        for table in ("suivies", "catalogue"):
            connus.update(str(cle).strip().lower() for cle in (outils.get(table) or {}))

        return cls(
            knowledge=knowledge,
            outils=outils,
            empreintes=frozenset(empreintes),
            chaines=frozenset(chaines),
            outils_connus=frozenset(connus),
        )


def _normaliser(texte: str) -> str:
    """Normalise une chaîne pour la comparaison : casse et espaces."""
    return " ".join(str(texte or "").lower().split())


def verifier_contenu_non_relu(
    contenu: Any,
    referentiel: Referentiel,
) -> dict[str, Any]:
    """Contrôle qu'un contenu produit n'est pas une relecture du référentiel.

    Le contrôle porte sur deux choses :

    - l'**empreinte** du contenu ne figure parmi aucune empreinte du
      référentiel : ce n'est pas, mot pour mot, une entrée du catalogue ;
    - les **chaînes** produites ne sont pas, pour l'essentiel, des chaînes
      déjà présentes dans le référentiel.

    Un taux de reprise de 100 % signifie une relecture ; un taux proche de
    zéro signifie une production nouvelle. Le seuil retenu est explicite,
    et il est vérifié par un contrôle négatif : le référentiel lui-même
    doit être détecté comme une relecture.
    """
    chaines = _chaines(contenu)
    if not chaines:
        return {
            "empreinte": _empreinte(contenu),
            "empreinte_dans_referentiel": _empreinte(contenu) in referentiel.empreintes,
            "chaines": 0,
            "chaines_reprises": 0,
            "taux_reprise": 0.0,
            "est_relecture": False,
        }

    reprises = [c for c in chaines if _normaliser(c) in referentiel.chaines]
    taux = len(reprises) / len(chaines)
    return {
        "empreinte": _empreinte(contenu),
        "empreinte_dans_referentiel": _empreinte(contenu) in referentiel.empreintes,
        "chaines": len(chaines),
        "chaines_reprises": len(reprises),
        "taux_reprise": round(taux, 4),
        "est_relecture": _empreinte(contenu) in referentiel.empreintes or taux >= 0.95,
    }


# ---------------------------------------------------------------------------
# Hygiène des journaux
# ---------------------------------------------------------------------------


def verifier_hygiene_journaux(texte: str, interdits: tuple[str, ...]) -> list[dict[str, Any]]:
    """Relit un journal et signale les lignes nominatives.

    Le contrôle est volontairement **textuel** : il ne suppose rien de la
    forme des journaux, et il attraperait donc aussi une fuite introduite
    par une modification future du code.
    """
    trouvees: list[dict[str, Any]] = []
    for numero, ligne in enumerate(texte.splitlines(), start=1):
        for interdit in interdits:
            if interdit and interdit in ligne:
                trouvees.append(
                    {
                        "ligne": numero,
                        "identifiant": interdit,
                        "extrait": ligne[:200],
                    }
                )
                break
    return trouvees


# ---------------------------------------------------------------------------
# Mesures
# ---------------------------------------------------------------------------


def _percentile(valeurs: list[int], percentile: float) -> int:
    """Percentile par rang, sans interpolation."""
    if not valeurs:
        return 0
    triees = sorted(valeurs)
    rang = max(1, math.ceil(percentile / 100 * len(triees)))
    return int(triees[rang - 1])


def _est_double(ligne: tuple[Any, ...]) -> bool:
    """Vrai si l'exécution vient d'un **fournisseur double** (T7, T8).

    Ces appels ne touchent pas le réseau : ils mesurent le nombre d'appels
    d'un lot sans consommer de quota. Leurs compteurs de tokens sont
    factices, et les compter comme une consommation de Groq rendrait le
    rapport faux.
    """
    _agent, _statut, tokens_in, tokens_out, _cout, latence = ligne
    return (
        int(tokens_in or 0) == SIGNATURE_DOUBLE["tokens_in"]
        and int(tokens_out or 0) == SIGNATURE_DOUBLE["tokens_out"]
        and int(latence or 0) == SIGNATURE_DOUBLE["latency_ms"]
    )


def _cumuler(lignes: list[tuple[Any, ...]]) -> tuple[dict[str, Any], list[int]]:
    """Cumul des compteurs d'une liste d'exécutions."""
    from app.models.enums import AgentRunStatus

    totaux = {
        "requetes": 0,
        "tokens_entree": 0,
        "tokens_sortie": 0,
        "tokens": 0,
        "cout_usd": 0.0,
        "reussites": 0,
        "rejets": 0,
        "echecs": 0,
    }
    latences: list[int] = []
    for _agent, statut, tokens_in, tokens_out, cout, latence in lignes:
        totaux["requetes"] += 1
        totaux["tokens_entree"] += int(tokens_in or 0)
        totaux["tokens_sortie"] += int(tokens_out or 0)
        totaux["tokens"] += int(tokens_in or 0) + int(tokens_out or 0)
        totaux["cout_usd"] += float(cout or 0.0)
        latences.append(int(latence or 0))
        if statut == AgentRunStatus.SUCCEEDED:
            totaux["reussites"] += 1
        elif statut == AgentRunStatus.REJECTED:
            totaux["rejets"] += 1
        else:
            totaux["echecs"] += 1
    totaux["cout_usd"] = round(totaux["cout_usd"], 9)
    return totaux, latences


def _par_agent(lignes: list[tuple[Any, ...]]) -> dict[str, Any]:
    """Détail par agent : compteurs, latences p50/p95."""
    from app.models.enums import AgentRunStatus

    par_agent: dict[str, dict[str, Any]] = {}
    for agent, statut, tokens_in, tokens_out, cout, latence in lignes:
        detail = par_agent.setdefault(
            str(agent),
            {
                "requetes": 0,
                "tokens": 0,
                "cout_usd": 0.0,
                "latences": [],
                "reussites": 0,
                "rejets": 0,
                "echecs": 0,
            },
        )
        detail["requetes"] += 1
        detail["tokens"] += int(tokens_in or 0) + int(tokens_out or 0)
        detail["cout_usd"] += float(cout or 0.0)
        detail["latences"].append(int(latence or 0))
        if statut == AgentRunStatus.SUCCEEDED:
            detail["reussites"] += 1
        elif statut == AgentRunStatus.REJECTED:
            detail["rejets"] += 1
        else:
            detail["echecs"] += 1

    final: dict[str, Any] = {}
    for agent, detail in sorted(par_agent.items()):
        latences_agent = detail.pop("latences")
        detail["latence_p50_ms"] = _percentile(latences_agent, 50)
        detail["latence_p95_ms"] = _percentile(latences_agent, 95)
        detail["cout_usd"] = round(detail["cout_usd"], 9)
        final[agent] = detail
    return final


def mesurer_jour(
    session: Any,
    instant: datetime | None = None,
    *,
    depuis: datetime | None = None,
) -> dict[str, Any]:
    """Mesure la consommation de la journée, **réel et simulé séparés**.

    La lecture traverse volontairement les organisations : c'est une
    **mesure de plateforme**, et non la consultation d'une entreprise. Le
    compteur de quota, lui, reste cloisonné par organisation : c'est ce que
    `quota.resume` renvoie, et les deux chiffres sont rapportés séparément.

    Deux populations sont distinguées, et jamais mélangées :

    - les **appels réseau réels**, faits chez Groq, dont les compteurs de
      tokens viennent de l'API du fournisseur ;
    - les **mesures à fournisseur double** (preuves T7 et T8), qui
      n'appellent personne et dont les compteurs sont factices.

    Les quotes de consommation du palier gratuit sont calculées sur les
    appels réels : les présenter avec les doublés donnerait un chiffre
    faux.

    `depuis` borne la mesure à une fenêtre : c'est ainsi que la recette
    isole les exécutions **de sa propre exécution**, des executions des
    recettes précédentes du même jour.
    """
    from sqlalchemy import select

    from app.core.tenant import portee_plateforme
    from app.models import AgentRun, CatalogueProposal
    from app.models.enums import AgentRunStatus, ProposalStatus

    moment = instant or datetime.now(UTC)
    jour = moment.astimezone(UTC).date()
    debut = datetime(jour.year, jour.month, jour.day, tzinfo=UTC)

    with portee_plateforme():
        filtre = AgentRun.started_at >= debut
        if depuis is not None:
            filtre = AgentRun.started_at >= depuis
        lignes = session.execute(
            select(
                AgentRun.agent_name,
                AgentRun.status,
                AgentRun.tokens_in,
                AgentRun.tokens_out,
                AgentRun.cost_usd,
                AgentRun.latency_ms,
            ).where(filtre)
        ).all()

        propositions = session.execute(
            select(CatalogueProposal.statut).where(CatalogueProposal.created_at >= debut)
        ).all()

    terminees = [
        ligne
        for ligne in lignes
        if ligne[1] in (AgentRunStatus.SUCCEEDED, AgentRunStatus.REJECTED, AgentRunStatus.FAILED)
    ]
    reelles = [ligne for ligne in terminees if not _est_double(ligne)]
    simulees = [ligne for ligne in terminees if _est_double(ligne)]

    totaux, latences = _cumuler(terminees)
    reels_totaux, reels_latences = _cumuler(reelles)
    simules_totaux, _simules_latences = _cumuler(simulees)

    en_attente = sum(1 for (statut,) in propositions if statut == ProposalStatus.PENDING)
    approuvees = sum(1 for (statut,) in propositions if statut == ProposalStatus.APPROVED)
    refusees = sum(
        1
        for (statut,) in propositions
        if statut in (ProposalStatus.REJECTED, ProposalStatus.CHANGES_REQUESTED)
    )

    executions = totaux["requetes"]
    #: Part des productions d'agents qui n'ont pas abouti sans
    #: intervention humaine : sorties rejetées, exécutions en échec, et
    #: productions laissées en attente d'une décision humaine.
    reprises = totaux["rejets"] + totaux["echecs"] + en_attente
    denominator = executions + en_attente

    return {
        "jour": jour.isoformat(),
        "totaux": totaux,
        "latence_p50_ms": _percentile(reels_latences, 50),
        "latence_p95_ms": _percentile(reels_latences, 95),
        "latence_max_ms": max(reels_latences) if reels_latences else 0,
        "par_agent": _par_agent(reelles),
        "executions_reelles": {
            **reels_totaux,
            "latence_p50_ms": _percentile(reels_latences, 50),
            "latence_p95_ms": _percentile(reels_latences, 95),
            "definition": (
                "Executions tracees dont les compteurs viennent de l'API du "
                "fournisseur (appels reseau reels)."
            ),
        },
        "executions_simulees": {
            **simules_totaux,
            "signature": dict(SIGNATURE_DOUBLE),
            "definition": (
                "Executions tracees produites par un fournisseur double "
                "(preuves T7 et T8) : aucun appel reseau, compteurs factices."
            ),
        },
        "executions_toutes": {
            **totaux,
            "latence_p50_ms": _percentile(latences, 50),
            "latence_p95_ms": _percentile(latences, 95),
        },
        "taux_rejet_sortie": round(totaux["rejets"] / executions, 4) if executions else 0.0,
        "taux_echec": round(totaux["echecs"] / executions, 4) if executions else 0.0,
        "propositions_catalogue": {
            "total": len(propositions),
            "en_attente_validation_humaine": en_attente,
            "approuvees": approuvees,
            "refusees": refusees,
        },
        "taux_reprise_humaine": round(reprises / denominator, 4) if denominator else 0.0,
        "formule_taux_reprise_humaine": (
            "(executions rejetees + executions en echec + productions en attente "
            "de validation humaine) / (executions terminees + productions en "
            "attente de validation humaine)"
        ),
        "plafond_free_tier": PLAFOND_FREE_TIER,
        "consommation_tokens_pourcent_du_plafond": (
            round(reels_totaux["tokens"] / PLAFOND_FREE_TIER["tokens_jour"], 6)
            if PLAFOND_FREE_TIER["tokens_jour"]
            else 0.0
        ),
        "consommation_requetes_pourcent_du_plafond": (
            round(reels_totaux["requetes"] / PLAFOND_FREE_TIER["requetes_jour"], 6)
            if PLAFOND_FREE_TIER["requetes_jour"]
            else 0.0
        ),
        "dimensionnement_100_requetes_jour": {
            "requetes_consommees": reels_totaux["requetes"],
            "plafond_annonce_au_2026_12_14": PLAFOND_FREE_TIER["requetes_jour_annonce_2026_12_14"],
            "taux": (
                round(
                    reels_totaux["requetes"]
                    / PLAFOND_FREE_TIER["requetes_jour_annonce_2026_12_14"],
                    4,
                )
                if PLAFOND_FREE_TIER["requetes_jour_annonce_2026_12_14"]
                else 0.0
            ),
        },
    }


# ---------------------------------------------------------------------------
# Exécution des preuves existantes
# ---------------------------------------------------------------------------


def _executions_de(
    session: Any,
    debut: datetime,
    fin: datetime,
) -> list[tuple[Any, ...]]:
    """Exécutions tracées créées entre deux instants.

    La fenêtre est celle d'une preuve : elle permet de dire, preuve par
    preuve, ce qui a été **réellement** appelé chez le fournisseur et ce
    qui ne l'a pas été.
    """
    from sqlalchemy import select

    from app.core.tenant import portee_plateforme
    from app.models import AgentRun

    with portee_plateforme():
        return session.execute(
            select(
                AgentRun.agent_name,
                AgentRun.status,
                AgentRun.tokens_in,
                AgentRun.tokens_out,
                AgentRun.cost_usd,
                AgentRun.latency_ms,
            ).where(AgentRun.started_at >= debut, AgentRun.started_at <= fin)
        ).all()


def purger_file_synthetique(session: Any) -> dict[str, Any]:
    """Annule les travaux en attente des organisations synthétiques.

    Le worker est une file **partagée** : il prend le prochain travail
    disponible, quel que soit son agent. Une preuve qui mesure un lot
    avec un fournisseur double (T7, T8) s'adresse donc au premier travail
    en attente de la file — et un lot abandonné par une exécution
    précédente (un 429, une preuve interrompue) lui fait composer une
    charge utile qui n'est pas la sienne.

    La purge ne concerne que les organisations **synthétiques** des
    preuves : aucune donnée d'entreprise n'est touchée, et aucun travail
    n'est exécuté — il est annulé, avec un code d'erreur explicite.
    """
    from sqlalchemy import select

    from app.core.tenant import SLUG_ORGANISATION_DEFAUT, portee_plateforme
    from app.models import AgentJob, Organization
    from app.models.enums import AgentJobStatus

    slugs = {SLUG_ORGANISATION_DEFAUT, *ORGANISATIONS_PURGEABLES}
    with portee_plateforme():
        identifiants = list(
            session.scalars(select(Organization.id).where(Organization.slug.in_(slugs))).all()
        )
        if not identifiants:
            return {"annules": 0, "agents": []}
        travaux = list(
            session.scalars(
                select(AgentJob).where(
                    AgentJob.status == AgentJobStatus.PENDING,
                    AgentJob.organization_id.in_(identifiants),
                )
            ).all()
        )
        agents = sorted({travail.agent_name for travail in travaux})
        for travail in travaux:
            travail.status = AgentJobStatus.CANCELLED
            travail.error_code = "PURGE_RECETTE"
            travail.locked_by = None
            travail.locked_at = None
        session.flush()

    return {"annules": len(travaux), "agents": agents}


@dataclass
class ResultatPreuve:
    """Résultat de l'exécution d'une preuve existante."""

    module: str
    code: int
    duree_s: float
    journal: str
    sortie: str
    erreurs: list[str] = field(default_factory=list)
    #: Nombre de requêtes HTTP réellement parties vers le fournisseur,
    #: tel que la preuve l'annonce elle-même.
    requetes_reseau: int = 0
    #: Nombre d'appels faits par le fournisseur double de la preuve : ces
    #: appels ne touchent pas le réseau.
    appels_double: int = 0
    #: Vrai si la preuve s'est heurtée à un quota du fournisseur.
    heurte_quota: bool = False
    #: Nombre de rejeux automatiques effectués.
    rejeux: int = 0
    #: Fenêtre d'exécution de la preuve : les exécutions tracées créées
    #: dans cet intervalle sont celles de la preuve.
    debut: datetime | None = None
    fin: datetime | None = None


def _entier_apres(texte: str, libelle: str) -> int | None:
    """Lit un entier annoncé par une preuve après un libellé.

    Les preuves affichent leurs compteurs avec le format « libelle :
    valeur ». La lecture est volontairement tolérante : si le libellé
    change, la recette le dit au lieu d'inventer un chiffre.
    """
    for ligne in texte.splitlines():
        if libelle in ligne:
            _, _, valeur = ligne.partition(":")
            chiffres = "".join(c for c in valeur if c.isdigit())
            if chiffres:
                return int(chiffres)
    return None


def executer_preuve(module: str, index: int) -> ResultatPreuve:
    """Exécute une preuve existante et capture son journal.

    La preuve tourne dans un **processus séparé** : c'est la seule façon
    d'obtenir son journal applicatif sans que le rapport console et le
    journal du service se confondent.

    Une preuve arrêtée par un quota du fournisseur (429) est **rejouée** :
    le palier gratuit de Groq plafonne à 8 000 tokens par minute, et une
    fenêtre saturée se vide en quelques secondes. Rejouer coûte un appel
    que le fournisseur n'a pas honoré ; ne pas rejouer, c'est perdre la
    preuve.
    """
    from app.core.config import settings

    JOURNAUX.mkdir(parents=True, exist_ok=True)
    journal = JOURNAUX / f"{index}_{module}.log"

    environnement = {
        **os.environ,
        "DATABASE_URL": str(settings.database_url),
        "PYTHONIOENCODING": "utf-8",
    }

    resultat = ResultatPreuve(module=module, code=1, duree_s=0.0, journal=str(journal), sortie="")
    for tentative in range(REJEUX_QUOTA + 1):
        debut = time.monotonic()
        instant_debut = datetime.now(UTC)
        termine = subprocess.run(
            [
                sys.executable,
                "-m",
                "tools.execution_avec_journal_t10",
                module,
                str(journal),
            ],
            cwd=str(BACKEND),
            env=environnement,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        duree = time.monotonic() - debut
        instant_fin = datetime.now(UTC)

        sortie = (termine.stdout or "") + (termine.stderr or "")
        erreurs: list[str] = []
        if termine.returncode != 0:
            erreurs.append(f"la preuve s'est terminee avec le code {termine.returncode}")
        if "PROBLEME :" in sortie:
            erreurs.append("la preuve a signale au moins un probleme")

        requetes = _entier_apres(sortie, "requetes totales parties")
        appels_double = _entier_apres(sortie, "appels du fournisseur double")
        heurte_quota = "429" in sortie or "QUOTA_ATTEINT" in sortie

        resultat = ResultatPreuve(
            module=module,
            code=termine.returncode,
            duree_s=round(duree, 2),
            journal=str(journal),
            sortie=sortie,
            erreurs=erreurs,
            requetes_reseau=requetes if requetes is not None else -1,
            appels_double=appels_double if appels_double is not None else 0,
            heurte_quota=heurte_quota,
            rejeux=tentative,
            debut=instant_debut,
            fin=instant_fin,
        )

        if resultat.code == 0 and not resultat.erreurs:
            return resultat
        if not heurte_quota or tentative >= REJEUX_QUOTA:
            return resultat

        print(
            f"    quota fournisseur atteint : rejeu de {module} "
            f"({tentative + 1}/{REJEUX_QUOTA}) dans {PAUSE_APPELS_S:.0f}s",
            flush=True,
        )
        time.sleep(PAUSE_APPELS_S)

    return resultat


# ---------------------------------------------------------------------------
# Environnement de la recette
# ---------------------------------------------------------------------------


def _nonce() -> str:
    """Marqueur unique d'exécution.

    La file des travaux est **idempotente** : deux dépôts de la même
    charge utile ne créent qu'un travail. Sans ce marqueur, une seconde
    exécution de la recette retrouverait le travail déjà annulé de la
    première, et la preuve de réversibilité perdrait sa valeur.
    """
    return datetime.now(UTC).strftime("%Y%m%d%H%M%S%f")


def _organisation(session: Any) -> Any:
    """Organisation synthétique dédiée à la recette."""
    from sqlalchemy import select

    from app.models import Organization

    organisation = session.scalar(select(Organization).where(Organization.slug == ORGANISATION))
    if organisation is None:
        organisation = Organization(slug=ORGANISATION, name="Recette finale T10")
        session.add(organisation)
        session.flush()
    return organisation


def _collaborateur(session: Any) -> Any:
    """Collaborateur synthétique de la recette, avec son profil."""
    from sqlalchemy import select

    from app.models import EmployeeProfile, User
    from app.models.enums import Role, RoleSource

    compte = session.scalar(select(User).where(User.email == EMAIL))
    if compte is None:
        compte = User(
            email=EMAIL,
            password_hash="recette-synthetique",
            role=Role.EMPLOYEE,
            role_source=RoleSource.ADMIN,
            employee_id=EMPLOYEE,
            full_name=NOM,
            department=SERVICE,
        )
        session.add(compte)
        session.flush()

    profil = session.scalar(select(EmployeeProfile).where(EmployeeProfile.employee_id == EMPLOYEE))
    if profil is None:
        profil = EmployeeProfile(
            user_id=compte.id,
            employee_id=EMPLOYEE,
            first_name="ALPHA",
            last_name="BETA",
            email=EMAIL,
            department=SERVICE,
            job_title="Developpeur",
            tools=[],
            past_trainings=[],
            preferences={},
        )
        session.add(profil)
        session.flush()
    return profil


def _consentement(session: Any, *, transfert_ia: bool) -> Any:
    """Consentement du collaborateur de la recette."""
    from app.services import profile

    consentement = profile.consentement_de(session, EMPLOYEE)
    consentement.collect = True
    consentement.share_with_supervisor = False
    consentement.ai_transfer = transfert_ia
    session.commit()
    return consentement


# ---------------------------------------------------------------------------
# Preuve 3 — réversibilité
# ---------------------------------------------------------------------------


def preuve_reversibilite(session: Any, fournisseur: Any, transport: Any) -> dict[str, Any]:
    """Prouve que le retrait du consentement IA annule le travail.

    Le protocole est strict : le travail est déposé, puis le consentement
    de transfert est retiré, puis le worker traite le travail. La preuve
    vaut s'il n'y a **aucune** requête réseau pendant ce traitement.
    """
    from app.agents import interviewer
    from app.models.enums import AgentJobStatus
    from app.services import profile
    from app.worker import traiter_job

    _consentement(session, transfert_ia=True)
    session.commit()

    theme = "Docker"
    reponse = f"Je l'utilise au quotidien pour builder mes images. [{_nonce()}]"
    travail = interviewer.deposer_relance(
        session,
        EMPLOYEE,
        theme,
        reponse,
        donnees_reelles=False,
    )
    session.commit()
    statut_apres_depot = travail.status

    avant_reseau = len(transport.corps)
    profil_consentement = profile.modifier_consentement(
        session,
        EMPLOYEE,
        collect=None,
        share_with_supervisor=None,
        raison="Retrait du transfert IA — preuve de réversibilité T10.",
        ai_transfer=False,
    )
    statut_apres_retrait = travail.status

    resultat = traiter_job(session, travail, fournisseur_llm=fournisseur)
    session.commit()

    requetes = len(transport.corps) - avant_reseau

    return {
        "travail": str(travail.id),
        "statut_apres_depot": statut_apres_depot.value,
        "statut_apres_retrait_consentement": statut_apres_retrait.value,
        "code_erreur_apres_retrait": travail.error_code,
        "statut_final": resultat.status.value,
        "code_erreur_final": resultat.error_code,
        "transfert_ia_autorise_apres_retrait": profil_consentement.ai_transfer,
        "requetes_reseau_pendant_le_traitement": requetes,
        "reussi": (
            statut_apres_retrait == AgentJobStatus.CANCELLED
            and travail.error_code == "CONSENTEMENT_IA_RETIRE"
            and requetes == 0
        ),
    }


# ---------------------------------------------------------------------------
# Preuve 4 — mode dégradé
# ---------------------------------------------------------------------------


def preuve_mode_degrade(session: Any, client: httpx.Client, transport: Any) -> dict[str, Any]:
    """Prouve que le mode dégradé reste fonctionnel, sans clé.

    Le protocole : le fournisseur est construit **sans clé** — c'est ce que
    reste d'une installation dont la clé a été révoquée. L'appel doit
    échouer proprement, sans exception non capturée, et **sans requête
    réseau** ; le repli déterministe du serveur doit rester servi, et
    **étiqueté** comme tel.
    """
    from app.agents import interviewer
    from app.core.config import settings
    from app.models.enums import AgentJobStatus
    from app.services.llm.groq import GroqFournisseur
    from app.worker import traiter_job

    _consentement(session, transfert_ia=True)
    session.commit()

    fournisseur = GroqFournisseur(
        client=client,
        cle_api="",
        base_url=settings.llm_base_url.rstrip("/"),
        timeout_s=30.0,
        max_retries=0,
    )

    theme = "Kubernetes"
    reponse = f"Je deploie des pods sur un cluster de recette. [{_nonce()}]"
    travail = interviewer.deposer_relance(
        session,
        EMPLOYEE,
        theme,
        reponse,
        donnees_reelles=False,
    )
    session.commit()

    avant_reseau = len(transport.corps)
    resultat = traiter_job(session, travail, fournisseur_llm=fournisseur)
    session.commit()
    requetes = len(transport.corps) - avant_reseau

    etat = interviewer.etat_relance(session, EMPLOYEE, theme, reponse)

    return {
        "travail": str(travail.id),
        "statut_final": resultat.status.value,
        "code_erreur_final": resultat.error_code,
        "requetes_reseau": requetes,
        "repli_source": etat.get("source"),
        "repli_libelle": etat.get("libelle"),
        "repli_message": etat.get("message"),
        "repli_question_presente": bool(etat.get("question")),
        "reussi": (
            resultat.status == AgentJobStatus.FAILED
            and resultat.error_code == "FOURNISSEUR_NON_CONFIGURE"
            and requetes == 0
            and etat.get("source") == "deterministe"
            and bool(etat.get("question"))
        ),
    }


# ---------------------------------------------------------------------------
# Preuve 6 — le contenu produit n'est pas une relecture
# ---------------------------------------------------------------------------


def preuve_contenu_non_relu(session: Any, referentiel: Referentiel) -> dict[str, Any]:
    """Contrôle que les productions du jour ne relisent pas le référentiel."""
    from sqlalchemy import select

    from app.core.tenant import portee_plateforme
    from app.models import AgentArtifact

    with portee_plateforme():
        artefacts = session.execute(
            select(
                AgentArtifact.agent_name,
                AgentArtifact.kind,
                AgentArtifact.sha256,
                AgentArtifact.content,
            )
        ).all()

    controles: list[dict[str, Any]] = []
    for agent, kind, sha, contenu in artefacts:
        verdict = verifier_contenu_non_relu(dict(contenu), referentiel)
        controles.append(
            {
                "agent": agent,
                "nature": kind,
                "empreinte_declaree": sha,
                **verdict,
            }
        )

    # Contrôle négatif : le référentiel lui-même doit être détecté comme
    # une relecture. Un contrôle qui ne détecte rien ne prouve rien.
    negatif = verifier_contenu_non_relu(referentiel.knowledge[0], referentiel)

    # La veille ne doit pas proposer un outil déjà connu du catalogue.
    outils_deja_connus: list[str] = []
    for agent, _kind, _sha, contenu in artefacts:
        if agent != "watch":
            continue
        for proposition in dict(contenu).get("propositions") or []:
            outil = str(proposition.get("outil") or "").strip().lower()
            if outil and outil in referentiel.outils_connus:
                outils_deja_connus.append(outil)

    return {
        "artefacts_controles": len(controles),
        "relectures_detectees": [c for c in controles if c["est_relecture"]],
        "taux_reprise_max": (max((c["taux_reprise"] for c in controles), default=0.0)),
        "controle_negatif": {
            "detecte_comme_relecture": negatif["est_relecture"],
            "taux_reprise": negatif["taux_reprise"],
        },
        "outils_deja_connus_proposes": outils_deja_connus,
        "reussi": (
            bool(controles)
            and not any(c["est_relecture"] for c in controles)
            and negatif["est_relecture"]
            and not outils_deja_connus
        ),
    }


# ---------------------------------------------------------------------------
# Sonde de quota
# ---------------------------------------------------------------------------


def sonder_quota(fournisseur: Any) -> dict[str, Any]:
    """Lit les en-têtes de quota renvoyés par Groq.

    La sonde est une **mesure**, pas une production d'agent : elle ne crée
    aucune ligne d'exécution, et elle est comptée à part dans le rapport.

    La marge de tokens est large (256) : les modèles `gpt-oss` expense une
    partie de leur budget en raisonnement, et une marge trop courte
    renvoie une réponse **vide** — le fournisseur a bien répondu, mais
    sans contenu, et l'en-tête de quota n'est alors jamais lu.
    """
    from app.services.llm.base import RequeteLLM

    if not fournisseur.configure():
        return {"configure": False, "quotas": {}}

    try:
        reponse = fournisseur.completer(
            RequeteLLM(
                modele="openai/gpt-oss-20b",
                messages=[{"role": "user", "content": "Reponds par le mot « ok »."}],
                agent="recette-t10-sonde",
                max_tokens=256,
                temperature=0.0,
                donnees_reelles=False,
            )
        )
    except Exception as erreur:  # noqa: BLE001 — la sonde ne doit rien casser
        return {
            "configure": True,
            "erreur": str(erreur),
            "code_erreur": getattr(erreur, "code", None),
            "quotas": {},
        }

    return {
        "configure": True,
        "modele": reponse.modele,
        "tokens_entree": reponse.tokens_entree,
        "tokens_sortie": reponse.tokens_sortie,
        "latence_ms": reponse.latence_ms,
        "quotas": dict(reponse.quotas),
    }


# ---------------------------------------------------------------------------
# Blocages déclarés
# ---------------------------------------------------------------------------


def blocages_declares() -> list[dict[str, str]]:
    """Les points qui ne sont pas satisfaits, et qui le restent."""
    return [
        {
            "id": "ZDR-GROQ",
            "etat": "NOT READY",
            "constat": (
                "La rétention zéro (ZDR) du compte Groq n'est pas vérifiable "
                "depuis l'API : les points de contrôle de confidentialité "
                "renvoient 404. Le drapeau llm_allow_real_data reste donc à "
                "False et le flux de données réelles de collaborateur reste "
                "bloqué. Toutes les preuves de la Phase 3 reposent sur des "
                "organisations et des collaborateurs synthétiques."
            ),
            "preuve_requise": (
                "Capture datée de la page « Data Controls » du compte Groq, "
                "montrant la rétention zéro active, ou une attestation "
                "contradictoire du fournisseur."
            ),
        },
        {
            "id": "RECHERCHE-WEB",
            "etat": "NOT READY",
            "constat": (
                "Aucune clé Brave Search ni Tavily n'est configurée : la "
                "passe « recherche » de la veille technologique ne peut pas "
                "être exercée pour de vrai. Seul le chemin « signal local » "
                "(observation du collecteur) est prouvé de bout en bout."
            ),
            "preuve_requise": (
                "Une clé Brave Search (ou Tavily) sur le compte de recette, "
                "puis rejeu de la preuve T8 avec recherche effective."
            ),
        },
        {
            "id": "ECRAN-IA-INDISPONIBLE",
            "etat": "NOT READY",
            "constat": (
                "Le serveur sait dire « génération IA temporairement "
                "indisponible » — le message est transporté jusqu'au client "
                "par GET /api/v1/profil/origines — mais l'écran collaborateur "
                "ne l'affiche pas. La réversibilité est donc prouvée côté "
                "serveur, pas côté interface."
            ),
            "preuve_requise": (
                "Rendu de agent_message dans l'espace collaborateur, avec "
                "test d'interface, pour la formation, l'évaluation et le "
                "profil."
            ),
        },
        {
            "id": "SERVICE-POSTGRESQL-WINDOWS",
            "etat": "NOT READY",
            "constat": (
                "L'enregistrement du service Windows PostgreSQL n'a pas pu "
                "être exécuté : il exige un PowerShell élevé, que la session "
                "de recette n'est pas. Le script est écrit, relu et testé "
                "jusqu'à la garde d'élevage, mais l'enregistrement lui-même "
                "n'est pas prouvé."
            ),
            "preuve_requise": (
                "Exécution de scripts/install-db-service.ps1 dans un "
                "PowerShell administrateur, avec sortie du service et "
                "redémarrage automatique observés."
            ),
        },
        {
            "id": "REJOUABILITE-OCTET-POUR-OCTET",
            "etat": "NOT READY",
            "constat": (
                "La rejouabilité au bit près n'est pas garantie par le "
                "fournisseur : les modèles gpt-oss ne garantissent pas "
                "l'identique malgré une graine et une température nulle. "
                "La rejouabilité prouvée est celle du serveur : mêmes faits, "
                "même version de prompt, même schéma."
            ),
            "preuve_requise": (
                "Modèle du fournisseur garantissant l'identique, ou "
                "comparaison de production expliquée et assumée par le "
                "fournisseur."
            ),
        },
    ]


# ---------------------------------------------------------------------------
# Point d'entrée
# ---------------------------------------------------------------------------


class TransportCapture(httpx.HTTPTransport):
    """Transport HTTP qui conserve le corps des requêtes envoyées.

    Il sert à prouver qu'un refus a bien eu lieu **avant** le réseau : le
    nombre de corps capturés ne change pas.
    """

    def __init__(self, interne: httpx.HTTPTransport) -> None:
        super().__init__()
        self.interne = interne
        self.corps: list[bytes] = []
        #: Réponses refusées par le fournisseur : (statut, corps).
        self.refus: list[tuple[int, bytes]] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.corps.append(request.content)
        reponse = self.interne.handle_request(request)
        if reponse.status_code != 200:
            self.refus.append((reponse.status_code, reponse.content))
        return reponse


def main() -> int:  # pragma: no cover - outil de preuve
    """Exécute la recette finale et renvoie 0 en cas de succès."""
    from app.core.config import settings
    from app.core.db import SessionLocal
    from app.core.tenant import contexte_organization
    from app.services.llm.groq import GroqFournisseur

    session = SessionLocal()
    transport = TransportCapture(httpx.HTTPTransport())
    client = httpx.Client(
        transport=transport,
        timeout=120.0,
        headers={"Content-Type": "application/json"},
    )
    fournisseur = GroqFournisseur.depuis_configuration(client=client)

    problemes: list[str] = []
    rapport: dict[str, Any] = {
        "genere_le": datetime.now(UTC).isoformat(),
        "organisation": ORGANISATION,
        "collaborateur": EMPLOYEE,
        "preuves": [],
        "mesures": {},
        "reversibilite": {},
        "mode_degrade": {},
        "hygiene_journaux": {},
        "contenu_non_relu": {},
        "sonde_quota": {},
        "blocages": blocages_declares(),
    }

    try:
        _titre("ENVIRONNEMENT DE LA RECETTE")
        _ligne("organisation synthétique", ORGANISATION)
        _ligne("collaborateur synthétique", EMPLOYEE)
        _ligne("fournisseur configuré", fournisseur.configure())
        _ligne("transfert de données réelles autorisé", settings.llm_allow_real_data)
        _ligne("modèles en configuration", settings.llm_models_table)
        _ligne("palier gratuit retenu", f"{PLAFOND_FREE_TIER['tokens_jour']} tokens/jour")
        if not fournisseur.configure():
            print("  ERREUR : aucune clé Groq : la recette réelle est impossible.")
            return 1

        # ---- Organisation et collaborateur de la recette ---------------
        organisation = _organisation(session)
        session.commit()
        slugs = list(settings.llm_synthetic_organization_list)
        if ORGANISATION not in slugs:
            slugs.append(ORGANISATION)
        settings.llm_synthetic_organization_slugs = ",".join(slugs)

        with contexte_organization(organisation.id):
            _collaborateur(session)
            _consentement(session, transfert_ia=True)
            session.commit()

            # ---- Sonde de quota ---------------------------------------
            _titre("SONDE DE QUOTA - PLAFONDS OBSERVES AUJOURD'HUI")
            avant_sonde = len(transport.corps)
            sonde = sonder_quota(fournisseur)
            sonde["requetes_reseau"] = len(transport.corps) - avant_sonde
            rapport["sonde_quota"] = sonde
            for cle, valeur in sorted(sonde.get("quotas", {}).items()):
                _ligne(cle, valeur)
            _ligne("modèle sondé", sonde.get("modele"))
            _ligne("requêtes réseau de la sonde", sonde["requetes_reseau"])
            if sonde.get("erreur"):
                problemes.append(f"la sonde de quota a echoue : {sonde['erreur']}")

            # ---- Preuves existantes -----------------------------------
            _titre("EXECUTION DES PREUVES EXISTANTES (T4 -> T8)")
            for index, module in enumerate(PREUVES, start=1):
                # La file du worker est partagée : un lot abandonné par une
                # exécution précédente ferait composer à la preuve une
                # charge utile qui n'est pas la sienne. On annule donc les
                # travaux en attente des organisations synthétiques avant
                # chaque preuve.
                purge = purger_file_synthetique(session)
                session.commit()
                if purge["annules"]:
                    _ligne(f"{module} : travaux en attente annulés", purge["annules"])
                print(f"  {module} ...", flush=True)
                resultat = executer_preuve(module, index)
                rapport["preuves"].append(
                    {
                        "module": module,
                        "code_retour": resultat.code,
                        "duree_s": resultat.duree_s,
                        "journal": resultat.journal,
                        "erreurs": resultat.erreurs,
                        "verdict_present": "OK :" in resultat.sortie,
                        "requetes_reseau": resultat.requetes_reseau,
                        "appels_fournisseur_double": resultat.appels_double,
                        "heurte_quota": resultat.heurte_quota,
                        "rejeux": resultat.rejeux,
                        "historique_reutilise": "historique" in resultat.sortie,
                        "travaux_annules_avant": purge["annules"],
                        "debut": resultat.debut.isoformat() if resultat.debut else None,
                        "fin": resultat.fin.isoformat() if resultat.fin else None,
                        "sortie": resultat.sortie,
                    }
                )
                _ligne(f"{module} : code", resultat.code)
                _ligne(f"{module} : durée", f"{resultat.duree_s} s")
                _ligne(f"{module} : requêtes réseau annoncées", resultat.requetes_reseau)
                if resultat.heurte_quota:
                    _ligne(f"{module} : a heurté un quota", True)
                for erreur in resultat.erreurs:
                    problemes.append(f"{module} : {erreur}")
                if index < len(PREUVES):
                    # Le palier gratuit de Groq plafonne à 8 000 tokens par
                    # minute : la fenêtre doit être vide avant la preuve
                    # suivante. Le resserrement annoncé au 14 décembre 2026
                    # (10 requêtes par minute) est plus strict encore.
                    time.sleep(PAUSE_APPELS_S)

            # ---- Mesures ----------------------------------------------
            _titre("MESURES DE LA JOURNEE - APPELS REELS ET MESURES SIMULEES")
            mesures = mesurer_jour(session)
            rapport["mesures"] = mesures
            reels = mesures["executions_reelles"]
            simules = mesures["executions_simulees"]
            _ligne("appels réseau réels (exécutions tracées)", reels["requetes"])
            _ligne(
                "tokens entrée / sortie (réels)",
                f"{reels['tokens_entree']} / {reels['tokens_sortie']}",
            )
            _ligne("coût réel", f"{reels['cout_usd']:.9f} USD")
            _ligne(
                "latence p50 / p95 (réels)",
                f"{mesures['latence_p50_ms']} / {mesures['latence_p95_ms']} ms",
            )
            _ligne("mesures à fournisseur double (aucun appel réseau)", simules["requetes"])
            _ligne("tokens des mesures à double (factices)", simules["tokens"])
            _ligne("taux de rejet de sortie", f"{mesures['taux_rejet_sortie'] * 100:.1f} %")
            _ligne("taux de reprise humaine", f"{mesures['taux_reprise_humaine'] * 100:.1f} %")
            _ligne(
                "tokens / plafond gratuit",
                f"{mesures['consommation_tokens_pourcent_du_plafond'] * 100:.3f} %",
            )
            _ligne(
                "requêtes / plafond 100 RPD",
                f"{mesures['dimensionnement_100_requetes_jour']['taux'] * 100:.1f} %",
            )
            print("  par agent (appels réels) :")
            for agent, detail in mesures["par_agent"].items():
                print(
                    f"    {agent:<20} requêtes={detail['requetes']} "
                    f"tokens={detail['tokens']} "
                    f"p50={detail['latence_p50_ms']}ms p95={detail['latence_p95_ms']}ms "
                    f"rejets={detail['rejets']} échecs={detail['echecs']}"
                )

            # ---- Cohérence preuve par preuve ---------------------------
            #
            # Chaque preuve annonce elle-même le nombre de requêtes parties
            # vers le fournisseur et le nombre d'appels faits par son
            # fournisseur double. On le confronte aux traces : une preuve
            # qui annoncerait un appel sans trace, ou une trace sans
            # appel, ne vaudrait rien.
            _titre("COHERENCE ENTRE LES PREUVES ET LES TRACES")
            total_preuves_reelles = 0
            total_preuves_simulees = 0
            for preuve in rapport["preuves"]:
                if preuve.get("debut") is None or preuve.get("fin") is None:
                    continue
                executions = _executions_de(
                    session,
                    datetime.fromisoformat(preuve["debut"]),
                    datetime.fromisoformat(preuve["fin"]),
                )
                reelles = [ligne for ligne in executions if not _est_double(ligne)]
                simulees = [ligne for ligne in executions if _est_double(ligne)]
                annonce_reseau = int(preuve.get("requetes_reseau", 0))
                annonce_double = int(preuve.get("appels_fournisseur_double", 0))
                preuve["executions_reelles"] = len(reelles)
                preuve["executions_simulees"] = len(simulees)
                preuve["coherence"] = (
                    len(reelles) == annonce_reseau and len(simulees) == annonce_double
                )
                total_preuves_reelles += len(reelles)
                total_preuves_simulees += len(simulees)
                _ligne(f"{preuve['module']} : requêtes réseau annoncées", annonce_reseau)
                _ligne(f"{preuve['module']} : exécutions réelles tracées", len(reelles))
                _ligne(f"{preuve['module']} : appels double annoncés", annonce_double)
                _ligne(f"{preuve['module']} : exécutions simulées tracées", len(simulees))
                if not preuve["coherence"]:
                    problemes.append(
                        f"{preuve['module']} : les annonces de la preuve et les "
                        "traces d'execution ne concordent pas"
                    )
                if preuve.get("historique_reutilise"):
                    _ligne(f"{preuve['module']} : historique réutilisé (aucun appel)", True)

            requetes_sonde = int(rapport["sonde_quota"].get("requetes_reseau", 0))
            total_reseau = total_preuves_reelles + requetes_sonde
            rapport["appels_reseau"] = {
                "preuves": total_preuves_reelles,
                "sonde": requetes_sonde,
                "total": total_reseau,
                "detail_par_preuve": {
                    preuve["module"]: preuve.get("requetes_reseau", 0)
                    for preuve in rapport["preuves"]
                },
                "note": (
                    "Un appel HTTP du fournisseur correspond a une execution "
                    "tracee. La sonde de quota est un appel de mesure : elle "
                    "ne cree aucune execution tracee."
                ),
            }
            _ligne("requêtes réseau réelles (preuves + sonde)", total_reseau)
            _ligne("exécutions à fournisseur double (mesures, aucun appel)", total_preuves_simulees)

            # ---- Réversibilité -----------------------------------------
            _titre("PREUVE DE REVERSIBILITE - RETRAIT DU CONSENTEMENT IA")
            reversibilite = preuve_reversibilite(session, fournisseur, transport)
            rapport["reversibilite"] = reversibilite
            for cle in (
                "statut_apres_depot",
                "statut_apres_retrait_consentement",
                "code_erreur_apres_retrait",
                "statut_final",
                "transfert_ia_autorise_apres_retrait",
                "requetes_reseau_pendant_le_traitement",
            ):
                _ligne(cle, reversibilite[cle])
            if not reversibilite["reussi"]:
                problemes.append("la reversibilite n'est pas prouvee")

            # ---- Mode dégradé ------------------------------------------
            _titre("PREUVE DE MODE DEGRADE - CLE GROQ ABSENTE")
            degrade = preuve_mode_degrade(session, client, transport)
            rapport["mode_degrade"] = degrade
            for cle in (
                "statut_final",
                "code_erreur_final",
                "requetes_reseau",
                "repli_source",
                "repli_message",
                "repli_question_presente",
            ):
                _ligne(cle, degrade[cle])
            if not degrade["reussi"]:
                problemes.append("le mode degrade n'est pas prouve")

            # ---- Hygiène des journaux ----------------------------------
            _titre("HYGIENE DES JOURNAUX - AUCUNE DONNEE NOMINATIVE")
            violations: list[dict[str, Any]] = []
            journaux_analyses: list[str] = []
            for preuve in rapport["preuves"]:
                chemin = Path(preuve["journal"])
                if not chemin.exists():
                    problemes.append(f"journal absent : {chemin.name}")
                    continue
                journaux_analyses.append(chemin.name)
                trouvees = verifier_hygiene_journaux(
                    chemin.read_text(encoding="utf-8", errors="replace"),
                    IDENTIFIANTS_NOMINATIFS,
                )
                for trouvee in trouvees:
                    violations.append({"journal": chemin.name, **trouvee})
            rapport["hygiene_journaux"] = {
                "journaux_analyses": journaux_analyses,
                "identifiants_recherches": list(IDENTIFIANTS_NOMINATIFS),
                "violations": violations,
                "reussi": not violations,
            }
            _ligne("journaux analysés", len(journaux_analyses))
            _ligne("identifiants recherchés", len(IDENTIFIANTS_NOMINATIFS))
            _ligne("violations", len(violations))
            for violation in violations[:10]:
                _ligne("  violation", violation)
            if violations:
                problemes.append(f"{len(violations)} ligne(s) de journal nominative(s)")

            # ---- Contenu non relu --------------------------------------
            _titre("PREUVE DE CONTENU NON RELU")
            referentiel = Referentiel.charger()
            non_relu = preuve_contenu_non_relu(session, referentiel)
            rapport["contenu_non_relu"] = non_relu
            _ligne("artefacts contrôlés", non_relu["artefacts_controles"])
            _ligne("taux de reprise maximal", non_relu["taux_reprise_max"])
            _ligne(
                "contrôle négatif détecte", non_relu["controle_negatif"]["detecte_comme_relecture"]
            )
            _ligne("outils déjà connus proposés", non_relu["outils_deja_connus_proposes"])
            if not non_relu["reussi"]:
                problemes.append("la preuve de contenu non relu n'est pas satisfaite")

        # ---- Verdict ---------------------------------------------------
        _titre("VERDICT DE LA RECETTE")
        rapport["problemes"] = problemes
        rapport["verdict"] = "OK" if not problemes else "ECHEC"
        if problemes:
            for probleme in problemes:
                print(f"  PROBLEME : {probleme}")
        else:
            print(
                "  OK : preuves existantes rejouees, mesures relevees, "
                "reversibilite prouvee, mode degrade intact, journaux "
                "hygienes, contenu produit non relu."
            )
        not_ready = [b for b in rapport["blocages"] if b["etat"] == "NOT READY"]
        print(f"  Points NON SATISFAITS et declares : {len(not_ready)}")
        for blocage in not_ready:
            print(f"    - {blocage['id']} : {blocage['constat'][:90]}...")
        _ligne("horodatage de la recette", datetime.now(UTC).isoformat())

        RAPPORT.write_text(
            json.dumps(rapport, ensure_ascii=False, indent=2, default=str) + "\n",
            encoding="utf-8",
        )
        print(f"  Rapport écrit : {RAPPORT}")
        return 1 if problemes else 0
    finally:
        client.close()
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())

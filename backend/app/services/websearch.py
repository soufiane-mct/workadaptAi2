"""Recherche web pour la veille technologique : Brave Search API, puis Tavily.

Deux fournisseurs, dans un ordre **fixe** :

1. **Brave Search API** — fournisseur principal ;
2. **Tavily** — repli, sollicité seulement si Brave a échoué.

Le fournisseur `browser_search` de Groq (Exa) est **exclu** du V1 : il
ajouterait un tiers et un transfert de données supplémentaires.

Trois règles governent ce module :

- **pas de clé, pas de recherche** — sans clé configurée, la recherche est
  refusée *avant* tout appel réseau, et la veille le dit ;
- **le budget est durable** — chaque recherche réellement émise est
  enregistrée, et le décompte mensuel et quotidien se lit dans ces
  enregistrements ;
- **une source sans date ne sert à rien** — une proposition affichée doit
  porter une URL et une date ; un résultat dont la date de publication est
  inconnue est conservé avec la **date de consultation**, et il le dit.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import WebSearchRun
from app.models.enums import WebProvider, WebSearchStatus


class RechercheBloquee(Exception):
    """La recherche web ne peut pas être exécutée.

    Le code est stable : il est journalisé et renvoyé à l'interface, sans
    aucun contenu de requête.
    """

    #: Code stable de la cause du blocage.
    code: str = "RECHERCHE_BLOQUEE"

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ResultatWeb:
    """Un résultat de recherche web, normalisé.

    `date` est **toujours** renseignée : c'est la date de publication
    quand le fournisseur la donne, la date de consultation sinon.
    `date_publication` est `None` dans ce second cas : rien n'est inventé.
    """

    titre: str
    url: str
    date: str
    date_publication: str | None
    extrait: str
    fournisseur: str
    requete: str

    def en_source(self) -> dict[str, Any]:
        """Source telle qu'elle est conservée dans une proposition."""
        return {
            "url": self.url,
            "date": self.date,
            "date_publication": self.date_publication,
            "titre": self.titre,
            "type": "WEB",
        }


def fournisseur_disponible() -> WebProvider | None:
    """Fournisseur qui serait utilisé, dans l'ordre de priorité.

    `None` signifie : aucune recherche web n'est possible. C'est un état
    **normal** : le produit continue de fonctionner, et la veille le dit.
    """
    if settings.brave_api_key.strip():
        return WebProvider.BRAVE
    if settings.tavily_api_key.strip():
        return WebProvider.TAVILY
    return None


def _debut_de_journee(instant: datetime | None = None) -> datetime:
    """Début de la journée UTC, pour la fenêtre de comptage."""
    moment = instant or datetime.now(UTC)
    jour = moment.astimezone(UTC).date()
    return datetime(jour.year, jour.month, jour.day, tzinfo=UTC)


def _debut_de_mois(instant: datetime | None = None) -> datetime:
    """Début du mois UTC, pour la fenêtre de comptage."""
    moment = (instant or datetime.now(UTC)).astimezone(UTC)
    return datetime(moment.year, moment.month, 1, tzinfo=UTC)


def consommation(session: Session, *, instant: datetime | None = None) -> dict[str, int]:
    """Consommation réelle de recherches web, lue dans les exécutions."""
    jour = session.scalar(
        select(func.count(WebSearchRun.id)).where(
            WebSearchRun.at >= _debut_de_journee(instant),
            WebSearchRun.statut != WebSearchStatus.BLOCKED,
        )
    )
    mois = session.scalar(
        select(func.count(WebSearchRun.id)).where(
            WebSearchRun.at >= _debut_de_mois(instant),
            WebSearchRun.statut != WebSearchStatus.BLOCKED,
        )
    )
    return {"jour": int(jour or 0), "mois": int(mois or 0)}


def etat(session: Session) -> dict[str, Any]:
    """État de la recherche web, pour l'interface et les contrôles."""
    fournisseur = fournisseur_disponible()
    compte = consommation(session)
    return {
        "fournisseur": fournisseur.value if fournisseur else None,
        "disponible": fournisseur is not None,
        "requetes_jour": compte["jour"],
        "requetes_mois": compte["mois"],
        "plafond_jour": settings.web_daily_request_budget,
        "plafond_mois": settings.web_monthly_request_budget,
    }


def _journaliser(
    session: Session,
    *,
    provider: WebProvider,
    requete: str,
    statut: WebSearchStatus,
    resultats: int = 0,
    code_erreur: str | None = None,
    instant: datetime | None = None,
) -> None:
    """Enregistre une recherche : c'est la trace du budget."""
    session.add(
        WebSearchRun(
            provider=provider,
            requete=requete[:512],
            statut=statut,
            resultats=resultats,
            code_erreur=code_erreur,
            at=instant or datetime.now(UTC),
        )
    )


def _date_iso(valeur: Any) -> str | None:
    """Lit une date de publication, si elle est exploitable."""
    if not isinstance(valeur, str) or not valeur.strip():
        return None
    texte = valeur.strip()
    try:
        moment = datetime.fromisoformat(texte.replace("Z", "+00:00"))
    except ValueError:
        try:
            moment = datetime.strptime(texte[:10], "%Y-%m-%d")
        except ValueError:
            return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).date().isoformat()


def _resultats_brave(donnees: Any, requete: str, maximum: int) -> list[ResultatWeb]:
    """Normalise une réponse Brave Search."""
    if not isinstance(donnees, dict):
        return []
    brut = donnees.get("web")
    liste = brut.get("results") if isinstance(brut, dict) else None
    if not isinstance(liste, list):
        return []
    consultation = datetime.now(UTC).date().isoformat()
    resultats: list[ResultatWeb] = []
    for item in liste[:maximum]:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not url.startswith(("http://", "https://")):
            continue
        publication = _date_iso(item.get("page_age")) or _date_iso(item.get("age"))
        resultats.append(
            ResultatWeb(
                titre=str(item.get("title") or url).strip(),
                url=url,
                date=publication or consultation,
                date_publication=publication,
                extrait=str(item.get("description") or "").strip(),
                fournisseur=WebProvider.BRAVE.value,
                requete=requete,
            )
        )
    return resultats


def _resultats_tavily(donnees: Any, requete: str, maximum: int) -> list[ResultatWeb]:
    """Normalise une réponse Tavily."""
    if not isinstance(donnees, dict):
        return []
    liste = donnees.get("results")
    if not isinstance(liste, list):
        return []
    consultation = datetime.now(UTC).date().isoformat()
    resultats: list[ResultatWeb] = []
    for item in liste[:maximum]:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not url.startswith(("http://", "https://")):
            continue
        publication = _date_iso(item.get("published_date"))
        resultats.append(
            ResultatWeb(
                titre=str(item.get("title") or url).strip(),
                url=url,
                date=publication or consultation,
                date_publication=publication,
                extrait=str(item.get("content") or "").strip(),
                fournisseur=WebProvider.TAVILY.value,
                requete=requete,
            )
        )
    return resultats


def _appeler(
    client: httpx.Client,
    provider: WebProvider,
    requete: str,
    maximum: int,
) -> list[ResultatWeb]:
    """Émet une recherche chez un fournisseur et normalise sa réponse."""
    if provider == WebProvider.BRAVE:
        reponse = client.get(
            settings.brave_base_url,
            params={"q": requete, "count": max(1, maximum)},
            headers={
                "Accept": "application/json",
                "X-Subscription-Token": settings.brave_api_key.strip(),
            },
            timeout=settings.web_timeout_s,
        )
        if reponse.status_code != 200:
            raise RechercheBloquee(
                f"Le fournisseur de recherche a refusé la requête ({reponse.status_code}).",
                code="ERREUR_FOURNISSEUR",
            )
        return _resultats_brave(reponse.json(), requete, maximum)

    reponse = client.post(
        settings.tavily_base_url,
        json={
            "api_key": settings.tavily_api_key.strip(),
            "query": requete,
            "max_results": max(1, maximum),
            "search_depth": "basic",
            "include_answer": False,
        },
        headers={"Accept": "application/json", "Content-Type": "application/json"},
        timeout=settings.web_timeout_s,
    )
    if reponse.status_code != 200:
        raise RechercheBloquee(
            f"Le fournisseur de repli a refusé la requête ({reponse.status_code}).",
            code="ERREUR_FOURNISSEUR",
        )
    return _resultats_tavily(reponse.json(), requete, maximum)


def chercher(
    session: Session,
    requetes: list[str],
    *,
    client: httpx.Client | None = None,
    instant: datetime | None = None,
) -> list[ResultatWeb]:
    """Cherche sur le web et renvoie les résultats normalisés.

    Le flux est **fail-closed** :

    - sans clé, rien n'est envoyé et une `RechercheBloquee` est levée ;
    - budget atteint, rien n'est envoyé non plus ;
    - un fournisseur en erreur est **essayé une fois**, puis le repli est
      sollicité ; si les deux échouent, l'erreur est remontée et la
      recherche est enregistrée en échec.

    Chaque tentative est enregistrée : le budget se lit dans ces lignes.
    """
    if not fournisseur_disponible():
        raise RechercheBloquee(
            "Aucune recherche web n'est possible : aucune clé de fournisseur n'est configurée.",
            code="CLE_ABSENTE",
        )

    compte = consommation(session, instant=instant)
    if compte["jour"] >= settings.web_daily_request_budget:
        raise RechercheBloquee(
            "Le budget quotidien de recherches web est atteint.",
            code="BUDGET_JOUR_ATTEINT",
        )
    if compte["mois"] >= settings.web_monthly_request_budget:
        raise RechercheBloquee(
            "Le budget mensuel de recherches web est atteint.",
            code="BUDGET_MOIS_ATTEINT",
        )

    utiles = [r.strip() for r in requetes if r and r.strip()]
    if not utiles:
        raise RechercheBloquee(
            "Aucune requête de recherche n'a été fournie.",
            code="REQUETE_ABSENTE",
        )
    utiles = utiles[: max(1, settings.watch_max_queries_per_run)]

    client_propre = client is None
    http = client or httpx.Client(timeout=settings.web_timeout_s)
    resultats: list[ResultatWeb] = []
    try:
        for requete in utiles:
            for provider in (WebProvider.BRAVE, WebProvider.TAVILY):
                if provider == WebProvider.BRAVE and not settings.brave_api_key.strip():
                    continue
                if provider == WebProvider.TAVILY and not settings.tavily_api_key.strip():
                    continue
                try:
                    trouves = _appeler(http, provider, requete, settings.web_results_per_query)
                except RechercheBloquee as erreur:
                    _journaliser(
                        session,
                        provider=provider,
                        requete=requete,
                        statut=WebSearchStatus.FAILED,
                        code_erreur=erreur.code,
                        instant=instant,
                    )
                    session.flush()
                    continue
                _journaliser(
                    session,
                    provider=provider,
                    requete=requete,
                    statut=WebSearchStatus.SUCCESS,
                    resultats=len(trouves),
                    instant=instant,
                )
                session.flush()
                resultats.extend(trouves)
                break
    finally:
        if client_propre:
            http.close()

    if not resultats:
        raise RechercheBloquee(
            "Les fournisseurs de recherche n'ont renvoyé aucun résultat.",
            code="AUCUN_RESULTAT",
        )
    return resultats


def fenetre_jours() -> int:
    """Âge maximal d'une source web retenue, en jours."""
    return max(int(settings.web_max_source_age_days), 1)


def source_trop_ancienne(source: dict[str, Any], *, instant: datetime | None = None) -> bool:
    """Vrai si une source est plus ancienne que la fenêtre retenue."""
    moment = instant or datetime.now(UTC)
    publication = source.get("date_publication") or source.get("date")
    if not isinstance(publication, str) or not publication.strip():
        return False
    try:
        jour = datetime.strptime(publication[:10], "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError:
        return False
    return jour < moment - timedelta(days=fenetre_jours())

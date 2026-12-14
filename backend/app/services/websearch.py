"""Recherche web pour la veille technologique : registres publics, Brave, Tavily.

Trois fournisseurs, dans un ordre **fixe** :

1. **Registres publics** (`npm`, `pypi`, `GitHub`) — fournisseur **sans clé** ;
2. **Brave Search API** — fournisseur principal de recherche ;
3. **Tavily** — repli, sollicité seulement si Brave a échoué.

Le fournisseur `browser_search` de Groq (Exa) est **exclu** du V1 : il
ajouterait un tiers et un transfert de données supplémentaires.

Pourquoi un fournisseur sans clé existe : la veille doit produire des
**exigences de marché sourcées** même quand aucun budget de recherche n'a
été acheté. Les registres publics sont des sources **réelles** — une
version publiée, à une date de publication réelle, à une URL réelle — et
elles ne demandent ni compte, ni secret, ni quota. Elles ne remplacent pas
un moteur de recherche : elles ne devinent pas une adresse, elles publient
l'état courant d'un paquet ou d'un dépôt. C'est exactement ce qu'il faut
pour établir « quelle est la version du monde aujourd'hui ».

Trois règles governent ce module :

- **pas de clé, pas de recherche par mot-clé** — sans clé configurée, la
  recherche par mot-clé est refusée *avant* tout appel réseau ; les
  registres publics restent disponibles et le disent ;
- **le budget est durable** — chaque recherche réellement émise est
  enregistrée, et le décompte mensuel et quotidien se lit dans ces
  enregistrements ;
- **une source sans date ne sert à rien** — une proposition affichée doit
  porter une URL et une date ; un résultat dont la date de publication est
  inconnue est conservé avec la **date de consultation**, et il le dit.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import WebSearchRun
from app.models.enums import WebProvider, WebSearchStatus


#: Préfixes des requêtes adressées aux registres publics.
#:
#: Le préfixe est **explicite** : le serveur choisit quelle source
#: interroger pour quelle compétence. Un registre ne devine pas une
#: adresse à partir d'un mot-clé ; il répond sur un paquet ou un dépôt
#: nommé. C'est ce qui garantit que la source obtenue est réelle et
#: reproductible, et non un résultat de moteur de recherche qu'on ne peut
#: pas refaire.
PREFIXES_REGISTRE = ("npm:", "pypi:", "github:")

#: Expression d'un nom de paquet npm.
#:
#: npm accepte les paquets **portés** (`@angular/core`) : la portée est
#: séparée par une barre oblique, et c'est la seule barre oblique admise.
_NOM_NPM = re.compile(r"^(@[A-Za-z0-9][A-Za-z0-9._-]{0,60}/)?[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")

#: Expression d'un nom de paquet PyPI.
_NOM_PYPI = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")

#: Expression d'un dépôt GitHub `propriétaire/dépôt`.
_DEPOT_GITHUB = re.compile(r"^[A-Za-z0-9_.-]{1,80}/[A-Za-z0-9_.-]{1,100}$")

#: En-têtes envoyés aux registres publics. L'agent de contact est exigé par
#: l'API npm et par l'API GitHub ; il n'identifie personne.
_ENTETES_REGISTRE = {
    "Accept": "application/json",
    "User-Agent": "workadapt-veille/1.0 (+https://workadapt.local)",
}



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
            "fournisseur": self.fournisseur,
        }


def fournisseur_disponible() -> WebProvider | None:
    """Fournisseur qui serait utilisé, dans l'ordre de priorité.

    `None` signifie : aucune recherche web n'est possible. C'est un état
    **normal** : le produit continue de fonctionner, et la veille le dit.

    Les registres publics sont **toujours** disponibles : ils ne demandent
    ni clé ni compte. C'est pourquoi une recherche par mot-clé reste
    impossible sans Brave ni Tavily, alors que la consultation d'un
    registre — elle — reste possible.
    """
    if settings.brave_api_key.strip():
        return WebProvider.BRAVE
    if settings.tavily_api_key.strip():
        return WebProvider.TAVILY
    return WebProvider.REGISTRES


def recherche_par_mot_cle_disponible() -> bool:
    """Vrai si une recherche **par mot-clé** est possible.

    C'est la distinction que l'interface doit faire : les registres
    publics répondent sur un paquet ou un dépôt nommé, pas sur une
    question ouverte. Les deux choses sont réelles ; elles ne se
    confondent pas.
    """
    return bool(settings.brave_api_key.strip() or settings.tavily_api_key.strip())


def _registre_gere(requete: str) -> str | None:
    """Registre qu'une requête désigne, si elle en désigne un.

    `npm:docker` → `npm` ; `pypi:fastapi` → `pypi` ;
    `github:kubernetes/kubernetes` → `github`. Une requête sans préfixe
    n'est adressée à aucun registre : elle n'est pas une erreur, elle
    n'est simplement pas de ce fournisseur.
    """
    texte = (requete or "").strip()
    for prefixe in PREFIXES_REGISTRE:
        if texte.lower().startswith(prefixe):
            return prefixe[:-1]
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
        "mot_cle_disponible": recherche_par_mot_cle_disponible(),
        "registres_disponibles": True,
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


def _source_registre(
    *,
    titre: str,
    url: str,
    publication: str | None,
    extrait: str,
    requete: str,
) -> ResultatWeb:
    """Construit un résultat de registre, daté.

    La date de publication est celle **du registre** quand elle existe ;
    sinon la date de consultation est employée, et `date_publication`
    reste `None` : rien n'est inventé.
    """
    consultation = datetime.now(UTC).date().isoformat()
    return ResultatWeb(
        titre=titre[:255],
        url=url,
        date=publication or consultation,
        date_publication=publication,
        extrait=extrait.strip()[:2_000],
        fournisseur=WebProvider.REGISTRES.value,
        requete=requete,
    )


def _resultats_npm(client: httpx.Client, paquet: str, requete: str) -> list[ResultatWeb]:
    """Version courante publiée d'un paquet npm, avec sa date de publication.

    Le registre npm publie la date de dernière modification du paquet :
    c'est elle qui est retenue comme date de publication. La page du
    paquet est l'URL conservée — elle est vérifiable par un tiers.
    """
    if not _NOM_NPM.match(paquet):
        return []
    url = f"https://registry.npmjs.org/{paquet}"
    reponse = client.get(
        url,
        headers={**_ENTETES_REGISTRE, "Accept": "application/vnd.npm.install-v1+json"},
        timeout=settings.web_timeout_s,
        follow_redirects=True,
    )
    if reponse.status_code != 200:
        raise RechercheBloquee(
            f"Le registre npm a refusé la requête ({reponse.status_code}).",
            code="ERREUR_FOURNISSEUR",
        )
    donnees = reponse.json()
    if not isinstance(donnees, dict):
        return []
    etiquettes = donnees.get("dist-tags")
    version = ""
    if isinstance(etiquettes, dict):
        version = str(etiquettes.get("latest") or "").strip()
    publication = _date_iso(donnees.get("modified"))
    description = ""
    versions = donnees.get("versions")
    if isinstance(versions, dict) and isinstance(versions.get(version), dict):
        description = str(versions[version].get("description") or "")
    if not version:
        return []
    extrait = f"Version npm courante : {version}."
    if description:
        extrait += f" {description}"
    return [
        _source_registre(
            titre=f"{paquet} {version} (npm)",
            url=f"https://www.npmjs.com/package/{paquet}",
            publication=publication,
            extrait=extrait,
            requete=requete,
        )
    ]


def _resultats_pypi(client: httpx.Client, paquet: str, requete: str) -> list[ResultatWeb]:
    """Version courante publiée sur PyPI, avec sa date de publication.

    PyPI expose la date de **téléversement** de la version courante :
    c'est la date de publication réelle du paquet.
    """
    if not _NOM_PYPI.match(paquet):
        return []
    url = f"https://pypi.org/pypi/{paquet}/json"
    reponse = client.get(
        url,
        headers=_ENTETES_REGISTRE,
        timeout=settings.web_timeout_s,
        follow_redirects=True,
    )
    if reponse.status_code != 200:
        raise RechercheBloquee(
            f"Le registre PyPI a refusé la requête ({reponse.status_code}).",
            code="ERREUR_FOURNISSEUR",
        )
    donnees = reponse.json()
    if not isinstance(donnees, dict):
        return []
    info = donnees.get("info")
    if not isinstance(info, dict):
        return []
    version = str(info.get("version") or "").strip()
    if not version:
        return []
    publication = None
    versions = donnees.get("releases")
    if isinstance(versions, dict):
        fichiers = versions.get(version)
        if isinstance(fichiers, list) and fichiers:
            premier = fichiers[0]
            if isinstance(premier, dict):
                publication = _date_iso(premier.get("upload_time_iso_8601"))
    resume = str(info.get("summary") or "").strip()
    extrait = f"Version PyPI courante : {version}."
    if resume:
        extrait += f" {resume}"
    return [
        _source_registre(
            titre=f"{paquet} {version} (PyPI)",
            url=f"https://pypi.org/project/{paquet}/",
            publication=publication,
            extrait=extrait,
            requete=requete,
        )
    ]


def _resultats_github_atom(client: httpx.Client, depot: str, requete: str) -> list[ResultatWeb]:
    """Dernière version publiée d'un dépôt GitHub, lue dans son flux Atom.

    L'API GitHub limite le débit des appels **anonymes** : une réponse trop
    fréquente, elle refuse. Le flux Atom des versions (`releases.atom`) est
    public, stable, et n'est pas soumis à cette limite : c'est donc le
    **repli** du dépôt, et non sa source unique.

    Le flux donne la version, son adresse et sa date de publication. La
    page du dépôt, elle, n'est pas lue ici : elle ne fait que répéter ce
    que le flux dit déjà.
    """
    if not _DEPOT_GITHUB.match(depot):
        return []
    url = f"https://github.com/{depot}/releases.atom"
    reponse = client.get(
        url,
        headers=_ENTETES_REGISTRE,
        timeout=settings.web_timeout_s,
        follow_redirects=True,
    )
    if reponse.status_code != 200:
        return []
    corps = reponse.text
    entree = corps.split("<entry>", 1)[-1].split("</entry>", 1)[0]
    if not entree:
        return []
    version = ""
    for balise in ("<title>", "<id>"):
        if balise in entree:
            version = entree.split(balise, 1)[1].split("</", 1)[0].strip()
            if version:
                break
    adresse = ""
    if "<link" in entree:
        fragment = entree.split("<link", 1)[1]
        if 'href="' in fragment:
            adresse = fragment.split('href="', 1)[1].split('"', 1)[0].strip()
    publication = ""
    for balise in ("<updated>", "<published>"):
        if balise in entree:
            publication = entree.split(balise, 1)[1].split("</", 1)[0].strip()
            if publication:
                break
    if not version:
        return []
    if not adresse:
        adresse = f"https://github.com/{depot}/releases/latest"
    return [
        _source_registre(
            titre=f"{depot} {version}",
            url=adresse,
            publication=_date_iso(publication),
            extrait=f"Dernière version publiée : {version}.",
            requete=requete,
        )
    ]


def _resultats_github(client: httpx.Client, depot: str, requete: str) -> list[ResultatWeb]:
    """Dernière version publiée d'un dépôt GitHub, et son état courant.

    Deux sources sont produites : la **version publiée** (avec sa date de
    publication) et la **page du dépôt** (avec sa dernière activité). Les
    deux sont vérifiables et datées.

    L'API GitHub est interrogée **d'abord**. Si elle refuse — c'est
    notamment le cas quand le débit des appels anonymes est atteint — le
    flux Atom du dépôt prend le relais : la veille ne perd pas sa source
    pour autant, et elle reste **réellement** sourcée.
    """
    if not _DEPOT_GITHUB.match(depot):
        return []
    entetes = {**_ENTETES_REGISTRE, "Accept": "application/vnd.github+json"}
    resultats: list[ResultatWeb] = []

    reponse = client.get(
        f"https://api.github.com/repos/{depot}/releases/latest",
        headers=entetes,
        timeout=settings.web_timeout_s,
        follow_redirects=True,
    )
    if reponse.status_code == 200:
        donnees = reponse.json()
        if isinstance(donnees, dict):
            version = str(donnees.get("tag_name") or donnees.get("name") or "").strip()
            url = str(donnees.get("html_url") or f"https://github.com/{depot}/releases").strip()
            publication = _date_iso(donnees.get("published_at"))
            corps = str(donnees.get("body") or "").strip()
            if version:
                extrait = f"Dernière version publiée : {version}."
                if corps:
                    extrait += f" {corps[:800]}"
                resultats.append(
                    _source_registre(
                        titre=f"{depot} {version}",
                        url=url,
                        publication=publication,
                        extrait=extrait,
                        requete=requete,
                    )
                )

    reponse = client.get(
        f"https://api.github.com/repos/{depot}",
        headers=entetes,
        timeout=settings.web_timeout_s,
        follow_redirects=True,
    )
    if reponse.status_code == 200:
        donnees = reponse.json()
        if isinstance(donnees, dict):
            description = str(donnees.get("description") or "").strip()
            sujets = donnees.get("topics")
            liste_sujets = ", ".join(str(s) for s in sujets) if isinstance(sujets, list) else ""
            publication = _date_iso(donnees.get("pushed_at"))
            extrait = ""
            if description:
                extrait += description
            if liste_sujets:
                extrait += (f" " if extrait else "") + f"Technologies déclarées : {liste_sujets}."
            if extrait:
                resultats.append(
                    _source_registre(
                        titre=f"{depot} — dépôt public",
                        url=f"https://github.com/{depot}",
                        publication=publication,
                        extrait=extrait,
                        requete=requete,
                    )
                )

    if not resultats:
        # L'API a refusé (débit anonyme atteint, dépôt sans version
        # publiée) : le flux Atom du dépôt prend le relais. Il est public,
        # et il donne la même information — la version publiée.
        resultats = _resultats_github_atom(client, depot, requete)
    return resultats


def _resultats_registres(client: httpx.Client, requete: str, maximum: int) -> list[ResultatWeb]:
    """Interroge le registre public désigné par la requête.

    La requête doit porter son préfixe (`npm:`, `pypi:`, `github:`) :
    c'est le serveur qui choisit la source, et une source choisie se
    refait à l'identique.
    """
    registre = _registre_gere(requete)
    if registre is None:
        return []
    cible = requete.split(":", 1)[1].strip()
    if registre == "npm":
        trouves = _resultats_npm(client, cible, requete)
    elif registre == "pypi":
        trouves = _resultats_pypi(client, cible, requete)
    else:
        trouves = _resultats_github(client, cible, requete)
    return trouves[: max(1, maximum)]


def _appeler(
    client: httpx.Client,
    provider: WebProvider,
    requete: str,
    maximum: int,
) -> list[ResultatWeb]:
    """Émet une recherche chez un fournisseur et normalise sa réponse."""
    if provider == WebProvider.REGISTRES:
        trouves = _resultats_registres(client, requete, maximum)
        if not trouves:
            raise RechercheBloquee(
                "Le registre public désigné n'a rien renvoyé pour cette requête.",
                code="AUCUN_RESULTAT",
            )
        return trouves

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

    - une recherche par mot-clé sans clé est refusée *avant* tout appel
      réseau, et la veille le dit ;
    - budget atteint, rien n'est envoyé non plus ;
    - un fournisseur en erreur est **essayé une fois**, puis le repli est
      sollicité ; si tous échouent, l'erreur est remontée et la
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

    # Une requête **par mot-clé** sans clé de fournisseur est refusée
    # *avant* tout appel réseau : elle ne peut pas aboutir, et le dire
    # franchement vaut mieux qu'un appel inutile au compte du fournisseur.
    # Les requêtes adressées à un registre public, elles, sont servies.
    if not recherche_par_mot_cle_disponible():
        for requete in utiles:
            if _registre_gere(requete) is None:
                raise RechercheBloquee(
                    "Aucune recherche par mot-clé n'est possible : aucune clé "
                    "de fournisseur n'est configurée.",
                    code="CLE_ABSENTE",
                )

    client_propre = client is None
    http = client or httpx.Client(timeout=settings.web_timeout_s)
    resultats: list[ResultatWeb] = []
    try:
        for requete in utiles:
            for provider in (WebProvider.BRAVE, WebProvider.TAVILY, WebProvider.REGISTRES):
                if provider == WebProvider.BRAVE and not settings.brave_api_key.strip():
                    continue
                if provider == WebProvider.TAVILY and not settings.tavily_api_key.strip():
                    continue
                if provider == WebProvider.REGISTRES and _registre_gere(requete) is None:
                    # Cette requête n'est adressée à aucun registre : ce
                    # n'est pas un échec, c'est une requête d'un autre
                    # type. Elle n'est pas journalisée comme une erreur.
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

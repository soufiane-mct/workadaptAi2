"""Catalogue versionné des outils : correspondance explicite vers les compétences.

Avant ce module, la correspondance outil → compétence était une constante
Python de 27 entrées. Deux conséquences ont été constatées pendant la
recette réelle :

- la forme « CI/CD » — 14 occurrences dans le cahier des charges d'un
  collaborateur réel — ne correspondait à aucune clé : le document citait
  l'outil et le serveur l'ignorait ;
- six outils fréquemment cités (VS Code, Chrome, Terminal, n8n, PostgreSQL,
  Spring Boot) ne mappaient vers aucune compétence, sans que rien ne dise
  qu'ils étaient connus.

Ce module remplace la constante par un **fichier versionné**,
`app/data/outils.json`, chargé une seule fois par processus. Il distingue
deux familles, et jamais une seule :

- `suivies` : l'outil est explicitement rattaché à une compétence suivie
  (Docker, CI/CD, Git, Angular, Tests, Kubernetes) ;
- `catalogue` : l'outil est **connu du produit**, mais aucune compétence
  suivie ne lui correspond. Il est alors tracé comme **proposition de
  catalogue**, à revoir humainement — jamais rattaché par approximation à
  une compétence qui « ressemble ».

La règle reste inchangée : une correspondance implicite resterait une
supposition, et une supposition ne peut pas créer un niveau.

Depuis le lot T8, le catalogue est **versionné en base** : le fichier
embarqué est la version initiale, et chaque proposition approuvée par un
humain produit une **nouvelle version**, conservée avec son empreinte. Le
catalogue effectif est donc relu périodiquement, et les analyses citent la
version qu'elles ont utilisée.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Any

from sqlalchemy import select

#: Fichier de catalogue, versionné avec le code.
CHEMIN = Path(__file__).resolve().parent.parent / "data" / "outils.json"

#: Délai maximal entre deux relectures du catalogue en base, en secondes.
#:
#: Le catalogue change peu, mais il change : une approbation doit se voir
#: sans attendre un redémarrage du service.
DELAI_RAFRAICHISSEMENT_S = 30.0


class CatalogueInvalide(Exception):
    """Le catalogue des outils est illisible ou incohérent."""


@dataclass(frozen=True)
class Proposition:
    """Outil connu du produit, sans compétence suivie correspondante.

    C'est une **proposition**, jamais une compétence : elle n'est publiée
    qu'après revue humaine, et elle ne modifie aucun niveau.
    """

    terme: str
    libelle: str
    famille: str


class CorrespondancesVivantes(Mapping[str, str]):
    """Vue **dynamique** des correspondances du catalogue courant.

    Une correspondance figée au chargement du module deviendrait fausse
    dès la première approbation : l'analyse, la collecte et la lecture de
    CV doivent suivre la version en vigueur. Cette vue délègue donc au
    catalogue courant à chaque accès.
    """

    def __getitem__(self, cle: str) -> str:
        return catalogue_courant().correspondances[cle]

    def __iter__(self) -> Iterator[str]:
        return iter(catalogue_courant().correspondances)

    def __len__(self) -> int:
        return len(catalogue_courant().correspondances)

    def __repr__(self) -> str:  # pragma: no cover - confort de lecture
        return f"<CorrespondancesVivantes {len(self)} entrées>"


#: État du catalogue courant, en mémoire.
@dataclass(frozen=True)
class _Etat:
    """Contenu effectif du catalogue et ses métadonnées.

    `contenu` est un **dictionnaire ordinaire**, et non une vue en lecture
    seule : c'est ce qui permet de le sérialiser tel quel pour le
    published une version, et de calculer son empreinte. Les tables
    dérivées (`correspondances`, `propositions`), elles, sont en lecture
    seule : ce sont elles que les modules lisent.
    """

    contenu: dict[str, Any]
    correspondances: Mapping[str, str]
    propositions: Mapping[str, Proposition]
    version: str
    sha256: str
    maj_le: float
    erreur: str | None = None


def _lire() -> dict[str, Any]:
    """Charge et valide le catalogue depuis le disque."""
    try:
        brut = json.loads(CHEMIN.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as erreur:
        raise CatalogueInvalide(
            f"Le catalogue des outils n'a pas pu être lu : {CHEMIN.name}."
        ) from erreur
    if not isinstance(brut, dict):
        raise CatalogueInvalide("Le catalogue des outils doit être un objet JSON.")
    for cle in ("version", "suivies", "catalogue"):
        if cle not in brut:
            raise CatalogueInvalide(f"Le catalogue des outils est incomplet : « {cle} » absent.")
    return brut


def _valider(contenu: Mapping[str, Any]) -> None:
    """Vérifie la structure d'un contenu de catalogue."""
    for cle in ("version", "suivies", "catalogue"):
        if cle not in contenu:
            raise CatalogueInvalide(f"Le catalogue des outils est incomplet : « {cle} » absent.")
    if not isinstance(contenu["suivies"], dict) or not isinstance(contenu["catalogue"], dict):
        raise CatalogueInvalide("Le catalogue des outils doit contenir deux tables d'objets.")


def _canonique(contenu: Mapping[str, Any]) -> str:
    """Forme canonique d'un contenu de catalogue.

    La forme canonique est **stable** : clés triées, séparateurs normaux,
    accents conservés. Deux contenus qui ne diffèrent que par l'ordre de
    leurs clés ont donc la même empreinte.
    """
    return json.dumps(
        {str(cle): valeur for cle, valeur in contenu.items()},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _empreinte(contenu: Mapping[str, Any]) -> str:
    """Empreinte SHA-256 du contenu canonique."""
    return hashlib.sha256(_canonique(contenu).encode("utf-8")).hexdigest()


def _construire(contenu: Mapping[str, Any]) -> tuple[Mapping[str, str], Mapping[str, Proposition]]:
    """Construit les deux tables du catalogue, en lecture seule."""
    table: dict[str, str] = {}
    for terme, code in contenu["suivies"].items():
        cle = str(terme).strip().lower()
        valeur = str(code).strip().lower()
        if not cle or not valeur:
            raise CatalogueInvalide("Le catalogue des outils contient une correspondance vide.")
        table[cle] = valeur

    connues: dict[str, Proposition] = {}
    for terme, details in contenu["catalogue"].items():
        cle = str(terme).strip().lower()
        if not cle:
            raise CatalogueInvalide("Le catalogue des outils contient une proposition sans terme.")
        libelle = str((details or {}).get("libelle") or cle)
        famille = str((details or {}).get("famille") or "Autre")
        connues[cle] = Proposition(terme=cle, libelle=libelle, famille=famille)

    return MappingProxyType(table), MappingProxyType(connues)


def _etat_initial() -> _Etat:
    """État initial : le catalogue embarqué."""
    contenu = _lire()
    correspondances, propositions = _construire(contenu)
    return _Etat(
        contenu=dict(contenu),
        correspondances=correspondances,
        propositions=propositions,
        version=str(contenu["version"]),
        sha256=_empreinte(contenu),
        maj_le=0.0,
    )


#: Catalogue courant, en mémoire. Il est remplacé à chaque relecture.
_ETAT: _Etat = _etat_initial()


def catalogue_courant() -> _Etat:
    """État courant du catalogue."""
    return _ETAT


def _remplacer(contenu: Mapping[str, Any], *, erreur: str | None = None) -> None:
    """Remplace le catalogue courant par un nouveau contenu."""
    global _ETAT
    correspondances, propositions = _construire(contenu)
    _ETAT = _Etat(
        contenu=dict(contenu),
        correspondances=correspondances,
        propositions=propositions,
        version=str(contenu.get("version") or ""),
        sha256=_empreinte(contenu),
        maj_le=time.monotonic(),
        erreur=erreur,
    )


def correspondances() -> Mapping[str, str]:
    """Correspondances explicites outil → compétence suivie.

    La table est en lecture seule : elle est lue par l'analyse, la
    collecte et la lecture de CV, et aucune de ces voies ne doit pouvoir
    la modifier à l'exécution.
    """
    return _ETAT.correspondances


def propositions() -> Mapping[str, Proposition]:
    """Outils connus du produit, sans compétence suivie correspondante."""
    return _ETAT.propositions


def correspondances_vivantes() -> CorrespondancesVivantes:
    """Vue dynamique des correspondances, pour les modules qui les lisent."""
    return CorrespondancesVivantes()


def version() -> str:
    """Version du catalogue en vigueur."""
    return _ETAT.version


def mis_a_jour_le() -> str:
    """Date de dernière mise à jour déclarée dans le catalogue."""
    return str(_ETAT.contenu.get("updatedAt") or "")


def empreinte() -> str:
    """Empreinte SHA-256 du catalogue en vigueur."""
    return _ETAT.sha256


def code_pour(outil: str) -> str | None:
    """Compétence suivie correspondant à un outil, ou `None`.

    La recherche est **exacte** sur le terme normalisé : « CI/CD », « CICD »
    et « CI CD » sont trois écritures distinctes du catalogue, toutes
    explicitement rattachées à la compétence CI/CD.
    """
    nom = (outil or "").strip().lower()
    if not nom:
        return None
    return correspondances().get(nom)


def proposition_pour(outil: str) -> Proposition | None:
    """Proposition de catalogue correspondant à un outil, ou `None`."""
    nom = (outil or "").strip().lower()
    if not nom:
        return None
    return propositions().get(nom)


def est_outil_catalogue(outil: str) -> bool:
    """Vrai si l'outil est connu du produit, suivi ou en proposition."""
    nom = (outil or "").strip().lower()
    if not nom:
        return False
    return nom in correspondances() or nom in propositions()


# --------------------------------------------------------------------------
# Versionnement
# --------------------------------------------------------------------------


def _version_suivante(version: str) -> str:
    """Version suivante d'un catalogue versionné.

    Une version sémantique est incrémentée **en mineure** : l'ajout d'un
    outil n'est pas un changement cassant. Une version non sémantique
    reçoit un suffixe, pour rester lisible et unique.
    """
    morceaux = version.strip().split(".")
    if len(morceaux) == 3 and all(m.isdigit() for m in morceaux):
        majeur, mineur, correctif = (int(m) for m in morceaux)
        return f"{majeur}.{mineur + 1}.0"
    return f"{version.strip() or '0'}.1"


def rafraichir(session: Any, *, force: bool = False) -> bool:
    """Relit le catalogue en base et le met en service s'il a changé.

    Le catalogue en base est la source de vérité dès qu'il existe une
    version. Le fichier embarqué reste la version initiale : il sert
    quand la table est vide, et il est la référence de comparaison.

    La relecture est **par palier** : au plus une fois toutes les
    `DELAI_RAFRAICHISSEMENT_S` secondes, sauf relecture forcée. Une
    version illisible **ne remplace pas** le catalogue en service : elle
    est signalée, et le catalogue précédent continue de faire foi.
    """
    maintenant = time.monotonic()
    if not force and _ETAT.maj_le and (maintenant - _ETAT.maj_le) < DELAI_RAFRAICHISSEMENT_S:
        return False

    from app.models import CatalogueVersion

    try:
        ligne = session.scalar(
            select(CatalogueVersion).order_by(CatalogueVersion.created_at.desc()).limit(1)
        )
    except Exception as erreur:  # pragma: no cover - base indisponible
        _remplacer(_ETAT.contenu, erreur=f"catalogue illisible : {erreur}")
        return False

    if ligne is None:
        # Aucune version en base : le fichier embarqué fait foi.
        if _ETAT.sha256 != _empreinte(_lire()):
            _remplacer(_lire())
        else:
            _remplacer(_ETAT.contenu)
        return True

    contenu = ligne.contenu or {}
    try:
        _valider(contenu)
    except CatalogueInvalide as erreur:
        _remplacer(_ETAT.contenu, erreur=str(erreur))
        return False

    if _empreinte(contenu) == _ETAT.sha256:
        _remplacer(contenu)
        return False

    _remplacer(contenu)
    return True


def appliquer_proposition(
    session: Any,
    *,
    outil: str,
    libelle: str,
    famille: str,
    code_competence: str | None = None,
    proposal_id: Any = None,
    note: str | None = None,
) -> str:
    """Publie une proposition approuvée et produit une **nouvelle version**.

    C'est le serveur qui publie, et seulement après une décision humaine
    tracée. L'agent n'a aucun accès à cette fonction.

    Le contenu publié est le catalogue courant **plus** l'outil approuvé.
    L'ancienne version n'est pas modifiée : elle reste dans l'historique,
    avec son empreinte.
    """
    from app.models import CatalogueVersion

    rafraichir(session, force=True)
    contenu = json.loads(json.dumps(_ETAT.contenu, ensure_ascii=False))
    _valider(contenu)

    cle = " ".join((outil or "").strip().lower().split())
    if not cle:
        raise CatalogueInvalide("Un outil sans nom ne peut pas entrer au catalogue.")

    if code_competence:
        # L'outil est rattaché à une compétence suivie : il entre dans la
        # table des correspondances **sous sa forme normalisée**, comme
        # toutes les autres. La table est une correspondance pure ; le
        # libellé et la famille restent dans la proposition, et la note de
        # version dit ce qui change.
        contenu["suivies"][cle] = code_competence.strip().lower()
        contenu["catalogue"].pop(cle, None)
    else:
        contenu["catalogue"][cle] = {
            "libelle": (libelle or cle).strip(),
            "famille": (famille or "Autre").strip(),
        }

    contenu["version"] = _version_suivante(str(contenu.get("version") or "0"))
    contenu["updatedAt"] = date.today().isoformat()

    _valider(contenu)
    version = str(contenu["version"])
    ligne = CatalogueVersion(
        version=version,
        sha256=_empreinte(contenu),
        contenu=contenu,
        origine="PROPOSITION_APPROUVEE",
        proposal_id=proposal_id,
        note=note,
    )
    session.add(ligne)
    session.flush()
    _remplacer(contenu)
    return version


def reinitialiser() -> None:
    """Recharge le catalogue **embarqué** : c'est l'état initial du produit.

    Le catalogue en base reste la source de vérité dès qu'il existe une
    version ; cette fonction remet le processus dans l'état d'une
    installation fraîche. Elle sert au tests et à une réinstallation.
    """
    _remplacer(_lire())


def publier_fichier(session: Any, *, note: str | None = None) -> str:
    """Publie le catalogue **embarqué** comme nouvelle version en base.

    Le catalogue en base fait foi dès qu'il existe. Cette fonction sert
    lorsqu'un lot de correspondances est livré avec le code — par exemple
    l'extension du catalogue aux dix domaines professionnels : les
    correspondances humanement approuvées restent dans l'historique, et la
    version publiée en conserve les decisions deja prises.
    """
    from app.models import CatalogueVersion

    contenu = _lire()
    _valider(contenu)
    version = str(contenu["version"])
    empreinte = _empreinte(contenu)
    existante = session.scalar(
        select(CatalogueVersion).where(CatalogueVersion.sha256 == empreinte).limit(1)
    )
    if existante is not None:
        _remplacer(contenu)
        return version
    contenu["version"] = _version_suivante(version)
    contenu["updatedAt"] = date.today().isoformat()
    ligne = CatalogueVersion(
        version=str(contenu["version"]),
        sha256=_empreinte(contenu),
        contenu=contenu,
        origine="REFERENTIEL_LIVRE",
        proposal_id=None,
        note=note,
    )
    session.add(ligne)
    session.flush()
    _remplacer(contenu)
    return str(contenu["version"])


def versions(session: Any, *, maximum: int = 20) -> list[dict[str, Any]]:
    """Historique des versions du catalogue, de la plus récente à la plus ancienne."""
    from sqlalchemy import select

    from app.models import CatalogueVersion

    lignes = session.scalars(
        select(CatalogueVersion)
        .order_by(CatalogueVersion.created_at.desc(), CatalogueVersion.version.desc())
        .limit(max(1, int(maximum)))
    ).all()
    return [
        {
            "version": ligne.version,
            "sha256": ligne.sha256,
            "origine": ligne.origine,
            "note": ligne.note,
            "created_at": ligne.created_at.isoformat() if ligne.created_at else None,
        }
        for ligne in lignes
    ]


def etat(session: Any) -> dict[str, Any]:
    """État du catalogue, pour l'interface et les contrôles."""
    rafraichir(session)
    return {
        "version": version(),
        "empreinte": empreinte(),
        "mis_a_jour_le": mis_a_jour_le(),
        "suivies": len(correspondances()),
        "catalogue": len(propositions()),
        "erreur": _ETAT.erreur,
    }

"""Lecture et analyse déterministe du CV transmis par le collaborateur.

Le serveur est l'autorité : le fichier reçu fait foi, son texte est extrait
par une lecture PDF, et les compétences citées sont **celles que le texte
contient réellement**. Aucune inférence, aucun modèle : une recherche de
termes, dont le résultat est daté, sourcé et vérifiable ligne par ligne.

Ce module ne conclut rien sur la maîtrise d'une compétence : un CV déclare
des acquis, il ne les prouve pas. La boucle d'analyse reste responsable de
la distinction entre déclaration et preuve.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from typing import Any

from app.services import catalogue
from app.services.analysis import libelle_de

#: Taille maximale acceptée pour un CV (octets). Au-delà, le document est
#: refusé : le profil n'a pas besoin d'un fichier énorme pour être analysé.
TAILLE_MAX = 5 * 1024 * 1024

#: Nombre maximal de caractères conservés dans le profil. Le texte intégral
#: reste dans le fichier du collaborateur ; l'interface n'a besoin que des
#: mentions vérifiables.
TEXTE_MAX = 20000

#: Types de documents acceptés. Un CV Word est un ZIP : son texte n'est pas
#: extractible sans convertisseur, il est donc refusé explicitement plutôt
#: qu'accepté pour être vide.
TYPES_ACCEPTES = {
    "application/pdf": "pdf",
    "text/plain": "texte",
    "text/markdown": "texte",
    "text/csv": "texte",
}

#: Extensions acceptées, en repli du type MIME déclaré par le navigateur.
EXTENSIONS_ACCEPTEES = {".pdf", ".txt", ".md", ".csv"}


class CvIllisible(Exception):
    """Le document transmis ne peut pas être lu."""


@dataclass
class Mention:
    """Une occurrence d'un outil connu dans le texte du CV."""

    terme: str
    code: str
    libelle: str
    lignes: list[int] = field(default_factory=list)


@dataclass
class Proposition:
    """Une occurrence d'un outil connu **sans compétence suivie**.

    L'outil est cité et connu du produit, mais aucune compétence suivie ne
    lui correspond. Il est tracé comme proposition de catalogue — à revoir
    humainement — et **jamais** rattaché à une compétence par approximation.
    """

    terme: str
    libelle: str
    famille: str
    lignes: list[int] = field(default_factory=list)


def type_document(nom_fichier: str, type_mime: str | None) -> str:
    """Nature du document, déduite du type MIME puis de l'extension."""
    mime = (type_mime or "").split(";")[0].strip().lower()
    if mime in TYPES_ACCEPTES:
        return TYPES_ACCEPTES[mime]
    minuscule = nom_fichier.lower()
    extensions = ((".pdf", "pdf"), (".txt", "texte"), (".md", "texte"), (".csv", "texte"))
    for extension, nature in extensions:
        if minuscule.endswith(extension):
            return nature
    raise CvIllisible(
        "Format de CV non pris en charge : PDF ou fichier texte. "
        "Les documents Word doivent être convertis en PDF avant l'envoi."
    )


def extraire_texte(contenu: bytes, nature: str) -> str:
    """Texte du document, extrait de ses octets.

    Un PDF est lu par page ; un fichier texte est décodé. Un document illisible
    est refusé explicitement : aucune extraction vide n'est acceptée en
    silence, pour ne jamais faire croire à une lecture réussie.
    """
    if nature == "pdf":
        return _texte_pdf(contenu)
    try:
        return contenu.decode("utf-8", errors="replace")
    except Exception as erreur:  # pragma: no cover - décodage hardly fails
        raise CvIllisible("Le document transmis n’a pas pu être décodé.") from erreur


def _texte_pdf(contenu: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        lecteur = PdfReader(io.BytesIO(contenu))
        pages = [page.extract_text() or "" for page in lecteur.pages]
    except (PdfReadError, ValueError, OSError) as erreur:
        raise CvIllisible(
            "Le PDF transmis n’a pas pu être lu : le document est peut-être protégé ou corrompu."
        ) from erreur
    texte = "\n".join(pages).strip()
    if not texte:
        raise CvIllisible(
            "Le PDF transmis ne contient aucun texte extractible : "
            "un CV scanné sans couche texte ne peut pas être analysé."
        )
    return texte


def mentions(texte: str) -> list[Mention]:
    """Outils connus cités dans le texte du CV.

    La recherche est **exacte et insensible à la casse** : un terme doit
    apparaître comme un mot entier. C'est une règle déterministe, pas une
    inférence : chaque occurrence est retenue avec son numéro de ligne.
    """
    lignes = texte.splitlines()
    trouvees: dict[str, Mention] = {}
    for terme, code in catalogue.correspondances().items():
        motif = re.compile(rf"(?<![\w-]){re.escape(terme)}(?![\w-])", re.IGNORECASE)
        numeros = [numero for numero, ligne in enumerate(lignes, start=1) if motif.search(ligne)]
        if not numeros:
            continue
        # Un même code peut être atteint par plusieurs termes (« docker » et
        # « docker desktop ») : la mention la plus précise est conservée.
        mention = Mention(terme=terme, code=code, libelle=libelle_de(code), lignes=numeros)
        existante = trouvees.get(code)
        if existante is None or len(mention.terme) > len(existante.terme):
            trouvees[code] = mention
    return sorted(trouvees.values(), key=lambda mention: mention.code)


def propositions(texte: str) -> list[Proposition]:
    """Outils connus du produit, cités dans le CV, sans compétence suivie.

    Avant ce lot, ces outils étaient **silencieusement ignorés** : le
    collaborateur lisait « CI/CD » (suivi) mais « PostgreSQL » ou « VS Code »
    disparaissaient du compte rendu, sans que rien ne dise qu'ils étaient
    connus. Ils sont désormais tracés comme propositions de catalogue.
    """
    lignes = texte.splitlines()
    trouvees: list[Proposition] = []
    for terme, proposition in catalogue.propositions().items():
        motif = re.compile(rf"(?<![\w-]){re.escape(terme)}(?![\w-])", re.IGNORECASE)
        numeros = [numero for numero, ligne in enumerate(lignes, start=1) if motif.search(ligne)]
        if not numeros:
            continue
        trouvees.append(
            Proposition(
                terme=terme,
                libelle=proposition.libelle,
                famille=proposition.famille,
                lignes=numeros,
            )
        )
    return sorted(trouvees, key=lambda proposition: proposition.terme)


def analyser(contenu: bytes, nom_fichier: str, type_mime: str | None) -> dict[str, Any]:
    """Analyse déterministe d'un CV et charge utile du profil.

    La charge utile décrit **ce que le document contient** : les termes
    trouvés, les lignes où ils apparaissent et le texte extrait. Elle ne dit
    rien du niveau du collaborateur.
    """
    nature = type_document(nom_fichier, type_mime)
    texte = extraire_texte(contenu, nature)
    trouves = mentions(texte)
    propositions_catalogue = propositions(texte)

    return {
        "fileName": nom_fichier,
        "contentType": (type_mime or nature).split(";")[0].strip().lower(),
        "size": len(contenu),
        "nature": nature,
        "skills": sorted({mention.libelle for mention in trouves}),
        "tools": sorted({mention.terme for mention in trouves}),
        "competences": [
            {
                "terme": mention.terme,
                "code": mention.code,
                "libelle": mention.libelle,
                "lignes": mention.lignes,
            }
            for mention in trouves
        ],
        # Outils cités et connus du produit, sans compétence suivie
        # correspondante : ils sont tracés, jamais rattachés par
        # approximation. Ils attendent une revue humaine.
        "catalogue": [
            {
                "terme": proposition.terme,
                "libelle": proposition.libelle,
                "famille": proposition.famille,
                "lignes": proposition.lignes,
            }
            for proposition in propositions_catalogue
        ],
        "text": texte[:TEXTE_MAX],
        "texteTronque": len(texte) > TEXTE_MAX,
        # Les expériences, certifications et projets ne sont pas déduits du
        # texte : ils exigent une lecture comprehensionnelle. Ils restent
        # vides tant qu'aucun agent ne les exploite.
        "experiences": [],
        "certifications": [],
        "projects": [],
    }

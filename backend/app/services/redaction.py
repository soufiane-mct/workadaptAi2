"""Pseudonymisation et minimisation des données avant tout envoi LLM.

Trois règles, appliquées **avant** que quoi que ce soit ne quitte le
serveur :

1. **Pseudonymisation** — nom, prénom, email, employeur, téléphone,
   identifiant de projet sont remplacés par des jetons (`[PERSONNE_1]`,
   `[ENTREPRISE_1]`…). La restauration se fait **côté serveur**, après le
   retour du modèle, à partir d'une table qui ne quitte jamais la machine ;
2. **extraction ciblée** — pour un CV, seules les fenêtres de paragraphe
   contenant un terme du référentiel sont envoyées, jamais le document
   entier ;
3. **journalisation sans contenu** — aucun journal ne contient la charge
   utile, la clé d'API, ni la donnée pseudonyimisée elle-même.

La détection d'un nom propre par expression régulière est **impossible de
manière fiable** : « Docker » serait pris pour un prénom. La pseudonymisation
donc fonctionne par **déclaration** : le serveur connaît le nom et le prénom
du collaborateur, il les déclare. Les adresses électroniques et les numéros de
téléphone sont en revanche détectés par motif, car ils sont sans ambiguïté.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

#: Motif d'une adresse électronique.
MOTIF_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]{2,}\b")

#: Motif d'un numéro de téléphone international ou français.
#:
#: Le motif est volontairement **strict** : il exige un séparateur (espace,
#: point, tiret) entre les groupes de chiffres. Sans cette exigence, une
#: date ISO comme « 2026-01-01 » serait prise pour un numéro de téléphone —
#: et le champ « date » d'une fiche deviendrait un jeton de personne.
MOTIF_TELEPHONE = re.compile(
    r"(?<![\w])(?:\+?\d{1,3}[\s.-]?)?(?:\d{2,4}[\s.-]){1,4}\d{2,4}(?![\w])"
)

#: Préfixe des jetons de personne.
PREFIXE_PERSONNE = "[PERSONNE_"
#: Préfixe des jetons d'entreprise.
PREFIXE_ENTREPRISE = "[ENTREPRISE_"
#: Préfixe des jetons de projet.
PREFIXE_PROJET = "[PROJET_"

#: Modèle des jetons de personne.
JETON_PERSONNE = "[PERSONNE_{index}]"
#: Modèle des jetons d'entreprise.
JETON_ENTREPRISE = "[ENTREPRISE_{index}]"
#: Modèle des jetons de projet.
JETON_PROJET = "[PROJET_{index}]"


@dataclass(frozen=True)
class Fenetre:
    """Une fenêtre de texte extraite, avec sa localisation.

    Le numéro de ligne permet de renvoyer la citation au collaborateur :
    « votre document, ligne 42 ».
    """

    texte: str
    ligne: int


@dataclass(frozen=True)
class LigneSource:
    """Une ligne du document d'origine, avec son numéro **absolu**.

    C'est l'unité de citation : le serveur y recherche la citation
    produite par un agent, et y recalcule le numéro de ligne. Le numéro
    est donc toujours celui du document d'origine, jamais celui d'une
    position dans un extrait.
    """

    numero: int
    texte: str


@dataclass
class TablePseudonymisation:
    """Table de correspondance, conservée **côté serveur**.

    Elle n'est jamais journalisée, jamais envoyée, et n'apparaît dans
    aucune trace : c'est elle qui permet de restituer le texte réel.
    """

    #: Valeur réelle → jeton.
    remplacements: dict[str, str] = field(default_factory=dict)
    #: Jeton → valeur réelle.
    inverses: dict[str, str] = field(default_factory=dict)

    def enregistrer(self, valeur: str, jeton: str) -> None:
        """Mémorise une correspondance valeur → jeton."""
        if valeur and valeur not in self.remplacements:
            self.remplacements[valeur] = jeton
            self.inverses[jeton] = valeur

    def pseudonymiser(self, texte: str) -> str:
        """Remplace les valeurs connues par leurs jetons.

        Les valeurs les plus longues d'abord : « Jean Dupont » doit être
        remplacé avant « Jean », sinon le nom de famille resterait visible.
        """
        resultat = texte
        for valeur in sorted(self.remplacements, key=len, reverse=True):
            if valeur:
                resultat = resultat.replace(valeur, self.remplacements[valeur])
        return resultat

    def restaurer(self, texte: str) -> str:
        """Rétablit les valeurs réelles à partir des jetons."""
        resultat = texte
        for jeton, valeur in self.inverses.items():
            resultat = resultat.replace(jeton, valeur)
        return resultat

    def fingerprint(self) -> str:
        """Empreinte de la table, pour tracer une transformation.

        L'empreinte ne permet pas de retrouver les valeurs : elle prouve
        seulement que deux exécutions ont pseudonyimisé la même chose.
        """
        import hashlib

        charge = "|".join(
            f"{jeton}={valeur}" for valeur, jeton in sorted(self.remplacements.items())
        )
        return hashlib.sha256(charge.encode("utf-8")).hexdigest()


def _jeton(prefixe: str, index: int) -> str:
    return prefixe.format(index=index)


def pseudonymiser(
    texte: str,
    *,
    personne: list[str] | None = None,
    entreprise: list[str] | None = None,
    projet: list[str] | None = None,
    table: TablePseudonymisation | None = None,
) -> tuple[str, TablePseudonymisation]:
    """Pseudonymise un texte et renvoie le texte transformed + sa table.

    Les valeurs déclarées (nom, prénom, employeur, projet) sont
    remplacées par des jetons. Les adresses électroniques et les numéros de
    téléphone sont détectés par motif et reçoivent un jeton du même type.
    """
    table = table or TablePseudonymisation()

    index_personne = 1 + sum(
        1 for jeton in table.inverses if jeton.startswith(PREFIXE_PERSONNE)
    )
    for valeur in personne or []:
        propre = (valeur or "").strip()
        if not propre or propre in table.remplacements:
            continue
        table.enregistrer(propre, _jeton(JETON_PERSONNE, index_personne))
        index_personne += 1

    index_entreprise = 1 + sum(
        1 for jeton in table.inverses if jeton.startswith(PREFIXE_ENTREPRISE)
    )
    for valeur in entreprise or []:
        propre = (valeur or "").strip()
        if not propre or propre in table.remplacements:
            continue
        table.enregistrer(propre, _jeton(JETON_ENTREPRISE, index_entreprise))
        index_entreprise += 1

    index_projet = 1 + sum(
        1 for jeton in table.inverses if jeton.startswith(PREFIXE_PROJET)
    )
    for valeur in projet or []:
        propre = (valeur or "").strip()
        if not propre or propre in table.remplacements:
            continue
        table.enregistrer(propre, _jeton(JETON_PROJET, index_projet))
        index_projet += 1

    # Les adresses électroniques sont sans ambiguïté : on les détecte.
    for trouve in sorted(set(MOTIF_EMAIL.findall(texte))):
        if trouve not in table.remplacements:
            table.enregistrer(trouve, _jeton(JETON_PERSONNE, index_personne))
            index_personne += 1

    # Les numéros de téléphone aussi, dès qu'ils ressemblent à un numéro.
    for trouve in sorted(set(MOTIF_TELEPHONE.findall(texte))):
        chiffres = re.sub(r"\D", "", trouve)
        if len(chiffres) < 8:
            continue
        if _est_une_date(trouve):
            # Une date ISO (« 2026-01-01 ») ressemble à un numéro : la
            # pseudonymiser transformerait une date en jeton de personne,
            # ce qui fausserait la donnée envoyée.
            continue
        if trouve not in table.remplacements:
            table.enregistrer(trouve, _jeton(JETON_PERSONNE, index_personne))
            index_personne += 1

    return table.pseudonymiser(texte), table


#: Motif d'une date ISO (`AAAA-MM-JJ`), éventuellement avec une heure.
MOTIF_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}([ T]\d{2}:\d{2}(:\d{2})?)?$")


def _est_une_date(valeur: str) -> bool:
    """Vrai si la valeur ressemble à une date ISO.

    Une date n'est pas une donnée personnelle : la pseudonymiser fausserait
    le contenu envoyé au modèle, qui verrait une date là où le document
    en contient une.
    """
    return bool(MOTIF_DATE.match(valeur.strip()))


def pseudonymiser_structure(
    donnees: dict[str, object],
    *,
    personne: list[str] | None = None,
    entreprise: list[str] | None = None,
    projet: list[str] | None = None,
) -> tuple[dict[str, object], TablePseudonymisation]:
    """Pseudonymise un dictionnaire, valeurs récursivement.

    Les clés ne sont jamais touchées : ce sont des noms de champs, pas
    des données.
    """
    table = TablePseudonymisation()
    resultat: dict[str, object] = {}
    for cle, valeur in donnees.items():
        resultat[cle] = _pseudonymiser_valeur(
            valeur,
            table=table,
            personne=personne,
            entreprise=entreprise,
            projet=projet,
        )
    return resultat, table


def _pseudonymiser_valeur(
    valeur: object,
    *,
    table: TablePseudonymisation,
    personne: list[str] | None,
    entreprise: list[str] | None,
    projet: list[str] | None,
) -> object:
    """Pseudonymise une valeur, quel que soit son type."""
    if isinstance(valeur, str):
        texte, _ = pseudonymiser(
            valeur,
            personne=personne,
            entreprise=entreprise,
            projet=projet,
            table=table,
        )
        return texte
    if isinstance(valeur, dict):
        return {
            str(cle): _pseudonymiser_valeur(
                sous,
                table=table,
                personne=personne,
                entreprise=entreprise,
                projet=projet,
            )
            for cle, sous in valeur.items()
        }
    if isinstance(valeur, list):
        return [
            _pseudonymiser_valeur(
                sous,
                table=table,
                personne=personne,
                entreprise=entreprise,
                projet=projet,
            )
            for sous in valeur
        ]
    return valeur


def lignes_relevantes(texte: str, termes: list[str]) -> list[LigneSource]:
    """Lignes retenues par l'extraction ciblée, une par ligne.

    Chaque ligne porte son numéro **absolu** dans le document d'origine.
    C'est ce qui permet au serveur de retrouver une citation et de
    recalculer son numéro de ligne : une citation vérifiable ligne par
    ligne, comme le plan l'exige.

    Une ligne vide n'est jamais retenue : elle ne contient aucun terme et
    n'apporte rien.
    """
    if not texte or not termes:
        return []

    retenues: list[LigneSource] = []
    for numero, ligne in enumerate(texte.splitlines(), start=1):
        if not ligne.strip():
            continue
        minuscule = ligne.casefold()
        if any((terme or "").strip().casefold() in minuscule for terme in termes):
            retenues.append(LigneSource(numero=numero, texte=ligne))
    return retenues


def fenetres_relevantes(
    texte: str,
    termes: list[str],
    *,
    largeur: int = 600,
) -> list[Fenetre]:
    """Extraction ciblée : fenêtres autour des termes du référentiel.

    Un CV n'est **jamais** envoyé en entier. Seules les fenêtres qui
    contiennent un terme du référentiel sont retenues, avec leur numéro de
    ligne : le modèle voit ce qui est pertinent, pas la vie privée du
    collaborateur.

    Les fenêtres qui se chevauchent sont fusionnées : envoyer deux fois la
    même phrase coûterait des tokens pour rien.
    """
    if not texte or not termes:
        return []

    lignes = texte.splitlines()
    positions: list[tuple[int, int]] = []
    for numero, ligne in enumerate(lignes, start=1):
        minuscule = ligne.casefold()
        if any((terme or "").strip().casefold() in minuscule for terme in termes):
            positions.append((numero, numero))

    if not positions:
        return []

    # Fusion des lignes consécutives en blocs.
    blocs: list[tuple[int, int]] = []
    debut, fin = positions[0]
    for numero, _ in positions[1:]:
        if numero <= fin + 1:
            fin = numero
        else:
            blocs.append((debut, fin))
            debut, fin = numero, numero
    blocs.append((debut, fin))

    fenetres: list[Fenetre] = []
    for premier, dernier in blocs:
        extrait = "\n".join(lignes[premier - 1 : dernier])
        fenetres.append(Fenetre(texte=extrait[:largeur], ligne=premier))
    return fenetres

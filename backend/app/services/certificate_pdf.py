"""Génération du PDF de certificat, sans dépendance externe.

Le document produit est un PDF 1.4 d'une page A4, en police Helvetica
(base 14, aucune fonte embarquée). Il ne prétend à aucune signature
électronique ni à une valeur réglementaire : c'est une **attestation
interne**, et le texte le dit.

Trois règles :

1. **aucune donnée sensible superflue** — le document ne porte que le nom
   du titulaire, la formation, la compétence, le score, la méthode, le
   numéro de série et la date ;
2. **un certificat révoqué se voit** — la mention « RÉVOQUÉ » est imprimée
   en clair, avec la date de révocation ;
3. **le numéro de série est la clé de vérification** — il est imprimé tel
   quel, et l'application sait le retrouver.

Le PDF est construit en mémoire, sans écrire de fichier temporaire.
"""

from __future__ import annotations

from datetime import datetime

#: Largeur et hauteur d'une page A4, en points PostScript.
LARGEUR = 595
HAUTEUR = 842


def _litteral(texte: str) -> bytes:
    """Chaîne PDF (WinAnsi) correctement échappée."""
    donnees = str(texte).encode("cp1252", "replace")
    donnees = donnees.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
    return b"(" + donnees + b")"


def _largeur(texte: str, taille: float, gras: bool = False) -> float:
    """Largeur approchée d'une chaîne, pour centrer sans mesurer la fonte.

    Helvetica a une largeur moyenne proche de 0,5 em ; le gras est
    légèrement plus large. L'approximation suffit pour un document
    centré, et évite d'embarquer une table de métriques complète.
    """
    facteur = 0.53 if gras else 0.5
    return len(texte) * taille * facteur


def _date(valeur: datetime | None) -> str:
    return "—" if valeur is None else valeur.strftime("%d/%m/%Y")


class _Contenu:
    """Accumulateur de commandes de texte PDF."""

    def __init__(self) -> None:
        self._commandes: list[bytes] = []

    def texte(
        self,
        x: float,
        y: float,
        contenu: str,
        *,
        taille: float = 12,
        gras: bool = False,
        gris: float = 0.15,
    ) -> None:
        fonte = b"/F2" if gras else b"/F1"
        self._commandes.append(
            b"BT %.2f %.2f Td %.2f %.2f %.2f rg %s %.2f Tf %s Tj ET"
            % (x, y, gris, gris, gris, fonte, taille, _litteral(contenu))
        )

    def centre(
        self,
        y: float,
        contenu: str,
        *,
        taille: float = 12,
        gras: bool = False,
        gris: float = 0.15,
    ) -> None:
        self.texte(
            (LARGEUR - _largeur(contenu, taille, gras)) / 2,
            y,
            contenu,
            taille=taille,
            gras=gras,
            gris=gris,
        )

    def filet(self, y: float, *, largeur: float = 320, gris: float = 0.65) -> None:
        x = (LARGEUR - largeur) / 2
        self._commandes.append(
            b"%.2f %.2f %.2f RG 0.8 w %.2f %.2f m %.2f %.2f l S"
            % (gris, gris, gris, x, y, x + largeur, y)
        )

    def cadre(self) -> None:
        self._commandes.append(
            b"0.12 0.25 0.45 RG 1.6 w 36 36 %d %d re S" % (LARGEUR - 72, HAUTEUR - 72)
        )

    def flux(self) -> bytes:
        return b"\n".join(self._commandes) + b"\n"


def _assembler(contenu: bytes) -> bytes:
    """Assemble les objets PDF et la table de références croisées."""
    objets: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] "
            b"/Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>"
        )
        % (LARGEUR, HAUTEUR),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
        b"<< /Length %d >>\nstream\n" % len(contenu) + contenu + b"endstream",
    ]

    sortie = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    positions: list[int] = []
    for index, corps in enumerate(objets, start=1):
        positions.append(len(sortie))
        sortie += b"%d 0 obj\n" % index + corps + b"\nendobj\n"

    debut_xref = len(sortie)
    sortie += b"xref\n0 %d\n" % (len(objets) + 1)
    sortie += b"0000000000 65535 f \n"
    for position in positions:
        sortie += b"%010d 00000 n \n" % position
    sortie += (
        b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
        % (len(objets) + 1, debut_xref)
    )
    return bytes(sortie)


def construire_pdf(
    *,
    employee_name: str,
    formation_title: str,
    skill_label: str,
    score: float,
    method_label: str,
    level_before: int,
    level_after: int,
    serial: str,
    issued_at: datetime | None,
    revoked_at: datetime | None = None,
) -> bytes:
    """Construit le PDF d'attestation interne."""
    c = _Contenu()
    c.cadre()

    c.centre(760, "WORKADAPT AI", taille=11, gras=True, gris=0.35)
    c.centre(730, "Attestation interne de formation", taille=24, gras=True, gris=0.1)
    c.filet(712)
    c.centre(
        690,
        "Document interne — aucune valeur réglementaire ni certification officielle",
        taille=9,
        gris=0.45,
    )

    c.centre(636, "Ce document atteste que", taille=11, gris=0.4)
    nom = employee_name.strip() or "Titulaire"
    c.centre(598, nom[:60], taille=22, gras=True, gris=0.1)
    c.centre(566, "a suivi et réussi la formation", taille=11, gris=0.4)
    c.centre(534, formation_title[:70], taille=15, gras=True, gris=0.12)
    c.centre(508, "Compétence évaluée : " + skill_label[:70], taille=11.5, gris=0.3)

    c.filet(486, largeur=260)
    c.centre(464, "Résultat de l'évaluation", taille=10, gris=0.45)
    c.centre(438, "%.1f / 100" % float(score), taille=20, gras=True, gris=0.12)

    colonnes = (
        ("Méthode", method_label),
        ("Niveau démontré", "%d → %d / 100" % (level_before, level_after)),
        ("Date de délivrance", _date(issued_at)),
    )
    largeur_colonne = (LARGEUR - 160) / len(colonnes)
    for index, (libelle, valeur) in enumerate(colonnes):
        centre_colonne = 80 + largeur_colonne * (index + 0.5)
        c.texte(
            centre_colonne - _largeur(libelle, 9) / 2,
            392,
            libelle,
            taille=9,
            gris=0.5,
        )
        c.texte(
            centre_colonne - _largeur(valeur, 11) / 2,
            374,
            valeur,
            taille=11,
            gras=True,
            gris=0.18,
        )

    c.filet(340, largeur=420)
    c.centre(318, "Numéro de série", taille=9, gris=0.5)
    c.centre(298, serial, taille=14, gras=True, gris=0.12)
    c.centre(
        276,
        "Vérification : présentez ce numéro à votre organisation WorkAdapt.",
        taille=9,
        gris=0.45,
    )

    if revoked_at is not None:
        c.centre(220, "RÉVOQUÉ", taille=26, gras=True, gris=0.75)
        c.centre(198, "Révoqué le " + _date(revoked_at), taille=10, gris=0.55)

    c.centre(
        92,
        "Document produit par WorkAdapt AI — attestation interne, non signée électroniquement.",
        taille=8.5,
        gris=0.55,
    )

    return _assembler(c.flux())

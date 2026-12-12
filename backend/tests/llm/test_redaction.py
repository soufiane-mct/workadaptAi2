"""Tests de la pseudonymisation et de l'extraction ciblée.

Ces tests prouvent la garantie centrale du socle : **rien de nominatif ne
quitte le serveur**. Une donnée pseudonymisée doit être restituée
exactement, et une donnée non déclarée doit rester détectable par motif
quand elle est sans ambiguïté (adresse électronique, téléphone).
"""

from __future__ import annotations

from app.services.redaction import (
    PREFIXE_ENTREPRISE,
    PREFIXE_PERSONNE,
    PREFIXE_PROJET,
    TablePseudonymisation,
    fenetres_relevantes,
    pseudonymiser,
    pseudonymiser_structure,
)

# --------------------------------------------------------------------------
# Pseudonymisation
# --------------------------------------------------------------------------


def test_un_nom_declere_est_remplace_par_un_jeton() -> None:
    """Le nom d'un collaborateur ne part jamais en clair."""
    texte, table = pseudonymiser(
        "Jean Dupont a travaillé sur Docker.",
        personne=["Jean Dupont"],
    )

    assert "Jean Dupont" not in texte
    assert "[PERSONNE_1]" in texte
    assert "Docker" in texte, "le contenu métier doit rester intact"


def test_la_restauration_retablit_exactement_le_texte() -> None:
    """La table permet de restituer le texte réel, côté serveur."""
    original = "Jean Dupont chez Durand SA, projet Migration 2024."
    masque, table = pseudonymiser(
        original,
        personne=["Jean Dupont"],
        entreprise=["Durand SA"],
        projet=["Migration 2024"],
    )

    assert masque != original
    assert table.restaurer(masque) == original


def test_les_adresses_electroniques_sont_detectees() -> None:
    """Une adresse électronique est sans ambiguïté : elle est détectée."""
    texte, table = pseudonymiser("Contact : jean.dupont@exemple.fr")

    assert "jean.dupont@exemple.fr" not in texte
    assert "[PERSONNE_1]" in texte
    assert table.restaurer(texte) == "Contact : jean.dupont@exemple.fr"


def test_les_numeros_de_telephone_sont_detectes() -> None:
    """Un numéro de téléphone est pseudonyimisé comme une personne."""
    texte, table = pseudonymiser("Appelez le +33 6 12 34 56 78.")

    assert "12 34 56 78" not in texte
    assert "[PERSONNE_1]" in texte
    assert table.restaurer(texte) == "Appelez le +33 6 12 34 56 78."


def test_un_nom_compose_est_remplace_avant_le_nom_simple() -> None:
    """« Jean Dupont » doit partir avant « Jean », sinon le nom subsiste."""
    table = TablePseudonymisation()
    table.enregistrer("Jean Dupont", "[PERSONNE_1]")
    table.enregistrer("Jean", "[PERSONNE_2]")

    masque = table.pseudonymiser("Jean Dupont, travaille avec Jean Martin.")

    assert "Jean Dupont" not in masque
    assert "Jean Martin" not in masque
    assert "[PERSONNE_1]" in masque
    assert "[PERSONNE_2]" in masque


def test_les_jetons_sont_prefixes_par_type() -> None:
    """Chaque type de donnée a son propre préfixe."""
    _, table = pseudonymiser(
        "Jean Dupont, Durand SA, projet Migration.",
        personne=["Jean Dupont"],
        entreprise=["Durand SA"],
        projet=["Migration"],
    )

    assert any(jeton.startswith(PREFIXE_PERSONNE) for jeton in table.inverses)
    assert any(jeton.startswith(PREFIXE_ENTREPRISE) for jeton in table.inverses)
    assert any(jeton.startswith(PREFIXE_PROJET) for jeton in table.inverses)


def test_une_vide_declaree_est_ignoree() -> None:
    """Une valeur vide ne produit pas de jeton fantôme."""
    _, table = pseudonymiser("texte", personne=["", "   "])

    assert table.inverses == {}


def test_la_table_ne_se_duplique_pas() -> None:
    """La même valeur déclarée deux fois garde le même jeton."""
    _, table = pseudonymiser(
        "Jean Dupont et Jean Dupont",
        personne=["Jean Dupont"],
    )

    assert len([j for j in table.inverses if j.startswith(PREFIXE_PERSONNE)]) == 1


def test_l_empreinte_de_la_table_ne_revele_rien() -> None:
    """L'empreinte prouve la transformation sans révéler la valeur."""
    _, table = pseudonymiser("Jean Dupont", personne=["Jean Dupont"])

    empreinte = table.fingerprint()
    assert len(empreinte) == 64
    assert "Jean Dupont" not in empreinte


def test_deux_pseudonymisations_differentes_ont_des_empreintes_differentes() -> None:
    """Deux jeux de données différents donnent deux empreintes différentes."""
    _, table_a = pseudonymiser("Jean Dupont", personne=["Jean Dupont"])
    _, table_b = pseudonymiser("Marie Curie", personne=["Marie Curie"])

    assert table_a.fingerprint() != table_b.fingerprint()


# --------------------------------------------------------------------------
# Pseudonymisation de structures
# --------------------------------------------------------------------------


def test_une_structure_est_pseudonymisee_recursivement() -> None:
    """Les valeurs d'un dictionnaire sont pseudonymisées, pas les clés."""
    donnees = {
        "employe": "Jean Dupont",
        "poste": "Développeur",
        "contacts": ["marie@exemple.fr", "06 11 22 33 44"],
        "projet": {"nom": "Migration", "employeur": "Durand SA"},
    }

    masque, table = pseudonymiser_structure(
        donnees,
        personne=["Jean Dupont"],
        entreprise=["Durand SA"],
        projet=["Migration"],
    )

    assert masque["employe"] == "[PERSONNE_1]"
    assert masque["poste"] == "Développeur", "une valeur métier reste intacte"
    assert "marie@exemple.fr" not in masque["contacts"][0]
    assert masque["projet"]["nom"].startswith("[PROJET_")
    assert masque["projet"]["employeur"] == "[ENTREPRISE_1]"
    # Les clés ne sont jamais touchées : ce sont des noms de champs.
    assert set(masque) == set(donnees)


def test_les_types_non_textuels_sont_preserves() -> None:
    """Un nombre, un booléen ou une date ne sont pas transformés.

    Une date ISO (« 2026-01-01 ») ressemble à un numéro de téléphone :
    sans garde-fou, elle deviendrait un jeton de personne et la donnée
    envoyée au modèle serait fausse.
    """
    donnees = {"niveau": 30, "evalue": True, "date": "2026-01-01"}

    masque, _table = pseudonymiser_structure(donnees)

    assert masque == donnees


# --------------------------------------------------------------------------
# Extraction ciblée
# --------------------------------------------------------------------------


def test_seules_les_fenetres_relevantes_sont_extraits() -> None:
    """Un document n'est jamais envoyé en entier : seules les fenêtres utiles."""
    texte = "\n".join(
        [
            "Ligne 1 : Rubrique administrative sans intérêt.",
            "Ligne 2 : Docker en production.",
            "Ligne 3 : Mention administrative sans intérêt.",
            "Ligne 4 : Kubernetes au quotidien.",
            "Ligne 5 : Rubrique administrative sans intérêt.",
        ]
    )

    fenetres = fenetres_relevantes(texte, ["docker", "kubernetes"])

    assert len(fenetres) == 2
    assert fenetres[0].ligne == 2
    assert fenetres[1].ligne == 4
    assert "administrative" not in fenetres[0].texte


def test_les_lignes_consecutives_sont_fusionnees() -> None:
    """Deux lignes voisines forment une seule fenêtre : moins de tokens."""
    texte = "\n".join(
        [
            "Docker ici.",
            "Kubernetes aussi.",
            "Rien ici.",
            "Rien non plus.",
        ]
    )

    fenetres = fenetres_relevantes(texte, ["docker", "kubernetes"])

    assert len(fenetres) == 1
    assert fenetres[0].ligne == 1
    assert "Rien ici." not in fenetres[0].texte


def test_une_fenetre_ne_depasse_pas_la_largeur_demandee() -> None:
    """La fenêtre est bornée : un paragraphe géant ne s'envoye pas en bloc."""
    texte = "Docker " + ("x" * 5000)

    fenetres = fenetres_relevantes(texte, ["docker"], largeur=100)

    assert len(fenetres[0].texte) <= 100


def test_un_document_sans_terme_ne_produit_rien() -> None:
    """Aucun terme pertinent : aucune fenêtre, donc rien à envoyer."""
    fenetres = fenetres_relevantes("Rien de pertinent ici.", ["docker"])

    assert fenetres == []


def test_une_recherche_sans_terme_ne_produit_rien() -> None:
    """Sans liste de termes, il n'y a pas d'extraction possible."""
    assert fenetres_relevantes("Docker", []) == []


def test_la_recherche_est_insensible_a_la_casse() -> None:
    """« DOCKER » et « docker » sont le même terme."""
    fenetres = fenetres_relevantes("DOCKER en production", ["docker"])

    assert len(fenetres) == 1
    assert fenetres[0].ligne == 1


def test_le_texte_entier_n_est_jamais_transmis() -> None:
    """Preuve directe : la partie non pertinente ne sort pas.

    C'est la garantie de minimisation : le collaborateur n'envoie pas son
    document, il envoie les lignes qui concernent son référentiel.
    """
    texte = "\n".join(
        [
            "COORDONNEES PERSONNELLES : adresse et telephone",
            "Docker est utilise",
            "Secret professionnel : budget interne",
        ]
    )

    fenetres = fenetres_relevantes(texte, ["docker"])

    contenu = "\n".join(fenetre.texte for fenetre in fenetres)
    assert "Docker est utilise" in contenu
    assert "Secret professionnel" not in contenu
    assert "COORDONNEES" not in contenu

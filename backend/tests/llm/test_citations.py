"""Tests de la vérification des citations — sans accès réseau.

Le serveur est l'autorité de la source : le numéro de ligne d'un
élément produit par un agent est **recalculé** à partir du document
d'origine, jamais recopié du modèle. Ces tests prouvent cette garantie.
"""

from __future__ import annotations

import pytest

from app.services.citations import lignes_source, verifier_et_corriger
from app.services.llm.base import SortieInvalide

#: Document source, avec ses numéros de ligne **absolus**.
PAYLOAD = {
    "document": {
        "lignes": [
            {"numero": 3, "texte": "Mise en place des pipelines CI/CD."},
            {"numero": 4, "texte": "Certification professionnelle."},
            {"numero": 5, "texte": "Migration de la base de donnees."},
        ]
    }
}


def _charge(citation: str, ligne: int) -> dict:
    """Sortie d'agent minimale."""
    return {
        "experiences": [
            {
                "intitule": "Developpeur backend",
                "organisation": None,
                "debut": None,
                "fin": None,
                "competence_code": None,
                "citation": citation,
                "ligne": ligne,
            }
        ],
        "certifications": [],
        "projects": [],
        "tools": [],
    }


def test_les_lignes_source_sont_lues_du_payload() -> None:
    """Le payload livre les lignes avec leur numéro absolu."""
    lignes = lignes_source(PAYLOAD)

    assert lignes == [
        (3, "Mise en place des pipelines CI/CD."),
        (4, "Certification professionnelle."),
        (5, "Migration de la base de donnees."),
    ]


def test_un_payload_sans_document_ne_donne_aucune_ligne() -> None:
    """Un agent qui ne travaille pas sur un document n'a pas de source."""
    assert lignes_source({"plan": ["etape 1"]}) == []


def test_le_numero_de_ligne_est_recalcule_par_le_serveur() -> None:
    """Le serveur impose le numéro trouvé, même si le modèle se trompe.

    Le modèle annonce la ligne 1 : c'est faux, la citation est en ligne 4.
    La sortie conservée porte le **vrai** numéro.
    """
    charge = _charge("Certification professionnelle.", 1)

    resultat = verifier_et_corriger(charge, PAYLOAD)

    assert resultat["experiences"][0]["ligne"] == 4


def test_une_citation_introuvable_rejette_la_sortie() -> None:
    """Une citation absente du document fait rejeter la sortie.

    C'est la garantie centrale : un agent qui cite une source
    inexistante n'a pas produit un fait, il a produit une invention.
    """
    charge = _charge("CompetenceSpring nivelee par un mentor imaginaire.", 2)

    with pytest.raises(SortieInvalide):
        verifier_et_corriger(charge, PAYLOAD)


def test_une_citation_reformulee_est_rejetee() -> None:
    """La citation doit être **verbatim** : une reformulation ne passe pas."""
    charge = _charge("Mise en place des pipelines d integration continue.", 3)

    with pytest.raises(SortieInvalide):
        verifier_et_corriger(charge, PAYLOAD)


def test_une_citation_avec_un_espace_different_est_retrouvee() -> None:
    """Seules les fins de ligne et l'indentation sont tolérées."""
    charge = _charge("Certification  professionnelle.", 4)

    resultat = verifier_et_corriger(charge, PAYLOAD)

    assert resultat["experiences"][0]["ligne"] == 4


def test_une_citation_vide_est_rejetee() -> None:
    """Une citation vide ne peut pas être retrouvée : elle est refusée."""
    charge = _charge("", 3)

    with pytest.raises(SortieInvalide):
        verifier_et_corriger(charge, PAYLOAD)


def test_sans_source_le_numero_du_modele_est_conserve() -> None:
    """Sans document source, la vérification n'a pas d'objet."""
    charge = _charge("n'importe quoi", 7)

    resultat = verifier_et_corriger(charge, {"plan": ["etape"]})

    assert resultat["experiences"][0]["ligne"] == 7


def test_la_correction_conserve_le_reste_de_la_sortie() -> None:
    """Seul le numéro de ligne change : le contenu produit est intact."""
    charge = _charge("Migration de la base de donnees.", 1)

    resultat = verifier_et_corriger(charge, PAYLOAD)

    element = resultat["experiences"][0]
    assert element["intitule"] == "Developpeur backend"
    assert element["citation"] == "Migration de la base de donnees."
    assert element["ligne"] == 5
    assert resultat["certifications"] == []
    assert resultat["projects"] == []

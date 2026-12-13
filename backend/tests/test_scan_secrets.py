"""Scan de secrets : le scanner doit voir juste.

Un scanner de secrets qui signale des phrases françaises ou des valeurs
de remplacement est un scanner qu'on finit par ignorer. Ces tests
vérifient donc les deux moitiés du contrat :

- il **voit** un vrai secret ;
- il **ne voit pas** ce qui n'en est pas un.

Ils vérifient aussi que le dépôt ne suit aucun fichier `.env`.
"""

from __future__ import annotations

import pathlib

from tools.scan_secrets_t9 import (
    VALEURS_PUBLIQUES,
    analyser,
    est_public,
    fichiers_suivis,
)

#: Fichier fictif : le scanner travaille sur un chemin, pas sur une base.
FICHIER = pathlib.Path(r"C:\exemple\confidential.txt")


def test_une_cle_de_fournisseur_est_signalee() -> None:
    """Une clé Groq dans un fichier est un secret, et doit être signalée."""
    # La valeur factice est assemblée à l'exécution : le scanner qui
    # contrôle le dépôt ne doit pas se signaler lui-même.
    texte = "GROQ_API_KEY=" + "gsk_" + "0123456789abcdefghijklmnopqrstuvwxyzABCDEF\n"

    trouves = analyser(FICHIER, texte)

    assert trouves
    assert "clé Groq" in trouves[0].nature


def test_un_jeton_jwt_est_signale() -> None:
    """Un jeton JWT est un secret, et doit être signalé."""
    texte = (
        "jeton=" + "eyJhbGciOiJIUzI1NiJ9." + "eyJzdWIiOiIxMjM0NTY3ODkwIn0." + "abcdefghijklmnop\n"
    )

    trouves = analyser(FICHIER, texte)

    assert trouves
    assert "jeton JWT" in trouves[0].nature


def test_un_bloc_de_cle_privee_est_signale() -> None:
    """Une clé privée PEM est un secret, et doit être signalée."""
    texte = "-----BEGIN " + "RSA PRIVATE KEY-----\nMIIEow...\n-----END RSA PRIVATE KEY-----\n"

    trouves = analyser(FICHIER, texte)

    assert trouves
    assert "clé privée" in trouves[0].nature


def test_une_url_avec_un_mot_de_passe_est_signalee() -> None:
    """Le mot de passe d'une URL est un secret, et doit être signalé."""
    texte = (
        "DATABASE_URL=postgresql+psycopg://workadapt" + ":un-mot-de-passe-long@localhost:5432/x\n"
    )

    trouves = analyser(FICHIER, texte)

    assert trouves
    assert "mot de passe dans une URL" in trouves[0].nature


def test_une_phrase_en_francais_n_est_pas_un_secret() -> None:
    """Un message d'erreur n'est pas un secret : le scanner ne doit pas crier."""
    texte = "errors.password = 'Le mot de passe doit contenir au moins 10 caracteres.';\n"

    assert analyser(FICHIER, texte) == []


def test_une_valeur_de_remplacement_n_est_pas_un_secret() -> None:
    """Un placeholder documenté n'est pas un secret."""
    texte = '$env:WORKADAPT_TOKEN = "<jeton affiche par la commande ci-dessus>"\n'

    assert analyser(FICHIER, texte) == []


def test_les_valeurs_publiques_ne_sont_pas_signalees() -> None:
    """Le mot de passe de démonstration est public : il ne doit pas crier."""
    texte = 'SEED_PASSWORD="Demo2026!"\n'

    assert analyser(FICHIER, texte) == []
    assert est_public("Demo2026!") is True
    assert est_public("gsk_" + "0123456789abcdefghijklmnopqrstuvwxyzABCDEF") is False


def test_chaque_valeur_publique_est_justifiee() -> None:
    """Une valeur publique sans raison n'est plus une valeur publique."""
    for valeur, raison in VALEURS_PUBLIQUES.items():
        assert raison.strip(), f"valeur publique sans raison : {valeur}"


def test_le_depot_ne_suit_aucun_fichier_env() -> None:
    """Un `.env` suivi par Git, c'est une clé publiée."""
    env_suivis = [chemin.name for chemin in fichiers_suivis() if chemin.name == ".env"]

    assert env_suivis == []


def test_le_scan_ne_signale_aucun_secret_du_depot() -> None:
    """Le dépôt lui-même ne doit contenir aucun secret."""
    from tools.scan_secrets_t9 import main

    assert main() == 0

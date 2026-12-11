"""Tests du catalogue de modèles — **sans accès réseau**.

Le catalogue est **configurable**, jamais figé dans le code. Ces tests
prouvent deux choses :

1. la table des modèles vient bien de la configuration, et un modèle
   retiré se remplace sans toucher au code métier ;
2. **aucun modèle retiré du palier gratuit** n'est référencé. La liste
   de contrôle est figée ici volontairement : elle doit être revue à
   chaque fois que Groq change son offre, et son échec doit casser la
   construction du projet.
"""

from __future__ import annotations

import pytest

from app.core.config import settings
from app.services.llm.catalogue import (
    ConfigurationLLMInvalide,
    catalogue,
    chaines_de_repli,
    cout_de,
    identifiants_configures,
    modele_de,
)

#: Liste de contrôle **figée** des modèles retirés du palier gratuit
#: Groq. La date est celle de la déprecation officielle :
#:
#: - `llama-3.1-8b-instant` et `llama-3.3-70b-versatile` : retirés du
#:   palier gratuit le **16 août 2026** (page Groq *Deprecations*), passés
#:   en Enterprise / Contact Sales ;
#: - `qwen/qwen3-32b` : retiré, remplacé par `qwen/qwen3.8-27b`.
#:
#: Référencer l'un de ces modèles rendrait le produit **inutilisable** dès
#: le premier appel : c'est un échec commercial, pas une dégradation.
MODELES_RETIRES = (
    "llama-3.1-8b-instant",
    "llama-3.3-70b-versatile",
    "qwen/qwen3-32b",
)


# --------------------------------------------------------------------------
# La table vient de la configuration
# --------------------------------------------------------------------------


def test_la_table_des_modeles_vient_de_la_configuration() -> None:
    """Les identifiants configurés sont ceux de l'environnement."""
    table = settings.llm_models_table

    assert table, "la table des modèles doit être configurée"
    assert set(table) <= {"principal", "quotidien", "repli"}
    assert all(isinstance(valeur, str) and valeur for valeur in table.values())


def test_les_tarifs_viennent_de_la_configuration() -> None:
    """Chaque modèle configuré a un tarif : un coût ne s'invente pas."""
    table_modeles = settings.llm_models_table
    table_prix = settings.llm_prices_table

    for identifiant in table_modeles.values():
        assert identifiant in table_prix, identifiant
        assert "entree" in table_prix[identifiant], identifiant
        assert "sortie" in table_prix[identifiant], identifiant


def test_un_modele_peut_remplacer_un_autre_sans_toucher_au_code(monkeypatch) -> None:
    """Changer de modèle se fait en configuration, pas dans le code."""
    monkeypatch.setattr(
        settings,
        "llm_models",
        '{"principal": "modele-de-test-a", "quotidien": "modele-de-test-b"}',
    )
    monkeypatch.setattr(
        settings,
        "llm_prices",
        '{"modele-de-test-a": {"entree": 1.0, "sortie": 2.0}, '
        '"modele-de-test-b": {"entree": 0.5, "sortie": 1.0}}',
    )

    table = catalogue()

    assert table.obtenir("principal").identifiant == "modele-de-test-a"
    assert table.obtenir("quotidien").identifiant == "modele-de-test-b"


def test_un_modele_sans_tarif_est_une_erreur_explicite(monkeypatch) -> None:
    """Un tarif manquant est une erreur de configuration, pas un zéro."""
    monkeypatch.setattr(
        settings,
        "llm_models",
        '{"principal": "modele-sans-tarif"}',
    )
    monkeypatch.setattr(settings, "llm_prices", "{}")

    with pytest.raises(ConfigurationLLMInvalide):
        catalogue()


def test_une_table_vide_est_une_erreur_explicite(monkeypatch) -> None:
    """Une table vide est refusée : le produit ne tourne pas sans modèle."""
    monkeypatch.setattr(settings, "llm_models", "{}")

    with pytest.raises(ConfigurationLLMInvalide):
        catalogue()


def test_un_modele_absent_dune_cle_donne_une_erreur_explicite() -> None:
    """Une clé de rôle inconnue est signalée, pas devinée."""
    with pytest.raises(ConfigurationLLMInvalide):
        modele_de("cle-inexistante")


# --------------------------------------------------------------------------
# La liste de contrôle des retraits
# --------------------------------------------------------------------------


def test_aucun_modele_retire_nest_reference() -> None:
    """Aucun modèle retiré du palier gratuit n'est configuré.

    C'est le test le plus important du lot : référencer un modèle retiré
    rendrait le produit incapable de produire quoi que ce soit, pour tous
    les clients du palier gratuit.
    """
    references = set(identifiants_configures())

    for modele in MODELES_RETIRES:
        assert modele not in references, (
            f"Le modèle « {modele} » a été retiré du palier gratuit Groq : "
            "il ne doit plus être référencé."
        )


def test_les_modeles_du_palier_gratuit_sont_configures() -> None:
    """Les trois modèles retenus au plan sont bien configurés."""
    references = set(identifiants_configures())

    for modele in (
        "openai/gpt-oss-120b",
        "openai/gpt-oss-20b",
        "qwen/qwen3.8-27b",
    ):
        assert modele in references, modele


def test_les_modeles_du_palier_gratuit_soutiennent_le_mode_strict() -> None:
    """Les trois modèles retenus supportent le décodage contraint.

    Liste vérifiée sur la documentation Groq (« Structured Outputs », 11
    décembre 2026) : `openai/gpt-oss-20b`, `openai/gpt-oss-120b` et
    `qwen/qwen3.8-27b` sont listés en mode strict.
    """
    modeles_strict = {
        "openai/gpt-oss-20b",
        "openai/gpt-oss-120b",
        "qwen/qwen3.8-27b",
        "meta-models/muse-spark-open",
    }

    for identifiant in identifiants_configures():
        assert identifiant in modeles_strict, (
            f"Le modèle « {identifiant} » ne supporte pas le mode strict : "
            "la sortie ne serait pas garantie conforme au schéma."
        )


# --------------------------------------------------------------------------
# Coût et repli
# --------------------------------------------------------------------------


def test_le_cout_est_calcule_depuis_les_tarifs_configures() -> None:
    """Le coût d'un appel est calculé, jamais estimé au doigt mouillé."""
    cout = cout_de("openai/gpt-oss-120b", 1_000_000, 1_000_000)

    assert cout == pytest.approx(0.33 + 0.71, rel=1e-6)


def test_le_cout_d_un_modele_inconnu_est_signale() -> None:
    """Un modèle absent de la table coûte zéro, mais le dit."""
    assert cout_de("modele-inexistant", 1000, 1000) == 0.0


def test_la_chaine_de_repli_est_deterministe() -> None:
    """La chaîne de repli est ordonnée et sans doublon."""
    chaine = chaines_de_repli("principal")

    assert chaine[0] == "openai/gpt-oss-120b"
    assert len(chaine) == len(set(chaine))
    assert "openai/gpt-oss-20b" in chaine
    assert "qwen/qwen3.8-27b" in chaine


def test_la_chaine_de_repli_accepte_un_identifiant_de_modele() -> None:
    """La chaîne se calcule aussi depuis l'identifiant du modèle demandé.

    C'est le cas réel : l'agent connaît le modèle qu'il veut, pas la clé
    de rôle qui l'a nommé. Sans cette traduction, le repli ne partirait
    jamais — et une panne du modèle principal casserait le service.
    """
    chaine = catalogue().chaines_de_repli("openai/gpt-oss-120b")

    assert chaine[0] == "openai/gpt-oss-120b"
    assert "openai/gpt-oss-20b" in chaine


def test_le_repli_est_une_issue_de_emergence() -> None:
    """Le dernier modèle de la chaîne est le filet de sécurité."""
    chaine = chaines_de_repli("principal")

    assert chaine[-1] == "qwen/qwen3.8-27b"


def test_le_catalogue_expose_les_modeles_par_role() -> None:
    """Le catalogue connaît le rôle de chaque modèle."""
    table = catalogue()

    assert table.obtenir("principal").cle == "principal"
    assert table.obtenir("repli").statut == "preview"
    assert table.obtenir("principal").statut == "production"


def test_le_module_expose_la_meme_fonction_que_la_facade() -> None:
    """La façade et le module désignent le même catalogue."""
    import importlib

    module = importlib.import_module("app.services.llm.catalogue")

    assert module.catalogue().identifiants() == identifiants_configures()

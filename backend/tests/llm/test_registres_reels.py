r"""Tests **réels** des registres publics — accès réseau assumé.

> ⚠️ Ce fichier est le **contraire** des autres tests du produit : il ne
> double rien, et il contacte **vraiment** npm, PyPI et GitHub. Il ne
> s'exécute que si la variable d'environnement `WA_TESTS_NET=1` est posée :
>
> ```powershell
> $env:WA_TESTS_NET="1"
> .\.venv\Scripts\python.exe -m pytest tests/llm/test_registres_reels.py -v
> ```
>
> Sans cette variable, les tests sont **ignorés** (`skip`) : la suite
> habituelle ne sort jamais du réseau.

Ce que ces tests prouvent :

1. les registres publics **répondent** réellement ;
2. la source conserve **l'adresse**, la **date de publication** et le
   **fournisseur** — la provenance n'est pas reconstituée ;
3. une source inventée ne peut pas être confondue avec une source
   consultée : l'adresse est bien celle du registre ;
4. une requête **par mot-clé** sans clé de fournisseur est refusée
   **avant** tout appel réseau.
"""

from __future__ import annotations

import os

import pytest
from sqlalchemy import select

from app.models import WebSearchRun
from app.services import websearch

#: Le test ne s'exécute que sur demande explicite.
RESEAU_ACTIF = os.environ.get("WA_TESTS_NET", "").strip() == "1"

pytestmark = pytest.mark.skipif(
    not RESEAU_ACTIF,
    reason=(
        "Test réseau : posez WA_TESTS_NET=1 pour consulter réellement les "
        "registres publics (npm, PyPI, GitHub)."
    ),
)


@pytest.mark.parametrize(
    ("requete", "prefixe_url"),
    [
        ("npm:react", "https://www.npmjs.com/package/react"),
        ("pypi:fastapi", "https://pypi.org/project/fastapi/"),
        (
            "github:kubernetes/kubernetes",
            "https://github.com/kubernetes/kubernetes/releases/tag/",
        ),
    ],
)
def test_un_registre_public_repond_reellement(session, requete, prefixe_url) -> None:
    """Le registre répond, et la source conservée porte sa vraie adresse."""
    resultats = websearch.chercher(session, [requete])

    assert resultats, "le registre aurait dû répondre"
    source = next(
        (item for item in resultats if item.url.startswith(prefixe_url)), None
    )
    assert source is not None, f"source attendue : {prefixe_url}"
    assert source.fournisseur == "REGISTRES"
    assert source.date
    assert source.date_publication


def test_le_registre_npm_expose_une_version_courante(session) -> None:
    """La version publiée est lisible, et elle est datée."""
    resultats = websearch.chercher(session, ["npm:react"])

    assert resultats
    source = resultats[0]
    assert "react" in source.url
    assert source.extrait or source.titre


def test_une_recherche_par_mot_cle_sans_cle_est_refusee_avant_le_reseau(
    session, monkeypatch
) -> None:
    """Sans Brave ni Tavily, une recherche ouverte ne part pas."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "brave_api_key", "")
    monkeypatch.setattr(settings, "tavily_api_key", "")

    with pytest.raises(websearch.RechercheBloquee) as erreur:
        websearch.chercher(session, ["comment mettre en place docker"])

    assert erreur.value.code == "CLE_ABSENTE"
    assert session.scalar(select(WebSearchRun.id)) is None

"""Tests des schémas stricts — **sans accès réseau**.

Le décodage contraint de Groq impose un sous-ensemble précis de JSON
Schema. Ces tests prouvent que **chaque** schéma d'agent du produit y
respecte, et que le générateur refuse un schéma non conforme au lieu de
produire une sortie invalide en production.
"""

from __future__ import annotations

import pytest
from pydantic import BaseModel, Field

from app.services import agent_registry
from app.services.agent_registry import AGENT_ENTRETIEN, AGENT_LECTURE_DOCUMENT
from app.services.llm.schema_generator import (
    SchemaNonStrict,
    est_strict,
    schema_strict,
    verifier_strict,
)

# --------------------------------------------------------------------------
# Conformité des schémas du produit
# --------------------------------------------------------------------------


def test_le_schema_de_l_agent_witness_est_strict() -> None:
    """Le schéma de l'agent livré respecte le mode strict."""
    schema = AGENT_LECTURE_DOCUMENT.schema_strict()

    assert est_strict(schema)
    assert schema["additionalProperties"] is False
    assert sorted(schema["required"]) == [
        "certifications",
        "experiences",
        "projects",
        "tools",
    ]


def test_le_schema_de_l_agent_entretien_est_strict() -> None:
    """Le schéma de l'agent de relance respecte le mode strict."""
    schema = AGENT_ENTRETIEN.schema_strict()

    assert est_strict(schema)
    assert schema["additionalProperties"] is False
    assert sorted(schema["required"]) == ["elements_attendus", "question", "theme"]


def test_un_outil_ne_porte_jamais_de_code_de_competence() -> None:
    """Le modèle ne rattache pas un outil à une compétence : le serveur le fait.

    L'agent « lecture de document » ne produit, pour un outil, que son nom
    et sa citation. Le code de compétence est **recalculé côté serveur**,
    à partir du catalogue versionné : un agent ne prend pas cette
    décision.
    """
    schema = AGENT_LECTURE_DOCUMENT.schema_strict()
    outil = schema["$defs"]["ElementOutilLU"]

    assert sorted(outil["properties"]) == ["citation", "intitule", "ligne"]
    assert "competence_code" not in outil["properties"]


def test_tous_les_champs_du_schema_witness_sont_requis() -> None:
    """Aucun champ n'est absent de `required`."""
    schema = AGENT_LECTURE_DOCUMENT.schema_strict()

    for objet in _objets(schema):
        assert set(objet.get("required", [])) == set(objet.get("properties", {}))


def test_les_champs_optionnels_sont_nullable() -> None:
    """Un champ optionnel est écrit `anyOf [type, null]`, jamais absent."""
    schema = AGENT_LECTURE_DOCUMENT.schema_strict()
    element = schema["$defs"]["ElementLU"]

    for nom in ("organisation", "debut", "fin", "competence_code"):
        assert "anyOf" in element["properties"][nom], nom
        variantes = element["properties"][nom]["anyOf"]
        assert any(variante.get("type") == "null" for variante in variantes), nom


def test_les_champs_obligatoires_ne_sont_pas_nullable() -> None:
    """Un champ obligatoire garde son type : le modèle doit le fournir."""
    schema = AGENT_LECTURE_DOCUMENT.schema_strict()
    element = schema["$defs"]["ElementLU"]

    for nom in ("intitule", "citation", "ligne"):
        assert "anyOf" not in element["properties"][nom], nom


def test_chaque_agent_declare_a_un_schema_strict() -> None:
    """Chaque agent du registre a un schéma strict-compatible.

    Le test échoue ici si un agent est déclaré avec un schéma non
    conforme : le défaut est visible au moment du développement, pas au
    premier appel en production.
    """
    agents = agent_registry.lister()
    assert agents, "au moins un agent doit être déclaré"

    for agent in agents:
        schema = agent.schema_strict()
        assert est_strict(schema), agent.nom


def test_le_prompt_dechaque_agent_est_versionne_et_hashable() -> None:
    """Chaque agent a un fichier de prompt lisible, et une empreinte stable."""
    for agent in agent_registry.lister():
        prompt = agent.lire_prompt()
        assert prompt.strip(), agent.nom
        assert agent.empreinte_prompt() == agent.empreinte_prompt(), agent.nom
        assert len(agent.empreinte_prompt()) == 64, agent.nom


# --------------------------------------------------------------------------
# Le générateur refuse ce qui n'est pas conforme
# --------------------------------------------------------------------------


def test_un_mot_cle_non_autorise_est_refuse() -> None:
    """Un mot-clé hors du sous-ensemble strict fait échouer la génération."""

    class AvecMotCle(BaseModel):
        valeur: int = Field(json_schema_extra={"unKeywordInconnu": 1})

    with pytest.raises(SchemaNonStrict):
        schema_strict(AvecMotCle)


def test_les_bornes_sont_retirees_du_schema_envoye() -> None:
    """Les bornes ne sont pas supportées par le décodage contraint.

    Elles ne sont pas perdues pour autant : le serveur les applique en
    validant la sortie avec le modèle Pydantic. Le schéma envoyé au
    modèle reste dans le sous-ensemble documenté par Groq.
    """

    class AvecBornes(BaseModel):
        texte: str = Field(min_length=3, max_length=20, pattern=r"^[A-Z]")
        nombre: int = Field(ge=1, le=10)

    schema = schema_strict(AvecBornes)

    assert "minLength" not in schema["properties"]["texte"]
    assert "maxLength" not in schema["properties"]["texte"]
    assert "pattern" not in schema["properties"]["texte"]
    assert "minimum" not in schema["properties"]["nombre"]
    assert "maximum" not in schema["properties"]["nombre"]
    assert est_strict(schema)


def test_une_borne_reste_appliquee_par_le_serveur() -> None:
    """La contrainte n'est pas perdue : le serveur la vérifie à réception."""
    from pydantic import ValidationError

    class AvecBornes(BaseModel):
        texte: str = Field(min_length=3)

    schema = schema_strict(AvecBornes)
    # Le schéma envoyé ne porte plus la borne…
    assert "minLength" not in schema["properties"]["texte"]
    # …mais la validation serveur la refuse toujours.
    with pytest.raises(ValidationError):
        AvecBornes.model_validate({"texte": "ab"})


def test_un_const_est_converti_en_enum() -> None:
    """`const` n'est pas documenté par Groq : il devient un `enum`."""
    from typing import Literal

    class AvecConst(BaseModel):
        genre: Literal["DA"]

    schema = schema_strict(AvecConst)

    assert schema["properties"]["genre"]["enum"] == ["DA"]
    assert "const" not in schema["properties"]["genre"]


def test_une_valeur_par_defaut_est_retiree_du_schema() -> None:
    """La valeur par défaut disparaît : elle trahirait l'incertitude."""

    class AvecDefaut(BaseModel):
        obligatoire: str
        optionnel: str = "valeur"

    schema = schema_strict(AvecDefaut)
    assert "default" not in schema["properties"]["optionnel"]
    # Le champ devient nullable **et** requis : le mode strict l'exige.
    assert "optionnel" in schema["required"]
    assert "anyOf" in schema["properties"]["optionnel"]


def test_un_sous_modele_optionnel_nullable_est_accepte() -> None:
    """Un sous-modèle nullable s'écrit `anyOf [$ref, null]`.

    C'est la forme documentée par Groq pour un élément récursif
    facultatif : elle est acceptée telle quelle.
    """

    class Sous(BaseModel):
        valeur: str

    class Parent(BaseModel):
        obligatoire: Sous
        optionnel: Sous | None = None

    schema = schema_strict(Parent)
    assert est_strict(schema)
    assert schema["properties"]["optionnel"]["anyOf"][1] == {"type": "null"}


def test_un_sous_modele_avec_valeur_par_defaut_est_refuse() -> None:
    """Un `$ref` nu et facultatif est refusé : le mode strict l'ambiguïse.

    Pydantic produit `{"$ref": ...}` seul pour un sous-modèle doté d'une
    valeur par défaut. L'envelopper dans un `anyOf` n'est pas documenté par
    Groq pour ce cas : le module refuse donc de produire un schéma
    ambigu.
    """

    class Sous(BaseModel):
        valeur: str

    class Parent(BaseModel):
        enfant: Sous = Field(default_factory=Sous)

    with pytest.raises(SchemaNonStrict):
        schema_strict(Parent)


def test_un_sous_modele_requis_est_accepte() -> None:
    """Un `$ref` requis passe : c'est la forme recommandée."""

    class Sous(BaseModel):
        valeur: str

    class Parent(BaseModel):
        enfant: Sous

    schema = schema_strict(Parent)
    assert est_strict(schema)
    assert schema["$defs"]["Sous"]["additionalProperties"] is False


def test_le_verificateur_refuse_un_objet_ouvert() -> None:
    """Un objet sans `additionalProperties: false` n'est pas strict."""
    schema = {
        "type": "object",
        "properties": {"a": {"type": "string"}},
        "required": ["a"],
    }

    with pytest.raises(SchemaNonStrict):
        verifier_strict(schema)


def test_le_verificateur_refuse_un_champ_non_requis() -> None:
    """Un champ absent de `required` n'est pas strict."""
    schema = {
        "type": "object",
        "properties": {"a": {"type": "string"}, "b": {"type": "string"}},
        "required": ["a"],
        "additionalProperties": False,
    }

    with pytest.raises(SchemaNonStrict):
        verifier_strict(schema)


def test_le_verificateur_refuse_un_mot_cle_inconnu() -> None:
    """Un mot-clé inconnu est refusé, même dans un sous-objet."""
    schema = {
        "type": "object",
        "properties": {"a": {"type": "string", "unKeyword": "x"}},
        "required": ["a"],
        "additionalProperties": False,
    }

    with pytest.raises(SchemaNonStrict):
        verifier_strict(schema)


def test_le_verificateur_refuse_un_mot_cle_de_borne() -> None:
    """Les bornes ne font pas partie du sous-ensemble strict envoyé."""
    schema = {
        "type": "object",
        "properties": {"a": {"type": "string", "maxLength": 10}},
        "required": ["a"],
        "additionalProperties": False,
    }

    with pytest.raises(SchemaNonStrict):
        verifier_strict(schema)


def test_est_strict_ne_leve_pas() -> None:
    """`est_strict` répond par un booléen, sans lever d'exception."""
    assert est_strict({"type": "object", "properties": {}, "required": []}) is False
    assert (
        est_strict(
            {"type": "object", "properties": {}, "required": [], "additionalProperties": False}
        )
        is True
    )


def test_une_liste_vide_est_un_schema_strict_valide() -> None:
    """Un objet sans propriété est strict : tout champ produit est refusé."""

    class Vide(BaseModel):
        pass

    schema = schema_strict(Vide)
    assert schema["required"] == []
    assert schema["additionalProperties"] is False


def _objets(schema: dict) -> list[dict]:
    """Tous les objets d'un schéma, y compris les définitions."""
    resultat: list[dict] = []
    if schema.get("type") == "object" or "properties" in schema:
        resultat.append(schema)
    for definition in schema.get("$defs", {}).values():
        resultat.extend(_objets(definition))
    for variante in schema.get("anyOf", []):
        if isinstance(variante, dict):
            resultat.extend(_objets(variante))
    if isinstance(schema.get("items"), dict):
        resultat.extend(_objets(schema["items"]))
    return resultat

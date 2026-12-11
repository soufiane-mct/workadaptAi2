"""Génération de schémas JSON **stricts** pour les sorties structurées.

Groq applique un décodage contraint quand `strict: true` est demandé. Les
contraintes sont strictes, et un simple `model_json_schema()` de Pydantic
ne les respecte pas :

- tous les champs doivent être listés dans `required` ;
- `additionalProperties` doit valoir `false` partout ;
- un champ optionnel s'écrit `anyOf: [type, {"type": "null"}]` — jamais
  « absent de `required` » ;
- une valeur par défaut n'a pas sa place : elle trahirait l'incertitude.

Ce module transforme donc le schéma Pydantic en un schéma strict, et
**échoue bruyamment** si le résultat n'est pas conforme. Un agent dont le
schéma n'est pas strict-compatible ne peut pas être branché : mieux vaut
une erreur de construction qu'une sortie non conforme en production.

Le sous-ensemble accepté est celui **documenté par Groq** (« Schema
Requirements », console Groq, 11 décembre 2026) :

| Catégorie | Mots-clés acceptés |
|---|---|
| Primitives | `type` (`string`, `number`, `integer`, `boolean`, `null`) |
| Complexes | `properties`, `items`, `enum`, `additionalProperties`, `required` |
| Composition | `anyOf`, `$defs`, `$ref` |
| Documentation | `description`, `title` |

Règles de conversion, appliquées propriété par propriété :

- un champ **requis et non nullable** garde son type : le modèle **doit**
  le fournir ;
- un champ **optionnel** (typé `X | None`, donc déjà nullable dans le
  schéma Pydantic) reste nullable ;
- un champ **avec une valeur par défaut** devient nullable **et** requis :
  le mode strict l'exige, et la valeur par défaut est retirée du schéma
  pour ne pas laisser croire qu'elle est garantie ;
- les **bornes de validation** (`minLength`, `maximum`, `pattern`…) sont
  retirées du schéma envoy au modèle : le décodage contraint ne les
  supporte pas. Elles ne sont pas perdues pour autant — le serveur les
  applique en validant la sortie avec le modèle Pydantic. La contrainte
  reste donc réelle, elle est simplement appliquée par le serveur ;
- un `const` est converti en `enum` à une valeur, seule forme documentée
  par Groq.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

#: Sous-ensemble de mots-clés JSON Schema accepté par le décodage contraint
#: de Groq. Tout autre mot-clé est **retiré** du schéma envoyé, et non
#: rejeté : la validation de la valeur reste faite par le serveur.
MOTS_CLES_AUTORISES = frozenset(
    {
        "$defs",
        "$ref",
        "additionalProperties",
        "anyOf",
        "description",
        "enum",
        "items",
        "properties",
        "required",
        "title",
        "type",
    }
)

#: Mots-clés de **bornes** : retirés du schéma envoyé au modèle, mais
#: toujours appliqués par le serveur à la validation de la sortie.
MOTS_CLES_DE_BORNES = frozenset(
    {
        "const",
        "default",
        "examples",
        "exclusiveMaximum",
        "exclusiveMinimum",
        "format",
        "maxItems",
        "maxLength",
        "maximum",
        "minItems",
        "minLength",
        "minimum",
        "multipleOf",
        "pattern",
        "uniqueItems",
    }
)


class SchemaNonStrict(Exception):
    """Le schéma produit n'est pas compatible avec le décodage contraint."""


def _est_nullable(schema: dict[str, Any]) -> bool:
    """Vrai si une propriété est nullable dans le schéma Pydantic.

    Pydantic représente `X | None` par `anyOf: [X, {"type": "null"}]`.
    """
    if "anyOf" in schema:
        variantes = schema["anyOf"]
        return any(
            isinstance(variante, dict) and variante.get("type") == "null"
            for variante in variantes
        )
    return schema.get("type") == "null"


def _est_reference(schema: dict[str, Any]) -> bool:
    """Vrai si la propriété référence un sous-modèle Pydantic."""
    return "$ref" in schema


def _enveloppe_nullable(sous_schema: dict[str, Any]) -> dict[str, Any]:
    """Enveloppe une propriété en `anyOf [type, null]`.

    L'enveloppe ne garde que la documentation : le type réel est porté par
    la première variante, sinon l'enveloppe contredirait `null`.
    """
    enveloppe = {
        cle: valeur
        for cle, valeur in sous_schema.items()
        if cle in ("title", "description")
    }
    enveloppe["anyOf"] = [sous_schema, {"type": "null"}]
    return enveloppe


def _normaliser(schema: Any, *, chemin: str = "$") -> Any:
    """Applique les règles stricts à un fragment de schéma."""
    if isinstance(schema, list):
        return [_normaliser(item, chemin=chemin) for item in schema]
    if not isinstance(schema, dict):
        return schema

    resultat: dict[str, Any] = {}
    for cle, valeur in schema.items():
        if cle in MOTS_CLES_DE_BORNES:
            # Les bornes sont retirées : le décodage contraint ne les
            # supporte pas. Elles restent appliquées par le serveur, qui
            # valide la sortie avec le modèle Pydantic.
            if cle == "const" and "enum" not in schema:
                # `const` est converti en `enum` à une valeur : c'est la
                # seule forme documentée par Groq.
                resultat["enum"] = [valeur]
            continue
        if cle not in MOTS_CLES_AUTORISES:
            raise SchemaNonStrict(
                f"Mot-clé JSON Schema non supporté en mode strict : « {cle} » ({chemin})."
            )
        if cle == "properties" and isinstance(valeur, dict):
            proprietes: dict[str, Any] = {}
            for nom, sous_schema in valeur.items():
                proprietes[nom] = _normaliser(sous_schema, chemin=f"{chemin}.{nom}")
            resultat[cle] = proprietes
        elif cle == "$defs" and isinstance(valeur, dict):
            definitions: dict[str, Any] = {}
            for nom, sous_schema in valeur.items():
                definitions[nom] = _normaliser(sous_schema, chemin=f"{chemin}.$defs.{nom}")
            resultat[cle] = definitions
        else:
            resultat[cle] = _normaliser(valeur, chemin=chemin)

    # Un objet strict refuse les propriétés non déclarées.
    if resultat.get("type") == "object" or "properties" in resultat:
        proprietes = resultat.get("properties", {})
        requis_pydantic = set(resultat.get("required", []))

        for nom, sous_schema in proprietes.items():
            if not isinstance(sous_schema, dict):
                continue
            if _est_reference(sous_schema):
                # Un `$ref` ne peut pas être enveloppé dans un `anyOf` : le
                # mode strict ne l'accepte pas. Le champ doit donc être
                # requis, et le modèle doit le fournir.
                if nom not in requis_pydantic:
                    raise SchemaNonStrict(
                        f"Le champ « {nom} » ({chemin}) référence un sous-modèle "
                        "et doit être requis : un « $ref » ne peut pas être "
                        "rendu nullable en mode strict."
                    )
                continue
            if _est_nullable(sous_schema):
                # Déjà nullable : le mode strict l'accepte tel quel.
                continue
            if nom not in requis_pydantic:
                # Champ avec une valeur par défaut : il devient nullable
                # **et** requis, la valeur par défaut étant retirée.
                proprietes[nom] = _enveloppe_nullable(sous_schema)

        resultat["additionalProperties"] = False
        # Tous les champs sont requis : l'agent répond toujours le schéma
        # complet, y compris quand une information est absente (elle est
        # alors `null`).
        resultat["required"] = sorted(proprietes.keys())

    return resultat


def schema_strict(modele: type[BaseModel]) -> dict[str, Any]:
    """Schéma JSON strict d'un modèle Pydantic.

    Lève `SchemaNonStrict` si le schéma produit n'est pas conforme aux
    contraintes du décodage contraint.
    """
    if not (isinstance(modele, type) and issubclass(modele, BaseModel)):
        raise SchemaNonStrict("Le schéma strict exige un modèle Pydantic.")

    brut = modele.model_json_schema()
    schema = _normaliser(brut)
    verifier_strict(schema)
    return schema


def verifier_strict(schema: dict[str, Any]) -> None:
    """Vérifie qu'un schéma respecte les contraintes du mode strict.

    La vérification est récursive : un objet imbriqué non strict invalide
    l'ensemble de la sortie.
    """
    if not isinstance(schema, dict):
        raise SchemaNonStrict("Un schéma doit être un objet JSON.")

    for cle in schema:
        if cle not in MOTS_CLES_AUTORISES:
            raise SchemaNonStrict(
                f"Mot-clé JSON Schema non supporté en mode strict : « {cle} »."
            )

    if schema.get("type") == "object" or "properties" in schema:
        if schema.get("additionalProperties") is not False:
            raise SchemaNonStrict(
                "Un objet strict doit refuser les propriétés non déclarées "
                "(`additionalProperties: false`)."
            )
        proprietes = schema.get("properties", {})
        requis = set(schema.get("required", []))
        manquants = set(proprietes) - requis
        if manquants:
            raise SchemaNonStrict(
                "Tous les champs doivent être requis en mode strict. "
                f"Manquants : {sorted(manquants)}."
            )
        en_trop = requis - set(proprietes)
        if en_trop:
            raise SchemaNonStrict(
                f"Des champs requis n'existent pas dans le schéma : {sorted(en_trop)}."
            )
        for _nom, sous_schema in proprietes.items():
            verifier_strict(sous_schema)

    for cle in ("anyOf", "oneOf", "allOf"):
        for variante in schema.get(cle, []):
            if isinstance(variante, dict):
                verifier_strict(variante)

    if isinstance(schema.get("items"), dict):
        verifier_strict(schema["items"])

    for _nom, definition in schema.get("$defs", {}).items():
        verifier_strict(definition)


def est_strict(schema: dict[str, Any]) -> bool:
    """Vrai si un schéma respecte le mode strict, sans lever d'exception."""
    try:
        verifier_strict(schema)
    except SchemaNonStrict:
        return False
    return True

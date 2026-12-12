"""Cloisonnement des données par entreprise (`organization_id`).

Le produit est vendu **mono-entreprise** : une installation appartient à une
seule entreprise. Le schéma est néanmoins préparé pour en accueillir
plusieurs, et l'isolation est **structurelle** : elle n'est pas laissée à la
vigilance de chaque appel applicatif.

Le principe est simple, et volontairement strict :

1. chaque donnée métier porte une colonne `organization_id` ;
2. une table qui porte cette colonne est **cloisonnée** ;
3. le serveur exécute chaque requête dans le contexte d'une organisation ;
4. le filtre global ajoute alors `organization_id = <organisation courante>`
   à toute lecture, mise à jour ou suppression portant sur une table
   cloisonnée ;
5. si aucune organisation courante n'est définie, la requête **échoue** :
   mieux vaut une erreur explicite qu'une lecture non cloisonnée.

Le point 5 est ce qui distingue cette brique d'un simple filtre
applicatif : il est **impossible** de lire une donnée cloisonnée sans
avoir déclaré pour qui on lit. Un `SELECT` oublié dans un service ne
renvoie pas « les données de tout le monde » : il lève `TenantNonDefini`.

L'écriture est cloisonnée de la même façon : chaque nouvelle ligne est
rattachée à l'organisation courante **avant** la compilation de
l'instruction, et une écriture faite sans organisation est refusée avec
la même erreur explicite.

Deux exceptions existent, et elles sont strictement délimitées :

- la **résolution d'identité** (`resolution_identite`) : au moment de la
  connexion, l'organisation ne peut pas être connue avant d'avoir trouvé
  le compte. La recherche porte sur une adresse e-mail unique dans toute
  l'installation, et l'organisation est déduite du compte trouvé ;
- la **portée plateforme** (`portee_plateforme`) : le worker de la file
  d'agents traverse les organisations pour choisir son prochain travail.
  Il réentre dans le cloisonnement dès qu'il tient un travail, avec
  l'organisation portée par ce travail.

Aucune de ces deux exceptions n'est utilisée ailleurs : `resolution_identite`
ne sert qu'à retrouver un compte, `portee_plateforme` qu'à la file de
travail. Elles sont vérifiées par `tests/test_isolation_tenant.py`.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from sqlalchemy import Table, event, inspect, select
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select, visitors

#: Nom de la colonne qui porte l'organisation d'une donnée cloisonnée.
COLONNE_ORGANISATION = "organization_id"

#: Slug de l'organisation de l'installation (mono-entreprise V1).
SLUG_ORGANISATION_DEFAUT = "default"

#: Identifiant de l'organisation de l'installation.
#:
#: Il est **fixe** : la migration d'installation le crée sous cet
#: identifiant, et le jeu de données de test le retrouve tel quel. Deux
#: installations successives de la même base le partagent sans qu'une
#: ligne soit pour autant attribuée à la mauvaise entreprise.
ORGANISATION_DEFAUT = uuid.UUID("11111111-1111-4111-8111-111111111111")

#: Nom affiché de l'organisation de l'installation.
NOM_ORGANISATION_DEFAUT = "WorkAdapt AI"

#: Organisation courante de la requête en cours.
_organisation_courante: ContextVar[uuid.UUID | None] = ContextVar(
    "workadapt_organisation_courante", default=None
)

#: Profondeur des exceptions au cloisonnement (résolution d'identité,
#: portée plateforme). Un compteur plutôt qu'un booléen : les contextes
#: peuvent s'imbriquer, et le dernier `reset` doit tout restaurer.
_hors_cloisonnement: ContextVar[int] = ContextVar("workadapt_hors_cloisonnement", default=0)


class TenantNonDefini(Exception):
    """Aucune organisation courante : une donnée cloisonnée ne peut pas être lue.

    C'est une **erreur de programmation**, pas une erreur d'utilisateur :
    un service a oublié de déclarer l'organisation pour le compte de
    qui il travaille. Le message est explicite pour que la faute soit
    trouvée, pas contournée.
    """


# ---------------------------------------------------------------------------
# Contexte d'organisation
# ---------------------------------------------------------------------------


def _normaliser(organisation: uuid.UUID | str) -> uuid.UUID:
    """Accepte un UUID ou une chaîne et renvoie toujours un UUID."""
    if isinstance(organisation, uuid.UUID):
        return organisation
    return uuid.UUID(str(organisation))


def organization_courante() -> uuid.UUID | None:
    """Organisation de la requête en cours, ou `None` si aucune n'est déclarée."""
    return _organisation_courante.get()


def exiger_organization() -> uuid.UUID:
    """Organisation courante, ou erreur explicite si aucune n'est déclarée."""
    organisation = _organisation_courante.get()
    if organisation is None:
        raise TenantNonDefini(
            "Aucune organisation courante n'est déclarée : cette requête "
            "toucherait des données cloisonnées sans périmètre. Déclarez "
            "l'organisation avant d'accéder aux données."
        )
    return organisation


@contextmanager
def contexte_organization(organisation: uuid.UUID | str) -> Iterator[uuid.UUID]:
    """Exécute un bloc dans le contexte d'une organisation.

    Le contexte est **restauré** à la sortie, même en cas d'exception :
    une requête qui échoue ne laisse pas l'organisation courante
    déformée pour la requête suivante.
    """
    identifiant = _normaliser(organisation)
    jeton = _organisation_courante.set(identifiant)
    try:
        yield identifiant
    finally:
        _organisation_courante.reset(jeton)


def slug_organisation_courante(session: Session) -> str | None:
    """Slug de l'organisation courante, ou `None` si elle n'est pas connue.

    Le registre des entreprises est **global** : cette lecture ne porte
    sur aucune donnée d'entreprise, seulement sur la ligne qui nomme le
    périmètre courant.
    """
    from app.models import Organization

    organisation = organization_courante()
    if organisation is None:
        return None
    slug = session.scalar(
        select(Organization.slug).where(Organization.id == organisation)
    )
    return str(slug) if slug else None


def organisation_synthetique(session: Session) -> bool:
    """Vrai si l'organisation courante est explicitement synthétique.

    La liste vient de la **configuration** (`LLM_SYNTHETIC_ORGANIZATION_SLUGS`) :
    elle est donc lisible, et auditable. Sans elle, le chemin « charge utile
    synthétique » est fermé — c'est le fail-closed du garde-fou de
    confidentialité, et il vaut pour **tous** les agents, pas pour un seul.
    """
    from app.core.config import settings

    slug = slug_organisation_courante(session)
    if not slug:
        return False
    return slug.strip().lower() in settings.llm_synthetic_organization_list


@contextmanager
def _exception_cloisonnement() -> Iterator[None]:
    """Suspend temporairement le cloisonnement."""
    jeton = _hors_cloisonnement.set(_hors_cloisonnement.get() + 1)
    try:
        yield
    finally:
        _hors_cloisonnement.reset(jeton)


def poser_organization(organisation: uuid.UUID | str | None) -> uuid.UUID | None:
    """Fixe l'organisation courante pour la durée du processus.

    Réservé aux outils en ligne de commande (seed, provisionnement d'un
    administrateur ou d'un poste) et aux tests : ce sont des processus
    courts, dont la vie entière relève d'une seule organisation. Les
    requêtes HTTP, elles, utilisent `contexte_organization`, qui restaure
    le contexte.

    `None` efface le périmètre : la lecture d'une donnée cloisonnée
    échoue alors explicitement.
    """
    identifiant = None if organisation is None else _normaliser(organisation)
    _organisation_courante.set(identifiant)
    return identifiant


@contextmanager
def resolution_identite() -> Iterator[None]:
    """Résolution d'un compte : l'organisation n'est pas encore connue.

    Utilisée **uniquement** au moment d'une connexion ou d'un
    rafraîchissement de session, où il faut trouver le compte avant de
    connaître son organisation. La recherche porte sur une valeur unique
    dans toute l'installation (adresse e-mail, empreinte de jeton).
    """
    with _exception_cloisonnement():
        yield


@contextmanager
def portee_plateforme() -> Iterator[None]:
    """Opération de plateforme : elle traverse volontairement les organisations.

    Réservée à la **file de travail** des agents, qui doit choisir son
    prochain travail parmi toutes les organisations. Le traitement du
    travail, lui, revient dans le cloisonnement de son organisation.
    """
    with _exception_cloisonnement():
        yield


# ---------------------------------------------------------------------------
# Filtre global
# ---------------------------------------------------------------------------


def _est_cloisonnee(table: Table) -> bool:
    """Une table est cloisonnée si et seulement si elle porte la colonne."""
    return COLONNE_ORGANISATION in table.c


def _tables_references(statement: Any) -> list[Table]:
    """Tables **et** sous-requêtes référencées par une instruction.

    Le parcours est exhaustif : il descend dans les sous-requêtes. C'est
    ce qui rend la détection fiable — une donnée cloisonnée cachée dans
    une sous-requête est tout de même détectée, et déclenche donc
    l'interdiction de lire sans organisation déclarée.
    """
    tables: list[Table] = []
    vues: set[int] = set()
    for element in visitors.iterate(statement):
        if isinstance(element, Table):
            identifiant = id(element)
            if identifiant not in vues:
                vues.add(identifiant)
                tables.append(element)
    return tables


def _froms_cloisonnes(from_: Any, profondeur: int = 0) -> list[tuple[Any, Any]]:
    """Couples (élément SQL, colonne d'organisation) à filtrer dans un FROM.

    L'élément SQL est la table ou l'alias **du niveau courant** : le
    critère doit porter sur ce qui est réellement dans la clause FROM,
    jamais sur une table profondeur plus loin — sinon la requête
    produirait un produit cartésien.
    """
    resultats: list[tuple[Any, Any]] = []
    if profondeur > 6:
        return resultats

    if isinstance(from_, Table):
        if _est_cloisonnee(from_):
            resultats.append((from_, from_.c[COLONNE_ORGANISATION]))
        return resultats

    # Alias ou sous-requête : l'élément encapsulé décide.
    element = getattr(from_, "element", None)
    if element is not None:
        if isinstance(element, Table):
            # Un alias de table porte les mêmes colonnes que la table.
            if COLONNE_ORGANISATION in from_.c:
                resultats.append((from_, from_.c[COLONNE_ORGANISATION]))
            return resultats
        if isinstance(element, Select):
            # Un alias de SELECT : le filtre doit être appliqué **à
            # l'intérieur**, sinon il porterait sur une table absente de
            # la clause FROM courante.
            _filtrer_select_encapsule(from_, element)
        return resultats

    # Jointure : les deux branches sont au même niveau.
    gauche = getattr(from_, "left", None)
    droite = getattr(from_, "right", None)
    if gauche is not None:
        resultats.extend(_froms_cloisonnes(gauche, profondeur + 1))
    if droite is not None:
        resultats.extend(_froms_cloisonnes(droite, profondeur + 1))
    return resultats


def _filtrer_select_encapsule(alias: Any, select_interne: Select) -> None:
    """Applique le filtre à l'intérieur d'un alias de SELECT.

    Le SELECT encapsulé est remplacé par sa version filtrée, et l'alias
    pointe désormais dessus. La mutation porte sur l'alias, pas sur le
    SELECT d'origine : le SELECT reste intact pour le code qui le
    réutilise.
    """
    filtre = select_interne
    modifie = False
    for table in _tables_references(select_interne):
        if _est_cloisonnee(table):
            filtre = filtre.where(table.c[COLONNE_ORGANISATION] == exiger_organization())
            modifie = True
    if modifie:
        alias.element = filtre


def _criteres_organisation(
    statement: Any,
    organisation: uuid.UUID,
) -> tuple[Any, bool]:
    """Renvoie l'instruction enrichie du critère d'organisation.

    Le second élément indique si l'instruction a été modifiée.
    """
    if isinstance(statement, Select):
        criteres: list[Any] = []
        for from_ in statement.get_final_froms():
            for _, colonne in _froms_cloisonnes(from_):
                criteres.append(colonne == organisation)
        if not criteres:
            return statement, False
        return statement.where(*criteres), True

    # `UPDATE` et `DELETE` en masse portent leur table cible.
    table = getattr(statement, "table", None)
    if isinstance(table, Table) and _est_cloisonnee(table):
        return statement.where(table.c[COLONNE_ORGANISATION] == organisation), True

    return statement, False


def _filtre_tenant(execute_state: Any) -> None:
    """Filtre global : restreint chaque requête à l'organisation courante."""
    statement = execute_state.statement
    if not (
        execute_state.is_select or execute_state.is_update or execute_state.is_delete
    ):
        return

    tables = _tables_references(statement)
    if not any(_est_cloisonnee(table) for table in tables):
        return

    if _hors_cloisonnement.get() > 0:
        return

    organisation = _organisation_courante.get()
    if organisation is None:
        raise TenantNonDefini(
            "Aucune organisation courante n'est déclarée : cette requête "
            "toucherait des données cloisonnées sans périmètre. Déclarez "
            "l'organisation avant d'accéder aux données."
        )

    nouveau, modifie = _criteres_organisation(statement, organisation)
    if modifie:
        execute_state.statement = nouveau


def installer_filtre_tenant() -> None:
    """Branche le cloisonnement sur toutes les sessions SQLAlchemy.

    Trois pièces, complémentaires :

    1. le **filtre global** (`do_orm_execute`) restreint les requêtes à
       l'organisation courante, et refuse toute lecture sans organisation ;
    2. l'**attribution** (`before_flush`) rattache chaque nouvelle ligne à
       l'organisation courante, et refuse l'écriture sans organisation ;
    3. la **garde de `Session.get`** (`SessionCloisonnee`) ferme la brèche
       du cache d'identité.

    Les écoutes sont posées sur la classe `Session` : elles s'appliquent
    donc à toutes les sessions, y compris celles créées hors de FastAPI
    (worker, seed, outils d'administration).
    """
    event.listen(Session, "do_orm_execute", _filtre_tenant)
    event.listen(Session, "before_flush", _avant_flush)


# ---------------------------------------------------------------------------
# Écriture : attribution de l'organisation
# ---------------------------------------------------------------------------


def _table_de(instance: Any) -> Table | None:
    """Table SQLAlchemy d'une instance ORM, si elle en porte une."""
    try:
        etat = inspect(instance)
    except Exception:  # pragma: no cover - objet non ORM
        return None
    return etat.mapper.local_table


def attribuer_organisation(session: Session) -> None:
    """Rattache chaque nouvelle ligne à l'organisation courante.

    L'attribution a lieu **avant** la compilation de l'instruction, dans
    l'événement `before_flush`. C'est ce qui rend l'échec lisible : une
    écriture faite sans organisation lève `TenantNonDefini` **telle
    quelle**, et non une erreur SQL enveloppée dans un `StatementError`.
    L'appelant peut donc la traiter directement, et le message reste
    intelligible au lieu d'être noyé dans une chaîne d'exception.

    Seules les lignes **nouvelles** sont concernées : une ligne déjà
    enregistrée porte son organisation, et la déplacer serait une
    opération de plateforme — hors du périmètre du V1.

    Une ligne d'une table partagée (`skills`, `agent_prompts`,
    `organizations`) n'est pas concernée : elle ne porte pas d'organisation.
    """
    organisation = _organisation_courante.get()
    for instance in session.new:
        table = _table_de(instance)
        if table is None or not _est_cloisonnee(table):
            continue
        if organisation is None:
            raise TenantNonDefini(
                "Aucune organisation courante n'est déclarée : cette écriture "
                "porterait une ligne sans périmètre. Déclarez l'organisation "
                "avant d'écrire."
            )
        setattr(instance, COLONNE_ORGANISATION, organisation)


def _avant_flush(session: Session, flush_context: Any, instances: Any) -> None:
    """Événement `before_flush` : attribue l'organisation avant compilation.

    Le troisième argument de l'événement est le paramètre `objects` de
    `Session.flush()`, déprécié et nul dans l'usage courant : ce sont
    `session.new` qui font foi.
    """
    attribuer_organisation(session)


# ---------------------------------------------------------------------------
# Lecture par clé primaire : garde du cache d'identité
# ---------------------------------------------------------------------------


def verifier_organisation_de_ligne(instance: Any) -> Any:
    """Vérifie qu'une ligne appartient bien à l'organisation courante.

    Une ligne d'une table partagée est renvoyée telle quelle. Une ligne
    cloisonnée qui n'appartient pas à l'organisation courante est traitée
    comme **absente** : l'appelant ne reçoit rien, exactement comme si la
    ligne n'existait pas.
    """
    table = _table_de(instance)
    if table is None or not _est_cloisonnee(table):
        return instance
    organisation = _organisation_courante.get()
    if organisation is None:
        raise TenantNonDefini(
            "Aucune organisation courante n'est déclarée : cette lecture "
            "toucherait des données cloisonnées sans périmètre. Déclarez "
            "l'organisation avant d'accéder aux données."
        )
    if getattr(instance, COLONNE_ORGANISATION, None) != organisation:
        return None
    return instance


class SessionCloisonnee(Session):
    """Session SQLAlchemy qui applique le cloisonnement à la lecture par clé.

    `Session.get()` peut servir une ligne **depuis le cache d'identité**
    sans exécuter la moindre requête : le filtre global n'est alors pas
    appliqué, et une ligne d'une autre organisation pourrait ressortir.
    Cette classe ferme la brèche : la ligne rendue est vérifiée, et une
    ligne qui n'appartient pas à l'organisation courante est traitée comme
    absente.
    """

    def get(self, entity: Any, ident: Any, **kwargs: Any) -> Any:
        instance = super().get(entity, ident, **kwargs)
        if instance is None:
            return None
        return verifier_organisation_de_ligne(instance)


# ---------------------------------------------------------------------------
# Organisation de l'installation
# ---------------------------------------------------------------------------


def organisation_installation(session: Session) -> uuid.UUID:
    """Organisation de l'installation (mono-entreprise V1).

    Elle est lue dans la table `organizations`, qui n'est **pas**
    cloisonnée : c'est le registre des entreprises, pas la donnée d'une
    entreprise.
    """
    from app.models import Organization

    identifiant = session.scalar(
        select(Organization.id).where(Organization.slug == SLUG_ORGANISATION_DEFAUT)
    )
    if identifiant is None:
        raise TenantNonDefini(
            "Aucune organisation n'est enregistrée pour cette installation. "
            "Lancez l'initialisation de la base (seed) avant d'utiliser le service."
        )
    return _normaliser(identifiant)


@contextmanager
def contexte_installation(session: Session) -> Iterator[uuid.UUID]:
    """Exécute un bloc dans le contexte de l'organisation de l'installation."""
    identifiant = organisation_installation(session)
    with contexte_organization(identifiant):
        yield identifiant


# ---------------------------------------------------------------------------
# Résolution d'identité
# ---------------------------------------------------------------------------


def resoudre_compte_par_email(
    session: Session,
    email: str,
) -> tuple[uuid.UUID, uuid.UUID] | None:
    """Retrouve un compte et son organisation à partir de son adresse e-mail.

    C'est le **seul** endroit du produit où une donnée cloisonnée est lue
    sans que l'organisation soit déjà connue : au moment d'une connexion,
    on ne peut pas connaître l'organisation avant d'avoir trouvé le
    compte. La recherche porte sur une adresse **unique dans toute
    l'installation** : elle renvoie donc au plus une ligne, et cette ligne
    porte l'organisation à utiliser ensuite.

    Le mot de passe n'est **pas** vérifié ici : cette fonction ne dit pas
    que le compte est légitime, elle dit seulement où il se trouve.
    """
    from app.models import User

    with resolution_identite():
        ligne = session.execute(
            select(User.id, User.organization_id).where(User.email == email)
        ).first()
    if ligne is None:
        return None
    return _normaliser(ligne[0]), _normaliser(ligne[1])


def email_deja_utilisee(session: Session, email: str) -> bool:
    """Une adresse e-mail est unique dans **toute** l'installation.

    L'adresse est l'identité de connexion : elle reste donc unique
    globalement, même si les données sont cloisonnées. Rendre cette
    unicité propre à chaque organisation obligerait l'écran de connexion
    à demander l'entreprise — c'est du multi-tenant applicatif, hors du
    périmètre du V1 mono-entreprise.
    """
    from app.models import User

    with resolution_identite():
        return session.scalar(select(User.id).where(User.email == email)) is not None

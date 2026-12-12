"""Recette HTTP reelle - lot T8 (veille technologique et catalogue versionne).

Cette recette interroge **l'API en fonctionnement** et verifie les
comportements visibles par l'administrateur :

1. l'etat de la veille est **serveur** : catalogue versionne, propositions
   et budget de recherche ;
2. la veille est **reservee a l'administrateur** : un collaborateur n'y
   accede pas ;
3. le service HTTP ne fait **jamais** d'appel au fournisseur : il depose un
   travail dans la file, et c'est le worker qui le traite ;
4. tant que la retention zero n'est pas prouvee, la veille de donnees
   reelles est **bloquee**, et le compte rendu le dit explicitement ;
5. la recherche web sans cle est **indisponible**, et l'etat le dit :
   rien n'est simule ;
6. une proposition se **decide** par l'API : refus motive, demande de
   modification, et approbation publiee - avec sa nouvelle version ;
7. une competence inexistante est **refusee** par le serveur.

Elle utilise les comptes de demonstration du projet (mot de passe lu dans la
configuration, jamais code en dur dans l'outil).

Usage :
    python -m tools.recette_http_t8
"""

from __future__ import annotations

import sys

import httpx

from app.core.config import settings

#: Adresse de l'API de recette.
BASE = "http://127.0.0.1:8010/api/v1"

#: Route de sante : elle est a la racine, hors du prefixe de version.
SANTE = "http://127.0.0.1:8010/health"

#: Compte administrateur de demonstration : seul habilite a decider.
EMAIL_ADMIN = "yassine.berrada@workadapt.demo"

#: Compte collaborateur de demonstration : il ne doit pas acceder a la
#: veille.
EMAIL_COLLABORATEUR = "soufiane.mechta@workadapt.demo"


def _ligne(titre: str, valeur: object) -> None:
    """Affiche une ligne de recette."""
    print(f"{titre:<46}: {valeur}")


def _titre(texte: str) -> None:
    """Affiche un bandeau de section."""
    print()
    print("=" * 76)
    print(texte)
    print("=" * 76)


def _connexion(client: httpx.Client, email: str) -> tuple[str | None, str]:
    """Connecte un compte de demonstration et renvoie (jeton, message)."""
    reponse = client.post(
        f"{BASE}/auth/login",
        json={"email": email, "password": settings.seed_password},
    )
    if reponse.status_code != 200:
        return None, f"connexion refusée ({reponse.status_code}) : {reponse.text[:120]}"
    return reponse.json()["access_token"], "connecté"


#: Propositions déposées par la recette : elles sont retirées à la fin.
DEPOSEES: list[str] = []


def _proposition_de_recette() -> str | None:
    """Dépose une proposition d'essai dans l'organisation de démonstration.

    La proposition est déposée par **le service du produit**, jamais par
    l'API : c'est le même chemin que celui de l'agent de veille. Elle
    permet d'exercer la décision humaine sans attendre une passe de
    veille réelle, et elle est retirée après la recette.

    Chaque proposition porte un **outil distinct** : le serveur n'accepte
    qu'une proposition en attente par outil, et la recette enchaîne
    plusieurs décisions.
    """
    import uuid

    from app.core.db import SessionLocal
    from app.core.tenant import ORGANISATION_DEFAUT, contexte_organization
    from app.services import catalogue_proposals

    outil = f"outil-recette-veille-{uuid.uuid4().hex[:8]}"
    session = SessionLocal()
    try:
        with contexte_organization(ORGANISATION_DEFAUT):
            proposition = catalogue_proposals.deposer(
                session,
                outil=outil,
                libelle="Outil de recette veille",
                famille="Recette",
                justification=(
                    "Proposition deposee par la recette HTTP du lot T8 : "
                    "elle ne simule pas un agent, elle exerce la decision "
                    "humaine sur une proposition reellement deposee."
                ),
                sources=[
                    {
                        "url": "observation:0000000000000000",
                        "date": "2026-12-12",
                        "titre": "Observation de recette",
                        "type": "OBSERVATION",
                    }
                ],
            )
            session.commit()
            if proposition is None:
                return None
            DEPOSEES.append(str(proposition.id))
            return str(proposition.id)
    finally:
        session.close()


def _retirer_propositions() -> str | None:
    """Retire les propositions de recette, et les versions qu'elles ont produites.

    Une approbation publie une version du catalogue : cette version est
    **globale**. La recette la retire donc, pour que le catalogue de la
    base de recette reste celui du produit, et que la recette soit
    rejouable.

    Les propositions **d'une exécution précédente** sont retirées aussi :
    une recette interrompue ne doit pas laisser de trace.
    """
    from sqlalchemy import select

    from app.core.db import SessionLocal
    from app.core.tenant import ORGANISATION_DEFAUT, contexte_organization
    from app.models import CatalogueProposal, CatalogueVersion
    from app.services import catalogue

    session = SessionLocal()
    try:
        with contexte_organization(ORGANISATION_DEFAUT):
            propositions = session.scalars(
                select(CatalogueProposal).where(
                    CatalogueProposal.outil.like("outil-recette-veille%")
                )
            ).all()
            for proposition in propositions:
                for version in session.scalars(
                    select(CatalogueVersion).where(CatalogueVersion.proposal_id == proposition.id)
                ).all():
                    session.delete(version)
                session.delete(proposition)
            session.commit()
            catalogue.reinitialiser()
            catalogue.rafraichir(session, force=True)
            derniere = session.scalar(
                select(CatalogueVersion).order_by(CatalogueVersion.created_at.desc())
            )
            return str(derniere.version) if derniere is not None else None
    finally:
        session.close()


def main() -> int:  # pragma: no cover - outil de recette
    """Execute la recette et renvoie 0 en cas de succes."""
    problemes: list[str] = []

    with httpx.Client(timeout=30.0) as client:
        _titre("CONNEXIONS")
        jeton_admin, message_admin = _connexion(client, EMAIL_ADMIN)
        _ligne(f"compte administrateur ({EMAIL_ADMIN})", message_admin)
        jeton_collaborateur, message_collaborateur = _connexion(client, EMAIL_COLLABORATEUR)
        _ligne(f"compte collaborateur ({EMAIL_COLLABORATEUR})", message_collaborateur)
        if not jeton_admin or not jeton_collaborateur:
            problemes.append("connexion impossible pour au moins un compte")
            return 1
        entetes_admin = {"Authorization": f"Bearer {jeton_admin}"}
        entetes_collaborateur = {"Authorization": f"Bearer {jeton_collaborateur}"}

        _titre("ETAT DE LA VEILLE - SERVEUR")
        etat = client.get(f"{BASE}/admin/veille", headers=entetes_admin)
        _ligne("statut", etat.status_code)
        if etat.status_code != 200:
            print(etat.text)
            return 1
        corps = etat.json()
        catalogue = corps["catalogue"]
        recherche = corps["recherche_web"]
        _ligne("version du catalogue", catalogue["version"])
        _ligne("empreinte du catalogue", catalogue["empreinte"][:24] + "…")
        _ligne("outils rattachés", catalogue["suivies"])
        _ligne("outils connus du produit", catalogue["catalogue"])
        _ligne("propositions par état", corps["propositions"])
        _ligne("fournisseur de recherche", recherche["fournisseur"])
        _ligne("recherche web disponible", recherche["disponible"])
        _ligne("plafond journalier", recherche["plafond_jour"])
        _ligne("plafond mensuel", recherche["plafond_mois"])
        _ligne("compétences suivies publiées", len(corps["competences"]))
        _ligne("statut de l'agent", corps["agent"].get("statut"))
        _ligne("message de l'agent", corps["agent"].get("message"))
        if not catalogue["version"]:
            problemes.append("l'état ne publie pas la version du catalogue")
        if not corps["competences"]:
            problemes.append(
                "l'état ne publie aucune compétence suivie : l'écran "
                "d'administration ne peut pas proposer de rattachement réel"
            )
        if recherche["disponible"] and recherche["fournisseur"] is None:
            problemes.append("la recherche est annoncée disponible sans fournisseur")

        _titre("VEILLE RESERVEE A L'ADMINISTRATEUR")
        refus = client.get(f"{BASE}/admin/veille", headers=entetes_collaborateur)
        _ligne("statut (collaborateur)", refus.status_code)
        if refus.status_code not in (401, 403):
            problemes.append(
                f"un collaborateur a pu consulter la veille : statut {refus.status_code}"
            )
        refus_lancer = client.post(
            f"{BASE}/admin/veille/lancer",
            headers=entetes_collaborateur,
            json={"requetes_web": []},
        )
        _ligne("statut du dépôt (collaborateur)", refus_lancer.status_code)
        if refus_lancer.status_code not in (401, 403):
            problemes.append("un collaborateur a pu déposer une veille")

        _titre("AUCUN APPEL AU FOURNISSEUR DEPUIS LE SERVICE HTTP")
        avant = client.get(SANTE).json()
        depose = client.post(
            f"{BASE}/admin/veille/lancer",
            headers=entetes_admin,
            json={"requetes_web": []},
        )
        _ligne("statut", depose.status_code)
        if depose.status_code != 200:
            print(depose.text)
            return 1
        compte = depose.json()
        for cle in ("candidats", "sources", "requetes_web", "lots"):
            _ligne(cle, compte.get(cle))
        _ligne("bloque", compte.get("bloque"))
        _ligne("message", compte.get("message"))
        apres = client.get(SANTE).json()
        _ligne(
            "requêtes de générations avant / après",
            f"{avant['llm']['quota']['requetes']} / {apres['llm']['quota']['requetes']}",
        )
        _ligne("données réelles autorisées", apres["llm"]["donnees_reelles_autorisees"])
        if avant["llm"]["quota"]["requetes"] != apres["llm"]["quota"]["requetes"]:
            problemes.append("une requête de génération est partie depuis le service HTTP")
        if apres["llm"]["donnees_reelles_autorisees"]:
            problemes.append("le transfert de données réelles devrait rester bloqué")
        if compte.get("bloque") != "DONNEES_REELLES_BLOQUEES":
            problemes.append(
                "le blocage des données réelles n'est pas signalé : la "
                "rétention zéro n'est pourtant pas prouvée"
            )
        if compte.get("lots"):
            problemes.append("des lots ont été déposés alors que les données réelles sont bloquées")

        _titre("PROPOSITIONS - SOURCES, DATES ET JUSTIFICATION")
        _retirer_propositions()
        _proposition_de_recette()
        liste = client.get(f"{BASE}/admin/veille/propositions", headers=entetes_admin)
        _ligne("statut", liste.status_code)
        if liste.status_code != 200:
            print(liste.text)
            return 1
        propositions = liste.json()
        _ligne("propositions listées", len(propositions))
        for proposition in propositions:
            _ligne(f"  {proposition['outil']}", proposition["statut"])
            _ligne("    origine", proposition["origine"])
            _ligne("    catalogue de référence", proposition["catalogue_version"])
            _ligne("    justification", proposition["justification"][:70])
            for source in proposition.get("sources") or []:
                _ligne(
                    "    source",
                    f"{source.get('url') or source.get('reference')} ({source.get('date')})",
                )
            if not proposition.get("sources"):
                problemes.append(f"la proposition {proposition['outil']} ne cite aucune source")
            for source in proposition.get("sources") or []:
                if not source.get("date"):
                    problemes.append(f"une source de {proposition['outil']} ne porte pas de date")
                if source.get("type") == "OBSERVATION" and not str(
                    source.get("reference") or ""
                ).startswith("observation:"):
                    problemes.append(
                        f"une source d'observation de {proposition['outil']} "
                        "n'est pas pseudonymisée"
                    )

        _titre("DECISION HUMAINE - REFUS MOTIVE")
        identifiant = _proposition_de_recette()
        if not identifiant:
            print("  aucune proposition a deposer : la decision n'est pas exercee")
            problemes.append("la proposition de recette n'a pas pu etre deposee")
        else:
            reponse = client.post(
                f"{BASE}/admin/veille/propositions/{identifiant}/refuser",
                headers=entetes_admin,
                json={"motif": "Usage ponctuel : la proposition revient a la prochaine veille."},
            )
            _ligne("statut", reponse.status_code)
            if reponse.status_code != 200:
                print(reponse.text)
                problemes.append("le refus motive n'a pas ete accepte")
            else:
                _ligne("statut de la proposition", reponse.json()["statut"])
                _ligne("motif conserve", reponse.json()["motif"])
                if reponse.json()["statut"] != "REJECTED":
                    problemes.append("le refus n'a pas change l'etat de la proposition")
                if not reponse.json().get("motif"):
                    problemes.append("le motif du refus n'a pas ete conserve")

        _titre("DECISION HUMAINE - DEMANDE DE MODIFICATION")
        identifiant = _proposition_de_recette()
        if identifiant:
            reponse = client.post(
                f"{BASE}/admin/veille/propositions/{identifiant}/demander-modification",
                headers=entetes_admin,
                json={"motif": "Preciser la famille de l'outil."},
            )
            _ligne("statut", reponse.status_code)
            if reponse.status_code != 200:
                print(reponse.text)
                problemes.append("la demande de modification n'a pas ete acceptee")
            else:
                _ligne("statut de la proposition", reponse.json()["statut"])
                _ligne("motif conserve", reponse.json()["motif"])
                if reponse.json()["statut"] != "CHANGES_REQUESTED":
                    problemes.append("la demande de modification n'a pas change l'etat")

        _titre("DECISION HUMAINE - COMPETENCE INEXISTANTE REFUSEE")
        identifiant = _proposition_de_recette()
        if identifiant:
            reponse = client.post(
                f"{BASE}/admin/veille/propositions/{identifiant}/approuver",
                headers=entetes_admin,
                json={
                    "motif": "Rattachement a une competence qui n'existe pas.",
                    "competence_code": "competence-inventee",
                },
            )
            _ligne("statut", reponse.status_code)
            _ligne("detail", reponse.json().get("detail"))
            if reponse.status_code != 409:
                problemes.append(
                    "le serveur a accepte une competence inexistante : "
                    f"statut {reponse.status_code}"
                )

        _titre("DECISION HUMAINE - APPROBATION ET PUBLICATION D'UNE VERSION")
        identifiant = _proposition_de_recette()
        if identifiant:
            catalogue_avant = client.get(f"{BASE}/admin/veille", headers=entetes_admin).json()[
                "catalogue"
            ]["version"]
            reponse = client.post(
                f"{BASE}/admin/veille/propositions/{identifiant}/approuver",
                headers=entetes_admin,
                json={
                    "motif": "Usage regulier sur les postes : outil a suivre.",
                    "competence_code": "devops",
                },
            )
            _ligne("statut", reponse.status_code)
            if reponse.status_code != 200:
                print(reponse.text)
                problemes.append("l'approbation n'a pas ete acceptee")
            else:
                corps = reponse.json()
                _ligne("statut de la proposition", corps["statut"])
                _ligne("competence visee", corps["competence_code"])
                _ligne("version appliquee", corps["version_appliquee"])
                catalogue_apres = client.get(f"{BASE}/admin/veille", headers=entetes_admin).json()[
                    "catalogue"
                ]["version"]
                _ligne(
                    "version du catalogue avant / apres", f"{catalogue_avant} / {catalogue_apres}"
                )
                if corps["statut"] != "APPROVED":
                    problemes.append("l'approbation n'a pas change l'etat de la proposition")
                if not corps.get("version_appliquee"):
                    problemes.append("l'approbation n'a pas produit de version du catalogue")
                if catalogue_apres == catalogue_avant:
                    problemes.append("l'approbation n'a pas change la version du catalogue")

        _titre("NETTOYAGE - LE CATALOGUE DE LA BASE RECONTIENT SA VERSION D'ORIGINE")
        version_en_base = _retirer_propositions()
        _ligne("version du catalogue en base apres nettoyage", version_en_base)
        propositions_finales = client.get(
            f"{BASE}/admin/veille/propositions", headers=entetes_admin
        ).json()
        _ligne("propositions restantes", len(propositions_finales))
        if propositions_finales:
            problemes.append("les propositions de recette n'ont pas ete retirees de la base")
        if version_en_base is None:
            problemes.append("la base ne porte plus aucune version du catalogue apres nettoyage")

    print()
    if problemes:
        for probleme in problemes:
            print(f"  PROBLEME : {probleme}")
        return 1
    print(
        "  OK : veille servie par le serveur, reservee a l'administrateur, "
        "blocage des donnees reelles signale, decisions motivees et "
        "competence inexistante refusee, aucun appel depuis le service HTTP."
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

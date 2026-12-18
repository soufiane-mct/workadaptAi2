"""Catalogue des outils : correspondance explicite, propositions tracées.

Deux constats de la recette réelle sont corrigés ici :

- **C2** — un document réel citant « CI/CD » (14 occurrences) était ignoré :
  la forme n'existait pas dans la carte outil → compétence. Les écritures
  « CI/CD », « CICD » et « CI CD » sont désormais déclarées explicitement ;
- **C3** — VS Code, Chrome, Terminal, n8n, PostgreSQL et Spring Boot ne
  mappaient vers aucune compétence, sans que rien ne dise qu'ils étaient
  connus. Ils sont désormais **tracés comme propositions de catalogue**,
  et **jamais** rattachés à une compétence par approximation.

Ces tests vérifient la règle centrale : une correspondance existe ou elle
n'existe pas ; aucune supposition ne crée un niveau.
"""

from app.db.seed import seed
from app.services import analysis, catalogue, cv

MOT_DE_PASSE = "Demo2026!"


# --- Le catalogue est versionné et lisible ----------------------------------


def test_le_catalogue_est_versionne() -> None:
    """Le catalogue porte une version : il est modifiable sans toucher au code."""
    assert catalogue.version()
    assert catalogue.mis_a_jour_le()


def test_le_catalogue_est_charge_une_seule_fois() -> None:
    """La table est en cache : elle ne bouge pas pendant l'exécution."""
    assert catalogue.correspondances() is catalogue.correspondances()
    assert catalogue.propositions() is catalogue.propositions()


def test_le_catalogue_est_en_lecture_seule() -> None:
    """Aucun chemin de lecture ne peut modifier la table en mémoire."""
    correspondances = catalogue.correspondances()
    try:
        correspondances["docker"] = "tests"  # type: ignore[index]
    except TypeError:
        return
    raise AssertionError("la table de correspondance doit être en lecture seule")


# --- C2 : les écritures de « CI/CD » sont reconnues -------------------------


def test_ci_cd_est_mappe_vers_la_competence_cicd() -> None:
    """« CI/CD » est une forme explicite, pas une approximation."""
    assert catalogue.code_pour("CI/CD") == "cicd"
    assert catalogue.code_pour("cicd") == "cicd"
    assert catalogue.code_pour("CI CD") == "cicd"
    assert catalogue.code_pour("ci/cd") == "cicd"


def test_la_declaration_de_ci_cd_cree_une_competence_suivie(session) -> None:
    """Une déclaration de « CI/CD » produit bien un écart sur la compétence."""
    seed(session, MOT_DE_PASSE)

    analysis.declarer(session, "emp-test-cicd", ["CI/CD"])
    session.commit()

    from sqlalchemy import select

    from app.models import Skill, SkillGap

    skill = session.scalar(select(Skill).where(Skill.code == "cicd"))
    assert skill is not None
    ecart = session.scalar(
        select(SkillGap).where(
            SkillGap.employee_id == "emp-test-cicd",
            SkillGap.skill_id == skill.id,
        )
    )
    assert ecart is not None
    assert ecart.basis == analysis.GapBasis.VERIFIED


def test_le_cv_releve_les_occurrences_de_ci_cd() -> None:
    """Les 14 occurrences de « CI/CD » d'un document réel sont relevées."""
    texte = "\n".join(
        [
            "Notre chaîne CI/CD doit rester verte.",
            "Mise en place de la CI/CD sur les dépôts.",
            "Revue de la configuration CI/CD.",
            "Alertes CI/CD déclenchées sur la branche principale.",
            "Documentation CI/CD publiée dans le wiki d'équipe.",
            "La CI/CD remplace les déploiements manuels de l'année dernière.",
            "Responsable de la CI/CD du périmètre plateforme.",
            "Le rapport de couverture alimente la CI/CD nightly.",
            "Migration de la CI/CD vers les runners internes.",
            "Astreinte sur la CI/CD pendant la bascule.",
            "Réduction du temps de cycle de la CI/CD.",
            "Le portail self-service expose les statuts CI/CD.",
            "Tests de non-régression sur la CI/CD du monorepo.",
            "Norme de nommage des jobs CI/CD.",
        ]
    )

    trouves = cv.mentions(texte)

    mention = next((item for item in trouves if item.code == "cicd"), None)
    assert mention is not None
    assert mention.terme == "ci/cd"
    assert len(mention.lignes) == 14


def test_le_cv_trace_les_outils_sans_competence_suivie() -> None:
    """VS Code est cité, tracé, et jamais rattaché.

    PostgreSQL, lui, **est** rattaché : le catalogue extended le rattache
    explicitement à la compétence `sql`. Un rattachement reste toujours
    explicite — il n'est jamais déduit d'une ressemblance de nom.
    """
    texte = "Usage de PostgreSQL en production et de VS Code au quotidien."

    trouves = cv.mentions(texte)
    propositions = cv.propositions(texte)

    # VS Code reste un outil connu sans compétence suivie : le dire ne
    # crée aucun niveau.
    assert all(item.code != "vscode" for item in trouves)

    termes = {proposition.terme for proposition in propositions}
    assert "vs code" in termes
    assert "postgresql" not in termes

    # PostgreSQL est rattaché, explicitement, à la compétence `sql`.
    mention = next((item for item in trouves if item.code == "sql"), None)
    assert mention is not None
    assert mention.terme == "postgresql"


def test_la_charge_utile_du_cv_conserve_les_propositions() -> None:
    """Le compte rendu du CV porte les propositions de catalogue."""
    charge = cv.analyser(
        b"PostgreSQL, n8n et Spring Boot au quotidien, avec Chrome et Terminal.",
        "cv.txt",
        "text/plain",
    )

    propositions = charge["catalogue"]
    termes = {item["terme"] for item in propositions}
    assert {"n8n", "spring boot", "chrome", "terminal"} <= termes
    for item in propositions:
        assert item["libelle"]
        assert item["famille"]
        assert item["lignes"]


# --- C3 : les outils connus sans compétence ne sont pas perdus --------------


def test_les_outils_du_catalogue_ne_produisent_aucun_niveau(session) -> None:
    """Déclarer « PostgreSQL » ne crée ni estimation, ni écart, ni niveau."""
    seed(session, MOT_DE_PASSE)

    analysis.declarer(session, "emp-test-catalogue", ["PostgreSQL", "VS Code", "n8n"])
    session.commit()

    from sqlalchemy import select

    from app.models import Skill, SkillEstimate, SkillGap

    for code in ("postgresql", "vscode", "n8n"):
        skill = session.scalar(select(Skill).where(Skill.code == code))
        assert skill is None, f"{code} ne doit pas devenir une compétence suivie"
        estimation = (
            session.scalar(
                select(SkillEstimate).where(
                    SkillEstimate.employee_id == "emp-test-catalogue",
                    SkillEstimate.skill_id == skill.id,
                )
            )
            if skill is not None
            else None
        )
        assert estimation is None
        ecart = (
            session.scalar(
                select(SkillGap).where(
                    SkillGap.employee_id == "emp-test-catalogue",
                    SkillGap.skill_id == skill.id,
                )
            )
            if skill is not None
            else None
        )
        assert ecart is None


def test_les_outils_du_catalogue_sont_connus_du_produit() -> None:
    """Ils sont connus : l'interface peut dire « outil cité, sans
    compétence suivie correspondante »."""
    for outil in ("VS Code", "Chrome", "Terminal", "n8n", "Spring Boot"):
        assert catalogue.est_outil_catalogue(outil) is True
        assert catalogue.proposition_pour(outil) is not None
        assert catalogue.code_pour(outil) is None


def test_un_outil_rattache_a_une_competence_suivie_n_est_pas_une_proposition() -> None:
    """Un outil explicitement rattaché n'est pas une proposition.

    PostgreSQL est rattaché à `sql` : il est donc une compétence suivie
    citée, et non un « outil connu sans compétence ». Le catalogue ne
    peut pas dire les deux.
    """
    assert catalogue.est_outil_catalogue("PostgreSQL") is True
    assert catalogue.code_pour("PostgreSQL") == "sql"
    assert catalogue.proposition_pour("PostgreSQL") is None


def test_un_outil_inconnu_n_est_pas_un_proposition() -> None:
    """Un terme absent du catalogue n'est pas inventé."""
    assert catalogue.est_outil_catalogue("tableurxyz") is False
    assert catalogue.proposition_pour("tableurxyz") is None
    assert catalogue.code_pour("tableurxyz") is None


def test_chaque_correspondance_designe_une_competence_suivie() -> None:
    """Aucune correspondance ne pointe vers une compétence inexistante."""
    for terme, code in catalogue.correspondances().items():
        pack = analysis.pack_de(code)
        assert pack is not None, f"« {terme} » pointe vers une compétence non suivie : {code}"

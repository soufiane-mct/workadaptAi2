"""Preuve de bout en bout de la veille : HTTP -> PostgreSQL.

Le script utilise **uniquement** l'API HTTP et la base de donnees : il ne
contourne aucune etape du produit. Il parle a un compte **synthetique**
(`emp-t7-veille`), dans une organisation declaree synthetique
(`preuve-t7`) : aucune donnee reelle n'est concernee.

Ce qui est prouve :

1. la projection, materialisee a la lecture, produit des signaux **sources**
   (URL, titre, date de publication, date de consultation, exigence
   d'origine) a partir des exigences de marche reelles de l'organisation ;
2. la **pertinence** applique la regle du serveur (importance + ecart connu)
   et le libelle en decoule ;
3. la projection est **idempotente** : deux lectures successives servent
   exactement les memes signaux ;
4. **promouvoir** un signal cree un ecart `VERIFIED` en base et une preuve
   `TECH_WATCH` portant toute la provenance ; une seconde promotion est
   refusee (409) ;
5. **ecarter** un signal le conserve en base avec sa source et ses dates,
   le masque de la lecture, et une seconde decision est refusee (409) ;
6. les decisions **survivent** a la projection suivante : un signal promu
   reste trace, un signal ecarte reste cache.

Le script est rejouable : sur une seconde execution il verifie l'etat deja
etabli (promotion et rejet deja faits) sans rien supprimer ni dupliquer.
"""

from __future__ import annotations

import io
import json
import sys
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from sqlalchemy import select  # noqa: E402

from app.core.db import SessionLocal  # noqa: E402
from app.core.tenant import contexte_organization  # noqa: E402
from app.models import (  # noqa: E402
    Evidence,
    MarketRequirement,
    Organization,
    Skill,
    SkillEstimate,
    SkillGap,
    TechSignal,
)
from app.models.enums import CollectionSource, GapBasis  # noqa: E402
from app.services import tech_signals as service  # noqa: E402

BASE = "http://127.0.0.1:8010/api/v1"
SLUG = "preuve-t7"
EMPLOYEE = "emp-t7-veille"
EMAIL = "veille.e2e@exemple.invalid"
MOT_DE_PASSE = "VeilleE2E!2026"

#: Competence dont un signal est promu en ecart.
SKILL_PROMUE = "angular"

#: Competence dont un signal est ecarte.
SKILL_ECARTEE = "devops"


class Echec(SystemExit):
    """Echec explicite de la preuve."""


def _attendu(condition: object, message: str) -> None:
    if not condition:
        raise Echec(f"ECHEC : {message}")


def _appel(
    methode: str, chemin: str, corps: dict | None = None, jeton: str | None = None
) -> tuple[int, object]:
    """Appel HTTP JSON, avec son code de retour."""
    donnees = json.dumps(corps).encode("utf-8") if corps is not None else None
    requete = urllib.request.Request(f"{BASE}{chemin}", data=donnees, method=methode)
    requete.add_header("Content-Type", "application/json")
    if jeton:
        requete.add_header("Authorization", f"Bearer {jeton}")
    try:
        with urllib.request.urlopen(requete, timeout=30) as reponse:
            brut = reponse.read().decode("utf-8")
            return reponse.status, json.loads(brut) if brut else None
    except urllib.error.HTTPError as erreur:
        brut = erreur.read().decode("utf-8")
        try:
            return erreur.code, json.loads(brut)
        except json.JSONDecodeError:
            return erreur.code, brut


def _connexion(email: str) -> str:
    """Ouvre une session et renvoie le jeton d'acces."""
    statut, corps = _appel("POST", "/auth/login", {"email": email, "password": MOT_DE_PASSE})
    if statut != 200:
        raise Echec(f"ECHEC : connexion impossible pour {email} : {statut} {corps}")
    return str(corps["access_token"])


def _date(valeur: str) -> datetime:
    """Date ISO 8601 servie par l'API, comparee en UTC."""
    return datetime.fromisoformat(valeur.replace("Z", "+00:00"))


def _libelle_pertinence(valeur: float) -> str:
    if valeur >= 0.75:
        return "HAUTE"
    if valeur >= 0.5:
        return "MOYENNE"
    return "FAIBLE"


@contextmanager
def _session_org():
    """Session en contexte d'organisation synthetique."""
    session = SessionLocal()
    try:
        organisation = session.scalar(select(Organization).where(Organization.slug == SLUG))
        if organisation is None:
            raise Echec(f"ECHEC : organisation de test absente : « {SLUG} ».")
        with contexte_organization(organisation.id):
            yield session
    finally:
        session.close()


def _code_etat(db) -> dict[str, bool]:
    """Pour chaque competence suivie : un ecart chiffre est-il connu ?

    C'est la definition du service : l'estimation existe et son niveau est
    inferieur a sa cible.
    """
    etats: dict[str, bool] = {}
    for code in (SKILL_PROMUE, SKILL_ECARTEE):
        skill = db.scalar(select(Skill).where(Skill.code == code))
        estimation = (
            db.scalar(
                select(SkillEstimate).where(
                    SkillEstimate.employee_id == EMPLOYEE,
                    SkillEstimate.skill_id == skill.id,
                )
            )
            if skill is not None
            else None
        )
        etats[code] = bool(estimation is not None and estimation.level < estimation.target)
    return etats


def _lire_signaux(jeton: str) -> list[dict]:
    statut, signaux = _appel("GET", "/profil/signaux", jeton=jeton)
    if statut != 200 or not isinstance(signaux, list):
        raise Echec(f"ECHEC : signaux illisibles : {statut} {signaux}")
    return signaux


def main() -> int:
    jeton = _connexion(EMAIL)
    print(f"1. connexion : OK ({EMAIL}, organisation synthetique {SLUG})")

    # -- 2. Lecture des signaux : la projection est materialisee a la lecture
    signaux = _lire_signaux(jeton)
    _attendu(bool(signaux), "aucun signal produit par la projection")
    print(f"2. GET /profil/signaux : {len(signaux)} signal(aux) pour {EMPLOYEE}")
    for signal in signaux:
        print(
            f"   - {signal['skill_code']:10s} {signal['nature']:11s} "
            f"{signal['importance']:10s} pertinence={signal['relevance']} "
            f"({signal['relevance_label']}) statut={signal['status']} "
            f"has_gap={signal['has_gap']} url={signal['url']}"
        )

    # -- 3. Provenance complete et pertinence reglee par le serveur
    with _session_org() as db:
        etats = _code_etat(db)
    codes_attendus = {SKILL_PROMUE, SKILL_ECARTEE}
    codes_servis = {signal["skill_code"] for signal in signaux}
    _attendu(
        bool(codes_servis) and codes_servis <= codes_attendus,
        f"competences servies inattendues : {sorted(codes_servis)}",
    )
    _attendu(
        SKILL_PROMUE in codes_servis,
        f"aucun signal servi pour la competence suivie {SKILL_PROMUE}",
    )
    for signal in signaux:
        _attendu(signal.get("employee_id") == EMPLOYEE, f"signal d'un autre collaborateur : {signal}")
        _attendu(str(signal.get("url", "")).startswith("https://"), f"signal sans URL source : {signal['id']}")
        _attendu(signal.get("source_date"), f"signal sans date de publication : {signal['id']}")
        _attendu(signal.get("retrieved_at"), f"signal sans date de consultation : {signal['id']}")
        _attendu(signal.get("market_requirement_id"), f"signal sans exigence d'origine : {signal['id']}")
        _attendu(
            signal.get("source_title") or signal.get("source"),
            f"signal sans source : {signal['id']}",
        )
        _attendu(
            _date(signal["source_date"]) <= _date(signal["retrieved_at"]),
            f"publication posterieure a la consultation : {signal['id']}",
        )
        _attendu(signal.get("suggested_formats"), f"signal sans format recommande : {signal['id']}")
        base = service.PERTINENCE_BASE.get(signal["importance"], 0.4)
        attendue = round(base + (service.MARGE_ECART if etats[signal["skill_code"]] else 0.0), 2)
        _attendu(
            abs(float(signal["relevance"]) - attendue) < 1e-9,
            f"pertinence {signal['relevance']} != regle serveur {attendue} : {signal['id']}",
        )
        _attendu(
            signal["relevance_label"] == _libelle_pertinence(attendue),
            f"libelle de pertinence incoherent : {signal['id']}",
        )
    print("3. provenance complete (URL, publication, consultation, exigence) et pertinence serveur : OK")

    # -- 4. Idempotence de la projection : deux lectures, memes signaux
    signaux_relus = _lire_signaux(jeton)
    _attendu(
        sorted(s["id"] for s in signaux) == sorted(s["id"] for s in signaux_relus),
        "la seconde lecture ne sert pas les memes signaux",
    )
    with _session_org() as db:
        db.expire_all()
        exigences = list(
            db.scalars(
                select(MarketRequirement).where(
                    MarketRequirement.skill_code.in_(sorted(codes_attendus)),
                    MarketRequirement.nature.in_(service.NATURES_SIGNAL),
                )
            ).all()
        )
        lignes = list(
            db.scalars(select(TechSignal).where(TechSignal.employee_id == EMPLOYEE)).all()
        )
    _attendu(
        len(lignes) == len(exigences),
        f"signaux en base ({len(lignes)}) != exigences reelles ({len(exigences)})",
    )
    _attendu(
        len({ligne.signal_hash for ligne in lignes}) == len(lignes),
        "empreintes de signaux dupliquees en base",
    )
    ecartes = [ligne for ligne in lignes if ligne.status == "ECARTE"]
    _attendu(
        len(signaux_relus) == len(lignes) - len(ecartes),
        "la lecture ne correspond pas aux signaux non ecartes de la base",
    )
    print(
        f"4. projection idempotente : {len(lignes)} signaux en base, "
        f"{len(signaux_relus)} servis, {len(ecartes)} ecarte(s)"
    )

    # -- 5. Promotion d'un signal en ecart source et date
    cible = next(
        (
            signal
            for signal in signaux_relus
            if signal["skill_code"] == SKILL_PROMUE and signal["nature"] == "TECHNOLOGIE"
        ),
        None,
    )
    if cible is None:
        cible = next((s for s in signaux_relus if s["skill_code"] == SKILL_PROMUE), None)
    _attendu(cible is not None, f"aucun signal sur {SKILL_PROMUE}")
    if cible["status"] == "NOUVEAU":
        statut, ecart = _appel(
            "POST", f"/profil/signaux/{cible['id']}/promouvoir", jeton=jeton
        )
        if statut != 200:
            raise Echec(f"ECHEC : promotion refusee : {statut} {ecart}")
        print(
            f"5. signal {cible['id']} ({cible['nature']}) promu -> ecart {ecart['id']} "
            f"{ecart['skill_code']} basis={ecart['basis']} "
            f"{ecart['current_level']} -> {ecart['target_level']}"
        )
        identifiant_ecart = str(ecart["id"])
    else:
        _attendu(
            cible["status"] == "PROMU",
            f"statut inattendu pour le signal promu : {cible['status']}",
        )
        print(f"5. signal deja promu par une execution precedente : {cible['id']}")
        identifiant_ecart = ""

    with _session_org() as db:
        db.expire_all()
        signal_db = db.get(TechSignal, uuid.UUID(cible["id"]))
        _attendu(signal_db is not None and signal_db.status == "PROMU", "statut PROMU absent en base")
        skill = db.scalar(select(Skill).where(Skill.code == SKILL_PROMUE))
        gap = db.scalar(
            select(SkillGap).where(
                SkillGap.employee_id == EMPLOYEE,
                SkillGap.skill_id == skill.id,
            )
        )
        _attendu(gap is not None, f"ecart absent en base pour {SKILL_PROMUE}")
        if identifiant_ecart:
            _attendu(str(gap.id) == identifiant_ecart, "l'ecart servi ne correspond pas a la base")
        _attendu(gap.basis == GapBasis.VERIFIED, f"ecart non VERIFIED : {gap.basis}")
        _attendu(cible["url"] in list(gap.sources or []), "l'ecart ne cite pas l'URL source")
        preuves = list(
            db.scalars(select(Evidence).where(Evidence.gap_id == gap.id)).all()
        )
        preuve = next(
            (p for p in preuves if p.source == CollectionSource.TECH_WATCH), None
        )
        _attendu(preuve is not None, "preuve TECH_WATCH absente pour l'ecart")
        payload = preuve.payload or {}
        _attendu(payload.get("url") == cible["url"], "preuve sans URL de source")
        _attendu(bool(payload.get("source_date")), "preuve sans date de publication")
        _attendu(bool(payload.get("retrieved_at")), "preuve sans date de consultation")
        _attendu(
            payload.get("market_requirement_id") == cible["market_requirement_id"],
            "preuve non rattachee a l'exigence d'origine",
        )
        print(
            f"   base : ecart {gap.id} VERIFIED, preuve {preuve.id} TECH_WATCH "
            f"(url, publication, consultation, exigence) : OK"
        )

    # Une seconde promotion est refusee : un ecart n'est pas duplique.
    statut, refus = _appel(
        "POST", f"/profil/signaux/{cible['id']}/promouvoir", jeton=jeton
    )
    _attendu(
        statut == 409,
        f"une seconde promotion aurait du etre refusee : {statut} {refus}",
    )
    print("   seconde promotion refusee (409) : OK")

    apres_promotion = _lire_signaux(jeton)
    promu = next((s for s in apres_promotion if s["id"] == cible["id"]), None)
    _attendu(promu is not None, "le signal promu n'est plus servi")
    _attendu(promu["status"] == "PROMU", f"statut servi apres promotion : {promu['status']}")
    _attendu(promu["has_gap"] is True, "has_gap n'est pas vrai apres promotion")
    _attendu(
        all(
            s["has_gap"] for s in apres_promotion if s["skill_code"] == SKILL_PROMUE
        ),
        "tous les signaux de la competence promue doivent signaler l'ecart",
    )
    print("   lecture apres promotion : statut PROMU et has_gap vrais : OK")

    # -- 6. Rejet d'un signal : conserve en base, masque de la lecture
    # Sur une execution rejouee, un signal deja ecarte est repris tel quel :
    # le script ne cree pas un nouveau rejet a chaque passage.
    with _session_org() as db:
        db.expire_all()
        deja_ecarte = db.scalar(
            select(TechSignal).where(
                TechSignal.employee_id == EMPLOYEE,
                TechSignal.skill_code == SKILL_ECARTEE,
                TechSignal.status == "ECARTE",
            )
        )
    if deja_ecarte is not None:
        id_ecarte = str(deja_ecarte.id)
        ecarte_cible = None
        print(f"6. signal deja ecarte par une execution precedente : {id_ecarte}")
    else:
        ecarte_cible = next(
            (
                signal
                for signal in apres_promotion
                if signal["skill_code"] == SKILL_ECARTEE and signal["status"] == "NOUVEAU"
            ),
            None,
        )
        _attendu(ecarte_cible is not None, f"aucun signal a ecarter sur {SKILL_ECARTEE}")
        id_ecarte = ecarte_cible["id"]
        statut, reponse = _appel(
            "POST", f"/profil/signaux/{id_ecarte}/ecarter", jeton=jeton
        )
        if statut != 200:
            raise Echec(f"ECHEC : rejet refuse : {statut} {reponse}")
        _attendu(reponse.get("status") == "ECARTE", f"statut de rejet inattendu : {reponse}")
        _attendu(reponse.get("url") == ecarte_cible["url"], "le rejet a perdu la source")
        print(f"6. signal {id_ecarte} ({ecarte_cible['nature']}) ecarte : conserve, masque")

    # Une seconde decision de rejet est refusee.
    statut, refus = _appel("POST", f"/profil/signaux/{id_ecarte}/ecarter", jeton=jeton)
    _attendu(
        statut == 409,
        f"un second rejet aurait du etre refuse : {statut} {refus}",
    )
    print("   second rejet refuse (409) : OK")

    finaux = _lire_signaux(jeton)
    ids_finaux = {signal["id"] for signal in finaux}
    _attendu(id_ecarte not in ids_finaux, "un signal ecarte est encore servi")
    _attendu(cible["id"] in ids_finaux, "un signal promu n'est plus trace")
    promu_final = next(s for s in finaux if s["id"] == cible["id"])
    _attendu(promu_final["status"] == "PROMU", "statut PROMU perdu a la relecture")
    _attendu(promu_final["has_gap"] is True, "has_gap perdu a la relecture")

    with _session_org() as db:
        db.expire_all()
        ecarte_db = db.get(TechSignal, uuid.UUID(id_ecarte))
        _attendu(ecarte_db is not None, "le signal ecarte a ete supprime de la base")
        _attendu(ecarte_db.status == "ECARTE", "le signal ecarte n'a pas le statut ECARTE")
        _attendu(ecarte_db.dismissed_at is not None, "le signal ecarte n'a pas de date de rejet")
        _attendu(bool(ecarte_db.url), "le signal ecarte a perdu son URL source")
        _attendu(ecarte_db.source_date is not None, "le signal ecarte a perdu sa date de publication")
        _attendu(ecarte_db.retrieved_at is not None, "le signal ecarte a perdu sa date de consultation")
        _attendu(
            ecarte_db.market_requirement_id is not None,
            "le signal ecarte a perdu son exigence d'origine",
        )
        tous = list(
            db.scalars(select(TechSignal).where(TechSignal.employee_id == EMPLOYEE)).all()
        )
        ecartes_base = {str(ligne.id) for ligne in tous if ligne.status == "ECARTE"}
        _attendu(
            len(tous) == len(exigences),
            f"la projection a duplique des signaux : {len(tous)} != {len(exigences)}",
        )
        _attendu(
            ids_finaux.isdisjoint(ecartes_base),
            "un signal ecarte en base est encore servi",
        )
        _attendu(
            len(finaux) == len(tous) - len(ecartes_base),
            f"lecture finale incoherente : {len(finaux)} servis pour {len(tous)} en base "
            f"et {len(ecartes_base)} ecartes",
        )
    relecture = _lire_signaux(jeton)
    _attendu(
        sorted(s["id"] for s in finaux) == sorted(s["id"] for s in relecture),
        "la projection suivante a modifie les signaux servis",
    )
    print(
        f"7. relecture : {len(finaux)} signaux servis, rejet conserve en base et masque, "
        f"promotion tracee, aucune duplication : OK"
    )
    print("PREUVE VEILLE E2E : OK")
    return 0


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    raise SystemExit(main())

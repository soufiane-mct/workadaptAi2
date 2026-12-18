"""Preuve de bout en bout de la relecture qualitative : HTTP -> worker -> Groq -> PostgreSQL.

Le script utilise **uniquement** l'API HTTP et la base de donnees : il ne
contourne aucune etape du produit. Il parle a un compte **synthetique**
(`emp-t7-relecture`), dans une organisation declaree synthetique
(`preuve-t7`) : aucune donnee reelle ne part vers le fournisseur.

Etape suivie :

1. connexion du collaborateur et de l'encadrant de preuve ;
2. reprise (ou creation) de la demande de formation sur l'ecart verifie ;
3. approbation, demarrage, preuves d'unite validees, preuve de fin, cloture —
   uniquement si le parcours n'est pas deja termine ;
4. ouverture (ou reprise) d'une epreuve `CASE_ANALYSIS` et remise de reponses
   libres qui couvrent les themes attendus ;
5. correction **serveur** : score, seuil et decision calcules avant tout appel
   d'agent ; le rapport est porte en base ;
6. attente de la relecture `relecteur` produite par le worker via Groq ;
7. verification de la relecture servie : origine `AGENT`, modele et date
   enregistres, couverture exacte des questions, verdicts qualitatifs,
   citations **verbatim** presentes dans les reponses stockees ;
8. verification en base : `EvaluationRecord` inchange (score, seuil, decision)
   avec relecture ajoutee au rapport, travail `relecteur` `SUCCEEDED` sur le
   chemin synthetique (`donnees_reelles=False`), charge utile sans identite,
   execution portant le modele servi.

Le script est rejouable : sur une seconde execution il reutilise le parcours
et l'epreuve corrigee dont la relecture agent est deja disponible, et rejoue
toutes les verifications sans rien supprimer ni dupliquer.
"""

from __future__ import annotations

import io
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from sqlalchemy import select  # noqa: E402

from app.core.db import SessionLocal  # noqa: E402
from app.core.tenant import contexte_organization  # noqa: E402
from app.models import (  # noqa: E402
    AgentJob,
    AgentRun,
    Evaluation,
    EvaluationRecord,
    Organization,
)
from app.models.enums import AgentJobStatus  # noqa: E402

BASE = "http://127.0.0.1:8010/api/v1"
SLUG = "preuve-t7"
EMPLOYEE = "emp-t7-relecture"
EMAIL = "relecture.e2e@exemple.invalid"
MOT_DE_PASSE = "RelectureE2E!2026"
EMAIL_ENCADRANT = "encadrant.e2e@exemple.invalid"
MOT_DE_PASSE_ENCADRANT = "TuteurE2E!2026"
CODE = "angular"
FORMAT = "PRACTICAL"
METHODE = "CASE_ANALYSIS"
ATTENTE_RELECTURE_SECONDES = 240.0
VERDICTS_RELECTURE = {"SOLIDE", "PARTIEL", "INSUFFISANT"}


class Echec(SystemExit):
    """Echec explicite de la preuve."""


def _attendu(condition: object, message: str) -> None:
    if not condition:
        raise Echec(f"ECHEC : {message}")


def _appel(
    methode: str, chemin: str, corps: dict | None = None, jeton: str | None = None
) -> tuple[int, object]:
    """Appel HTTP JSON, avec son code de retour."""
    donnees = (
        json.dumps(corps, ensure_ascii=False).encode("utf-8") if corps is not None else None
    )
    requete = urllib.request.Request(f"{BASE}{chemin}", data=donnees, method=methode)
    requete.add_header("Content-Type", "application/json")
    if jeton:
        requete.add_header("Authorization", f"Bearer {jeton}")
    try:
        with urllib.request.urlopen(requete, timeout=60) as reponse:
            brut = reponse.read().decode("utf-8")
            return reponse.status, json.loads(brut) if brut else None
    except urllib.error.HTTPError as erreur:
        brut = erreur.read().decode("utf-8")
        try:
            return erreur.code, json.loads(brut)
        except json.JSONDecodeError:
            return erreur.code, brut


def _connexion(email: str, mot_de_passe: str) -> str:
    """Ouvre une session et renvoie le jeton d'acces."""
    statut, corps = _appel(
        "POST", "/auth/login", {"email": email, "password": mot_de_passe}
    )
    if statut != 200 or not isinstance(corps, dict):
        raise Echec(f"ECHEC : connexion impossible pour {email} : {statut} {corps}")
    return str(corps["access_token"])


def _forme_de_comparaison(texte: str) -> str:
    """Forme de comparaison du serveur : casse, accents et espaces normalises."""
    sans_accents = unicodedata.normalize("NFKD", texte or "")
    sans_accents = "".join(c for c in sans_accents if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sans_accents).strip().lower()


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


def _lire_relecture(jeton: str, evaluation_id: str) -> dict:
    statut, corps = _appel(
        "GET", f"/evaluations/epreuves/{evaluation_id}/relecture", jeton=jeton
    )
    if statut != 200 or not isinstance(corps, dict):
        raise Echec(f"ECHEC : etat de relecture illisible : {statut} {corps}")
    return corps


def _attendre_relecture(jeton: str, evaluation_id: str) -> dict:
    """Attend la relecture produite par le worker ; echoue si elle est indisponible."""
    limite = time.monotonic() + ATTENTE_RELECTURE_SECONDES
    dernier = ""
    while True:
        etat = _lire_relecture(jeton, evaluation_id)
        statut = str(etat.get("status") or "")
        if statut == "PRET":
            return etat
        if statut == "INDISPONIBLE":
            raise Echec(
                "ECHEC : relecture indisponible : "
                f"{etat.get('code_erreur')} — {etat.get('message')}"
            )
        if statut == "NON_DEMANDE":
            raise Echec(
                "ECHEC : aucun travail de relecture n'a ete depose "
                "(chemin de transfert ferme ou epreuve sans reponse libre)."
            )
        if statut != dernier:
            print(f"   etat relecture : {statut} ({etat.get('message')})")
            dernier = statut
        if time.monotonic() >= limite:
            raise Echec(
                f"ECHEC : relecture non disponible apres "
                f"{int(ATTENTE_RELECTURE_SECONDES)} s (dernier etat : {statut})"
            )
        time.sleep(3)


def _reponse(question: dict[str, Any]) -> str:
    """Reponse libre qui couvre les notions attendues de la question."""
    themes = " ".join(str(theme) for theme in (question.get("expectedThemes") or []))
    corps = themes.strip() or str(question.get("prompt") or "").strip()
    reponse = (
        f"Raisonnement : {corps}. Cette justification est complète, elle cite les "
        "notions attendues et s'appuie sur un exemple concret tiré du poste."
    )
    if len(reponse) < 60:
        reponse += " Le raisonnement detaille les faits, les hypotheses et la decision."
    return reponse


def _terminer_parcours(jeton: str, request_id: str) -> None:
    """Depose les preuves d'unite validees, la preuve de fin, puis cloture le parcours."""
    statut, programme = _appel(
        "GET", f"/formations/demandes/{request_id}/programme", jeton=jeton
    )
    if statut != 200 or not isinstance(programme, dict):
        raise Echec(f"ECHEC : programme illisible : {statut} {programme}")
    labs = list((programme.get("content") or {}).get("labs") or [])
    _attendu(bool(labs), "programme pratique sans lab")

    statut, progression = _appel(
        "GET", f"/formations/demandes/{request_id}/progression", jeton=jeton
    )
    if statut != 200 or not isinstance(progression, dict):
        raise Echec(f"ECHEC : progression illisible : {statut} {progression}")
    etats = {
        str(unite.get("unitId")): str(unite.get("status"))
        for unite in (progression.get("units") or [])
    }

    statut, preuves = _appel("GET", f"/formations/demandes/{request_id}/preuves", jeton=jeton)
    if statut != 200 or not isinstance(preuves, list):
        raise Echec(f"ECHEC : preuves illisibles : {statut} {preuves}")
    validees = {
        str(preuve.get("unit_id"))
        for preuve in preuves
        if preuve.get("verdict") == "VALIDE" and preuve.get("verified") is True
    }

    deposees = 0
    for lab in labs:
        unit_id = str(lab["id"])
        if etats.get(unit_id) == "DONE":
            continue
        if unit_id not in validees:
            criteres = [str(c) for c in (lab.get("successCriteria") or [])]
            etapes = [str(s) for s in (lab.get("steps") or [])]
            narrative = " ".join(
                [
                    f"J'ai realise le lab {lab.get('title', '')} et produit une trace verifiable.",
                    f"Objectif : {lab.get('objective', '')}",
                    f"Criteres de reussite couverts : {' '.join(criteres)}.",
                    f"Etapes suivies : {' '.join(etapes)}.",
                    "Chaque decision est justifiee et le resultat a ete controle avant transmission.",
                ]
            )
            corps_preuve = {
                "unit_id": unit_id,
                "narrative": narrative,
                "duration_minutes": lab.get("estimatedMinutes") or 30,
                "kind": "COMMANDES",
                "steps": [
                    {
                        "label": etape,
                        "done": True,
                        "detail": "Etape realisee et documentee avec trace.",
                    }
                    for etape in etapes[:3]
                ],
                "criteria": [
                    {
                        "label": critere,
                        "done": True,
                        "detail": "Critere observe sur le resultat produit.",
                    }
                    for critere in criteres[:3]
                ],
                "commands": ["npm test -- --watch=false", "npm run build"],
                "outputs": [
                    "Tests verifies : resultat conforme observe",
                    "Compilation reussie sans erreur bloquante",
                ],
            }
            statut, preuve = _appel(
                "POST",
                f"/formations/demandes/{request_id}/preuves",
                corps_preuve,
                jeton=jeton,
            )
            if statut != 200 or not isinstance(preuve, dict):
                raise Echec(f"ECHEC : preuve refusee pour {unit_id} : {statut} {preuve}")
            if preuve.get("verdict") != "VALIDE" or preuve.get("verified") is not True:
                raise Echec(
                    f"ECHEC : verdict de preuve inattendu pour {unit_id} : "
                    f"{preuve.get('verdict')} ({preuve.get('score')}/100) {preuve.get('feedback')}"
                )
            deposees += 1
        statut, corps = _appel(
            "POST",
            f"/formations/demandes/{request_id}/unites/{unit_id}/terminer",
            jeton=jeton,
        )
        if statut != 200:
            raise Echec(f"ECHEC : cloture d'unite refusee pour {unit_id} : {statut} {corps}")
    print(f"   unites terminees : {len(labs)} / {len(labs)} ({deposees} preuve(s) deposee(s))")

    statut, corps = _appel(
        "POST",
        f"/formations/demandes/{request_id}/preuve-fin",
        {
            "proof": (
                "Resultat d'execution produit, journal des commandes et decisions joint au dossier."
            )
        },
        jeton=jeton,
    )
    if statut != 200:
        raise Echec(f"ECHEC : preuve de fin refusee : {statut} {corps}")
    statut, corps = _appel(
        "POST", f"/formations/demandes/{request_id}/cloturer", jeton=jeton
    )
    if statut != 200 or not isinstance(corps, dict) or corps.get("status") != "COMPLETED":
        raise Echec(f"ECHEC : cloture refusee : {statut} {corps}")


def main() -> int:
    jeton = _connexion(EMAIL, MOT_DE_PASSE)
    jeton_encadrant = _connexion(EMAIL_ENCADRANT, MOT_DE_PASSE_ENCADRANT)
    print(
        f"1. connexions : OK ({EMAIL}, encadrant {EMAIL_ENCADRANT}, "
        f"organisation synthetique {SLUG})"
    )

    # -- 2. Ecart verifie ----------------------------------------------------
    statut, ecarts = _appel("GET", "/profil/ecarts", jeton=jeton)
    if statut != 200 or not isinstance(ecarts, list):
        raise Echec(f"ECHEC : ecarts illisibles : {statut} {ecarts}")
    ecart = next((item for item in ecarts if item.get("skill_code") == CODE), None)
    _attendu(ecart is not None, f"aucun ecart pour {CODE}")
    _attendu(ecart.get("basis") == "VERIFIED", f"ecart non verifie : {ecart.get('basis')}")
    gap_id = str(ecart["id"])
    print(
        f"2. ecart verifie : {CODE} {ecart.get('current_level')} -> "
        f"{ecart.get('target_level')} (gap {gap_id})"
    )

    # -- 3. Demande de formation ---------------------------------------------
    statut, demandes = _appel("GET", "/formations/demandes", jeton=jeton)
    if statut != 200 or not isinstance(demandes, list):
        raise Echec(f"ECHEC : demandes illisibles : {statut} {demandes}")
    demande = next(
        (item for item in reversed(demandes) if str(item.get("gap_id")) == gap_id), None
    )
    if demande is None:
        statut, corps = _appel(
            "POST",
            "/formations/demandes",
            {
                "gap_id": gap_id,
                "format": FORMAT,
                "justification": (
                    "Parcours pratique pour evaluer la competence et faire relire "
                    "qualitativement les reponses libres."
                ),
            },
            jeton=jeton,
        )
        if statut != 201 or not isinstance(corps, dict):
            raise Echec(f"ECHEC : creation de la demande impossible : {statut} {corps}")
        demande = corps
    request_id = str(demande["id"])
    etat_demande = str(demande.get("status") or "")
    print(f"3. demande de formation : {request_id} (statut {etat_demande})")

    # -- 4. Parcours complet (uniquement s'il n'est pas deja termine) --------
    if etat_demande == "PENDING":
        statut, corps = _appel(
            "POST",
            f"/formations/demandes/{request_id}/decision",
            {
                "decision": "APPROVE",
                "note": "Parcours valide pour la preuve de relecture.",
            },
            jeton=jeton_encadrant,
        )
        if statut != 200 or not isinstance(corps, dict) or corps.get("status") != "APPROVED":
            raise Echec(f"ECHEC : approbation refusee : {statut} {corps}")
        etat_demande = "APPROVED"
        print("4. approbation de l'encadrant : APPROVED")
    if etat_demande in ("APPROVED", "CHANGES_REQUESTED"):
        statut, corps = _appel(
            "POST", f"/formations/demandes/{request_id}/demarrer", jeton=jeton
        )
        if statut != 200:
            raise Echec(f"ECHEC : demarrage refuse : {statut} {corps}")
        etat_demande = "IN_PROGRESS"
        print("5. demarrage du parcours : IN_PROGRESS")
    if etat_demande == "IN_PROGRESS":
        _terminer_parcours(jeton, request_id)
        etat_demande = "COMPLETED"
        print("6. parcours cloture : COMPLETED")
    _attendu(
        etat_demande == "COMPLETED",
        f"etat de la demande inattendu avant evaluation : {etat_demande}",
    )

    # -- 5. Epreuve CASE_ANALYSIS : reprise ou nouvelle tentative ------------
    statut, epreuves = _appel(
        "GET", f"/evaluations/demandes/{request_id}/epreuves", jeton=jeton
    )
    if statut != 200 or not isinstance(epreuves, list):
        raise Echec(f"ECHEC : epreuves illisibles : {statut} {epreuves}")
    candidates = [item for item in epreuves if item.get("method") == METHODE]
    epreuve: dict | None = None
    reprise = False
    if candidates:
        candidate = candidates[-1]
        if candidate.get("status") == "GENERATION":
            print("   epreuve en composition par l'agent : attente...")
            limite = time.monotonic() + 120
            while candidate.get("status") == "GENERATION":
                if time.monotonic() >= limite:
                    raise Echec("ECHEC : epreuve toujours en GENERATION apres 120 s")
                time.sleep(3)
                statut, candidate = _appel(
                    "GET", f"/evaluations/epreuves/{candidate['id']}", jeton=jeton
                )
                if statut != 200 or not isinstance(candidate, dict):
                    raise Echec(f"ECHEC : epreuve illisible : {statut} {candidate}")
        if candidate.get("status") in ("CORRIGEE", "ECHEC"):
            etat_precedent = _lire_relecture(jeton, str(candidate["id"]))
            if etat_precedent.get("status") == "PRET" and etat_precedent.get("origin") == "AGENT":
                epreuve = candidate
                reprise = True
            elif etat_precedent.get("status") in ("EN_ATTENTE", "EN_COURS"):
                # Le travail precedent est encore en file : on l'attend.
                epreuve = candidate
                reprise = True
            else:
                # Aucune relecture agent disponible : nouvelle tentative, nouveau travail.
                epreuve = None
        else:
            epreuve = candidate

    if epreuve is None:
        statut, corps = _appel(
            "POST",
            f"/evaluations/demandes/{request_id}/epreuves",
            {"method": METHODE},
            jeton=jeton,
        )
        if statut != 201 or not isinstance(corps, dict):
            raise Echec(f"ECHEC : ouverture de l'epreuve impossible : {statut} {corps}")
        epreuve = corps
        if epreuve.get("status") == "GENERATION":
            limite = time.monotonic() + 120
            while epreuve.get("status") == "GENERATION":
                if time.monotonic() >= limite:
                    raise Echec("ECHEC : epreuve toujours en GENERATION apres 120 s")
                time.sleep(3)
                statut, epreuve = _appel(
                    "GET", f"/evaluations/epreuves/{epreuve['id']}", jeton=jeton
                )
                if statut != 200 or not isinstance(epreuve, dict):
                    raise Echec(f"ECHEC : epreuve illisible : {statut} {epreuve}")
        print(
            f"7. epreuve ouverte : {epreuve['id']} ({METHODE}, statut {epreuve.get('status')}, "
            f"origine {epreuve.get('origin')})"
        )
    else:
        print(
            f"7. epreuve existante reutilisee : {epreuve['id']} "
            f"(statut {epreuve.get('status')})"
        )

    evaluation_id = str(epreuve["id"])
    questions = list((epreuve.get("document") or {}).get("questions") or [])
    _attendu(bool(questions), "epreuve sans question")
    for question in questions:
        for interdit in ("correctIndexes", "explanation", "corrige"):
            _attendu(
                interdit not in question,
                f"bareme transmis dans la copie publique de l'epreuve : {interdit}",
            )
    ids_questions = [str(question["id"]) for question in questions]

    # -- 6. Reponses et correction serveur -----------------------------------
    if reprise:
        answers = {
            str(cle): str(valeur)
            for cle, valeur in (epreuve.get("answers") or {}).items()
        }
        _attendu(
            set(answers) == set(ids_questions),
            f"reponses stockees incompletes : {sorted(answers)}",
        )
        statut, record = _appel(
            "GET", f"/evaluations/epreuves/{evaluation_id}/rapport", jeton=jeton
        )
        if statut != 200 or not isinstance(record, dict):
            raise Echec(f"ECHEC : rapport existant illisible : {statut} {record}")
        print(
            f"8. rapport existant relu : score {record['score']}/100, "
            f"seuil {record['pass_score']}, decision {record['decision']}"
        )
    else:
        answers = {str(question["id"]): _reponse(question) for question in questions}
        if epreuve.get("status") == "PRETE":
            statut, corps = _appel(
                "POST", f"/evaluations/epreuves/{evaluation_id}/demarrer", jeton=jeton
            )
            if statut != 200 or not isinstance(corps, dict) or corps.get("status") != "EN_COURS":
                raise Echec(f"ECHEC : demarrage de l'epreuve refuse : {statut} {corps}")
            print("   epreuve demarree : EN_COURS")
        statut, record = _appel(
            "POST",
            f"/evaluations/epreuves/{evaluation_id}/remettre",
            {"answers": answers},
            jeton=jeton,
        )
        if statut != 200 or not isinstance(record, dict):
            raise Echec(f"ECHEC : remise de l'epreuve refusee : {statut} {record}")
        print(
            f"8. epreuve remise et corrigee par le serveur : score {record['score']}/100, "
            f"seuil {record['pass_score']}, decision {record['decision']}"
        )

    score_avant = float(record["score"])
    seuil_avant = int(record["pass_score"])
    decision_avant = str(record["decision"])
    _attendu(
        abs(score_avant - 100.0) < 1e-9,
        f"score serveur inattendu pour des reponses couvrant tous les themes : {score_avant}",
    )
    _attendu(record.get("passed") is True, f"reussite attendue : {record.get('passed')}")
    _attendu(decision_avant == "REUSSI", f"decision serveur inattendue : {decision_avant}")
    _attendu(score_avant >= seuil_avant, "score inferieur au seuil avec une decision REUSSI")

    # -- 7. Relecture produite par l'agent -----------------------------------
    print("9. attente de la relecture qualitative (worker -> Groq)...")
    etat = _attendre_relecture(jeton, evaluation_id)
    _attendu(etat.get("status") == "PRET", f"statut de relecture inattendu : {etat.get('status')}")
    _attendu(etat.get("origin") == "AGENT", f"origine de relecture inattendue : {etat.get('origin')}")
    modele = str(etat.get("model") or "").strip()
    _attendu(bool(modele), "relecture sans modele enregistre")
    _attendu(bool(str(etat.get("generated_at") or "").strip()), "relecture sans date de generation")
    items_relus = list(etat.get("items") or [])
    _attendu(bool(items_relus), "relecture sans item")

    ids_relus = [str(item.get("item") or "") for item in items_relus]
    _attendu(
        len(ids_relus) == len(set(ids_relus)),
        f"items relus dupliques : {ids_relus}",
    )
    _attendu(
        set(ids_relus) == set(ids_questions),
        f"couverture de relecture incomplete : relus={sorted(ids_relus)} "
        f"attendus={sorted(ids_questions)}",
    )
    formes = {identifiant: _forme_de_comparaison(answers[identifiant]) for identifiant in ids_questions}
    total_citations = 0
    for item in items_relus:
        identifiant = str(item.get("item"))
        verdict = str(item.get("verdict") or "")
        _attendu(
            verdict in VERDICTS_RELECTURE,
            f"verdict qualitatif inconnu pour {identifiant} : {verdict}",
        )
        _attendu(
            bool(str(item.get("resume") or "").strip()),
            f"resume vide pour {identifiant}",
        )
        _attendu(
            isinstance(item.get("points_forts"), list),
            f"points_forts invalides pour {identifiant}",
        )
        _attendu(
            isinstance(item.get("points_a_ameliorer"), list),
            f"points_a_ameliorer invalides pour {identifiant}",
        )
        for citation in item.get("citations") or []:
            extrait = str(citation.get("extrait") or "")
            _attendu(bool(extrait.strip()), f"citation vide pour {identifiant}")
            _attendu(
                _forme_de_comparaison(extrait) in formes[identifiant],
                f"citation absente de la reponse stockee pour {identifiant} : {extrait!r}",
            )
            total_citations += 1
    _attendu(total_citations >= 1, "aucune citation verbatim dans la relecture produite")
    print(
        f"10. relecture verifiee : {len(items_relus)} item(s) couverts, "
        f"{total_citations} citation(s) verbatim, modele {modele}, "
        f"verdicts {sorted({str(item['verdict']) for item in items_relus})}"
    )

    # -- 8. Le rapport et la relecture ne divergent pas ----------------------
    statut, rapport = _appel(
        "GET", f"/evaluations/epreuves/{evaluation_id}/rapport", jeton=jeton
    )
    if statut != 200 or not isinstance(rapport, dict):
        raise Echec(f"ECHEC : rapport illisible apres relecture : {statut} {rapport}")
    _attendu(
        abs(float(rapport["score"]) - score_avant) < 1e-9,
        f"le score a change apres relecture : {rapport['score']} != {score_avant}",
    )
    _attendu(
        int(rapport["pass_score"]) == seuil_avant,
        f"le seuil a change apres relecture : {rapport['pass_score']} != {seuil_avant}",
    )
    _attendu(
        str(rapport["decision"]) == decision_avant,
        f"la decision a change apres relecture : {rapport['decision']} != {decision_avant}",
    )
    relecture_rapport = (rapport.get("report") or {}).get("relecture")
    _attendu(
        isinstance(relecture_rapport, dict) and relecture_rapport.get("origin") == "AGENT",
        "le rapport ne porte pas la relecture de l'agent",
    )
    rapport_relu = [
        (str(item.get("item")), str(item.get("verdict")), str(item.get("resume")))
        for item in (relecture_rapport.get("items") or [])
    ]
    etat_relu = [
        (str(item.get("item")), str(item.get("verdict")), str(item.get("resume")))
        for item in items_relus
    ]
    _attendu(
        rapport_relu == etat_relu,
        "le rapport stocke et la route de relecture divergent",
    )

    # -- 9. Verification directe en base -------------------------------------
    with _session_org() as db:
        db.expire_all()
        evaluation_uuid = uuid.UUID(evaluation_id)
        item_db = db.get(Evaluation, evaluation_uuid)
        _attendu(item_db is not None, "epreuve absente de la base")
        _attendu(
            item_db.employee_id == EMPLOYEE,
            f"epreuve d'un autre collaborateur : {item_db.employee_id}",
        )
        record_db = db.scalar(
            select(EvaluationRecord).where(EvaluationRecord.evaluation_id == evaluation_uuid)
        )
        _attendu(record_db is not None, "rapport de correction absent de la base")
        _attendu(record_db.employee_id == EMPLOYEE, "rapport d'un autre collaborateur")
        _attendu(
            abs(float(record_db.score) - score_avant) < 1e-9,
            f"score en base modifie : {record_db.score} != {score_avant}",
        )
        _attendu(record_db.passed is True, f"reussite en base inattendue : {record_db.passed}")
        rapport_db = dict(record_db.report or {})
        _attendu(
            str(rapport_db.get("decision")) == decision_avant,
            f"decision en base modifiee : {rapport_db.get('decision')}",
        )
        _attendu(
            int(rapport_db.get("passScore") or 0) == seuil_avant,
            f"seuil en base modifie : {rapport_db.get('passScore')}",
        )
        _attendu(
            abs(float(rapport_db.get("score") or 0) - score_avant) < 1e-9,
            f"score du rapport en base modifie : {rapport_db.get('score')}",
        )
        relecture_db = rapport_db.get("relecture")
        _attendu(isinstance(relecture_db, dict), "relecture absente du rapport en base")
        _attendu(
            relecture_db.get("origin") == "AGENT",
            f"origine de relecture en base inattendue : {relecture_db.get('origin')}",
        )
        _attendu(
            str(relecture_db.get("modele") or "").strip() == modele,
            f"modele en base ({relecture_db.get('modele')}) different du modele servi ({modele})",
        )
        _attendu(
            bool(str(relecture_db.get("genereLe") or "").strip()),
            "date de generation absente du rapport en base",
        )
        items_db = list(relecture_db.get("items") or [])
        _attendu(
            len(items_db) == len(items_relus)
            and {str(i.get("item")) for i in items_db} == set(ids_questions),
            "items de relecture en base differents de la couverture servie",
        )

        jobs = list(
            db.scalars(
                select(AgentJob)
                .where(AgentJob.agent_name == "relecteur")
                .order_by(AgentJob.created_at.asc())
            ).all()
        )
        job = next(
            (
                j
                for j in reversed(jobs)
                if str((j.payload or {}).get("_evaluation") or "") == evaluation_id
            ),
            None,
        )
        _attendu(job is not None, "aucun travail relecteur en base pour cette epreuve")
        _attendu(
            job.status == AgentJobStatus.SUCCEEDED,
            f"statut du travail relecteur : {job.status} (erreur {job.error_code})",
        )
        _attendu(job.employee_id == EMPLOYEE, f"travail relecteur d'un autre collaborateur : {job.employee_id}")
        charge = dict(job.payload or {})
        _attendu(
            charge.get("donnees_reelles") is False,
            f"chemin de transfert attendu synthetique : donnees_reelles={charge.get('donnees_reelles')!r}",
        )
        items_charge = list(charge.get("items") or [])
        _attendu(
            len(items_charge) == len(ids_questions),
            f"charge relecteur incomplete : {len(items_charge)} item(s)",
        )
        charge_texte = json.dumps(charge, ensure_ascii=False).lower()
        for interdit in (
            EMAIL.lower(),
            EMPLOYEE.lower(),
            "relecture preuve",
            MOT_DE_PASSE.lower(),
            EMAIL_ENCADRANT.lower(),
        ):
            _attendu(
                interdit not in charge_texte,
                f"donnee identifiante dans la charge relecteur : « {interdit} »",
            )
        _attendu(job.run_id is not None, "travail relecteur sans execution associee")
        run = db.get(AgentRun, job.run_id)
        _attendu(run is not None, "execution du relecteur absente de la base")
        _attendu(
            run.model == modele,
            f"modele de l'execution ({run.model}) different du modele servi ({modele})",
        )
        _attendu(int(run.tokens_out or 0) > 0, "execution relecteur sans tokens de sortie")
        print(
            f"11. base : rapport {record_db.id} inchange ({score_avant}/100, seuil {seuil_avant}, "
            f"decision {decision_avant}), relecture AGENT ({relecture_db.get('modele')}), "
            f"travail {job.id} SUCCEEDED sur le chemin synthetique, charge sans identite"
        )

    print("PREUVE RELECTURE E2E : OK")
    return 0


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    raise SystemExit(main())

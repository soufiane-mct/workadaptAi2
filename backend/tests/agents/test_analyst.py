"""Tests de l'agent « analyste » — **sans accès réseau**.

L'analyste rédige l'**inférence** d'un écart : la phrase qui explique, à
partir des faits relevés, ce que l'écart recouvre. Ces tests prouvent les
règles qui gouvernent son comportement :

1. **une inférence par écart, citée et unique** — cent écarts reçoivent
   cent inférences distinctes, chacune adossée à un fait traçable ;
2. **aucun niveau modifié** — l'agent produit un texte, jamais une décision ;
3. **la divergence est celle du serveur** — elle est détectée par lui, et
   l'agent ne peut pas en inventer une ;
4. **rien n'est inventé** — un fait qui n'appartient pas à l'écart, ou une
   cible modifiée, fait refuser la production entière ;
5. **deux exécutions, le même résultat** — le cache par contenu évite de
   régénérer une inférence déjà à jour ;
6. **le repli est explicite** — sans production d'agent, l'inférence affichée
   est celle des règles du serveur, et elle le dit.

Le fournisseur est **doublé** : aucun appel ne part vers Groq.
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from app.agents import analyst
from app.core.config import settings
from app.models import AgentJob, Consent, Skill, SkillGap
from app.models.enums import (
    CollectionEventType,
    CollectionSource,
    GapBasis,
    GapLifecycle,
    GapPriority,
    InferenceOrigin,
)
from app.services import analysis, collection, inference
from app.services.llm.base import ReponseLLM
from app.worker import executer, traiter_un_job

#: Mot de passe du compte de démonstration de la graine.
#:
#: Il vient de la **configuration**, et non d'une constante écrite ici : le
#: test ne doit pas réintroduire dans Git une valeur de mot de passe.
MOT_DE_PASSE = settings.seed_password

#: Compétence utilisée par les tests : elle existe dans les packs de
#: connaissance et dans le catalogue des outils.
COMPETENCE = "docker"


def _consentement(session, employee_id: str, *, ai: bool = True) -> Consent:
    """Consentement de test : collecte et transfert accordés."""
    consentement = session.scalar(select(Consent).where(Consent.employee_id == employee_id))
    if consentement is None:
        consentement = Consent(
            employee_id=employee_id,
            collect=True,
            ai_transfer=ai,
        )
        session.add(consentement)
    else:
        consentement.collect = True
        consentement.ai_transfer = ai
    session.flush()
    return consentement


def _collaborateur(
    session,
    index: int,
    *,
    sources: tuple[CollectionSource, ...] = (CollectionSource.COLLECTOR,),
    declare: bool = False,
) -> str:
    """Crée un collaborateur, ses faits et son écart.

    `sources` détermine la nature des faits : une activité **observée** sur
    le poste (collecteur), ou une **déclaration** (entretien).
    """
    employee_id = f"emp-t7-{index:03d}"
    for source in sources:
        observe = source == CollectionSource.COLLECTOR
        collection.enregistrer_source_documentaire(
            session,
            employee_id,
            code=source,
            label="Activité observée — Docker" if observe else "Entretien",
            description=(
                "Activité de bureau observée"
                if observe
                else "Réponses au diagnostic conversationnel"
            ),
            event_type=(
                CollectionEventType.APP_USAGE if observe else CollectionEventType.PROFILE_UPDATE
            ),
            titre="Docker — 2 h de travail",
            detail="Session de travail sur Docker relevée par le collecteur.",
            preuve="Collecteur local · 1 session",
            skill_codes=[COMPETENCE],
            confiance=0.6,
            payload={},
        )
    if declare:
        analysis.declarer(
            session,
            employee_id,
            ["Docker"],
            source=sources[0].value,
        )
    else:
        analysis.exposer(session, employee_id, [COMPETENCE], source=sources[0])
    _consentement(session, employee_id)
    session.flush()
    return employee_id


class AnalystDouble:
    """Fournisseur LLM doublé : produit une inférence conforme par écart.

    Le contenu produit est **dérivé de la charge reçue** : le double ne
    fait que reformuler, il n'invente ni écart, ni fait, ni cible.
    """

    def __init__(self, *, mutateur=None) -> None:
        self.appels: list = []
        self.modele = "openai/gpt-oss-20b"
        self.mutateur = mutateur

    def completer(self, requete) -> ReponseLLM:
        self.appels.append(requete)
        charge = json.loads(requete.messages[1]["content"])
        inferences = []
        for ecart in charge["ecarts"]:
            inference_ = {
                "ecart": ecart["id"],
                "texte": (
                    f"Inférence de test pour {ecart['competence']} "
                    f"({ecart['id'][:8]}) : les faits relevés montrent une "
                    f"activité sur {len(ecart['faits'])} fait(s), et la cible "
                    f"reste {ecart['cible']} sur 100."
                ),
                "cible": ecart["cible"],
                "faits": [
                    {
                        "fait": ecart["faits"][0]["id"],
                        "portee": "Ce fait établit l'exposition, jamais la maîtrise.",
                    }
                ],
                "divergence": None,
            }
            inferences.append(inference_)
        if self.mutateur is not None:
            self.mutateur(inferences)
        return ReponseLLM(
            contenu=json.dumps({"inferences": inferences}, ensure_ascii=False),
            modele=self.modele,
            tokens_entree=500,
            tokens_sortie=300,
            latence_ms=300,
            cout_usd=0.0002,
        )


def _deposer(session, *, donnees_reelles: bool = False):
    """Dépose l'analyse quotidienne et rend le compte rendu."""
    resultat = analyst.deposer_analyse_quotidienne(
        session,
        donnees_reelles=donnees_reelles,
    )
    session.flush()
    return resultat


def _ecarts(session) -> list[SkillGap]:
    """Tous les écarts de la base de test."""
    return list(session.scalars(select(SkillGap).order_by(SkillGap.employee_id)).all())


# --------------------------------------------------------------------------
# Le catalogue : ce que l'agent voit, et ce qu'il ne voit pas
# --------------------------------------------------------------------------


def test_la_charge_transmise_ne_porte_aucune_donnee_personnelle(session) -> None:
    """Ni matricule, ni e-mail, ni table de correspondance ne partent."""
    from app.services import agent_registry
    from app.worker import _construire_requete

    _collaborateur(session, 1)
    _deposer(session)

    job = session.scalar(select(AgentJob).where(AgentJob.agent_name == analyst.AGENT))
    assert job is not None
    requete = _construire_requete(agent_registry.obtenir(analyst.AGENT), dict(job.payload))
    contenu = requete.messages[1]["content"]

    assert analyst.CLE_CIBLES not in contenu
    assert analyst.CLE_LOT not in contenu
    assert "donnees_reelles" not in contenu
    assert "emp-t7-001" not in contenu
    assert "ecarts" in contenu


def test_le_catalogue_des_ecarts_ne_comporte_que_des_faits_tracables(session) -> None:
    """Chaque écart proposé porte au moins un fait daté et sourcé."""
    _collaborateur(session, 1)
    _deposer(session)

    job = session.scalar(select(AgentJob).where(AgentJob.agent_name == analyst.AGENT))
    assert job is not None
    ecarts = list(job.payload["ecarts"])
    assert ecarts
    for ecart in ecarts:
        assert ecart["faits"], "un écart sans fait ne doit pas être proposé"
        for fait in ecart["faits"]:
            assert fait["id"]
            assert fait["source"]
            assert fait["le"]


def test_un_ecart_sans_fait_n_est_pas_propose(session) -> None:
    """Sans fait traçable, l'écart garde l'inférence des règles du serveur."""
    _collaborateur(session, 1)
    # Un écart sans fait : créé directement, sans événement dans le fil.
    skill = session.scalar(select(Skill).where(Skill.code == COMPETENCE))
    ecart = SkillGap(
        employee_id="emp-t7-900",
        skill_id=skill.id,
        current_level=20,
        target_level=70,
        basis=GapBasis.VERIFIED,
        priority=GapPriority.MEDIUM,
        inference=analysis.INFERENCE_DECLARATION,
        sources=["CV"],
        recommended_formats=[],
        status=GapLifecycle.NOUVEAU,
    )
    session.add(ecart)
    session.flush()

    resultat = _deposer(session)

    assert resultat.ecarts_examines >= 2
    assert resultat.ecarts_a_analyser == 1
    session.refresh(ecart)
    assert ecart.inference_origin == InferenceOrigin.DETERMINISTE


# --------------------------------------------------------------------------
# L'étiquetage : une règle du serveur ne se présente jamais comme une IA
# --------------------------------------------------------------------------


def test_un_texte_des_regles_du_serveur_est_etiquette_a_la_servie(session) -> None:
    """Le serveur étiquette le texte qu'il sert, même s'il est ancien.

    Un écart écrit avant que l'origine de l'inférence ne soit tracée
    porte un texte qui ne dit pas d'où il vient. C'est le **serveur** qui
    le marque au moment du service : l'interface ne décide jamais de la
    provenance.
    """
    _collaborateur(session, 1)
    skill = session.scalar(select(Skill).where(Skill.code == COMPETENCE))
    ecart = SkillGap(
        employee_id="emp-t7-901",
        skill_id=skill.id,
        current_level=20,
        target_level=70,
        basis=GapBasis.VERIFIED,
        priority=GapPriority.MEDIUM,
        inference="Usage régulier de Docker sans optimisation d'image.",
        sources=["OBSERVED"],
        recommended_formats=[],
        status=GapLifecycle.NOUVEAU,
    )
    session.add(ecart)
    session.flush()

    servi = analysis.inference_ecart(ecart, session=session)

    assert servi.startswith(analysis.MARQUEUR_REGLE)
    assert "Usage régulier de Docker" in servi


def test_une_inference_d_agent_est_servie_telle_quelle(session) -> None:
    """Une inférence d'agent n'est jamais réétiquetée « règle du serveur »."""
    _collaborateur(session, 1)
    _deposer(session)
    executer(session, fournisseur_llm=AnalystDouble(), max_jobs=5)
    session.commit()

    ecart = _ecarts(session)[0]
    assert ecart.inference_origin == InferenceOrigin.AGENT

    servi = analysis.inference_ecart(ecart, session=session)

    assert servi == ecart.inference
    assert not servi.startswith(analysis.MARQUEUR_REGLE)


# --------------------------------------------------------------------------
# La production : une inférence par écart, citée et unique
# --------------------------------------------------------------------------


def test_cent_ecarts_recoivent_cent_inferences_distinctes(session) -> None:
    """Cent écarts, cent inférences, chacune adossée à un fait traçable."""
    for index in range(1, 101):
        _collaborateur(session, index)

    resultat = _deposer(session)
    assert resultat.ecarts_a_analyser == 100

    fournisseur = AnalystDouble()
    # Le découpage en lots tient compte du budget de tokens par minute :
    # avec les exigences de marché jointes à chaque écart, les 100 écarts
    # peuvent représenter plus de 20 lots. On laisse au worker assez de
    # cycles pour traiter tous les lots déposés.
    executer(session, fournisseur_llm=fournisseur, max_jobs=60)
    session.commit()

    ecarts = _ecarts(session)
    assert len(ecarts) == 100
    textes = set()
    for ecart in ecarts:
        assert ecart.inference_origin == InferenceOrigin.AGENT
        assert ecart.inference
        assert ecart.inference_sources, "l'inférence doit citer un fait"
        assert ecart.inference_sources[0]["id"]
        assert ecart.inference_sources[0]["portee"]
        assert ecart.inference_hash
        assert ecart.inference_at is not None
        assert ecart.inference_model == "openai/gpt-oss-20b"
        textes.add(ecart.inference)
    assert len(textes) == 100, "deux écarts différents ne doivent jamais avoir le même texte"


def test_aucun_niveau_n_est_modifie_par_l_agent(session) -> None:
    """L'agent produit un texte : aucun niveau, cible, priorité ou statut."""
    _collaborateur(session, 1)
    avant = {
        ecart.id: (
            ecart.current_level,
            ecart.target_level,
            ecart.gap,
            ecart.priority,
            ecart.confidence,
            ecart.status,
        )
        for ecart in _ecarts(session)
    }

    _deposer(session)
    executer(session, fournisseur_llm=AnalystDouble(), max_jobs=5)
    session.commit()

    for ecart in _ecarts(session):
        assert (
            ecart.current_level,
            ecart.target_level,
            ecart.gap,
            ecart.priority,
            ecart.confidence,
            ecart.status,
        ) == avant[ecart.id]


def test_deux_executions_donnent_le_meme_resultat(session) -> None:
    """Le cache par contenu évite de régénérer une inférence déjà à jour."""
    _collaborateur(session, 1)
    _deposer(session)

    premier = AnalystDouble()
    executer(session, fournisseur_llm=premier, max_jobs=5)
    session.commit()
    ecart = _ecarts(session)[0]
    texte = ecart.inference
    empreinte = ecart.inference_hash
    assert len(premier.appels) == 1

    second = _deposer(session)
    assert second.ecarts_en_cache == 1
    assert second.ecarts_a_analyser == 0
    assert second.lots == 0

    executer(session, fournisseur_llm=AnalystDouble(), max_jobs=5)
    session.commit()

    ecart = _ecarts(session)[0]
    assert ecart.inference == texte
    assert ecart.inference_hash == empreinte


# --------------------------------------------------------------------------
# La divergence : détectée par le serveur
# --------------------------------------------------------------------------


def test_la_divergence_entretien_poste_est_signalee(session) -> None:
    """Une déclaration sans activité observée est signalée par le serveur."""
    _collaborateur(
        session,
        1,
        sources=(CollectionSource.INTERVIEW,),
        declare=True,
    )

    ecart = _ecarts(session)[0]
    _, faits, divergence, _ = inference.cible_ecart(session, ecart)
    assert faits
    assert divergence == inference.DIVERGENCE_DECLARATION_SANS_OBSERVATION

    _deposer(session)
    executer(session, fournisseur_llm=AnalystDouble(), max_jobs=5)
    session.commit()

    ecart = _ecarts(session)[0]
    assert ecart.inference_divergence is not None
    assert ecart.inference_divergence["nature"] == inference.DIVERGENCE_DECLARATION_SANS_OBSERVATION
    assert "entretien" in ecart.inference_divergence["texte"].lower()


def test_une_divergence_non_detectee_par_le_serveur_est_refusee(session) -> None:
    """L'agent ne peut pas inventer une divergence.

    L'écart retenu porte à la fois une déclaration et une activité observée :
    le serveur n'a donc détecté **aucune** divergence, et l'agent ne peut en
    fabriquer aucune.
    """
    _collaborateur(
        session,
        1,
        sources=(CollectionSource.INTERVIEW, CollectionSource.COLLECTOR),
        declare=True,
    )
    ecart = _ecarts(session)[0]
    _, _, divergence, _ = inference.cible_ecart(session, ecart)
    assert divergence is None

    def mutateur(inferences: list[dict]) -> None:
        inferences[0]["divergence"] = "Une divergence que le serveur n'a pas vue."

    _deposer(session)
    resultat = traiter_un_job(session, fournisseur_llm=AnalystDouble(mutateur=mutateur))
    session.commit()

    assert resultat is not None
    assert resultat.status.value == "FAILED"
    ecart = _ecarts(session)[0]
    assert ecart.inference_origin == InferenceOrigin.DETERMINISTE


def test_deux_ecarts_ne_ported_jamais_la_meme_inference(session) -> None:
    """Une production qui répète le même texte pour deux écarts est refusée."""
    _collaborateur(session, 1)
    _collaborateur(session, 2)

    def mutateur(inferences: list[dict]) -> None:
        inferences[1]["texte"] = inferences[0]["texte"]

    _deposer(session)
    resultat = traiter_un_job(session, fournisseur_llm=AnalystDouble(mutateur=mutateur))
    session.commit()

    assert resultat is not None
    assert resultat.status.value == "FAILED"
    for ecart in _ecarts(session):
        assert ecart.inference_origin == InferenceOrigin.DETERMINISTE


# --------------------------------------------------------------------------
# Les invariants du domaine
# --------------------------------------------------------------------------


def test_un_fait_qui_n_appartient_pas_a_l_ecart_est_refuse(session) -> None:
    """Une inférence adossée à un fait étranger est refusée entièrement."""
    _collaborateur(session, 1)
    _collaborateur(session, 2)

    _deposer(session)
    job = session.scalar(select(AgentJob).where(AgentJob.agent_name == analyst.AGENT))
    assert job is not None
    cible = job.payload["ecarts"][0]
    autre = job.payload["ecarts"][1]

    production = {
        "inferences": [
            {
                "ecart": cible["id"],
                "texte": "Une inférence qui s'appuie sur un fait étranger.",
                "cible": cible["cible"],
                "faits": [
                    {
                        "fait": autre["faits"][0]["id"],
                        "portee": "Ce fait appartient à un autre écart.",
                    }
                ],
                "divergence": None,
            }
        ]
    }

    with pytest.raises(inference.InferenceRefusee) as erreur:
        inference.valider_inference(production["inferences"][0], cible)

    assert erreur.value.code == "FAIT_INCONNU"


def test_une_cible_modifiee_est_refusee(session) -> None:
    """L'agent cite la cible : il ne la recalcule pas."""
    _collaborateur(session, 1)
    _deposer(session)
    job = session.scalar(select(AgentJob).where(AgentJob.agent_name == analyst.AGENT))
    assert job is not None
    cible = job.payload["ecarts"][0]

    production = {
        "ecart": cible["id"],
        "texte": "Une inférence qui annonce une autre cible.",
        "cible": cible["cible"] + 10,
        "faits": [
            {
                "fait": cible["faits"][0]["id"],
                "portee": "Ce fait appuie l'inférence.",
            }
        ],
        "divergence": None,
    }

    with pytest.raises(inference.InferenceRefusee) as erreur:
        inference.valider_inference(production, cible)

    assert erreur.value.code == "CIBLE_INCONNUE"


def test_un_ecart_sans_inference_est_refuse(session) -> None:
    """Une production incomplète est refusée : les écarts restent inchangés."""
    _collaborateur(session, 1)
    _collaborateur(session, 2)
    _deposer(session)

    def mutateur(inferences: list[dict]) -> None:
        inferences.pop()

    resultat = traiter_un_job(session, fournisseur_llm=AnalystDouble(mutateur=mutateur))
    session.commit()

    assert resultat is not None
    assert resultat.status.value == "FAILED"
    for ecart in _ecarts(session):
        assert ecart.inference_origin == InferenceOrigin.DETERMINISTE


# --------------------------------------------------------------------------
# Le repli : explicite, jamais silencieux
# --------------------------------------------------------------------------


def test_sans_agent_l_inference_des_regles_du_serveur_est_conservee(session) -> None:
    """L'écart affiche la règle du serveur, et le dit dans son texte."""
    _collaborateur(session, 1)
    ecart = _ecarts(session)[0]

    assert ecart.inference_origin == InferenceOrigin.DETERMINISTE
    assert "règle serveur" in ecart.inference.lower()


def test_un_echec_de_l_agent_ramene_la_regle_du_serveur(session) -> None:
    """Une production refusée laisse l'écart avec son inférence serveur."""
    _collaborateur(session, 1)
    _deposer(session)

    def mutateur(inferences: list[dict]) -> None:
        inferences[0]["ecart"] = "ecart-inexistant"

    resultat = traiter_un_job(session, fournisseur_llm=AnalystDouble(mutateur=mutateur))
    session.commit()

    assert resultat is not None
    assert resultat.status.value == "FAILED"
    ecart = _ecarts(session)[0]
    assert ecart.inference_origin == InferenceOrigin.DETERMINISTE
    assert "règle serveur" in ecart.inference.lower()


# --------------------------------------------------------------------------
# La citation des exigences de marché : identifiant ou texte exact résolu
# --------------------------------------------------------------------------


def test_une_exigence_citee_par_son_texte_long_est_resolue() -> None:
    """Le schéma accepte le texte exact et le serveur le résout vers l'id.

    Régression : le modèle recopiait le texte de l'exigence (plus de 64
    caractères) dans le champ `exigence`, qui attend l'identifiant `id` ;
    la validation du schéma rejetait alors toute la production.
    """
    from app.services import agent_registry

    texte = (
        "Utiliser la version 1.37.4 ou supérieure de Kubernetes pour garantir "
        "la compatibilité avec les dernières fonctionnalités et correctifs de sécurité."
    )
    assert len(texte) > 64
    identifiant = "a" * 64
    cible = {
        "id": "b" * 64,
        "cible": 70,
        "faits": [{"id": "fait-1"}],
        "exigences_marche": [
            {"id": identifiant, "exigence": texte, "nature": "TECHNOLOGIE"}
        ],
    }
    charge = {
        "inferences": [
            {
                "ecart": cible["id"],
                "texte": (
                    "Une inférence recevable qui s'appuie sur le fait reçu et "
                    "cite l'exigence du marché sans prononcer de verdict."
                ),
                "cible": 70,
                "faits": [
                    {"fait": "fait-1", "portee": "Ce fait appuie l'inférence."}
                ],
                "divergence": None,
                "exigences_marche": [
                    {
                        "exigence": texte,
                        "portee": "Cette exigence n'est pas encore satisfaite.",
                    }
                ],
                "nouveaux_outils": None,
                "obsolescence": None,
            }
        ]
    }

    valide = agent_registry.obtenir("analyst").schema_sortie.model_validate(charge)
    production = valide.model_dump(mode="json")["inferences"][0]
    resultat = inference.valider_inference(production, cible)

    assert resultat["exigences_marche"][0]["id"] == identifiant
    assert resultat["exigences_marche"][0]["exigence"] == texte

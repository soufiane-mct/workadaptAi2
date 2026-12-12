"""Analyse des faits : exposition et déclaration, jamais maîtrise déduite.

Ce module relie les faits collectés au référentiel des compétences. Il
respecte une règle simple et non négociable : **une activité observée ne
prouve rien**.

Cinq origines sont distinguées, et jamais confondues :

- `EXPOSITION` : un outil a été observé sur le poste. C'est un placeholder
  technique : le niveau reste à 0, la confiance à 0, la date d'évaluation est
  vide, et l'écart est nul par construction. L'interface affiche « Niveau non
  évalué » ;
- `DECLARED` : le collaborateur a lui-même déclaré cette compétence dans son
  profil. Le niveau retenu est prudent et daté, mais ce n'est toujours pas
  une évaluation ;
- `OBSERVED` : une formation a été suivie, ou l'activité a été consolidée.
  Le niveau progresse, mais **une formation ne vérifie pas une maîtrise** :
  seule l'épreuve le fait ;
- `ASSESSED` : une évaluation a été passée. C'est le seul mécanisme qui
  vérifie une maîtrise ;
- `CERTIFIED` : une évaluation a été réussie et un certificat a été délivré.

Une compétence n'est donc **évaluée** que si sa source est `ASSESSED` ou
`CERTIFIED` (`est_evalue`). Une déclaration ou une observation affichent un
niveau, jamais un niveau vérifié.

Deux règles de protection s'appliquent sans exception :

1. l'exposition **ne modifie jamais** une estimation existante : ni niveau,
   ni confiance, ni source, ni date d'évaluation ;
2. l'exposition **ne produit jamais** de déficit numérique : l'écart
   correspondant porte la base `EXPOSITION`, et PostgreSQL lui attribue un
   déficit nul.

Aucune ligne d'historique de niveau n'est écrite pour une pure exposition :
l'historique décrit une évolution vérifiée, pas la présence d'un outil.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import (
    Evidence,
    Skill,
    SkillEstimate,
    SkillGap,
)
from app.models.enums import (
    AppNotificationType,
    CollectionSource,
    GapBasis,
    GapLifecycle,
    GapPriority,
    InferenceOrigin,
    SkillSource,
)
from app.services import catalogue, knowledge, notifications

# Placeholder technique d'une compétence exposée : il ne dit rien de la
# maîtrise et n'est jamais présenté comme un niveau.
NIVEAU_NON_EVALUE = 0

# Niveau prudent retenu pour une compétence déclarée par le collaborateur,
# sans projet ni manipulation observée. Cette valeur est une convention de
# produit, pas une mesure : elle est documentée et testée.
NIVEAU_DECLARE = 30

# Confiance d'une déclaration : faible, elle repose sur la parole du
# collaborateur, pas sur une vérification.
CONFIANCE_DECLARATION = 0.5

# Confiance d'une exposition : nulle. Une présence n'est pas une preuve.
CONFIANCE_EXPOSITION = 0.0

# Correspondance entre un outil observé ou déclaré et une compétence suivie.
#
# La table vit dans `app/data/outils.json` : elle est **versionnée** et
# modifiable sans toucher au code. Seules les correspondances explicites y
# sont déclarées : toute correspondance implicite resterait une supposition,
# et une supposition ne peut pas créer un niveau.
#
# Les outils connus du produit mais sans compétence suivie correspondante
# (« VS Code », « PostgreSQL »…) sont tracés comme **propositions de
# catalogue** : ils ne sont jamais rattachés à une compétence, et ils ne
# sont plus ignorés en silence.
# La vue est **dynamique** : le catalogue est versionné et une approbation
# peut le modifier en cours de service. Une copie figée au chargement du
# module deviendrait fausse dès la première version approuvée.
OUTILS_VERSES: Mapping[str, str] = catalogue.correspondances_vivantes()

# Formats de formation recommandés par compétence.
#
# Cette table est une **règle déterministe et explicable**, pas une
# inférence : elle associe une compétence à des formats de pratique
# pertinents. Le serveur en est l'autorité ; le mode démonstration, qui
# fonctionne sans serveur, porte le miroir local de cette même règle dans
# `frontend/src/app/core/data/recommendations.ts`.
FORMATS_PAR_COMPETENCE: dict[str, list[str]] = {
    "docker": ["PRACTICAL", "PROJECT", "SIMULATION", "MULTIMEDIA"],
    "cicd": ["PRACTICAL", "PROJECT", "SIMULATION", "MULTIMEDIA"],
    "kubernetes": ["PRACTICAL", "PROJECT", "SIMULATION", "MULTIMEDIA"],
    "tests": ["INTERACTIVE", "PRACTICAL", "PROJECT", "MULTIMEDIA"],
    "angular": ["PROJECT", "MULTIMEDIA", "INTERACTIVE", "AI_TUTORED"],
    "git": ["MULTIMEDIA", "INTERACTIVE", "PRACTICAL"],
}

# Formats proposés quand la compétence n'est pas encore référencée.
FORMATS_PAR_DEFAUT = [
    "MULTIMEDIA",
    "INTERACTIVE",
    "PRACTICAL",
    "PROJECT",
    "SIMULATION",
    "AI_TUTORED",
    "COLLABORATIVE",
]

# Inférence affichée pour un écart d'exposition : elle dit explicitement ce
# que l'observation ne dit pas.
INFERENCE_EXPOSITION = (
    "Règle serveur : activité observée sur le poste, le niveau n'est pas "
    "évalué. Une exposition ne constitue jamais une preuve de maîtrise, "
    "une évaluation reste nécessaire."
)

# Repli déterministe de l'inférence d'un écart vérifié.
#
# Tant que l'agent analyste n'a rien produit - appel refusé, quota
# atteint, sortie non conforme - c'est ce texte qui est rendu. Il porte le
# mot **règle serveur** : le collaborateur sait ce qu'il lit, et ce texte
# n'est jamais présenté comme le résultat d'une lecture automatique.
INFERENCE_DECLARATION = (
    "Règle serveur (aucune inférence automatique) : "
    "compétence déclarée dans le profil, sans activité observée sur le poste — "
    "le niveau retenu est prudent et ne vaut pas évaluation."
)

#: Producteur d'inférence d'écart. `None` tant qu'aucun agent d'analyse
#: n'est branché : le repli déterministe étiqueté est alors rendu.
_PRODUCTEUR_INFERENCE: Callable[[SkillGap], str] | None = None

#: Marqueur qui annonce une inférence produite par les **règles du serveur**.
#:
#: Il est présent dans **tout** texte déterministe servi : une règle du
#: serveur n'est jamais présentée comme une production d'IA, même lorsque
#: le texte a été écrit avant que l'origine de l'inférence ne soit
#: tracée.
MARQUEUR_REGLE = "Règle serveur"


def enregistrer_producteur_inference(producteur: Callable[[SkillGap], str] | None) -> None:
    """Branche (ou retire) le producteur d'inférence d'écart.

    C'est le **crochet** prévu pour l'agent d'analyse : tant qu'il n'est
    pas branché, la fiche d'écart rend le repli déterministe. Un agent qui
    échoue ne fait pas disparaitre l'inférence : le repli prend le relais.
    """
    global _PRODUCTEUR_INFERENCE
    _PRODUCTEUR_INFERENCE = producteur


def etiqueter_regle(texte: str) -> str:
    """Prefixe un texte déterministe par le marqueur des règles du serveur.

    Le marquage est **idempotent** : un texte déjà étiqueté est rendu tel
    quel. Il est appliqué au moment du service, ce qui garantit la
    transparence des écarts écrits avant que l'origine de l'inférence ne
    soit tracée.
    """
    nettoye = str(texte or "").strip()
    if not nettoye:
        return nettoye
    if nettoye.startswith(MARQUEUR_REGLE):
        return nettoye
    return f"{MARQUEUR_REGLE} : {nettoye}"


def repli_inference(gap: SkillGap, *, session: Session | None = None) -> str:
    """Texte de repli de l'inférence d'un écart, selon sa base.

    Le repli est **toujours étiqueté** : il dit qu'il vient des règles du
    serveur. Il ne prétend jamais être le résultat d'une lecture
    automatique par un agent.

    Quand la session est fournie, l'écart d'exposition conserve le
    détail des faits observés : le repli reste alors aussi précis que
    l'inférence qu'il remplace.
    """
    if gap.basis == GapBasis.EXPOSITION:
        if session is not None:
            skill = session.get(Skill, gap.skill_id)
            if skill is not None:
                return _inference_exposition(session, gap, skill.label)
        return INFERENCE_EXPOSITION
    return INFERENCE_DECLARATION


def inference_ecart(gap: SkillGap, *, session: Session | None = None) -> str:
    """Texte d'inférence affiché sur la fiche d'écart.

    L'inférence **stockée** par l'agent « analyste » est consommée en
    priorité : elle porte sa date, son modèle et les faits qu'elle cite.

    En son absence — ou en cas d'échec — c'est le texte des **règles du
    serveur** qui est rendu, et il porte toujours son marqueur : il dit
    qu'il n'est pas le résultat d'une lecture automatique par un agent.
    L'interface ne montre jamais une inférence absente, et ne présente
    jamais une règle du serveur comme le produit d'un agent.
    """
    if gap.inference_origin == InferenceOrigin.AGENT:
        stocke = str(gap.inference or "").strip()
        if stocke:
            return stocke
    if _PRODUCTEUR_INFERENCE is not None:
        try:
            produit = _PRODUCTEUR_INFERENCE(gap)
        except Exception:  # pragma: no cover - garde-fou du repli
            produit = ""
        if isinstance(produit, str) and produit.strip():
            return produit.strip()
    stocke = str(gap.inference or "").strip()
    if stocke:
        # Le texte des règles du serveur reste précis — mais il doit dire
        # qu'il en est une.
        return etiqueter_regle(stocke)
    return repli_inference(gap, session=session)


def appliquer_inference(gap: SkillGap, *, session: Session | None = None) -> str:
    """Calcule l'inférence d'un écart et l'applique à la fiche."""
    gap.inference = inference_ecart(gap, session=session)
    return gap.inference


def formats_recommandes(code: str) -> list[str]:
    """Formats de formation recommandés pour une compétence.

    La recommandation est **une règle déterministe**, pas une inférence :
    elle associe la compétence à des formats de pratique pertinents. Le
    serveur en est l'autorité.
    """
    formats = FORMATS_PAR_COMPETENCE.get((code or "").strip().lower())
    if formats:
        return list(formats)
    return list(FORMATS_PAR_DEFAUT)


@dataclass
class ResultatAnalyse:
    """Ce que l'analyse a réellement produit."""

    expositions: int = 0
    declarations: int = 0
    nouveaux_ecarts: int = 0
    ecarts_suspendus: int = 0


def fenetre_analyse_jours() -> int:
    """Fenêtre d'analyse, en jours : au-delà, l'observation est périmée."""
    return max(int(settings.analysis_window_days), 1)


def est_evalue(estimation: SkillEstimate) -> bool:
    """Vrai si le niveau affiché repose sur une vérification.

    **Seules deux origines vérifient une maîtrise** : `ASSESSED` (une
    épreuve a été passée) et `CERTIFIED` (une épreuve a été réussie). Tout
    le reste — `DECLARED`, `OBSERVED`, `EXPOSITION` — est daté et sourcé,
    mais ce n'est pas une évaluation.

    La correction est nécessaire : une déclaration pose `last_assessed_at`,
    et l'ancien test « une date d'évaluation suffit » classait donc toute
    déclaration comme évaluée. Une compétence déclarée n'a jamais été
    vérifiée : elle ne doit pas être comptée, affichée ni aggregée comme
    telle.
    """
    return estimation.source in (SkillSource.ASSESSED, SkillSource.CERTIFIED)


def niveau_affiche(estimation: SkillEstimate) -> int | None:
    """Niveau affichable, ou `None` quand la compétence n'a aucun niveau.

    Seule l'**exposition** est dépourvue de niveau : son `0` est un
    placeholder technique, jamais une mesure. Un niveau observé ou déclaré
    reste affiché, mais il porte sa source — il n'est jamais présenté comme
    un niveau vérifié (c'est le rôle de `evaluated`).
    """
    if estimation.source == SkillSource.EXPOSITION:
        return None
    return estimation.level


def pack_de(code: str) -> dict | None:
    """Pack de connaissance d'une compétence suivie."""
    for pack in knowledge.packs():
        if pack.get("key") == code:
            return pack
    return None


def cible_de(code: str) -> int:
    """Cible attendue pour une compétence suivie."""
    pack = pack_de(code)
    if pack is None:
        return 0
    return int(pack.get("target") or 0)


def categorie_de(code: str) -> str:
    """Catégorie d'une compétence suivie."""
    pack = pack_de(code)
    if pack is None:
        return "Autres"
    return str(pack.get("category") or "Autres")


def libelle_de(code: str) -> str:
    """Libellé d'une compétence suivie."""
    pack = pack_de(code)
    if pack is None:
        return code
    return str(pack.get("label") or code)


def code_declaration(outil: str) -> str | None:
    """Compétence suivie correspondant à un outil déclaré par le collaborateur.

    La correspondance vient du catalogue versionné : elle est explicite, ou
    elle n'existe pas. Un outil connu sans compétence suivie (VS Code,
    PostgreSQL…) ne produit **aucun** rattachement : il est tracé comme
    proposition de catalogue.
    """
    return catalogue.code_pour(outil)


def skill_suivie(session: Session, code: str) -> Skill | None:
    """Ligne du référentiel pour une compétence suivie, créée si besoin.

    Le référentiel des compétences suivies vit dans les packs de connaissance :
    c'est la source unique des libellés, catégories et cibles.
    """
    skill = session.scalar(select(Skill).where(Skill.code == code))
    if skill is not None:
        return skill
    pack = pack_de(code)
    if pack is None:
        return None
    skill = Skill(
        code=code,
        label=libelle_de(code),
        category=categorie_de(code),
        description=str(pack.get("subject") or "") or None,
    )
    session.add(skill)
    session.flush()
    return skill


def _estimation(session: Session, employee_id: str, skill_id: uuid.UUID) -> SkillEstimate | None:
    """Estimation courante d'un collaborateur pour une compétence."""
    return session.scalar(
        select(SkillEstimate).where(
            SkillEstimate.employee_id == employee_id,
            SkillEstimate.skill_id == skill_id,
        )
    )


def _ecart_verifie(session: Session, employee_id: str, skill_id: uuid.UUID) -> SkillGap | None:
    """Écart vérifié existant pour un couple collaborateur / compétence."""
    return session.scalar(
        select(SkillGap).where(
            SkillGap.employee_id == employee_id,
            SkillGap.skill_id == skill_id,
            SkillGap.basis == GapBasis.VERIFIED,
        )
    )


def _ecart_exposition(session: Session, employee_id: str, skill_id: uuid.UUID) -> SkillGap | None:
    """Écart d'exposition existant, sans demande de formation attached."""
    return session.scalar(
        select(SkillGap).where(
            SkillGap.employee_id == employee_id,
            SkillGap.skill_id == skill_id,
            SkillGap.basis == GapBasis.EXPOSITION,
            SkillGap.request_id.is_(None),
        )
    )


def priorite_de(deficit: int) -> GapPriority:
    """Priorité déduite de l'ampleur du déficit.

    La priorité est une **valeur dérivée** : elle se calcule, elle ne se
    saisit pas. C'est cette règle qui permet de la recalculer à chaque
    progression du niveau.
    """
    if deficit >= 30:
        return GapPriority.HIGH
    if deficit >= 15:
        return GapPriority.MEDIUM
    return GapPriority.LOW


def recalculer_priorite(
    gap: SkillGap,
    *,
    instant: datetime | None = None,
) -> GapPriority:
    """Recalcule la priorité d'un écart d'après son déficit courant.

    Avant ce lot, `gap.priority` était écrite **une seule fois**, à la
    création de l'écart : après une évaluation réussie ou une formation
    terminée, le déficit réel avait changé mais la priorité affichée
    restait celle du départ. Le collaborateur voyait alors « priorité
    haute » sur un écart réduit à quelques points.

    Le déficit est celui que PostgreSQL calcule (`gap.gap`), et la date du
    recalcul est conservée : la lecture d'un écart dit **quand** sa priorité
    a été revue, pas seulement ce qu'elle vaut.
    """
    if gap.basis == GapBasis.EXPOSITION:
        # Une exposition n'a pas de déficit : sa priorité reste basse, quel
        # que soit le niveau technique qu'elle porte.
        deficit = 0
    else:
        deficit = max(0, gap.target_level - gap.current_level)
    gap.priority = priorite_de(deficit)
    gap.priority_updated_at = instant or datetime.now(UTC)
    return gap.priority


def _inference_exposition(session: Session, gap: SkillGap, label: str) -> str:
    """Inférence d'un écart d'exposition, fondée sur les faits observés.

    Le texte ne décrit que ce que les faits portent : le nombre
    d'observations réellement enregistrées et la fenêtre où elles ont eu
    lieu. Il ne conclut rien sur la maîtrise.
    """
    faits = session.scalars(
        select(Evidence).where(Evidence.gap_id == gap.id).order_by(Evidence.observed_at)
    ).all()
    if not faits:
        return INFERENCE_EXPOSITION
    premier = faits[0].observed_at
    dernier = faits[-1].observed_at
    if len(faits) == 1:
        moments = f"le {premier.date().isoformat()}"
    else:
        moments = f"du {premier.date().isoformat()} au {dernier.date().isoformat()}"
    return (
        f"Règle serveur : {len(faits)} activité(s) observée(s) sur {label}, "
        f"{moments} : le niveau reste « non évalué ». "
        "Une exposition ne constitue jamais une preuve de maîtrise, "
        "une évaluation reste nécessaire."
    )


def exposer(
    session: Session,
    employee_id: str,
    codes: list[str],
    *,
    moment: datetime | None = None,
    moments: dict[str, datetime] | None = None,
    source: CollectionSource = CollectionSource.COLLECTOR,
) -> ResultatAnalyse:
    """Enregistre une exposition observée sur le poste.

    L'exposition ne modifie **jamais** une estimation existante et ne produit
    **jamais** de déficit numérique. Elle consigne au besoin :

    - une estimation placeholder (`EXPOSITION`, niveau 0, confiance 0, sans
      date d'évaluation) : l'interface affiche « Niveau non évalué » ;
    - un écart de base `EXPOSITION` : PostgreSQL lui attribue un déficit nul ;
    - une preuve **non vérifiée**, horodatée, qui porte le fait observé ;
    - une notification qui l'annonce comme telle.

    `moments` porte, pour chaque compétence, l'heure **réelle** du fait
    observé : la preuve est datée au moment où l'activité a eu lieu, et non
    au moment de la synchronisation.

    Si un écart vérifié existe déjà pour cette compétence, l'exposition
    n'en ajoute pas un second : le déficit réel reste le seul déficit.
    """
    resultat = ResultatAnalyse()
    defaut = moment or datetime.now(UTC)
    for code in dict.fromkeys(codes):
        instant = (moments or {}).get(code) or defaut
        skill = skill_suivie(session, code)
        if skill is None:
            continue

        estimation = _estimation(session, employee_id, skill.id)
        if estimation is None:
            session.add(
                SkillEstimate(
                    employee_id=employee_id,
                    skill_id=skill.id,
                    level=NIVEAU_NON_EVALUE,
                    target=cible_de(code),
                    confidence=CONFIANCE_EXPOSITION,
                    trend=0,
                    source=SkillSource.EXPOSITION,
                    last_assessed_at=None,
                )
            )
            session.flush()

        if _ecart_verifie(session, employee_id, skill.id) is not None:
            # Un déficit vérifié existe déjà : l'exposition n'en ajoute pas un
            # autre, elle ne ferait que doubler l'information.
            continue

        ecart = _ecart_exposition(session, employee_id, skill.id)
        if ecart is None:
            ecart = SkillGap(
                employee_id=employee_id,
                skill_id=skill.id,
                current_level=NIVEAU_NON_EVALUE,
                target_level=cible_de(code),
                basis=GapBasis.EXPOSITION,
                priority=GapPriority.LOW,
                priority_updated_at=instant,
                confidence=CONFIANCE_EXPOSITION,
                inference=INFERENCE_EXPOSITION,
                sources=[source.value],
                recommended_formats=[],
                status=GapLifecycle.NOUVEAU,
                detected_at=instant,
            )
            session.add(ecart)
            session.flush()
            resultat.nouveaux_ecarts += 1

            notifications.notifier(
                session,
                employee_id=employee_id,
                type=AppNotificationType.SKILL_EXPOSED,
                title=f"Activité observée : {skill.label}",
                message=(
                    f"Une activité a été relevée sur {skill.label}. "
                    "Votre niveau reste « non évalué » : une exposition ne vaut pas "
                    "évaluation. Passez par une formation puis une évaluation."
                ),
                audience=["EMPLOYEE"],
                link="/app/competences",
            )
        elif ecart.status == GapLifecycle.SUSPENDU:
            ecart.status = GapLifecycle.NOUVEAU

        # Le fait observé est consigné à chaque exposition : c'est lui qui
        # fonde l'inférence affichée, et il n'est jamais vérifié.
        session.add(
            Evidence(
                employee_id=employee_id,
                gap_id=ecart.id,
                source=source,
                label=f"Exposition observée — {skill.label}",
                observed_at=instant,
                verified=False,
                weight=CONFIANCE_EXPOSITION,
                payload={"skill": code, "basis": GapBasis.EXPOSITION.value},
            )
        )
        session.flush()
        ecart.inference = _inference_exposition(session, ecart, skill.label)
        resultat.expositions += 1
    return resultat


def declarer(
    session: Session,
    employee_id: str,
    outils: list[str],
    *,
    moment: datetime | None = None,
    source: str = CollectionSource.CV.value,
) -> ResultatAnalyse:
    """Enregistre les compétences déclarées par le collaborateur.

    Une déclaration est un fait daté : elle porte un niveau prudent et
    explicite, et elle produit un écart vérifié (le déficit porte sur la
    distance à la cible, pas sur une observation d'activité).

    Elle ne modifie jamais une estimation déjà observée, évaluée ou
    certifiée : elle n'ajoute que ce qui manque.

    `source` identifie le document déclaratif à l'origine de la citation —
    un CV, un entretien. Sans cela, l'écart porterait toujours la mention du
    CV, alors que la citation vient d'un autre document.
    """
    resultat = ResultatAnalyse()
    instant = moment or datetime.now(UTC)
    for outil in outils:
        code = code_declaration(outil)
        if code is None:
            continue
        skill = skill_suivie(session, code)
        if skill is None:
            continue

        estimation = _estimation(session, employee_id, skill.id)
        if estimation is None:
            estimation = SkillEstimate(
                employee_id=employee_id,
                skill_id=skill.id,
                level=NIVEAU_DECLARE,
                target=cible_de(code),
                confidence=CONFIANCE_DECLARATION,
                trend=0,
                source=SkillSource.DECLARED,
                last_assessed_at=instant,
            )
            session.add(estimation)
            session.flush()
            resultat.declarations += 1
        elif estimation.source == SkillSource.EXPOSITION:
            # La déclaration remplace le placeholder d'exposition : elle est
            # plus informative, mais elle ne dit toujours pas la maîtrise.
            estimation.source = SkillSource.DECLARED
            estimation.level = NIVEAU_DECLARE
            estimation.confidence = CONFIANCE_DECLARATION
            estimation.last_assessed_at = instant
            estimation.trend = 0
            resultat.declarations += 1
        else:
            # Une estimation observée, évaluée ou certifiée n'est jamais
            # réécrite par une déclaration.
            continue

        if _ecart_verifie(session, employee_id, skill.id) is not None:
            continue

        ecart = SkillGap(
            employee_id=employee_id,
            skill_id=skill.id,
            current_level=estimation.level,
            target_level=estimation.target,
            basis=GapBasis.VERIFIED,
            priority=priorite_de(max(0, estimation.target - estimation.level)),
            priority_updated_at=instant,
            confidence=CONFIANCE_DECLARATION,
            inference=INFERENCE_DECLARATION,
            sources=[source],
            recommended_formats=formats_recommandes(code),
            status=GapLifecycle.NOUVEAU,
            detected_at=instant,
        )
        session.add(ecart)
        session.flush()
        # L'inférence affichée passe par le crochet : le repli déterministe
        # est étiqueté comme tel, et l'agent d'analyse le remplacera quand
        # il sera branché.
        appliquer_inference(ecart, session=session)
        resultat.nouveaux_ecarts += 1

        notifications.notifier(
            session,
            employee_id=employee_id,
            type=AppNotificationType.GAP_DETECTED,
            title=f"Écart identifié : {skill.label}",
            message=(
                f"Compétence déclarée à {estimation.level}/100 pour une cible de "
                f"{estimation.target}. Cet écart doit être validé par une "
                "formation puis une évaluation."
            ),
            audience=["EMPLOYEE"],
            link="/app/competences",
        )
    return resultat


def suspendre_expositions(session: Session, employee_id: str) -> int:
    """Suspend les écarts d'exposition d'un collaborateur.

    La suspension n'efface rien : elle arrête l'analyse et signale que les
    données ne sont plus exploitées. Le retrait du consentement est traité
    comme une suspension, jamais comme une suppression.
    """
    ecarts = session.scalars(
        select(SkillGap).where(
            SkillGap.employee_id == employee_id,
            SkillGap.basis == GapBasis.EXPOSITION,
        )
    ).all()
    suspendus = 0
    for ecart in ecarts:
        if ecart.status != GapLifecycle.SUSPENDU:
            ecart.status = GapLifecycle.SUSPENDU
            suspendus += 1
    return suspendus


def retablir_expositions(session: Session, employee_id: str) -> int:
    """Rétablit les écarts d'exposition après le retour du consentement."""
    ecarts = session.scalars(
        select(SkillGap).where(
            SkillGap.employee_id == employee_id,
            SkillGap.basis == GapBasis.EXPOSITION,
            SkillGap.status == GapLifecycle.SUSPENDU,
        )
    ).all()
    retablis = 0
    for ecart in ecarts:
        ecart.status = GapLifecycle.NOUVEAU
        retablis += 1
    return retablis

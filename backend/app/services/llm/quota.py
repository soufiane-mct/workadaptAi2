"""Suivi des quotas : requêtes, tokens et coût.

Les plafonds ne sont pas décoratifs : le palier gratuit de Groq permet
**1 000 requêtes et 200 000 tokens par jour**, et un resserrement à
100 requêtes par jour est annoncé. Le système est donc dimensionné pour
100 requêtes par jour, et il **compte** ce qu'il consomme.

Le compteur est **durable** : il est lu dans les exécutions réelles
(`agent_runs`), pas dans une variable en mémoire. Un redémarrage du worker
ne remet donc pas le compteur à zéro, et un quota ne peut pas être
contourné en relançant le service.

Trois plafonds sont surveillés :

- requêtes par jour ;
- tokens par jour ;
- coût par jour, en dollars US.

Un plafond atteint n'est **pas** une erreur visible : le travail reste en
attente, et l'interface annonce « génération IA temporairement
indisponible ».
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import AgentJob, AgentRun
from app.models.enums import AgentRunStatus


@dataclass(frozen=True)
class Consommation:
    """Consommation réelle de la journée."""

    #: Requêtes effectivement envoyées au fournisseur.
    requetes: int
    #: Tokens d'entrée et de sortie consommés.
    tokens: int
    #: Coût réel, en dollars US.
    cout_usd: float
    #: Plafond quotidien de requêtes.
    plafond_requetes: int
    #: Plafond quotidien de tokens.
    plafond_tokens: int
    #: Plafond quotidien de coût.
    plafond_cout_usd: float

    @property
    def requetes_restantes(self) -> int:
        """Requêtes encore autorisées aujourd'hui."""
        return max(0, self.plafond_requetes - self.requetes)

    @property
    def tokens_restants(self) -> int:
        """Tokens encore autorisés aujourd'hui."""
        return max(0, self.plafond_tokens - self.tokens)

    @property
    def cout_restant_usd(self) -> float:
        """Coût encore autorisé aujourd'hui."""
        return max(0.0, self.plafond_cout_usd - self.cout_usd)

    @property
    def plafond_atteint(self) -> bool:
        """Vrai si un plafond est atteint."""
        return (
            self.requetes >= self.plafond_requetes
            or self.tokens >= self.plafond_tokens
            or self.cout_usd >= self.plafond_cout_usd
        )

    def raison(self) -> str | None:
        """Premier plafond atteint, avec son nom."""
        if self.requetes >= self.plafond_requetes:
            return "QUOTA_REQUETES"
        if self.tokens >= self.plafond_tokens:
            return "QUOTA_TOKENS"
        if self.cout_usd >= self.plafond_cout_usd:
            return "PLAFOND_COUT"
        return None

    def peut_envoyer(self, tokens_estimes: int = 0) -> tuple[bool, str | None]:
        """Vrai si un appel peut partir, et sinon pourquoi."""
        if self.requetes >= self.plafond_requetes:
            return False, "QUOTA_REQUETES"
        if self.tokens + max(0, tokens_estimes) > self.plafond_tokens:
            return False, "QUOTA_TOKENS"
        if self.cout_usd >= self.plafond_cout_usd:
            return False, "PLAFOND_COUT"
        return True, None


def _debut_de_journee(instant: datetime | None = None) -> datetime:
    """Début de la journée UTC, pour la fenêtre de comptage."""
    moment = instant or datetime.now(UTC)
    jour = moment.astimezone(UTC).date()
    return datetime(jour.year, jour.month, jour.day, tzinfo=UTC)


def consommation_du_jour(
    session: Session,
    *,
    instant: datetime | None = None,
    plafond_requetes: int | None = None,
    plafond_tokens: int | None = None,
    plafond_cout_usd: float | None = None,
) -> Consommation:
    """Consommation réelle de la journée, lue dans les exécutions.

    Le comptage est **conservateur** : une exécution qui a échoué est
    comptée comme une exécution qui a réussi. Un appel parti chez le
    fournisseur mais dont la réponse a été refusée ou invalidée a bien
    consomme une requête de son quota : le compter « pour rien » serait
    une illusion de marge. Seules les exécutions terminées comptent —
    une exécution jamais menée (annulée, en attente) n'a rien consommé.
    """
    debut = _debut_de_journee(instant)
    ligne = session.execute(
        select(
            func.count(AgentRun.id),
            func.coalesce(func.sum(AgentRun.tokens_in), 0),
            func.coalesce(func.sum(AgentRun.tokens_out), 0),
            func.coalesce(func.sum(AgentRun.cost_usd), 0.0),
        ).where(
            AgentRun.started_at >= debut,
            AgentRun.status.in_(
                (AgentRunStatus.SUCCEEDED, AgentRunStatus.REJECTED, AgentRunStatus.FAILED)
            ),
        )
    ).one()
    requetes, tokens_in, tokens_out, cout = ligne
    return Consommation(
        requetes=int(requetes or 0),
        tokens=int(tokens_in or 0) + int(tokens_out or 0),
        cout_usd=float(cout or 0.0),
        plafond_requetes=(
            settings.llm_daily_request_budget if plafond_requetes is None else plafond_requetes
        ),
        plafond_tokens=(
            settings.llm_daily_token_budget if plafond_tokens is None else plafond_tokens
        ),
        plafond_cout_usd=(
            settings.llm_daily_cost_budget_usd if plafond_cout_usd is None else plafond_cout_usd
        ),
    )


def peut_appeler(
    session: Session,
    *,
    tokens_estimes: int = 0,
    instant: datetime | None = None,
) -> tuple[bool, str | None]:
    """Vrai si un appel peut partir aujourd'hui.

    Le contrôle est fait **avant** l'appel : un quota atteint ne doit pas
    coûter une requête au fournisseur pour apprendre qu'il est atteint.
    """
    consommation = consommation_du_jour(session, instant=instant)
    return consommation.peut_envoyer(tokens_estimes)


def consommation_collaborateur_du_jour(
    session: Session,
    employee_id: str | None,
    *,
    instant: datetime | None = None,
) -> Consommation:
    """Consommation du jour **d'un collaborateur**.

    Le comptage reste **conservateur**, comme celui de l'organisation : une
    exécution qui a échoué est comptée comme une exécution qui a réussi.

    LeCollaborateur est identifié par son `employee_id`, celui que portent
    les travaux d'agents. Il ne s'agit jamais d'un nom : c'est un
    identifiant métier, et la ligne ne contient aucun contenu.
    """
    if not employee_id:
        # Un travail d'organisation ne vise personne : il n'est soumis
        # qu'au quota de l'organisation.
        return Consommation(
            requetes=0,
            tokens=0,
            cout_usd=0.0,
            plafond_requetes=settings.llm_daily_request_budget_per_employee,
            plafond_tokens=settings.llm_daily_token_budget_per_employee,
            plafond_cout_usd=settings.llm_daily_cost_budget_usd,
        )
    debut = _debut_de_journee(instant)
    ligne = session.execute(
        select(
            func.count(AgentRun.id),
            func.coalesce(func.sum(AgentRun.tokens_in), 0),
            func.coalesce(func.sum(AgentRun.tokens_out), 0),
            func.coalesce(func.sum(AgentRun.cost_usd), 0.0),
        )
        .join(AgentJob, AgentRun.job_id == AgentJob.id)
        .where(
            AgentRun.started_at >= debut,
            AgentJob.employee_id == employee_id,
            AgentRun.status.in_(
                (AgentRunStatus.SUCCEEDED, AgentRunStatus.REJECTED, AgentRunStatus.FAILED)
            ),
        )
    ).one()
    requetes, tokens_in, tokens_out, cout = ligne
    return Consommation(
        requetes=int(requetes or 0),
        tokens=int(tokens_in or 0) + int(tokens_out or 0),
        cout_usd=float(cout or 0.0),
        plafond_requetes=settings.llm_daily_request_budget_per_employee,
        plafond_tokens=settings.llm_daily_token_budget_per_employee,
        plafond_cout_usd=settings.llm_daily_cost_budget_usd,
    )


def peut_appeler_collaborateur(
    session: Session,
    employee_id: str | None,
    *,
    tokens_estimes: int = 0,
    instant: datetime | None = None,
) -> tuple[bool, str | None]:
    """Vrai si l'appel peut partir, pour l'organisation **et** la personne.

    Les deux plafonds s'appliquent : celui de l'organisation protège le
    compte du fournisseur, celui du collaborateur protège l'entreprise d'un
    seul usage intensif. Un travail qui ne vise aucun collaborateur
    n'est soumis qu'au premier.
    """
    autorise, raison = peut_appeler(session, tokens_estimes=tokens_estimes, instant=instant)
    if not autorise:
        return False, raison
    if not employee_id:
        return True, None
    consommation = consommation_collaborateur_du_jour(session, employee_id, instant=instant)
    if consommation.requetes >= consommation.plafond_requetes:
        return False, "QUOTA_COLLABORATEUR_REQUETES"
    if consommation.tokens + max(0, tokens_estimes) > consommation.plafond_tokens:
        return False, "QUOTA_COLLABORATEUR_TOKENS"
    return True, None


def prochaine_reprise(instant: datetime | None = None) -> datetime:
    """Moment où le quota quotidien repart.

    Le compteur est journalier : la reprise est donc le lendemain, à
    l'ouverture de la journée UTC. En attendant, le job reste `PENDING`.
    """
    moment = instant or datetime.now(UTC)
    jour = moment.astimezone(UTC).date()
    lendemain = jour + timedelta(days=1)
    return datetime(lendemain.year, lendemain.month, lendemain.day, tzinfo=UTC)


#: Bornes de la reprise après un refus `429` du **fournisseur**.
#:
#: Le palier gratuit de Groq plafonne à 8 000 tokens **par minute** : le
#: quota se reconstitue en quelques secondes, pas au lendemain. Le délai
#: demandé par le fournisseur (`retry-after`) est donc respecté, mais
#: borné : jamais plus de quinze minutes d'attente, jamais moins d'une
#: seconde, et une minute si le fournisseur n'a rien dit.
REPRISE_FOURNISSEUR_MIN_S = 1.0
REPRISE_FOURNISSEUR_MAX_S = 900.0
REPRISE_FOURNISSEUR_DEFAUT_S = 60.0


def reprise_apres_refus_fournisseur(
    delai_s: float | None = None,
    *,
    instant: datetime | None = None,
) -> datetime:
    """Moment où un travail doit retenter après un `429` du fournisseur.

    C'est la contrepartie de `prochaine_reprise`, qui vaut pour le quota
    **quotidien** du produit. Les deux ne se confondent pas : repousser un
    travail « jusqu'à demain » alors que le fournisseur est de nouveau
    disponible au bout de treize secondes ferait perdre une journée de
    production pour rien.
    """
    moment = instant or datetime.now(UTC)
    delai = REPRISE_FOURNISSEUR_DEFAUT_S if not delai_s or delai_s <= 0 else float(delai_s)
    delai = max(REPRISE_FOURNISSEUR_MIN_S, min(REPRISE_FOURNISSEUR_MAX_S, delai))
    return moment + timedelta(seconds=delai)


def resume(
    session: Session,
    *,
    instant: datetime | None = None,
) -> dict[str, float | str | None]:
    """Résumé chiffré de la journée, pour la santé du service.

    Aucune donnée nominative : uniquement des compteurs et des plafonds.
    """
    consommation = consommation_du_jour(session, instant=instant)
    return {
        "requetes": consommation.requetes,
        "tokens": consommation.tokens,
        "cout_usd": round(consommation.cout_usd, 6),
        "plafond_requetes": consommation.plafond_requetes,
        "plafond_tokens": consommation.plafond_tokens,
        "plafond_cout_usd": consommation.plafond_cout_usd,
        "plafond_atteint": consommation.plafond_atteint,
        "raison": consommation.raison(),
    }

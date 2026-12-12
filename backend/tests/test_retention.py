"""Conservation des données : ce qui part, et ce qui reste.

Une politique de conservation qui n'est pas appliquée est une déclaration
sans valeur. Ces tests vérifient donc **l'effet** de la purge : les faits
bruts hors délai disparaissent, ce qui porte une preuve reste, et la purge
est journalisée par entreprise.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.core.config import settings
from app.core.tenant import ORGANISATION_DEFAUT
from app.models import (
    AuditEntry,
    CollectionEvent,
    CollectionRun,
    Evidence,
    RefreshToken,
    Skill,
    SkillEstimate,
)
from app.models.enums import (
    CollectionEventType,
    CollectionRunKind,
    CollectionRunStatus,
    CollectionSource,
    SkillSource,
)
from app.services.retention import ACTION, purger

#: Instant de référence des tests : la purge est déterministe.
MAINTENANT = datetime(2026, 12, 12, 10, 0, 0, tzinfo=UTC)


def _evenement(session, *, il_y_a: timedelta, identifiant: str) -> CollectionEvent:
    """Crée un fait de collecte observé il y a un certain temps."""
    evenement = CollectionEvent(
        id=uuid.uuid4(),
        employee_id="EMP-001",
        event_id=identifiant,
        source=CollectionSource.COLLECTOR,
        event_type=CollectionEventType.APP_USAGE,
        occurred_at=MAINTENANT - il_y_a,
        label="Éditeur ouvert",
    )
    session.add(evenement)
    session.flush()
    return evenement


def _estimation(session, *, source: SkillSource) -> SkillEstimate:
    """Crée une estimation de niveau, vérifiée ou non."""
    from app.db.seed import EMPLOYEE_ID

    competence = session.scalar(select(Skill).where(Skill.code == "python"))
    if competence is None:
        competence = Skill(code="python", label="Python", category="Langages")
        session.add(competence)
        session.flush()
    estimation = SkillEstimate(
        employee_id=EMPLOYEE_ID,
        skill_id=competence.id,
        level=70,
        target=80,
        source=source,
        confidence=0.9,
    )
    session.add(estimation)
    session.flush()
    return estimation


def test_les_faits_bruts_hors_delai_disparaissent(session) -> None:
    """Un fait observé il y a plus de trente jours part."""
    evenement = _evenement(session, il_y_a=timedelta(days=45), identifiant="evt-ancien")

    rapport = purger(session, maintenant=MAINTENANT)
    session.commit()

    assert rapport.total >= 1
    assert session.get(CollectionEvent, evenement.id) is None


def test_les_faits_recents_sont_conserves(session) -> None:
    """Un fait observé hier reste : la fenêtre d'analyse n'est pas écoulée."""
    evenement = _evenement(session, il_y_a=timedelta(days=1), identifiant="evt-recent")

    purger(session, maintenant=MAINTENANT)
    session.commit()

    assert session.get(CollectionEvent, evenement.id) is not None


def test_le_delai_de_conservation_est_parametrable(session, monkeypatch) -> None:
    """C'est l'exploitant qui fixe la durée, pas le code."""
    evenement = _evenement(session, il_y_a=timedelta(days=10), identifiant="evt-dix-jours")
    monkeypatch.setattr(settings, "retention_collecte_jours", 5)

    purger(session, maintenant=MAINTENANT)
    session.commit()

    assert session.get(CollectionEvent, evenement.id) is None


def test_ce_qui_porte_une_preuve_n_est_pas_purge(session) -> None:
    """Une estimation vérifiée est une preuve : elle reste."""
    estimation = _estimation(session, source=SkillSource.ASSESSED)

    purger(session, maintenant=MAINTENANT)
    session.commit()

    assert session.get(SkillEstimate, estimation.id) is not None


def test_le_journal_d_audit_n_est_pas_purge(session) -> None:
    """Le journal d'audit porte une trace de décision : il reste."""
    entree = AuditEntry(
        actor="Administrateur plateforme",
        action="Validation d'un compte",
        target="compte",
        detail="Compte validé",
    )
    session.add(entree)
    session.flush()
    identifiant = entree.id

    purger(session, maintenant=MAINTENANT)
    session.commit()

    assert session.get(AuditEntry, identifiant) is not None


def test_les_preuves_de_collectie_hors_delai_partent(session) -> None:
    """Les preuves brutes de collecte sont des données brutes : elles part."""
    from app.db.seed import EMPLOYEE_ID

    preuve = Evidence(
        employee_id=EMPLOYEE_ID,
        source=CollectionSource.COLLECTOR,
        label="Docker observé",
        observed_at=MAINTENANT - timedelta(days=60),
        verified=False,
        weight=0.5,
    )
    session.add(preuve)
    session.flush()
    identifiant = preuve.id

    purger(session, maintenant=MAINTENANT)
    session.commit()

    assert session.get(Evidence, identifiant) is None


def _jeton(session, *, empreinte: str, expire_le: datetime, revoque_le: datetime | None):
    """Crée un jeton de session rattaché à un compte réel."""
    from app.db.seed import seed
    from app.models import User

    seed(session, "Demo2026!")
    compte = session.scalar(select(User).where(User.email == "soufiane.mechta@workadapt.demo"))
    assert compte is not None
    jeton = RefreshToken(
        user_id=compte.id,
        token_hash=empreinte,
        expires_at=expire_le,
        revoked_at=revoque_le,
    )
    session.add(jeton)
    session.flush()
    return jeton


def test_un_jeton_revoque_reste_pendant_le_delai(session) -> None:
    """La trace « cette session a-t-elle été révoquée ? » a une durée."""
    jeton = _jeton(
        session,
        empreinte="empreinte-1",
        expire_le=MAINTENANT + timedelta(days=30),
        revoque_le=MAINTENANT - timedelta(days=2),
    )
    identifiant = jeton.id

    purger(session, maintenant=MAINTENANT)
    session.commit()

    assert session.get(RefreshToken, identifiant) is not None


def test_un_jeton_revoque_ancien_part(session) -> None:
    """Passé le délai, le jeton révoqué part."""
    jeton = _jeton(
        session,
        empreinte="empreinte-2",
        expire_le=MAINTENANT - timedelta(days=60),
        revoque_le=MAINTENANT - timedelta(days=50),
    )
    identifiant = jeton.id

    purger(session, maintenant=MAINTENANT)
    session.commit()

    assert session.get(RefreshToken, identifiant) is None


def test_les_executions_de_collectie_anciennes_partent(session) -> None:
    """Une exécution de collecte ancienne n'a plus d'intérêt."""
    execution = CollectionRun(
        id=uuid.uuid4(),
        employee_id="EMP-001",
        kind=CollectionRunKind.DAILY,
        status=CollectionRunStatus.SUCCESS,
        started_at=MAINTENANT - timedelta(days=50),
        finished_at=MAINTENANT - timedelta(days=50),
        events_count=10,
    )
    session.add(execution)
    session.flush()
    identifiant = execution.id

    purger(session, maintenant=MAINTENANT)
    session.commit()

    assert session.get(CollectionRun, identifiant) is None


def test_la_purge_est_journalisee_par_entreprise(session) -> None:
    """Chaque entreprise concernée reçoit une entrée d'audit."""
    _evenement(session, il_y_a=timedelta(days=90), identifiant="evt-journalisee")

    purger(session, maintenant=MAINTENANT)
    session.commit()

    entrees = list(session.scalars(select(AuditEntry).where(AuditEntry.action == ACTION)).all())
    assert len(entrees) == 1
    assert entrees[0].detail is not None
    assert "evenement" in entrees[0].detail


def test_une_purge_sans_effet_ne_laisse_pas_de_trace(session) -> None:
    """Une purge qui ne retire rien ne pollue pas le journal."""
    _evenement(session, il_y_a=timedelta(days=1), identifiant="evt-recent-journalisee")

    purger(session, maintenant=MAINTENANT)
    session.commit()

    entrees = list(session.scalars(select(AuditEntry).where(AuditEntry.action == ACTION)).all())
    assert entrees == []


def test_etat_donne_le_volume_sans_purger(session) -> None:
    """L'état des lieux ne supprime rien."""
    evenement = _evenement(session, il_y_a=timedelta(days=90), identifiant="evt-etat")

    from app.services.retention import etat

    volumes = etat(session)

    assert volumes["evenements"] == 1
    assert session.get(CollectionEvent, evenement.id) is not None


def test_la_purge_porte_sur_une_entreprise_precise(session) -> None:
    """La purge d'une entreprise ne touche pas celle d'une autre."""
    from app.core.tenant import contexte_organization
    from app.models import Organization

    autre = Organization(slug="autre-entreprise", name="Autre entreprise")
    session.add(autre)
    session.flush()

    evenement = _evenement(session, il_y_a=timedelta(days=90), identifiant="evt-mien")
    identifiant = evenement.id

    with contexte_organization(autre.id):
        evenement_autre = _evenement(session, il_y_a=timedelta(days=90), identifiant="evt-autre")
        identifiant_autre = evenement_autre.id

    purger(session, maintenant=MAINTENANT, organisation=ORGANISATION_DEFAUT)
    session.commit()

    assert session.get(CollectionEvent, identifiant) is None
    with contexte_organization(autre.id):
        assert session.get(CollectionEvent, identifiant_autre) is not None


def test_le_compte_des_lignes_est_exact(session) -> None:
    """Le rapport annonce le nombre réellement retiré."""
    _evenement(session, il_y_a=timedelta(days=90), identifiant="evt-1")
    _evenement(session, il_y_a=timedelta(days=90), identifiant="evt-2")

    rapport = purger(session, maintenant=MAINTENANT)
    session.commit()

    restants = int(
        session.scalar(
            select(func.count())
            .select_from(CollectionEvent)
            .where(CollectionEvent.source == CollectionSource.COLLECTOR)
        )
        or 0
    )
    assert restants == 0
    assert rapport.rapports[str(ORGANISATION_DEFAUT)].evenements_supprimes == 2

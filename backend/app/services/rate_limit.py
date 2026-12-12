"""Limitation de débit : par adresse IP et par utilisateur.

Un service exposed sur Internet sans plafond n'est pas un service : c'est
une ressource que n'importe qui peut épuiser. La limitation de débit est
donc une **règle de survie**, appliquée avant le traitement de la
requête — et pas seulement sur les écritures.

Trois choix structurants, tous dictés par le contexte du projet :

1. **Le limiteur est en base, pas en mémoire.** Un compteur en mémoire
   repart à zéro à chaque redémarrage, et ne compte qu'une instance sur
   plusieurs. Ici le compteur est durable : il compte ce qui a réellement
   été servi, même après un arrêt du service.

2. **L'incrément est atomique.** Il se fait en une seule instruction
   (`INSERT … ON CONFLICT DO UPDATE`), et non en « lire, puis écrire ».
   Deux requêtes simultanées ne peuvent donc pas franchir le plafond en se
   croyant chacune sous la limite : c'est exactement le cas d'usage que la
   limitation de débit est censée couvrir.

3. **L'adresse IP n'est pas conservée en clair.** Elle est pseudonymisée
   avec une clé secrète du serveur : le compteur groupe les requêtes sans
   retenir une donnée personnelle. La conséquence est assumée et
   documentée : une rotation du secret remet les compteurs d'adresse à
   zéro — c'est un prix acceptable pour ne pas garder d'adresse IP dans la
   base.

Les compteurs sont **globaux** : une limitation par adresse IP doit
s'appliquer avant toute session, donc aux tentatives de connexion, quand
aucune organisation n'est encore connue.
"""

from __future__ import annotations

import hashlib
import hmac
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import RateLimitCounter

#: Une minute.
FENETRE_MINUTE = 60

#: Une journée.
FENETRE_JOUR = 86_400


@dataclass(frozen=True)
class Decision:
    """Verdict du limiteur pour une requête."""

    #: La requête est-elle servie ?
    autorise: bool
    #: Périmètre compté.
    scope: str
    #: Nombre d'appels observés dans la fenêtre, appel compris.
    compte: int
    #: Plafond applicable.
    plafond: int
    #: Durée de la fenêtre, en secondes.
    fenetre_s: int
    #: Secondes restant avant que la fenêtre se rouvre.
    retry_after_s: int

    @property
    def raison(self) -> str:
        """Code de refus, lisible par un journal et par un test."""
        return f"RATE_LIMIT_{self.scope.upper()}"


def pseudonyme_adresse(adresse: str) -> str:
    """Empreinte stable et non réversible d'une adresse IP.

    La clé est le secret de signature du serveur : sans elle, l'empreinte
    serait calculable par quiconque devine l'adresse. Avec elle, la table
    des compteurs ne contient aucune donnée personnelle.
    """
    secret = settings.jwt_secret.encode("utf-8")
    return hmac.new(secret, adresse.strip().encode("utf-8"), hashlib.sha256).hexdigest()


def debut_de_fenetre(instant: datetime | None, fenetre_s: int) -> datetime:
    """Ouverture de la fenêtre qui contient l'instant donné.

    Les fenêtres sont **alignées** sur l'horloge : une fenêtre d'une minute
    commence à la minute, une fenêtre d'une journée à minuit UTC. Deux
    requêtes espacées de quelques secondes mais de part et d'autre d'une
    frontière ne peuvent donc pas «glisser » vers deux fenêtres distintas.
    """
    moment = (instant or datetime.now(UTC)).astimezone(UTC)
    epoch = int(moment.timestamp())
    aligne = epoch - (epoch % fenetre_s)
    return datetime.fromtimestamp(aligne, tz=UTC)


def _incrementer(session: Session, scope: str, cle: str, debut: datetime) -> int:
    """Incrémente le compteur et renvoie la nouvelle valeur.

    L'opération est atomique : `ON CONFLICT DO UPDATE` incrémente en base.
    Une lecture suivie d'une écriture laisserait passer deux requêtes
    concurrentes de trop.
    """
    instruction = (
        pg_insert(RateLimitCounter)
        .values(
            id=uuid.uuid4(),
            scope=scope,
            key_hash=cle,
            window_started_at=debut,
            count=1,
        )
        .on_conflict_do_update(
            index_elements=[
                RateLimitCounter.scope,
                RateLimitCounter.key_hash,
                RateLimitCounter.window_started_at,
            ],
            set_={
                "count": RateLimitCounter.count + 1,
                "updated_at": func.now(),
            },
        )
        .returning(RateLimitCounter.count)
    )
    return int(session.scalar(instruction) or 0)


def autorise(
    session: Session,
    *,
    scope: str,
    cle: str,
    plafond: int,
    fenetre_s: int,
    instant: datetime | None = None,
) -> Decision:
    """Compte l'appel et dit s'il est servi.

    Un plafond négatif ou nul signifie « aucune requête autorisée » : le
    service est alors fermé à ce périmètre, ce qui est utile pour couper
    un flux sans arrêter le processus.
    """
    debut = debut_de_fenetre(instant, fenetre_s)
    compte = _incrementer(session, scope, cle, debut)
    reste = (debut + timedelta(seconds=fenetre_s) - (instant or datetime.now(UTC))).total_seconds()
    return Decision(
        autorise=compte <= plafond,
        scope=scope,
        compte=compte,
        plafond=plafond,
        fenetre_s=fenetre_s,
        retry_after_s=max(1, int(reste + 0.999)),
    )


def purger(session: Session, *, avant: datetime | None = None) -> int:
    """Supprime les compteurs hors de leur durée de conservation.

    Un compteur de plus de sept jours ne peut plus bloquer qui que ce soit :
    sa fenêtre est depuis longtemps refermée. Le garder ne servirait qu'à
    gonfler la table.
    """
    limite = avant or (
        datetime.now(UTC) - timedelta(days=settings.rate_limit_counter_retention_days)
    )
    resultat = session.execute(
        delete(RateLimitCounter).where(RateLimitCounter.window_started_at < limite)
    )
    return int(resultat.rowcount or 0)  # type: ignore[attr-defined]

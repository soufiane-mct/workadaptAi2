"""Router v1 : les routers métier s'ajoutent ici au fil des incréments B1 à B7.

Le router v1 porte la **limitation de débit générale** : par adresse IP
pour toutes les routes, et par utilisateur pour les routes authentifiées.
Les routes d'authentification portent en plus une limite **plus stricte**,
déclenchée dans leur propre router.

La route `/ping` est elle aussi limitée : c'est une route publique, et
une sonde de disponibilité ne doit pas pouvoir être utilisée pour épuiser
le service. La route `/health`, elle, est hors du préfixe `/api/v1` : une
supervision doit toujours pouvoir joindre le service.
"""

from fastapi import APIRouter, Depends

from app.api.deps import limitation_debit
from app.api.v1 import (
    admin,
    auth,
    collection,
    equipe,
    evaluation,
    notifications,
    pilotage,
    profile,
    training,
)

router = APIRouter(
    prefix="/api/v1",
    tags=["v1"],
    dependencies=[Depends(limitation_debit)],
)


@router.get("/ping")
def ping() -> dict[str, str]:
    return {"service": "workadapt-api", "version": "v1"}


router.include_router(auth.router)
router.include_router(admin.router)
router.include_router(profile.router)
router.include_router(collection.router)
router.include_router(training.router)
router.include_router(evaluation.router)
router.include_router(equipe.router)
router.include_router(notifications.router)
router.include_router(pilotage.router)

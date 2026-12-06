"""Router v1 : les routers métier s'ajoutent ici au fil des incréments B1 à B7."""

from fastapi import APIRouter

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

router = APIRouter(prefix="/api/v1", tags=["v1"])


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

"""Router v1 : les routers métier s'ajoutent ici au fil des incréments B1 à B7."""

from fastapi import APIRouter

router = APIRouter(prefix="/api/v1", tags=["v1"])


@router.get("/ping")
def ping() -> dict[str, str]:
    return {"service": "workadapt-api", "version": "v1"}

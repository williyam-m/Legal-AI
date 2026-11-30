from __future__ import annotations

from fastapi import APIRouter, Response

from app.core.errors import not_found
from app.modules.india.catalog import catalog_payload
from app.modules.india.locations import get_state, load_locations

router = APIRouter(prefix="/reference", tags=["reference"])

_CACHE = "public, max-age=3600"


@router.get("/catalog")
async def catalog(response: Response) -> dict:
    response.headers["Cache-Control"] = _CACHE
    return catalog_payload()


@router.get("/states")
async def states(response: Response) -> list[dict]:
    response.headers["Cache-Control"] = _CACHE
    return [
        {"name": s["name"], "type": s["type"], "high_court": s["high_court"], "district_count": len(s["districts"])}
        for s in load_locations()
    ]


@router.get("/states/{state}/districts")
async def districts(state: str, response: Response) -> dict:
    data = get_state(state)
    if not data:
        raise not_found("State")
    response.headers["Cache-Control"] = _CACHE
    return {"state": data["name"], "high_court": data["high_court"], "districts": data["districts"]}

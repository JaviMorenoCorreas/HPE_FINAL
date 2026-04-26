from typing import Any, Dict

from fastapi import APIRouter, Body

from app.services.incidents_service import (
    create_incident,
    list_incidents_service,
    delete_incident_service,
)

router = APIRouter()

@router.post("/incidents")
async def post_incident(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    from app.main import ws_manager
    return await create_incident(payload, ws_manager)

@router.get("/incidents")
def get_incidents(active_only: bool = False, limit: int = 500) -> Dict[str, Any]:
    return list_incidents_service(active_only=active_only, limit=limit)

@router.delete("/incidents/{incidencia_id}")
async def delete_incident(incidencia_id: str) -> Dict[str, Any]:
    from app.main import ws_manager
    return await delete_incident_service(incidencia_id, ws_manager)
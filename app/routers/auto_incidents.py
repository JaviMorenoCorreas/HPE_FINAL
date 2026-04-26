from typing import Any, Dict, Optional

from fastapi import APIRouter, Body

from app.services.auto_incidents_service import auto_incidents_service

router = APIRouter()


@router.get("/auto-incidents/status")
def auto_incidents_status() -> Dict[str, Any]:
    return {
        "ok": True,
        "data": auto_incidents_service.status(),
    }


@router.post("/auto-incidents/start")
async def auto_incidents_start(payload: Optional[Dict[str, Any]] = Body(default=None)) -> Dict[str, Any]:
    from app.main import ws_manager

    payload = payload or {}

    interval_s = payload.get("interval_s")
    jitter_s = payload.get("jitter_s")
    max_active = payload.get("max_active")

    result = auto_incidents_service.start(
        ws_manager=ws_manager,
        interval_s=interval_s,
        jitter_s=jitter_s,
        max_active=max_active,
    )

    return result


@router.post("/auto-incidents/stop")
def auto_incidents_stop() -> Dict[str, Any]:
    return auto_incidents_service.stop()
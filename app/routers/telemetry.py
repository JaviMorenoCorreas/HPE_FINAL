from typing import Any, Dict

from fastapi import APIRouter, Body, HTTPException

from app.services.telemetry_service import ingest_telemetry
from app.services.audit_logger import log_audit_event

router = APIRouter(prefix="", tags=["telemetry"])


@router.post("/telemetry")
async def post_telemetry(
    payload: Dict[str, Any] = Body(...),
) -> Dict[str, Any]:
    try:
        # Import tardio para evitar dependencias circulares
        from app.main import ws_manager

        result = await ingest_telemetry(payload, ws_manager)
        return result

    except Exception as e:
        camion_id = payload.get("camion_id")

        log_audit_event(
            action="telemetry_processing_error",
            entity_type="telemetry",
            entity_id=str(camion_id) if camion_id else None,
            camion_id=str(camion_id) if camion_id else None,
            origin="telemetry_router",
            status="ERROR",
            details=str(e),
            event_data=payload,
        )

        raise HTTPException(
            status_code=500,
            detail="Error procesando telemetria",
        )
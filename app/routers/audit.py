from fastapi import APIRouter, HTTPException, Query

from app.services.audit_logger import (
    get_audit_logs,
    get_audit_logs_by_incident,
    get_audit_logs_by_security_event,
    verify_audit_chain,
)

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("/logs")
async def audit_logs(limit: int = Query(100, ge=1, le=500)) -> dict:
    items = get_audit_logs(limit=limit)

    return {
        "items": items,
        "count": len(items),
    }


@router.get("/incidents/{incidencia_id}")
async def audit_logs_for_incident(
    incidencia_id: str,
    limit: int = Query(500, ge=1, le=2000),
) -> dict:
    items = get_audit_logs_by_incident(incidencia_id=incidencia_id, limit=limit)

    return {
        "incidencia_id": incidencia_id,
        "items": items,
        "count": len(items),
    }


@router.get("/security-events/{event_id}")
async def audit_logs_for_security_event(
    event_id: int,
    limit: int = Query(500, ge=1, le=2000),
) -> dict:
    items = get_audit_logs_by_security_event(
        security_event_id=event_id,
        limit=limit,
    )

    return {
        "security_event_id": event_id,
        "items": items,
        "count": len(items),
    }


@router.get("/verify")
async def audit_verify_chain() -> dict:
    result = verify_audit_chain()

    if not result["valid"]:
        raise HTTPException(
            status_code=500,
            detail={
                "message": "Cadena de auditoria invalida",
                "result": result,
            },
        )

    return {
        "ok": True,
        "verification": result,
    }
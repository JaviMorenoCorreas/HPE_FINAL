from typing import Optional

from fastapi import APIRouter, Body, HTTPException, Query

from app.services.security_monitor import (
    archive_security_event,
    create_security_event,
    get_security_event_by_id,
    get_security_events,
    get_security_summary,
    resolve_security_event,
    review_security_event,
    simulate_security_event,
)

router = APIRouter(prefix="/security", tags=["security"])


@router.get("/events")
async def security_events(
    limit: int = Query(100, ge=1, le=500),
    status: Optional[str] = Query(None),
) -> dict:
    items = get_security_events(limit=limit)

    if status is not None:
        wanted_status = status.strip().lower()
        items = [item for item in items if str(item.get("status", "")).lower() == wanted_status]

    return {
        "items": items,
        "count": len(items),
    }


@router.get("/events/{event_id}")
async def security_event_detail(event_id: int) -> dict:
    item = get_security_event_by_id(event_id)

    if item is None:
        raise HTTPException(status_code=404, detail="Evento de seguridad no encontrado")

    return item


@router.get("/summary")
async def security_summary() -> dict:
    return get_security_summary()


@router.post("/simulate")
async def security_simulate(kind: str = Query("gps")) -> dict:
    return simulate_security_event(kind=kind)


@router.post("/simulate/custom")
async def security_simulate_custom(payload: dict = Body(...)) -> dict:
    event_type = str(payload.get("event_type") or "generic_security_event").strip()
    severity = str(payload.get("severity") or "LOW").strip().upper()
    source = str(payload.get("source") or "simulation").strip()
    camion_id: Optional[str] = payload.get("camion_id")
    incidencia_id: Optional[str] = payload.get("incidencia_id")
    description = str(payload.get("description") or "Evento de seguridad simulado").strip()
    raw_payload = payload.get("raw_payload")
    status = str(payload.get("status") or "active").strip().lower()
    parent_event_id = payload.get("parent_event_id")

    if status not in ("active", "reviewed", "resolved", "archived"):
        raise HTTPException(status_code=400, detail="Estado no valido")

    event_id = create_security_event(
        event_type=event_type,
        severity=severity,
        source=source,
        camion_id=camion_id,
        incidencia_id=incidencia_id,
        description=description,
        raw_payload=raw_payload,
        status=status,
        parent_event_id=parent_event_id,
    )

    created = get_security_event_by_id(event_id)

    return {
        "ok": True,
        "event_id": event_id,
        "created": created,
    }


@router.post("/events/{event_id}/review")
async def security_event_review(
    event_id: int,
    payload: dict = Body(default={}),
) -> dict:
    reviewed_by = str(payload.get("reviewed_by") or "operator").strip()
    notes = payload.get("notes")

    ok = review_security_event(
        event_id=event_id,
        reviewed_by=reviewed_by,
        notes=notes,
    )

    if not ok:
        raise HTTPException(
            status_code=400,
            detail="No se pudo revisar el evento. Comprueba que exista y que este en estado active",
        )

    item = get_security_event_by_id(event_id)

    return {
        "ok": True,
        "event_id": event_id,
        "status": item["status"] if item else "reviewed",
        "item": item,
    }


@router.post("/events/{event_id}/resolve")
async def security_event_resolve(
    event_id: int,
    payload: dict = Body(default={}),
) -> dict:
    resolved_by = str(payload.get("resolved_by") or "operator").strip()
    resolution_notes = payload.get("resolution_notes")
    resolution_code = payload.get("resolution_code")

    ok = resolve_security_event(
        event_id=event_id,
        resolved_by=resolved_by,
        resolution_notes=resolution_notes,
        resolution_code=resolution_code,
    )

    if not ok:
        raise HTTPException(
            status_code=400,
            detail="No se pudo resolver el evento. Comprueba que exista y que este en estado active o reviewed",
        )

    item = get_security_event_by_id(event_id)

    return {
        "ok": True,
        "event_id": event_id,
        "status": item["status"] if item else "resolved",
        "item": item,
    }


@router.post("/events/{event_id}/archive")
async def security_event_archive(
    event_id: int,
    payload: dict = Body(default={}),
) -> dict:
    actor_id = str(payload.get("actor_id") or "system").strip()
    actor_type = str(payload.get("actor_type") or "system").strip()

    ok = archive_security_event(
        event_id=event_id,
        actor_id=actor_id,
        actor_type=actor_type,
    )

    if not ok:
        raise HTTPException(
            status_code=400,
            detail="No se pudo archivar el evento. Comprueba que exista y que este en estado resolved",
        )

    item = get_security_event_by_id(event_id)

    return {
        "ok": True,
        "event_id": event_id,
        "status": item["status"] if item else "archived",
        "item": item,
    }
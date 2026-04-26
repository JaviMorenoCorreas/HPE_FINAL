import asyncio
from datetime import datetime, timezone
from typing import Any, Dict
import math

from fastapi import HTTPException

from app.db.queries import (
    _safe_float,
    _safe_str,
    _parse_ts,
    insert_or_update_incident,
    list_incidents,
    delete_incident_db,
)
from app.config import FIRE_EXTINGUISH_EFF
from app.services.risk_service import _water_need_l
from app.geo.osrm import osrm_nearest_routable
from app.services.dispatch_service import assign_best_trucks
from app.services.animation_service import (
    animate_truck_to_incident,
    animate_support_truck_to_incident,
    cancel_truck_task
)
from app.ws.manager import WSManager
from app.services.audit_logger import log_audit_event


def _required_trucks_for_incident(data: Dict[str, Any]) -> int:
    source = str(data.get("source") or "").lower().strip()

    # Solo la incidencia extrema manda varios camiones
    if source == "ui_extreme":
        return 6

    # El resto, un solo camión
    return 1


def _generic_incident_work_seconds(tipo: str, prioridad: str) -> float:
    """
    Trabajo total inicial para incidencias no-incendio.
    Debe ser coherente con animation_service._incident_work_seconds.
    """
    t = str(tipo or "").lower().strip()
    p = str(prioridad or "").lower().strip()

    if t == "accidente":
        base = 180.0
    elif t == "rescate":
        base = 300.0
    elif t == "inundacion":
        base = 420.0
    elif t == "otros":
        base = 120.0
    else:
        base = 120.0

    if p == "alta":
        base *= 1.4
    elif p == "baja":
        base *= 0.8

    return float(base)


async def _postprocess_and_dispatch_incident(data, ws_manager):
    lat = float(data["lat"])
    lon = float(data["lon"])
    incidencia_id = str(data["incidencia_id"])
    n_trucks = _required_trucks_for_incident(data)

    log_audit_event(
        action="incident_dispatch_started",
        entity_type="incident",
        entity_id=incidencia_id,
        incidencia_id=incidencia_id,
        origin="dispatch_service",
        status="INFO",
        details={
            "lat": lat,
            "lon": lon,
            "n_trucks_requested": n_trucks,
            "tipo": data.get("tipo"),
            "prioridad": data.get("prioridad"),
            "source": data.get("source"),
        },
        event_data=data,
    )

    assigned_list = await asyncio.to_thread(
        assign_best_trucks,
        incidencia_id=incidencia_id,
        lat=lat,
        lon=lon,
        tipo=str(data.get("tipo", "")),
        prioridad=str(data.get("prioridad", "")),
        n_trucks=n_trucks,
        fire_remaining=float(data.get("fire_remaining", 0.0)),
    )

    if not assigned_list:
        def _nearest_only():
            try:
                nearest = osrm_nearest_routable(lat, lon)
                if nearest is None:
                    return lat, lon
                nlat, nlon, _ = nearest
                return float(nlat), float(nlon)
            except Exception:
                return lat, lon

        dest_lat, dest_lon = await asyncio.to_thread(_nearest_only)

        log_audit_event(
            action="incident_dispatch_reroute_attempt",
            entity_type="incident",
            entity_id=incidencia_id,
            incidencia_id=incidencia_id,
            origin="dispatch_service",
            status="WARNING",
            details={
                "reason": "no_trucks_found_for_original_point",
                "dest_lat": float(dest_lat),
                "dest_lon": float(dest_lon),
            },
        )

        assigned_list = await asyncio.to_thread(
            assign_best_trucks,
            incidencia_id=incidencia_id,
            lat=float(dest_lat),
            lon=float(dest_lon),
            tipo=str(data.get("tipo", "")),
            prioridad=str(data.get("prioridad", "")),
            n_trucks=n_trucks,
            fire_remaining=float(data.get("fire_remaining", 0.0)),
        )
    else:
        dest_lat, dest_lon = lat, lon

    if not assigned_list:
        log_audit_event(
            action="incident_dispatch_failed",
            entity_type="incident",
            entity_id=incidencia_id,
            incidencia_id=incidencia_id,
            origin="dispatch_service",
            status="ERROR",
            details={
                "reason": "no_available_trucks",
                "tipo": data.get("tipo"),
                "prioridad": data.get("prioridad"),
            },
            event_data=data,
        )
        return

    data["dest_lat"] = float(dest_lat)
    data["dest_lon"] = float(dest_lon)
    data["assigned_camion_id"] = assigned_list[0]["camion_id"]
    data["eta_s"] = assigned_list[0]["eta_s"]
    data["assigned_ts"] = assigned_list[0]["assigned_ts"]
    data["assigned_camiones"] = assigned_list
    data["n_camiones_asignados"] = len(assigned_list)

    log_audit_event(
        action="incident_assigned",
        entity_type="incident",
        entity_id=incidencia_id,
        incidencia_id=incidencia_id,
        camion_id=str(assigned_list[0]["camion_id"]),
        origin="dispatch_service",
        status="INFO",
        details={
            "n_camiones_asignados": len(assigned_list),
            "assigned_camion_id": assigned_list[0]["camion_id"],
            "eta_s": assigned_list[0]["eta_s"],
            "dest_lat": float(dest_lat),
            "dest_lon": float(dest_lon),
        },
        event_data={"assigned_camiones": assigned_list},
    )

    await ws_manager.broadcast({"type": "incident_assigned", "data": data})

    slots = _incident_slots(float(dest_lat), float(dest_lon), len(assigned_list))

    for idx, assigned in enumerate(assigned_list):
        camion_id = str(assigned["camion_id"])
        slot_lat, slot_lon = slots[idx]

        log_audit_event(
            action="truck_assigned_to_incident",
            entity_type="truck",
            entity_id=camion_id,
            incidencia_id=incidencia_id,
            camion_id=camion_id,
            origin="dispatch_service",
            status="INFO",
            details={
                "incident_id": incidencia_id,
                "support_unit": idx > 0,
                "eta_s": assigned.get("eta_s"),
                "slot_lat": float(slot_lat),
                "slot_lon": float(slot_lon),
            },
        )

        cancel_truck_task(camion_id)

        asyncio.create_task(
            animate_truck_to_incident(
                ws_manager=ws_manager,
                camion_id=camion_id,
                incident_id=incidencia_id,
                dest_lat=float(slot_lat),
                dest_lon=float(slot_lon),
                step_m=25.0,
                move_speed_kmh=35.0,
            )
        )


async def create_incident(payload: Dict[str, Any], ws_manager: WSManager) -> Dict[str, Any]:
    required = ["tipo", "prioridad", "estado", "lat", "lon"]
    for k in required:
        if k not in payload:
            log_audit_event(
                action="incident_creation_rejected",
                entity_type="incident",
                entity_id=None,
                origin="incidents_api",
                status="ERROR",
                details={"reason": f"Missing field: {k}"},
                event_data=payload,
            )
            return {"ok": False, "error": f"Missing field: {k}"}

    incidencia_id = _safe_str(payload.get("incidencia_id"))
    if not incidencia_id:
        incidencia_id = f"I{int(datetime.utcnow().timestamp() * 1000)}"

    tipo = _safe_str(payload.get("tipo")) or ""
    prioridad = _safe_str(payload.get("prioridad")) or ""
    estado = _safe_str(payload.get("estado")) or ""
    descripcion = _safe_str(payload.get("descripcion")) or ""
    ts = _parse_ts(payload.get("timestamp") or payload.get("ts"))

    lat = _safe_float(payload.get("lat"))
    lon = _safe_float(payload.get("lon"))
    source = _safe_str(payload.get("source")) or "ui"

    if lat is None or lon is None:
        log_audit_event(
            action="incident_creation_rejected",
            entity_type="incident",
            entity_id=incidencia_id,
            incidencia_id=incidencia_id,
            origin="incidents_api",
            status="ERROR",
            details="lat/lon invalid",
            event_data=payload,
        )
        return {"ok": False, "error": "lat/lon invalid"}

    tipo_norm = tipo.lower().strip()

    fire_total = 0.0
    fire_remaining = 0.0
    work_total = 0.0
    work_remaining = 0.0

    source_norm = str(source or "").lower().strip()

    if tipo_norm == "incendio":
        # Mismo fuego que una incidencia normal
        water_need_total = float(_water_need_l(tipo, prioridad))

        # La extrema solo añade mas trabajo despues del fuego
        if source_norm == "ui_extreme":
            water_need_total *= 5.0
            work_total = 1800.0
            work_remaining = work_total

        eff = float(max(1e-6, FIRE_EXTINGUISH_EFF))
        fire_total = water_need_total / eff
        fire_remaining = fire_total
    else:
        work_total = _generic_incident_work_seconds(tipo, prioridad)
        work_remaining = work_total
    
    created_at = datetime.utcnow().replace(tzinfo=timezone.utc).isoformat()

    data = {
        "incidencia_id": incidencia_id,
        "tipo": tipo,
        "prioridad": prioridad,
        "estado": estado,
        "descripcion": descripcion,
        "timestamp": ts,
        "lat": float(lat),
        "lon": float(lon),
        "fire_total": fire_total,
        "fire_remaining": fire_remaining,
        "work_total": work_total,
        "work_remaining": work_remaining,
        "source": source,
        "created_at": created_at,
        "resolved_at": None,
        "resolution_seconds": None,
    }

    insert_or_update_incident(data)

    log_audit_event(
        action="incident_created",
        entity_type="incident",
        entity_id=incidencia_id,
        incidencia_id=incidencia_id,
        origin="incidents_api",
        status="INFO",
        details={
            "tipo": tipo,
            "prioridad": prioridad,
            "estado": estado,
            "source": source,
            "lat": float(lat),
            "lon": float(lon),
            "fire_total": fire_total,
            "work_total": work_total,
        },
        event_data=data,
    )

    await ws_manager.broadcast({"type": "incident", "data": data})

    asyncio.create_task(_postprocess_and_dispatch_incident(dict(data), ws_manager))

    return {"ok": True, "data": data}


def list_incidents_service(active_only: bool = False, limit: int = 500) -> Dict[str, Any]:
    return list_incidents(active_only=active_only, limit=limit)


async def delete_incident_service(incidencia_id: str, ws_manager: WSManager) -> Dict[str, Any]:
    inc_id = _safe_str(incidencia_id)
    if not inc_id:
        log_audit_event(
            action="incident_delete_rejected",
            entity_type="incident",
            entity_id=None,
            origin="incidents_api",
            status="ERROR",
            details="incidencia_id invalido",
        )
        raise HTTPException(status_code=400, detail="incidencia_id invalido")

    ok = delete_incident_db(inc_id)
    if not ok:
        log_audit_event(
            action="incident_delete_not_found",
            entity_type="incident",
            entity_id=inc_id,
            incidencia_id=inc_id,
            origin="incidents_api",
            status="ERROR",
            details="incidencia no encontrada",
        )
        raise HTTPException(status_code=404, detail="incidencia no encontrada")

    log_audit_event(
        action="incident_deleted",
        entity_type="incident",
        entity_id=inc_id,
        incidencia_id=inc_id,
        origin="incidents_api",
        status="INFO",
        details={"incidencia_id": inc_id},
    )

    await ws_manager.broadcast({"type": "incident_deleted", "data": {"incidencia_id": inc_id}})
    return {"ok": True, "data": {"incidencia_id": inc_id}}


def _offset_latlon_m(lat: float, lon: float, dx_m: float, dy_m: float):
    # dx_m = este/oeste, dy_m = norte/sur
    lat_deg_per_m = 1.0 / 111320.0
    lon_deg_per_m = 1.0 / max(1e-6, 111320.0 * math.cos(math.radians(lat)))

    new_lat = float(lat) + dy_m * lat_deg_per_m
    new_lon = float(lon) + dx_m * lon_deg_per_m
    return new_lat, new_lon


def _incident_slots(lat: float, lon: float, n: int):
    # Reparte camiones en un pequeno anillo alrededor de la incidencia
    if n <= 1:
        return [(float(lat), float(lon))]

    radius_m = 18.0
    out = []

    for i in range(n):
        ang = (2.0 * math.pi * i) / float(n)
        dx = radius_m * math.cos(ang)
        dy = radius_m * math.sin(ang)
        p_lat, p_lon = _offset_latlon_m(lat, lon, dx, dy)
        out.append((p_lat, p_lon))

    return out
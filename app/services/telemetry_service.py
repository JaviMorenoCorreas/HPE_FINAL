from typing import Any, Dict
from math import radians, sin, cos, sqrt, atan2
from datetime import datetime

from app.db.queries import (
    _parse_ts,
    upsert_state,
    get_state,
    get_active_incident_for_truck,
)
from app.geo.snap import snap_to_allowed_road
from app.ws.manager import WSManager
from app.services.risk_service import compute_resource_risk
from app.services.audit_logger import log_audit_event
from app.services.security_monitor import create_security_event


INTERNAL_SOURCES = {
    "seed",
    "dispatch",
    "dispatch_work",
    "refill",
    "refill_done",
    "refuel",
    "refuel_done",
    "return_to_incident",
    "dispatch_support",
    "dispatch_support_return",
}


def _safe_float(value: Any) -> float | None:
    try:
        return float(value)
    except Exception:
        return None


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0

    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)

    a = (
        sin(dlat / 2) ** 2
        + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    )
    c = 2 * atan2(sqrt(a), sqrt(1 - a))
    return r * c


def _parse_iso_to_dt(value: Any):
    if value is None:
        return None

    try:
        text = str(value).replace("Z", "+00:00")
        return datetime.fromisoformat(text)
    except Exception:
        return None


def _extract_state_data(state_result: Any) -> Dict[str, Any] | None:
    if state_result is None:
        return None

    if isinstance(state_result, dict):
        if "data" in state_result and isinstance(state_result["data"], dict):
            return state_result["data"]
        return state_result

    return None


def _extract_incident_id(active_incident: Any) -> str | None:
    if active_incident is None:
        return None

    if isinstance(active_incident, dict):
        incident_id = active_incident.get("incidencia_id")
        if incident_id is not None:
            return str(incident_id)

    return None


def _detect_telemetry_anomalies(
    payload: Dict[str, Any],
    current_state: Dict[str, Any] | None,
    incidencia_id: str | None = None,
) -> list[dict]:
    events = []

    camion_id = str(payload.get("camion_id") or "").strip()
    new_lat = _safe_float(payload.get("lat"))
    new_lon = _safe_float(payload.get("lon"))
    new_ts = _parse_iso_to_dt(payload.get("timestamp"))

    if not camion_id:
        events.append(
            {
                "event_type": "invalid_truck_id",
                "severity": "MEDIUM",
                "source": "telemetry_api",
                "description": "Telemetria recibida con camion_id vacio o invalido",
                "camion_id": None,
                "incidencia_id": incidencia_id,
                "raw_payload": payload,
            }
        )
        return events

    if current_state is None:
        return events

    old_lat = _safe_float(current_state.get("lat"))
    old_lon = _safe_float(current_state.get("lon"))
    old_ts = _parse_iso_to_dt(current_state.get("ts") or current_state.get("timestamp"))

    if (
        new_lat is not None
        and new_lon is not None
        and old_lat is not None
        and old_lon is not None
        and new_ts is not None
        and old_ts is not None
    ):
        dt_seconds = (new_ts - old_ts).total_seconds()

        if dt_seconds > 0:
            distance_km = _haversine_km(old_lat, old_lon, new_lat, new_lon)
            speed_kmh = distance_km / (dt_seconds / 3600.0)

            if speed_kmh > 140:
                events.append(
                    {
                        "event_type": "telemetry_gps_anomaly",
                        "severity": "HIGH",
                        "source": "telemetry_api",
                        "description": f"Salto GPS imposible detectado para {camion_id}. Velocidad estimada: {speed_kmh:.2f} km/h",
                        "camion_id": camion_id,
                        "incidencia_id": incidencia_id,
                        "raw_payload": {
                            "previous": {
                                "lat": old_lat,
                                "lon": old_lon,
                                "ts": current_state.get("ts") or current_state.get("timestamp"),
                            },
                            "current": {
                                "lat": new_lat,
                                "lon": new_lon,
                                "ts": payload.get("timestamp"),
                            },
                            "estimated_speed_kmh": round(speed_kmh, 2),
                        },
                    }
                )

        elif dt_seconds < 0:
            events.append(
                {
                    "event_type": "timestamp_anomaly",
                    "severity": "MEDIUM",
                    "source": "telemetry_api",
                    "description": f"Timestamp fuera de orden detectado para {camion_id}",
                    "camion_id": camion_id,
                    "incidencia_id": incidencia_id,
                    "raw_payload": {
                        "previous_ts": current_state.get("ts") or current_state.get("timestamp"),
                        "current_ts": payload.get("timestamp"),
                    },
                }
            )

    prev_agua = current_state.get("agua_pct")
    new_agua = payload.get("agua_pct")
    prev_comb = current_state.get("combustible_pct")
    new_comb = payload.get("combustible_pct")

    try:
        if prev_agua is not None and new_agua is not None:
            if float(new_agua) - float(prev_agua) > 30:
                events.append(
                    {
                        "event_type": "resource_integrity_alert",
                        "severity": "MEDIUM",
                        "source": "telemetry_api",
                        "description": f"Aumento anomalo de agua detectado para {camion_id}",
                        "camion_id": camion_id,
                        "incidencia_id": incidencia_id,
                        "raw_payload": {
                            "previous_agua_pct": prev_agua,
                            "current_agua_pct": new_agua,
                        },
                    }
                )
    except Exception:
        pass

    try:
        if prev_comb is not None and new_comb is not None:
            if float(new_comb) - float(prev_comb) > 30:
                events.append(
                    {
                        "event_type": "resource_integrity_alert",
                        "severity": "MEDIUM",
                        "source": "telemetry_api",
                        "description": f"Aumento anomalo de combustible detectado para {camion_id}",
                        "camion_id": camion_id,
                        "incidencia_id": incidencia_id,
                        "raw_payload": {
                            "previous_combustible_pct": prev_comb,
                            "current_combustible_pct": new_comb,
                        },
                    }
                )
    except Exception:
        pass

    return events


async def ingest_telemetry(payload: Dict[str, Any], ws_manager: WSManager) -> Dict[str, Any]:
    required = ["camion_id", "lat", "lon"]
    for k in required:
        if k not in payload:
            log_audit_event(
                action="telemetry_rejected",
                entity_type="telemetry",
                entity_id=str(payload.get("camion_id")) if payload.get("camion_id") else None,
                camion_id=str(payload.get("camion_id")) if payload.get("camion_id") else None,
                origin="telemetry_api",
                status="ERROR",
                details={"reason": f"Missing field: {k}"},
                event_data=payload,
            )
            return {"ok": False, "error": f"Missing field: {k}"}

    camion_id = str(payload["camion_id"]).strip()

    payload["timestamp"] = _parse_ts(payload.get("timestamp") or payload.get("ts"))
    payload["estado_vehiculo"] = payload.get("estado_vehiculo") or "libre"
    payload["tipo_camion"] = payload.get("tipo_camion")
    payload["base_id"] = payload.get("base_id")

    source = str(payload.get("source") or "").lower().strip()

    log_audit_event(
        action="telemetry_received",
        entity_type="truck",
        entity_id=camion_id,
        camion_id=camion_id,
        origin="telemetry_api",
        status="INFO",
        details={
            "source": source,
            "lat": payload.get("lat"),
            "lon": payload.get("lon"),
            "timestamp": payload.get("timestamp"),
        },
        event_data=payload,
    )

    # Seed inicial: se acepta siempre
    if source == "seed":
        upsert_state(payload)

        log_audit_event(
            action="truck_state_updated",
            entity_type="truck",
            entity_id=camion_id,
            camion_id=camion_id,
            origin="seed",
            status="INFO",
            details="Estado inicial cargado desde seed",
            event_data=payload,
        )

        await ws_manager.broadcast({"type": "telemetry", "data": payload})
        return {"ok": True}

    # Estado actual del camion
    state_result = get_state(camion_id)
    current_state = _extract_state_data(state_result)

    # Si el camion ya esta asignado a una incidencia activa,
    # ignoramos telemetria externa para que no machaque la animacion.
    active_incident = get_active_incident_for_truck(camion_id)
    active_incident_id = _extract_incident_id(active_incident)

    busy_by_dispatch = False
    if current_state:
        current_estado = str(current_state.get("estado_vehiculo") or "").lower().strip()
        current_source = str(current_state.get("source") or "").lower().strip()

        if current_estado == "ocupado" and current_source in INTERNAL_SOURCES:
            busy_by_dispatch = True

    is_external_source = source not in INTERNAL_SOURCES

    if is_external_source and (active_incident is not None or busy_by_dispatch):
        log_audit_event(
            action="telemetry_ignored",
            entity_type="truck",
            entity_id=camion_id,
            incidencia_id=active_incident_id,
            camion_id=camion_id,
            origin="telemetry_api",
            status="WARNING",
            details={
                "reason": "truck_busy_with_incident",
                "source": source,
            },
            event_data=payload,
        )

        security_event_id = create_security_event(
            event_type="external_telemetry_blocked",
            severity="MEDIUM",
            source="telemetry_api",
            camion_id=camion_id,
            incidencia_id=active_incident_id,
            description="Telemetria externa ignorada porque el camion estaba ocupado en una incidencia",
            raw_payload=payload,
        )

        log_audit_event(
            action="security_alert_raised",
            entity_type="security_event",
            entity_id=str(security_event_id),
            incidencia_id=active_incident_id,
            camion_id=camion_id,
            security_event_id=security_event_id,
            origin="telemetry_api",
            status="MEDIUM",
            details={
                "event_type": "external_telemetry_blocked",
                "description": "Telemetria externa ignorada porque el camion estaba ocupado en una incidencia",
            },
            event_data=payload,
        )

        return {
            "ok": True,
            "ignored": True,
            "reason": "truck_busy_with_incident",
        }

    try:
        lat = float(payload["lat"])
        lon = float(payload["lon"])
    except Exception:
        log_audit_event(
            action="telemetry_rejected",
            entity_type="truck",
            entity_id=camion_id,
            camion_id=camion_id,
            origin="telemetry_api",
            status="ERROR",
            details="Latitud o longitud no validas",
            event_data=payload,
        )

        security_event_id = create_security_event(
            event_type="invalid_coordinates",
            severity="HIGH",
            source="telemetry_api",
            camion_id=camion_id,
            incidencia_id=active_incident_id,
            description="Telemetria rechazada por coordenadas invalidas",
            raw_payload=payload,
        )

        log_audit_event(
            action="security_alert_raised",
            entity_type="security_event",
            entity_id=str(security_event_id),
            incidencia_id=active_incident_id,
            camion_id=camion_id,
            security_event_id=security_event_id,
            origin="telemetry_api",
            status="HIGH",
            details={
                "event_type": "invalid_coordinates",
                "description": "Telemetria rechazada por coordenadas invalidas",
            },
            event_data=payload,
        )

        return {"ok": False, "error": "Latitud o longitud no validas"}

    snapped = snap_to_allowed_road(lat, lon, search_radius_m=140, max_snap_m=70)
    if snapped is None:
        log_audit_event(
            action="telemetry_rejected",
            entity_type="truck",
            entity_id=camion_id,
            camion_id=camion_id,
            origin="telemetry_api",
            status="ERROR",
            details="Punto fuera de vias accesibles o demasiado lejos",
            event_data=payload,
        )

        security_event_id = create_security_event(
            event_type="invalid_geospatial_point",
            severity="HIGH",
            source="telemetry_api",
            camion_id=camion_id,
            incidencia_id=active_incident_id,
            description="Telemetria rechazada por estar fuera de vias accesibles o exceder la distancia maxima de snap",
            raw_payload=payload,
        )

        log_audit_event(
            action="security_alert_raised",
            entity_type="security_event",
            entity_id=str(security_event_id),
            incidencia_id=active_incident_id,
            camion_id=camion_id,
            security_event_id=security_event_id,
            origin="telemetry_api",
            status="HIGH",
            details={
                "event_type": "invalid_geospatial_point",
                "description": "Telemetria rechazada por estar fuera de vias accesibles o exceder la distancia maxima de snap",
            },
            event_data=payload,
        )

        return {"ok": False, "error": "Punto fuera de vias accesibles o demasiado lejos"}

    payload["lat"] = snapped["lat"]
    payload["lon"] = snapped["lon"]
    payload["snap_dist_m"] = snapped["snap_dist_m"]

    anomaly_events = _detect_telemetry_anomalies(
        payload=payload,
        current_state=current_state,
        incidencia_id=active_incident_id,
    )

    for event in anomaly_events:
        security_event_id = create_security_event(
            event_type=event["event_type"],
            severity=event["severity"],
            source=event["source"],
            camion_id=event.get("camion_id"),
            incidencia_id=event.get("incidencia_id"),
            description=event["description"],
            raw_payload=event.get("raw_payload"),
        )

        log_audit_event(
            action="security_alert_raised",
            entity_type="security_event",
            entity_id=str(security_event_id),
            incidencia_id=event.get("incidencia_id"),
            camion_id=event.get("camion_id"),
            security_event_id=security_event_id,
            origin="telemetry_api",
            status=event["severity"],
            details={
                "event_type": event["event_type"],
                "description": event["description"],
            },
            event_data=event.get("raw_payload"),
        )

    upsert_state(payload)

    log_audit_event(
        action="truck_state_updated",
        entity_type="truck",
        entity_id=camion_id,
        incidencia_id=active_incident_id,
        camion_id=camion_id,
        origin="telemetry_api",
        status="INFO",
        details={
            "lat": payload.get("lat"),
            "lon": payload.get("lon"),
            "snap_dist_m": payload.get("snap_dist_m"),
            "estado_vehiculo": payload.get("estado_vehiculo"),
        },
        event_data=payload,
    )

    await ws_manager.broadcast({"type": "telemetry", "data": payload})

    try:
        alert = compute_resource_risk(payload)
        if alert:
            log_audit_event(
                action="resource_risk_alert_generated",
                entity_type="truck",
                entity_id=camion_id,
                incidencia_id=active_incident_id,
                camion_id=camion_id,
                origin="risk_service",
                status="WARNING",
                details=alert,
                event_data=payload,
            )
            await ws_manager.broadcast(alert)
    except Exception as e:
        log_audit_event(
            action="resource_risk_error",
            entity_type="truck",
            entity_id=camion_id,
            incidencia_id=active_incident_id,
            camion_id=camion_id,
            origin="risk_service",
            status="ERROR",
            details=str(e),
            event_data=payload,
        )

    return {"ok": True}
import asyncio
from datetime import datetime
from typing import Optional, List, Tuple, Dict, Any

from app.config import (
    LOW_FUEL_THRESHOLD,
    LOW_WATER_THRESHOLD,
    INCIDENT_BASE_FLOW_LPS,
    INCIDENT_FLOW_MULT_ALTA,
    INCIDENT_FLOW_MULT_BAJA,
    FIRE_EXTINGUISH_EFF,
    MIN_WATER_TO_WORK_L,
    ACCIDENT_BASE_FLOW_LPS,
    ACCIDENT_FLOW_MULT_ALTA,
    ACCIDENT_FLOW_MULT_BAJA,
    SIM_TIME_SCALE,
    SIM_DT_S,
)
from app.db.conn import db
from app.db.queries import (
    upsert_state,
    set_incident_status,
    clear_incident_assignment,
    get_incident_by_id,
    get_base_latlon,
    get_nearest_hydrant,
    get_nearest_gas_station,
    apply_incident_work,
    apply_generic_incident_work,
)
from app.geo.osrm import osrm_nearest_routable, _osrm_route_geojson
from app.geo.polyline import _sample_polyline_every_meters
from app.ws.manager import WSManager

from app.services.risk_service import (
    compute_resource_risk,
    _fuel_rate_pct_per_km,
)

# =========================
# Velocidades realistas
# =========================
INCIDENT_MOVE_SPEED_KMH = 35.0
INCIDENT_STEP_M = 25.0

SUPPORT_MOVE_SPEED_KMH = 30.0
SUPPORT_STEP_M = 25.0

REFILL_MOVE_SPEED_KMH = 18.0
REFILL_STEP_M = 12.0

REFUEL_MOVE_SPEED_KMH = 20.0
REFUEL_STEP_M = 12.0

ACTIVE_TRUCK_TASKS: Dict[str, asyncio.Task] = {}


def register_truck_task(camion_id: str) -> None:
    task = asyncio.current_task()
    if task is not None:
        ACTIVE_TRUCK_TASKS[camion_id] = task


def cancel_truck_task(camion_id: str) -> None:
    task = ACTIVE_TRUCK_TASKS.get(camion_id)
    current = asyncio.current_task()

    if task is not None and task is not current and not task.done():
        task.cancel()


def clear_truck_task(camion_id: str) -> None:
    task = ACTIVE_TRUCK_TASKS.get(camion_id)
    current = asyncio.current_task()

    if task is current:
        ACTIVE_TRUCK_TASKS.pop(camion_id, None)

def _tick_for_speed(step_m: float, speed_kmh: float) -> float:
    speed_mps = max(0.1, float(speed_kmh) * 1000.0 / 3600.0)
    return float(step_m) / speed_mps


def _water_flow_lps(incident_tipo: str, prioridad: str, tipo_camion: Optional[str]) -> float:
    """
    Caudal de agua (litros/segundo).
    """
    it = str(incident_tipo or "").lower().strip()
    pr = str(prioridad or "").lower().strip()
    _t = str(tipo_camion or "").lower().strip()

    if it == "incendio":
        mult = 1.0
        if pr == "alta":
            mult = float(INCIDENT_FLOW_MULT_ALTA)
        elif pr == "baja":
            mult = float(INCIDENT_FLOW_MULT_BAJA)
        return float(INCIDENT_BASE_FLOW_LPS) * mult

    elif it == "accidente":
        mult = 1.0
        if pr == "alta":
            mult = float(ACCIDENT_FLOW_MULT_ALTA)
        elif pr == "baja":
            mult = float(ACCIDENT_FLOW_MULT_BAJA)
        return float(ACCIDENT_BASE_FLOW_LPS) * mult

    return 0.0


def _fallback_straight_route(
    start_lat: float,
    start_lon: float,
    end_lat: float,
    end_lon: float,
    n_points: int = 140,
) -> List[Tuple[float, float]]:
    n = max(2, int(n_points))
    out: List[Tuple[float, float]] = []
    for i in range(n):
        t = i / (n - 1)
        lat = start_lat + (end_lat - start_lat) * t
        lon = start_lon + (end_lon - start_lon) * t
        out.append((lat, lon))
    return out


def _get_truck_max_resources(camion_id: str) -> Tuple[Optional[int], Optional[int]]:
    conn = db()
    cur = conn.cursor()
    r = cur.execute(
        "SELECT agua_pct_max, combustible_pct_max FROM trucks WHERE camion_id = ?",
        (camion_id,),
    ).fetchone()
    conn.close()

    if not r:
        return (None, None)

    return (
        int(r["agua_pct_max"]) if r["agua_pct_max"] is not None else None,
        int(r["combustible_pct_max"]) if r["combustible_pct_max"] is not None else None,
    )


async def animate_truck_to_incident(
    ws_manager: WSManager,
    camion_id: str,
    incident_id: str,
    dest_lat: float,
    dest_lon: float,
    step_m: float = INCIDENT_STEP_M,
    move_speed_kmh: float = INCIDENT_MOVE_SPEED_KMH,
) -> None:
    register_truck_task(camion_id)

    try:
        tick_s = _tick_for_speed(step_m, move_speed_kmh)

        conn = db()
        cur = conn.cursor()
        row = cur.execute(
            "SELECT * FROM truck_state WHERE camion_id = ?",
            (camion_id,),
        ).fetchone()
        row = dict(row) if row else None
        conn.close()

        if not row:
            return

        fuel_pct = 0.0 if row.get("combustible_pct") is None else float(row["combustible_pct"])
        water_l = 0.0 if row.get("agua_pct") is None else float(row["agua_pct"])

        start_lat = float(row["lat"])
        start_lon = float(row["lon"])

        start_near = osrm_nearest_routable(start_lat, start_lon)
        dest_near = osrm_nearest_routable(float(dest_lat), float(dest_lon))
        if start_near is not None:
            start_lat, start_lon, _ = start_near
        if dest_near is not None:
            dest_lat, dest_lon, _ = dest_near

        route_pts: Optional[list] = None
        try:
            route_pts = _osrm_route_geojson(
                float(start_lat),
                float(start_lon),
                float(dest_lat),
                float(dest_lon),
            )
        except Exception as e:
            print("OSRM route error:", e)
            route_pts = None

        if not route_pts or len(route_pts) < 2:
            route_pts = _fallback_straight_route(
                start_lat,
                start_lon,
                float(dest_lat),
                float(dest_lon),
                n_points=140,
            )

        sampled = _sample_polyline_every_meters(route_pts, step_m=step_m)
        if len(sampled) < 2:
            return

        for (lat, lon) in sampled[1:]:
            ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

            step_km = float(step_m) / 1000.0
            fuel_pct = max(
                0.0,
                fuel_pct - (step_km * _fuel_rate_pct_per_km(row.get("tipo_camion"))),
            )

            payload = {
                "camion_id": camion_id,
                "timestamp": ts,
                "lat": float(lat),
                "lon": float(lon),
                "agua_pct": int(round(water_l)),
                "velocidad_kmh": float(move_speed_kmh),
                "combustible_pct": int(round(fuel_pct)),
                "estado_vehiculo": "ocupado",
                "tipo_camion": row.get("tipo_camion"),
                "base_id": row.get("base_id"),
                "source": "dispatch",
                "snap_dist_m": None,
            }

            upsert_state(payload, insert_event=True)
            await ws_manager.broadcast({"type": "telemetry", "data": payload})

            try:
                alert = compute_resource_risk(payload)
                if alert:
                    await ws_manager.broadcast(alert)
            except Exception:
                pass

            await asyncio.sleep(sleep_real(float(tick_s)))

        ts_arr = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
        arrived_payload = {
            "camion_id": camion_id,
            "timestamp": ts_arr,
            "lat": float(dest_lat),
            "lon": float(dest_lon),
            "agua_pct": int(round(water_l)),
            "velocidad_kmh": 0.0,
            "combustible_pct": int(round(fuel_pct)),
            "estado_vehiculo": "ocupado",
            "tipo_camion": row.get("tipo_camion"),
            "base_id": row.get("base_id"),
            "source": "dispatch",
            "snap_dist_m": None,
        }
        upsert_state(arrived_payload, insert_event=True)
        await ws_manager.broadcast({"type": "telemetry", "data": arrived_payload})

        inc = get_incident_by_id(incident_id)
        if inc and str(inc.get("estado") or "").lower().strip() in {"abierta", "pendiente"}:
            set_incident_status(incident_id, "en_proceso")
            inc = get_incident_by_id(incident_id)
            if inc:
                await ws_manager.broadcast({"type": "incident", "data": inc})

        # Importante: calcular el caudal real antes de empezar a trabajar
        inc = get_incident_by_id(incident_id)
        if not inc:
            return

        flow_lps = _water_flow_lps(
            incident_tipo=str(inc.get("tipo") or ""),
            prioridad=str(inc.get("prioridad") or ""),
            tipo_camion=row.get("tipo_camion"),
        )

        # El primer camion que llegue empieza a trabajar inmediatamente
        water_l, fuel_pct, incident_closed = await _work_at_incident(
            ws_manager=ws_manager,
            camion_id=camion_id,
            incident_id=incident_id,
            water_l=water_l,
            fuel_pct=fuel_pct,
            flow_lps=flow_lps,
        )

        while True:
            water_l, fuel_pct, incident_closed = await _work_at_incident(
                ws_manager=ws_manager,
                camion_id=camion_id,
                incident_id=incident_id,
                water_l=water_l,
                fuel_pct=fuel_pct,
                flow_lps=flow_lps,
            )

            # Si la incidencia ya termino, salir del bucle
            if incident_closed:
                break

            # Si no termino, asumimos que se quedo sin agua y debe ir a rellenar
            hy = get_nearest_hydrant(float(dest_lat), float(dest_lon))
            if not hy:
                print(f"[REFILL] {camion_id} no encontro hidrante cercano")
                return

            agua_max_l, _ = _get_truck_max_resources(camion_id)
            agua_max_l = float(agua_max_l or 0.0)

            refill_tick_s = _tick_for_speed(REFILL_STEP_M, REFILL_MOVE_SPEED_KMH)

            # Ir al hidrante
            await _animate_truck_simple_leg(
                ws_manager=ws_manager,
                camion_id=camion_id,
                row=row,
                start_lat=float(dest_lat),
                start_lon=float(dest_lon),
                end_lat=float(hy["lat"]),
                end_lon=float(hy["lon"]),
                fuel_pct_ref=fuel_pct,
                water_l_ref=water_l,
                estado_vehiculo="ocupado",
                source="refill_during_incident",
                step_m=REFILL_STEP_M,
                tick_s=refill_tick_s,
                move_speed_kmh=REFILL_MOVE_SPEED_KMH,
            )

            # Rellenar agua
            water_l = float(agua_max_l)

            ts_refill = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
            refill_payload = {
                "camion_id": camion_id,
                "timestamp": ts_refill,
                "lat": float(hy["lat"]),
                "lon": float(hy["lon"]),
                "agua_pct": int(round(water_l)),
                "velocidad_kmh": 0.0,
                "combustible_pct": int(round(fuel_pct)),
                "estado_vehiculo": "ocupado",
                "tipo_camion": row.get("tipo_camion"),
                "base_id": row.get("base_id"),
                "source": "refill_done_during_incident",
                "snap_dist_m": None,
            }
            upsert_state(refill_payload, insert_event=True)
            await ws_manager.broadcast({"type": "telemetry", "data": refill_payload})

            # Volver a la incidencia
            await _animate_truck_simple_leg(
                ws_manager=ws_manager,
                camion_id=camion_id,
                row=row,
                start_lat=float(hy["lat"]),
                start_lon=float(hy["lon"]),
                end_lat=float(dest_lat),
                end_lon=float(dest_lon),
                fuel_pct_ref=fuel_pct,
                water_l_ref=water_l,
                estado_vehiculo="ocupado",
                source="return_to_incident",
                step_m=step_m,
                tick_s=tick_s,
                move_speed_kmh=move_speed_kmh,
            )

            ts_back = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
            back_payload = {
                "camion_id": camion_id,
                "timestamp": ts_back,
                "lat": float(dest_lat),
                "lon": float(dest_lon),
                "agua_pct": int(round(water_l)),
                "velocidad_kmh": 0.0,
                "combustible_pct": int(round(fuel_pct)),
                "estado_vehiculo": "ocupado",
                "tipo_camion": row.get("tipo_camion"),
                "base_id": row.get("base_id"),
                "source": "back_to_incident",
                "snap_dist_m": None,
            }
            upsert_state(back_payload, insert_event=True)
            await ws_manager.broadcast({"type": "telemetry", "data": back_payload})

            # Recalcular por si la incidencia cambio mientras iba y volvia
            inc = get_incident_by_id(incident_id)
            if not inc:
                return

            flow_lps = _water_flow_lps(
                incident_tipo=str(inc.get("tipo") or ""),
                prioridad=str(inc.get("prioridad") or ""),
                tipo_camion=row.get("tipo_camion"),
            )

        inc2 = get_incident_by_id(incident_id)
        if inc2 and _is_incident_closed(inc2):
            clear_incident_assignment(incident_id)
            await ws_manager.broadcast({"type": "incident", "data": inc2})

        agua_max_l, comb_max = _get_truck_max_resources(camion_id)
        agua_max_l = float(agua_max_l or 0.0)
        comb_max = float(comb_max or 100.0)

        current_lat = float(dest_lat)
        current_lon = float(dest_lon)

        needs_refill = agua_max_l > 0 and float(water_l) < float(agua_max_l)

        if needs_refill:
            hy = get_nearest_hydrant(current_lat, current_lon)
            if hy:
                refill_tick_s = _tick_for_speed(REFILL_STEP_M, REFILL_MOVE_SPEED_KMH)

                await _animate_truck_simple_leg(
                    ws_manager=ws_manager,
                    camion_id=camion_id,
                    row=row,
                    start_lat=current_lat,
                    start_lon=current_lon,
                    end_lat=float(hy["lat"]),
                    end_lon=float(hy["lon"]),
                    fuel_pct_ref=fuel_pct,
                    water_l_ref=water_l,
                    estado_vehiculo="libre",
                    source="refill",
                    step_m=REFILL_STEP_M,
                    tick_s=refill_tick_s,
                    move_speed_kmh=REFILL_MOVE_SPEED_KMH,
                )

                current_lat = float(hy["lat"])
                current_lon = float(hy["lon"])
                water_l = float(agua_max_l)

                ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
                payload = {
                    "camion_id": camion_id,
                    "timestamp": ts,
                    "lat": current_lat,
                    "lon": current_lon,
                    "agua_pct": int(round(water_l)),
                    "velocidad_kmh": 0.0,
                    "combustible_pct": int(round(fuel_pct)),
                    "estado_vehiculo": "libre",
                    "tipo_camion": row.get("tipo_camion"),
                    "base_id": row.get("base_id"),
                    "source": "refill_done",
                    "snap_dist_m": None,
                }
                upsert_state(payload, insert_event=True)
                await ws_manager.broadcast({"type": "telemetry", "data": payload})

        if fuel_pct <= LOW_FUEL_THRESHOLD:
            st = get_nearest_gas_station(current_lat, current_lon)
            if st:
                refuel_tick_s = _tick_for_speed(REFUEL_STEP_M, REFUEL_MOVE_SPEED_KMH)

                await _animate_truck_simple_leg(
                    ws_manager=ws_manager,
                    camion_id=camion_id,
                    row=row,
                    start_lat=current_lat,
                    start_lon=current_lon,
                    end_lat=float(st["lat"]),
                    end_lon=float(st["lon"]),
                    fuel_pct_ref=fuel_pct,
                    water_l_ref=water_l,
                    estado_vehiculo="libre",
                    source="refuel",
                    step_m=REFUEL_STEP_M,
                    tick_s=refuel_tick_s,
                    move_speed_kmh=REFUEL_MOVE_SPEED_KMH,
                )

                current_lat = float(st["lat"])
                current_lon = float(st["lon"])
                fuel_pct = float(comb_max)

                ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
                payload = {
                    "camion_id": camion_id,
                    "timestamp": ts,
                    "lat": current_lat,
                    "lon": current_lon,
                    "agua_pct": int(round(water_l)),
                    "velocidad_kmh": 0.0,
                    "combustible_pct": int(round(fuel_pct)),
                    "estado_vehiculo": "libre",
                    "tipo_camion": row.get("tipo_camion"),
                    "base_id": row.get("base_id"),
                    "source": "refuel_done",
                    "snap_dist_m": None,
                }
                upsert_state(payload, insert_event=True)
                await ws_manager.broadcast({"type": "telemetry", "data": payload})

        base_id = row.get("base_id")
        base_ll = get_base_latlon(str(base_id)) if base_id else None

        if not base_ll:
            ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
            payload = {
                "camion_id": camion_id,
                "timestamp": ts,
                "lat": current_lat,
                "lon": current_lon,
                "agua_pct": int(round(water_l)),
                "velocidad_kmh": 0.0,
                "combustible_pct": int(round(fuel_pct)),
                "estado_vehiculo": "libre",
                "tipo_camion": row.get("tipo_camion"),
                "base_id": row.get("base_id"),
                "source": "dispatch",
                "snap_dist_m": None,
            }
            upsert_state(payload, insert_event=True)
            await ws_manager.broadcast({"type": "telemetry", "data": payload})
            return

        base_lat, base_lon = base_ll

        back_route_pts: Optional[list] = None
        try:
            back_route_pts = _osrm_route_geojson(
                float(current_lat),
                float(current_lon),
                float(base_lat),
                float(base_lon),
            )
        except Exception:
            back_route_pts = None

        if not back_route_pts or len(back_route_pts) < 2:
            back_route_pts = _fallback_straight_route(
                float(current_lat),
                float(current_lon),
                float(base_lat),
                float(base_lon),
                n_points=140,
            )

        back_sampled = _sample_polyline_every_meters(back_route_pts, step_m=step_m)
        if len(back_sampled) < 2:
            return

        for (lat, lon) in back_sampled[1:]:
            ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

            step_km = float(step_m) / 1000.0
            fuel_pct = max(
                0.0,
                fuel_pct - (step_km * _fuel_rate_pct_per_km(row.get("tipo_camion"))),
            )

            payload = {
                "camion_id": camion_id,
                "timestamp": ts,
                "lat": float(lat),
                "lon": float(lon),
                "agua_pct": int(round(water_l)),
                "velocidad_kmh": float(move_speed_kmh),
                "combustible_pct": int(round(fuel_pct)),
                "estado_vehiculo": "ocupado",
                "tipo_camion": row.get("tipo_camion"),
                "base_id": row.get("base_id"),
                "source": "dispatch",
                "snap_dist_m": None,
            }

            upsert_state(payload, insert_event=True)
            await ws_manager.broadcast({"type": "telemetry", "data": payload})
            await asyncio.sleep(sleep_real(float(tick_s)))

        if agua_max_l is not None:
            water_l = float(agua_max_l)
        if comb_max is not None:
            fuel_pct = float(comb_max)

        ts_end = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
        final_back_payload = {
            "camion_id": camion_id,
            "timestamp": ts_end,
            "lat": float(base_lat),
            "lon": float(base_lon),
            "agua_pct": int(round(water_l)),
            "velocidad_kmh": 0.0,
            "combustible_pct": int(round(fuel_pct)),
            "estado_vehiculo": "libre",
            "tipo_camion": row.get("tipo_camion"),
            "base_id": row.get("base_id"),
            "source": "dispatch",
            "snap_dist_m": None,
        }

        upsert_state(final_back_payload, insert_event=True)
        await ws_manager.broadcast({"type": "telemetry", "data": final_back_payload})

    except asyncio.CancelledError:
        raise
    finally:
        clear_truck_task(camion_id)

async def animate_support_truck_to_incident(
    ws_manager: WSManager,
    camion_id: str,
    incident_id: str,
    dest_lat: float,
    dest_lon: float,
    step_m: float = SUPPORT_STEP_M,
    move_speed_kmh: float = SUPPORT_MOVE_SPEED_KMH,
) -> None:
    register_truck_task(camion_id)

    try:
        tick_s = _tick_for_speed(step_m, move_speed_kmh)

        conn = db()
        cur = conn.cursor()
        row = cur.execute(
            "SELECT * FROM truck_state WHERE camion_id = ?",
            (camion_id,),
        ).fetchone()
        row = dict(row) if row else None
        conn.close()

        if not row:
            return

        fuel_pct = 0.0 if row.get("combustible_pct") is None else float(row["combustible_pct"])
        water_l = 0.0 if row.get("agua_pct") is None else float(row["agua_pct"])

        start_lat = float(row["lat"])
        start_lon = float(row["lon"])

        await _animate_truck_simple_leg(
            ws_manager=ws_manager,
            camion_id=camion_id,
            row=row,
            start_lat=start_lat,
            start_lon=start_lon,
            end_lat=float(dest_lat),
            end_lon=float(dest_lon),
            fuel_pct_ref=fuel_pct,
            water_l_ref=water_l,
            estado_vehiculo="ocupado",
            source="dispatch_support",
            step_m=step_m,
            tick_s=tick_s,
            move_speed_kmh=move_speed_kmh,
        )

        ts_arr = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
        arrived_payload = {
            "camion_id": camion_id,
            "timestamp": ts_arr,
            "lat": float(dest_lat),
            "lon": float(dest_lon),
            "agua_pct": int(round(water_l)),
            "velocidad_kmh": 0.0,
            "combustible_pct": int(round(fuel_pct)),
            "estado_vehiculo": "ocupado",
            "tipo_camion": row.get("tipo_camion"),
            "base_id": row.get("base_id"),
            "source": "dispatch_support",
            "snap_dist_m": None,
        }
        upsert_state(arrived_payload, insert_event=True)
        await ws_manager.broadcast({"type": "telemetry", "data": arrived_payload})

        inc = get_incident_by_id(incident_id)
        if not inc:
            return

        flow_lps = _water_flow_lps(
            incident_tipo=str(inc.get("tipo") or ""),
            prioridad=str(inc.get("prioridad") or ""),
            tipo_camion=row.get("tipo_camion"),
        )

        water_l, fuel_pct, incident_closed = await _work_at_incident(
            ws_manager=ws_manager,
            camion_id=camion_id,
            incident_id=incident_id,
            water_l=water_l,
            fuel_pct=fuel_pct,
            flow_lps=flow_lps,
        )

        if not incident_closed:
            return

        inc2 = get_incident_by_id(incident_id)
        if inc2 and _is_incident_closed(inc2):
            clear_incident_assignment(incident_id)
            await ws_manager.broadcast({"type": "incident", "data": inc2})

        agua_max_l, comb_max = _get_truck_max_resources(camion_id)
        agua_max_l = float(agua_max_l or 0.0)
        comb_max = float(comb_max or 100.0)

        water_pct = 100.0
        if agua_max_l > 0:
            water_pct = (water_l / agua_max_l) * 100.0

        if fuel_pct <= LOW_FUEL_THRESHOLD:
            st = get_nearest_gas_station(float(dest_lat), float(dest_lon))
            if st:
                refuel_tick_s = _tick_for_speed(REFUEL_STEP_M, REFUEL_MOVE_SPEED_KMH)

                await _animate_truck_simple_leg(
                    ws_manager=ws_manager,
                    camion_id=camion_id,
                    row=row,
                    start_lat=float(dest_lat),
                    start_lon=float(dest_lon),
                    end_lat=float(st["lat"]),
                    end_lon=float(st["lon"]),
                    fuel_pct_ref=fuel_pct,
                    water_l_ref=water_l,
                    estado_vehiculo="ocupado",
                    source="refuel",
                    step_m=REFUEL_STEP_M,
                    tick_s=refuel_tick_s,
                    move_speed_kmh=REFUEL_MOVE_SPEED_KMH,
                )

                fuel_pct = float(comb_max)

                ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
                payload = {
                    "camion_id": camion_id,
                    "timestamp": ts,
                    "lat": float(st["lat"]),
                    "lon": float(st["lon"]),
                    "agua_pct": int(round(water_l)),
                    "velocidad_kmh": 0.0,
                    "combustible_pct": int(round(fuel_pct)),
                    "estado_vehiculo": "ocupado",
                    "tipo_camion": row.get("tipo_camion"),
                    "base_id": row.get("base_id"),
                    "source": "refuel_done",
                    "snap_dist_m": None,
                }
                upsert_state(payload, insert_event=True)
                await ws_manager.broadcast({"type": "telemetry", "data": payload})

                water_pct = 100.0 if agua_max_l <= 0 else (water_l / agua_max_l) * 100.0

        if water_pct <= LOW_WATER_THRESHOLD:
            hy = get_nearest_hydrant(float(dest_lat), float(dest_lon))
            if hy:
                refill_tick_s = _tick_for_speed(REFILL_STEP_M, REFILL_MOVE_SPEED_KMH)

                await _animate_truck_simple_leg(
                    ws_manager=ws_manager,
                    camion_id=camion_id,
                    row=row,
                    start_lat=float(dest_lat),
                    start_lon=float(dest_lon),
                    end_lat=float(hy["lat"]),
                    end_lon=float(hy["lon"]),
                    fuel_pct_ref=fuel_pct,
                    water_l_ref=water_l,
                    estado_vehiculo="ocupado",
                    source="refill",
                    step_m=REFILL_STEP_M,
                    tick_s=refill_tick_s,
                    move_speed_kmh=REFILL_MOVE_SPEED_KMH,
                )

                if agua_max_l > 0:
                    water_l = float(agua_max_l)

                ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
                payload = {
                    "camion_id": camion_id,
                    "timestamp": ts,
                    "lat": float(hy["lat"]),
                    "lon": float(hy["lon"]),
                    "agua_pct": int(round(water_l)),
                    "velocidad_kmh": 0.0,
                    "combustible_pct": int(round(fuel_pct)),
                    "estado_vehiculo": "ocupado",
                    "tipo_camion": row.get("tipo_camion"),
                    "base_id": row.get("base_id"),
                    "source": "refill_done",
                    "snap_dist_m": None,
                }
                upsert_state(payload, insert_event=True)
                await ws_manager.broadcast({"type": "telemetry", "data": payload})

        base_id = row.get("base_id")
        base_ll = get_base_latlon(str(base_id)) if base_id else None

        if not base_ll:
            ts_end = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
            final_payload = {
                "camion_id": camion_id,
                "timestamp": ts_end,
                "lat": float(dest_lat),
                "lon": float(dest_lon),
                "agua_pct": int(round(water_l)),
                "velocidad_kmh": 0.0,
                "combustible_pct": int(round(fuel_pct)),
                "estado_vehiculo": "libre",
                "tipo_camion": row.get("tipo_camion"),
                "base_id": row.get("base_id"),
                "source": "dispatch_support",
                "snap_dist_m": None,
            }
            upsert_state(final_payload, insert_event=True)
            await ws_manager.broadcast({"type": "telemetry", "data": final_payload})
            return

        base_lat, base_lon = base_ll

        await _animate_truck_simple_leg(
            ws_manager=ws_manager,
            camion_id=camion_id,
            row=row,
            start_lat=float(dest_lat),
            start_lon=float(dest_lon),
            end_lat=float(base_lat),
            end_lon=float(base_lon),
            fuel_pct_ref=fuel_pct,
            water_l_ref=water_l,
            estado_vehiculo="ocupado",
            source="dispatch_support_return",
            step_m=step_m,
            tick_s=tick_s,
            move_speed_kmh=move_speed_kmh,
        )

        if agua_max_l is not None:
            water_l = float(agua_max_l)
        if comb_max is not None:
            fuel_pct = float(comb_max)

        ts_end = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
        final_payload = {
            "camion_id": camion_id,
            "timestamp": ts_end,
            "lat": float(base_lat),
            "lon": float(base_lon),
            "agua_pct": int(round(water_l)),
            "velocidad_kmh": 0.0,
            "combustible_pct": int(round(fuel_pct)),
            "estado_vehiculo": "libre",
            "tipo_camion": row.get("tipo_camion"),
            "base_id": row.get("base_id"),
            "source": "dispatch_support",
            "snap_dist_m": None,
        }
        upsert_state(final_payload, insert_event=True)
        await ws_manager.broadcast({"type": "telemetry", "data": final_payload})
        
    except asyncio.CancelledError:
        raise
    finally:
        clear_truck_task(camion_id)

async def _animate_truck_simple_leg(
    ws_manager: WSManager,
    camion_id: str,
    row: Dict[str, Any],
    start_lat: float,
    start_lon: float,
    end_lat: float,
    end_lon: float,
    fuel_pct_ref: float,
    water_l_ref: float,
    estado_vehiculo: str,
    source: str,
    step_m: float,
    tick_s: float,
    move_speed_kmh: float,
) -> None:
    start_near = osrm_nearest_routable(float(start_lat), float(start_lon))
    dest_near = osrm_nearest_routable(float(end_lat), float(end_lon))
    if start_near is not None:
        start_lat, start_lon, _ = start_near
    if dest_near is not None:
        end_lat, end_lon, _ = dest_near

    route_pts: Optional[list] = None
    try:
        route_pts = _osrm_route_geojson(
            float(start_lat),
            float(start_lon),
            float(end_lat),
            float(end_lon),
        )
    except Exception:
        route_pts = None

    if not route_pts or len(route_pts) < 2:
        route_pts = _fallback_straight_route(
            float(start_lat),
            float(start_lon),
            float(end_lat),
            float(end_lon),
            n_points=140,
        )

    sampled = _sample_polyline_every_meters(route_pts, step_m=float(step_m))
    if len(sampled) < 2:
        return

    fuel_pct = float(fuel_pct_ref)
    water_l = float(water_l_ref)

    for (lat, lon) in sampled[1:]:
        ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

        step_km = float(step_m) / 1000.0
        fuel_pct = max(
            0.0,
            fuel_pct - (step_km * _fuel_rate_pct_per_km(row.get("tipo_camion"))),
        )

        payload = {
            "camion_id": camion_id,
            "timestamp": ts,
            "lat": float(lat),
            "lon": float(lon),
            "agua_pct": int(round(water_l)),
            "velocidad_kmh": float(move_speed_kmh),
            "combustible_pct": int(round(fuel_pct)),
            "estado_vehiculo": estado_vehiculo,
            "tipo_camion": row.get("tipo_camion"),
            "base_id": row.get("base_id"),
            "source": source,
            "snap_dist_m": None,
        }
        upsert_state(payload, insert_event=True)
        await ws_manager.broadcast({"type": "telemetry", "data": payload})
        await asyncio.sleep(sleep_real(float(tick_s)))


def sim_dt() -> float:
    return float(SIM_DT_S)


def sleep_real(sim_seconds: float) -> float:
    scale = float(SIM_TIME_SCALE) if float(SIM_TIME_SCALE) > 0 else 1.0
    return max(0.0, float(sim_seconds) / scale)


def _is_incident_closed(inc: Optional[Dict[str, Any]]) -> bool:
    if not inc:
        return True

    fire_remaining = float((inc or {}).get("fire_remaining") or 0.0)
    work_remaining = float((inc or {}).get("work_remaining") or 0.0)
    estado = str((inc or {}).get("estado") or "").strip().lower()

    if fire_remaining > 0.0:
        return False

    if work_remaining > 0.0:
        return False

    return estado in {"resuelta", "solucionada", "cerrada", "cerrado"}


def _incident_work_seconds(tipo: str, prioridad: str) -> float:
    t = str(tipo or "").lower().strip()
    p = str(prioridad or "").lower().strip()

    if t == "incendio":
        return 0.0

    elif t == "accidente":
        base = 180.0
    elif t == "rescate":
        base = 300.0
    elif t == "inundacion":
        base = 420.0
    else:
        base = 120.0

    if p == "alta":
        base *= 1.4
    elif p == "baja":
        base *= 0.8

    return float(base)


async def _work_at_incident(
    ws_manager,
    camion_id: str,
    incident_id: str,
    water_l: float,
    fuel_pct: float,
    flow_lps: float,
):
    while True:
        inc_now = get_incident_by_id(incident_id)
        if not inc_now:
            print(f"[WORK] {camion_id} incidencia no encontrada")
            return water_l, fuel_pct, True

        fire_remaining = float(inc_now.get("fire_remaining") or 0.0)
        work_remaining = float(inc_now.get("work_remaining") or 0.0)

        dt = float(sim_dt())

        print(
            f"[WORK] camion={camion_id} inc={incident_id} "
            f"fire={fire_remaining:.2f} work={work_remaining:.2f} "
            f"agua={water_l:.2f} flow={flow_lps:.2f}"
        )

        # 1) Primero apagar fuego
        if fire_remaining > 0.0:
            used_l = min(float(water_l), float(flow_lps) * dt)

            if used_l <= 0.0:
                print(f"[WORK] {camion_id} sin agua para seguir trabajando")
                return water_l, fuel_pct, False

            water_l = max(0.0, float(water_l) - used_l)
            extinguish_amount = used_l * float(FIRE_EXTINGUISH_EFF)

            inc_now = apply_incident_work(incident_id, extinguish_amount)

            ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
            payload = {
                "camion_id": camion_id,
                "timestamp": ts,
                "lat": None,
                "lon": None,
                "agua_pct": int(round(water_l)),
                "velocidad_kmh": 0.0,
                "combustible_pct": int(round(fuel_pct)),
                "estado_vehiculo": "ocupado",
                "source": "working_incident",
                "snap_dist_m": None,
            }

            conn = db()
            cur = conn.cursor()
            row = cur.execute(
                "SELECT * FROM truck_state WHERE camion_id = ?",
                (camion_id,),
            ).fetchone()
            conn.close()

            if row:
                payload["lat"] = float(row["lat"])
                payload["lon"] = float(row["lon"])
                payload["tipo_camion"] = row["tipo_camion"]
                payload["base_id"] = row["base_id"]
                upsert_state(payload, insert_event=True)
                await ws_manager.broadcast({"type": "telemetry", "data": payload})

            inc_now = get_incident_by_id(incident_id)
            if inc_now:
                await ws_manager.broadcast({"type": "incident", "data": inc_now})

        # 2) Cuando ya no quede fuego, hacer trabajo
        elif work_remaining > 0.0:
            inc_now = apply_generic_incident_work(incident_id, dt)

            inc_now = get_incident_by_id(incident_id)
            if inc_now:
                await ws_manager.broadcast({"type": "incident", "data": inc_now})

        # 3) Solo terminar cuando no quede ni fuego ni trabajo
        else:
            set_incident_status(incident_id, "resuelta")
            inc_now = get_incident_by_id(incident_id)

            if inc_now:
                await ws_manager.broadcast({"type": "incident", "data": inc_now})

            print(f"[WORK] {camion_id} incidencia {incident_id} resuelta")
            return water_l, fuel_pct, True

        await asyncio.sleep(sleep_real(dt))
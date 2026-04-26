from typing import Any, Dict, Optional, Tuple

from app.db.queries import (
    get_active_incident_for_truck,
    get_base_latlon,
    get_nearest_hydrant,
)
from app.geo.haversine import haversine_m
from app.geo.osrm import osrm_route_metrics
from app.config import FIRE_EXTINGUISH_EFF


FUEL_PCT_PER_KM_DEFAULT = 0.12
FUEL_SAFETY_MARGIN = 1.15
WATER_CAP_L_DEFAULT = 3000

def fire_to_water_l(fire_amount: float) -> float:
    eff = float(max(1e-6, FIRE_EXTINGUISH_EFF))
    return max(0.0, float(fire_amount) / eff)

def _fuel_rate_pct_per_km(tipo_camion: Optional[str]) -> float:
    t = str(tipo_camion or "").lower().strip()
    if "forest" in t or "rural" in t:
        return 0.16
    if "ligero" in t or "light" in t:
        return 0.10
    return FUEL_PCT_PER_KM_DEFAULT


def _water_capacity_l(tipo_camion: Optional[str]) -> int:
    t = str(tipo_camion or "").lower().strip()
    if "nodriza" in t or "cisterna" in t:
        return 8000
    if "urbano" in t:
        return 3500
    return WATER_CAP_L_DEFAULT


def _water_need_l(incident_tipo: str, prioridad: str) -> int:
    it = str(incident_tipo or "").lower().strip()
    pr = str(prioridad or "").lower().strip()

    base = 0
    if it == "incendio":
        base = 1800
    elif it == "inundacion":
        base = 0
    elif it == "accidente":
        base = 200
    elif it == "rescate":
        base = 0
    else:
        base = 400

    mult = 1.0
    if pr == "alta":
        mult = 2.0
    elif pr == "baja":
        mult = 0.75
    return int(round(base * mult))


def _route_distance_m(a: Tuple[float, float], b: Tuple[float, float]) -> float:
    m = osrm_route_metrics(a[0], a[1], b[0], b[1])
    if m and m.get("distance_m"):
        return float(m["distance_m"])
    return float(haversine_m(a[0], a[1], b[0], b[1]))


def compute_resource_risk(
    truck_state: Dict[str, Any],
    incident: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    if incident is None:
        incident = get_active_incident_for_truck(str(truck_state.get("camion_id") or ""))
    if not incident:
        return None

    inc_lat = float(incident.get("dest_lat") or incident.get("lat"))
    inc_lon = float(incident.get("dest_lon") or incident.get("lon"))

    cur_lat = float(truck_state.get("lat"))
    cur_lon = float(truck_state.get("lon"))

    dist_m = _route_distance_m((cur_lat, cur_lon), (inc_lat, inc_lon))
    dist_km = dist_m / 1000.0

    # Fuel check
    fuel_pct = truck_state.get("combustible_pct")
    fuel_pct = 0 if fuel_pct is None else int(fuel_pct)
    rate = _fuel_rate_pct_per_km(truck_state.get("tipo_camion"))
    need_pct = dist_km * rate * FUEL_SAFETY_MARGIN
    fuel_ok = float(fuel_pct) >= float(need_pct)

    # Water check
    agua_pct = truck_state.get("agua_pct")
    agua_pct = 0 if agua_pct is None else int(agua_pct)
    cap_l = _water_capacity_l(truck_state.get("tipo_camion"))
    water_now_l = (agua_pct / 100.0) * float(cap_l)
    water_need_l = float(_water_need_l(str(incident.get("tipo") or ""), str(incident.get("prioridad") or "")))
    water_ok = water_now_l >= water_need_l

    if fuel_ok and water_ok:
        return None

    base_latlon = None
    if truck_state.get("base_id"):
        base_latlon = get_base_latlon(str(truck_state.get("base_id")))

    # Important: nearest hydrant computed from incident location
    nearest_h = get_nearest_hydrant(inc_lat, inc_lon)

    return {
        "type": "resource_alert",
        "camion_id": str(truck_state.get("camion_id")),
        "incidencia_id": str(incident.get("incidencia_id")),
        "issues": {
            "fuel": {
                "ok": fuel_ok,
                "fuel_pct": float(fuel_pct),
                "need_pct": float(round(need_pct, 2)),
                "distance_km": float(round(dist_km, 2)),
            },
            "water": {
                "ok": water_ok,
                "water_now_l": float(round(water_now_l, 0)),
                "water_need_l": float(round(water_need_l, 0)),
                "water_cap_l": float(cap_l),
            },
        },
        "suggestions": {
            "nearest_hydrant": nearest_h,
            "return_base": {
                "base_id": truck_state.get("base_id"),
                "lat": base_latlon[0] if base_latlon else None,
                "lon": base_latlon[1] if base_latlon else None,
            },
            "change_unit": {"hint": "Reasignar otra unidad libre"},
        },
    }
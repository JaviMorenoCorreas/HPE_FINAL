from datetime import datetime
from typing import Any, Dict, List

from app.db.conn import db
from app.db.queries import (
    _get_candidate_trucks,
    mark_truck_occupied_and_set_incident_assignment,
    mark_truck_occupied,
    add_incident_assignment,
)
from app.geo.haversine import haversine_m
from app.geo.osrm import _osrm_table_eta_seconds
from app.services.risk_service import _water_need_l, fire_to_water_l


def _truck_water_l(truck: Dict[str, Any]) -> float:
    try:
        # En tu proyecto agua_pct se esta usando como litros actuales
        return max(0.0, float(truck.get("agua_pct") or 0.0))
    except Exception:
        return 0.0


def _rank_candidates_by_eta(
    candidates: List[Dict[str, Any]],
    dest_lat: float,
    dest_lon: float,
) -> List[Dict[str, Any]]:
    if not candidates:
        return []

    origins = [(float(t["lat"]), float(t["lon"])) for t in candidates]

    try:
        etas = _osrm_table_eta_seconds(origins, (float(dest_lat), float(dest_lon)))
    except Exception:
        etas = []
        for (olat, olon) in origins:
            d_m = haversine_m(float(olat), float(olon), float(dest_lat), float(dest_lon))
            eta = d_m / 8.33
            etas.append(float(eta))

    ranked = []
    for i, eta in enumerate(etas):
        if eta is None:
            continue

        truck = dict(candidates[i])
        truck["_eta"] = float(eta)
        truck["_water_l"] = _truck_water_l(truck)
        ranked.append(truck)

    ranked.sort(key=lambda t: float(t["_eta"]))
    return ranked


def _rank_candidates_by_mixed_score(
    trucks: List[Dict[str, Any]],
    water_need_l: float,
) -> List[Dict[str, Any]]:
    """
    Menor score = mejor
    Mezcla:
    - cercania
    - agua disponible
    """
    if not trucks:
        return []

    eta_values = [float(t["_eta"]) for t in trucks]
    eta_min = min(eta_values)
    eta_max = max(eta_values)

    scored = []

    for truck in trucks:
        eta = float(truck["_eta"])
        water_l = float(truck["_water_l"])

        if eta_max > eta_min:
            eta_norm = (eta - eta_min) / (eta_max - eta_min)
        else:
            eta_norm = 0.0

        if water_need_l > 0.0:
            water_ratio = min(1.0, water_l / water_need_l)
        else:
            water_ratio = 1.0

        # Damos mas peso a la cercania, pero premiamos bastante el agua
        score = (0.60 * eta_norm) + (0.40 * (1.0 - water_ratio))

        # Penalizacion fuerte si no tiene nada de agua
        if water_l <= 0.0:
            score += 5.0

        t = dict(truck)
        t["_score"] = float(score)
        scored.append(t)

    scored.sort(key=lambda t: (float(t["_score"]), float(t["_eta"])))
    return scored


def _select_trucks_for_incident(
    ranked: List[Dict[str, Any]],
    tipo: str,
    prioridad: str,
    min_trucks: int,
    fire_remaining: float | None = None,
) -> List[Dict[str, Any]]:
    min_trucks = max(1, int(min_trucks))

    if not ranked:
        return []

    if str(tipo or "").lower().strip() == "incendio" and fire_remaining is not None:
        water_need_l = float(fire_to_water_l(fire_remaining))
    else:
        water_need_l = float(_water_need_l(tipo, prioridad))

    # Si no requiere agua, mantenemos logica simple por score/ETA
    if water_need_l <= 0.0:
        mixed = _rank_candidates_by_mixed_score(ranked, water_need_l)
        return mixed[:min_trucks]

    # 1) Primero mirar si hay alguno que pueda resolverla solo
    solo_capable = [t for t in ranked if float(t["_water_l"]) >= water_need_l]

    if solo_capable:

        solo_capable = _rank_candidates_by_mixed_score(solo_capable, water_need_l)

        if min_trucks == 1:
            return [solo_capable[0]]

        selected: List[Dict[str, Any]] = []
        used_ids = set()

        # El primero sera uno que si puede resolverla
        selected.append(solo_capable[0])
        used_ids.add(str(solo_capable[0]["camion_id"]))

        # El resto se completa por score mixto
        remaining = [t for t in ranked if str(t["camion_id"]) not in used_ids]
        remaining = _rank_candidates_by_mixed_score(remaining, water_need_l)

        for t in remaining:
            selected.append(t)
            if len(selected) >= min_trucks:
                break

        return selected

    # 2) Si ninguno puede solo, buscar combinacion de varios
    ranked_mixed = _rank_candidates_by_mixed_score(ranked, water_need_l)

    selected: List[Dict[str, Any]] = []
    total_water_l = 0.0

    for t in ranked_mixed:
        selected.append(t)
        total_water_l += float(t["_water_l"])

        if len(selected) >= min_trucks and total_water_l >= water_need_l:
            return selected
    
    return selected


def assign_best_trucks(
    incidencia_id: str,
    lat: float,
    lon: float,
    tipo: str,
    prioridad: str = "",
    n_trucks: int = 1,
    fire_remaining: float | None = None,
) -> List[Dict[str, Any]]:
    conn = db()
    cur = conn.cursor()

    candidates = _get_candidate_trucks(cur, tipo)
    conn.close()

    if not candidates:
        return []

    ranked = _rank_candidates_by_eta(
        candidates=candidates,
        dest_lat=float(lat),
        dest_lon=float(lon),
    )

    selected = _select_trucks_for_incident(
        ranked=ranked,
        tipo=str(tipo or ""),
        prioridad=str(prioridad or ""),
        min_trucks=int(n_trucks),
        fire_remaining=fire_remaining,
    )

    if not selected:
        return []

    assigned_ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    assigned = []

    for idx, chosen in enumerate(selected):
        camion_id = str(chosen["camion_id"])
        eta_s = int(round(float(chosen["_eta"])))
        is_primary = 1 if idx == 0 else 0

        if is_primary:
            mark_truck_occupied_and_set_incident_assignment(
                incidencia_id=incidencia_id,
                camion_id=camion_id,
                eta_s=eta_s,
                assigned_ts=assigned_ts,
            )
        else:
            mark_truck_occupied(camion_id, assigned_ts)
            add_incident_assignment(
                incidencia_id=incidencia_id,
                camion_id=camion_id,
                eta_s=eta_s,
                assigned_ts=assigned_ts,
            )

        assigned.append(
            {
                "camion_id": camion_id,
                "eta_s": eta_s,
                "assigned_ts": assigned_ts,
                "is_primary": is_primary,
                "water_l": float(chosen["_water_l"]),
                "score": float(chosen.get("_score", 0.0)),
            }
        )

    primary = assigned[0]
    add_incident_assignment(
        incidencia_id=incidencia_id,
        camion_id=str(primary["camion_id"]),
        eta_s=int(primary["eta_s"]),
        assigned_ts=str(primary["assigned_ts"]),
    )

    return assigned
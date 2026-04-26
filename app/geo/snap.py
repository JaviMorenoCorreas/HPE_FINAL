'''
Para que vaya por donde debe y no se confunda de camino, se le puede "snapear" a la carretera más cercana. Esto es especialmente útil
para corregir errores de GPS o para asegurarse de que el punto de inicio o destino esté en una carretera válida.
'''

import math
from functools import lru_cache
from typing import Dict, List, Optional, Tuple

import requests

from app.config import OVERPASS_URL
from app.geo.haversine import haversine_m


ALLOWED_HIGHWAYS = {
    "motorway", "trunk", "primary", "secondary", "tertiary",
    "motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link",
    "residential", "living_street", "unclassified", "road", "service", "track",
}
EXCLUDED_HIGHWAYS = {"footway", "cycleway", "steps", "pedestrian", "path", "corridor"}


def project_point_to_segment(
    lat: float,
    lon: float,
    a_lat: float,
    a_lon: float,
    b_lat: float,
    b_lon: float,
) -> Tuple[float, float]:
    lat0 = math.radians(lat)
    mx = 111320.0 * math.cos(lat0)
    my = 110540.0

    px = lon * mx
    py = lat * my
    ax = a_lon * mx
    ay = a_lat * my
    bx = b_lon * mx
    by = b_lat * my

    abx = bx - ax
    aby = by - ay
    apx = px - ax
    apy = py - ay

    denom = abx * abx + aby * aby
    if denom <= 1e-9:
        return a_lat, a_lon

    t = (apx * abx + apy * aby) / denom
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0

    cx = ax + t * abx
    cy = ay + t * aby

    c_lon = cx / mx
    c_lat = cy / my
    return c_lat, c_lon


@lru_cache(maxsize=2000)
def overpass_roads_around(lat_round: float, lon_round: float, radius_m: int) -> dict:
    query = f"""
    [out:json][timeout:25];
    (
      way(around:{radius_m},{lat_round},{lon_round})["highway"];
    );
    (._;>;);
    out body;
    """
    resp = requests.post(OVERPASS_URL, data={"data": query}, timeout=20)
    resp.raise_for_status()
    return resp.json()


def snap_to_allowed_road(
    lat: float,
    lon: float,
    search_radius_m: int = 120,
    max_snap_m: int = 60,
) -> Optional[Dict[str, float]]:
    lat_r = round(lat, 4)
    lon_r = round(lon, 4)

    data = overpass_roads_around(lat_r, lon_r, search_radius_m)

    nodes: Dict[int, Tuple[float, float]] = {}
    ways: List[List[int]] = []

    for el in data.get("elements", []):
        if el.get("type") == "node":
            nodes[int(el["id"])] = (float(el["lat"]), float(el["lon"]))
        elif el.get("type") == "way":
            tags = el.get("tags", {}) or {}
            hw = tags.get("highway")
            if not hw:
                continue
            if hw in EXCLUDED_HIGHWAYS:
                continue
            if hw not in ALLOWED_HIGHWAYS:
                continue
            nds = el.get("nodes", []) or []
            if len(nds) >= 2:
                ways.append([int(x) for x in nds])

    best: Optional[Tuple[float, float, float]] = None  # (dist_m, snap_lat, snap_lon)

    for nds in ways:
        for i in range(len(nds) - 1):
            a = nodes.get(nds[i])
            b = nodes.get(nds[i + 1])
            if not a or not b:
                continue
            s_lat, s_lon = project_point_to_segment(lat, lon, a[0], a[1], b[0], b[1])
            d = haversine_m(lat, lon, s_lat, s_lon)
            if best is None or d < best[0]:
                best = (d, s_lat, s_lon)

    if best is None:
        return None
    if best[0] > float(max_snap_m):
        return None

    return {"lat": float(best[1]), "lon": float(best[2]), "snap_dist_m": float(best[0])}
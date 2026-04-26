from typing import List, Optional, Tuple, Any, Dict

import requests

from app.config import OSRM_URL


def osrm_nearest_routable(lat: float, lon: float) -> Optional[Tuple[float, float, float]]:
    # returns (lat, lon, distance_m)
    try:
        url = f"{OSRM_URL}/nearest/v1/driving/{lon},{lat}"
        r = requests.get(url, params={"number": 1}, timeout=6)
        r.raise_for_status()
        j = r.json()
        wps = j.get("waypoints") or []
        if not wps:
            return None
        loc = wps[0].get("location")
        if not loc or len(loc) < 2:
            return None
        nlon = float(loc[0])
        nlat = float(loc[1])
        dist = float(wps[0].get("distance") or 0.0)
        return (nlat, nlon, dist)
    except Exception as e:
        print("OSRM nearest error:", e)
        return None


def _osrm_table_eta_seconds(
    origins_latlon: List[Tuple[float, float]],
    dest_latlon: Tuple[float, float],
) -> List[Optional[float]]:
    coords: List[str] = []
    for (lat, lon) in origins_latlon:
        coords.append(f"{lon},{lat}")
    coords.append(f"{dest_latlon[1]},{dest_latlon[0]}")

    n = len(origins_latlon)
    sources = ";".join(str(i) for i in range(n))
    destinations = str(n)

    url = f"{OSRM_URL}/table/v1/driving/" + ";".join(coords)
    params = {
        "sources": sources,
        "destinations": destinations,
        "annotations": "duration",
    }

    r = requests.get(url, params=params, timeout=8)
    r.raise_for_status()
    j = r.json()

    durations = j.get("durations")
    if not durations:
        return [None] * n

    out: List[Optional[float]] = []
    for i in range(n):
        v = None
        if i < len(durations) and durations[i] and len(durations[i]) > 0:
            v = durations[i][0]
        out.append(v if isinstance(v, (int, float)) else None)

    return out


def _osrm_route_geojson(
    start_lat: float,
    start_lon: float,
    end_lat: float,
    end_lon: float,
) -> Optional[List[Tuple[float, float]]]:
    url = f"{OSRM_URL}/route/v1/driving/{start_lon},{start_lat};{end_lon},{end_lat}"
    params = {"overview": "full", "geometries": "geojson"}

    r = requests.get(url, params=params, timeout=10)
    r.raise_for_status()
    j = r.json()

    routes = j.get("routes") or []
    if not routes:
        print("OSRM route: no routes for", start_lat, start_lon, "=>", end_lat, end_lon, "resp_code=200")
        return None

    geom = routes[0].get("geometry") or {}
    coords = geom.get("coordinates") or []
    if not coords:
        return None

    out: List[Tuple[float, float]] = []
    for c in coords:
        if not c or len(c) < 2:
            continue
        lon = float(c[0])
        lat = float(c[1])
        out.append((lat, lon))

    return out if len(out) >= 2 else None

def osrm_route_metrics(
    start_lat: float,
    start_lon: float,
    end_lat: float,
    end_lon: float,
) -> Optional[Dict[str, Any]]:
    try:
        url = f"{OSRM_URL}/route/v1/driving/{start_lon},{start_lat};{end_lon},{end_lat}"
        params = {"overview": "false", "alternatives": "false", "steps": "false"}
        r = requests.get(url, params=params, timeout=10)
        r.raise_for_status()
        j = r.json()
        routes = j.get("routes") or []
        if not routes:
            print("OSRM route: no routes for", start_lat, start_lon, "=>", end_lat, end_lon, "resp_code=200")
            return None

        # distance in meters, duration in seconds
        dist_m = routes[0].get("distance")
        dur_s = routes[0].get("duration")

        out: Dict[str, Any] = {
            "distance_m": float(dist_m) if dist_m is not None else None,
            "duration_s": float(dur_s) if dur_s is not None else None,
        }
        return out
    except Exception as e:
        print("OSRM route metrics error:", e)
        return None
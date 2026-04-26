from typing import List, Tuple

from app.geo.haversine import haversine_m


def _sample_polyline_every_meters(
    pts: List[Tuple[float, float]],
    step_m: float = 25.0,
) -> List[Tuple[float, float]]:
    if not pts:
        return []

    out = [pts[0]]
    acc = 0.0

    for i in range(1, len(pts)):
        a = out[-1]
        b = pts[i]
        seg = haversine_m(a[0], a[1], b[0], b[1])
        if seg <= 1e-6:
            continue

        while acc + seg >= step_m:
            remain = step_m - acc
            t = remain / seg
            lat = a[0] + (b[0] - a[0]) * t
            lon = a[1] + (b[1] - a[1]) * t
            out.append((lat, lon))

            a = out[-1]
            seg = haversine_m(a[0], a[1], b[0], b[1])
            acc = 0.0

        acc += seg

    if haversine_m(out[-1][0], out[-1][1], pts[-1][0], pts[-1][1]) > 2.0:
        out.append(pts[-1])

    return out
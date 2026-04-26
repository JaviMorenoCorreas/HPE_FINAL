import csv
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
import sqlite3

from app.config import BASES_CSV, TRUCKS_CSV, HIDRANTS_CSV, GAS_STATIONS_CSV
from app.db.conn import db
from app.geo.haversine import haversine_m
from app.geo.osrm import _osrm_table_eta_seconds

def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso(dt_str: Any):
    if not dt_str:
        return None
    try:
        txt = str(dt_str).strip()
        if txt.endswith("Z"):
            txt = txt[:-1] + "+00:00"
        return datetime.fromisoformat(txt)
    except Exception:
        return None

def get_incident_by_id(incidencia_id: str) -> Optional[Dict[str, Any]]:
    conn = db()
    cur = conn.cursor()
    row = cur.execute(
        "SELECT * FROM incidents WHERE incidencia_id = ?",
        (incidencia_id,),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def set_incident_status(incidencia_id: str, estado: str) -> None:
    conn = db()
    cur = conn.cursor()
    cur.execute(
        "UPDATE incidents SET estado = ? WHERE incidencia_id = ?",
        (estado, incidencia_id),
    )
    conn.commit()
    conn.close()


def apply_incident_work(incidencia_id: str, extinguish_amount: float) -> Dict[str, Any]:
    """
    Trabajo compartido para incendios:
    - Resta fire_remaining de forma atomica
    - NO marca resuelta solo por acabar el fuego
    - Solo se marca resuelta si tambien work_remaining == 0
    - Guarda resolved_at y resolution_seconds al resolverse
    """
    conn = db()
    cur = conn.cursor()

    amount = max(0.0, float(extinguish_amount or 0.0))

    cur.execute("BEGIN IMMEDIATE")
    row = cur.execute(
        """
        SELECT fire_remaining, work_remaining, estado, created_at, resolved_at, resolution_seconds
        FROM incidents
        WHERE incidencia_id = ?
        """,
        (str(incidencia_id),),
    ).fetchone()

    if not row:
        conn.commit()
        conn.close()
        return {}

    current_fire = max(0.0, float(row["fire_remaining"] or 0.0))
    current_work = max(0.0, float(row["work_remaining"] or 0.0))
    current_estado = str(row["estado"] or "")

    if _is_solved_incident(current_estado) and current_fire <= 0.0 and current_work <= 0.0:
        out = cur.execute(
            "SELECT * FROM incidents WHERE incidencia_id = ?",
            (str(incidencia_id),),
        ).fetchone()
        conn.commit()
        conn.close()
        return dict(out) if out else {}

    new_fire = max(0.0, current_fire - amount)

    resolved_at = row["resolved_at"]
    resolution_seconds = row["resolution_seconds"]

    if new_fire <= 0.0 and current_work <= 0.0:
        new_estado = "resuelta"

        if not resolved_at:
            now_dt = datetime.now(timezone.utc)
            created_dt = _parse_iso(row["created_at"])
            resolved_at = now_dt.isoformat()
            if created_dt is not None:
                resolution_seconds = max(0, int((now_dt - created_dt).total_seconds()))
            else:
                resolution_seconds = 0
    else:
        new_estado = "en_proceso"

    cur.execute(
        """
        UPDATE incidents
        SET fire_remaining = ?,
            estado = ?,
            resolved_at = ?,
            resolution_seconds = ?
        WHERE incidencia_id = ?
        """,
        (
            float(new_fire),
            new_estado,
            resolved_at,
            resolution_seconds,
            str(incidencia_id),
        ),
    )

    out = cur.execute(
        "SELECT * FROM incidents WHERE incidencia_id = ?",
        (str(incidencia_id),),
    ).fetchone()

    conn.commit()
    conn.close()
    return dict(out) if out else {}


def apply_generic_incident_work(incidencia_id: str, worked_seconds: float) -> Dict[str, Any]:
    conn = db()
    cur = conn.cursor()

    amount = max(0.0, float(worked_seconds or 0.0))

    cur.execute("BEGIN IMMEDIATE")
    row = cur.execute(
        """
        SELECT fire_remaining, work_remaining, estado, created_at, resolved_at, resolution_seconds
        FROM incidents
        WHERE incidencia_id = ?
        """,
        (str(incidencia_id),),
    ).fetchone()

    if not row:
        conn.commit()
        conn.close()
        return {}

    current_fire = max(0.0, float(row["fire_remaining"] or 0.0))
    current_work = max(0.0, float(row["work_remaining"] or 0.0))
    current_estado = str(row["estado"] or "")

    if _is_solved_incident(current_estado) and current_fire <= 0.0 and current_work <= 0.0:
        out = cur.execute(
            "SELECT * FROM incidents WHERE incidencia_id = ?",
            (str(incidencia_id),),
        ).fetchone()
        conn.commit()
        conn.close()
        return dict(out) if out else {}

    new_work = max(0.0, current_work - amount)

    resolved_at = row["resolved_at"]
    resolution_seconds = row["resolution_seconds"]

    if current_fire <= 0.0 and new_work <= 0.0:
        new_estado = "resuelta"

        if not resolved_at:
            now_dt = datetime.now(timezone.utc)
            created_dt = _parse_iso(row["created_at"])
            resolved_at = now_dt.isoformat()
            if created_dt is not None:
                resolution_seconds = max(0, int((now_dt - created_dt).total_seconds()))
            else:
                resolution_seconds = 0
    else:
        new_estado = "en_proceso"

    cur.execute(
        """
        UPDATE incidents
        SET work_remaining = ?,
            estado = ?,
            resolved_at = ?,
            resolution_seconds = ?
        WHERE incidencia_id = ?
        """,
        (
            float(new_work),
            new_estado,
            resolved_at,
            resolution_seconds,
            str(incidencia_id),
        ),
    )

    out = cur.execute(
        "SELECT * FROM incidents WHERE incidencia_id = ?",
        (str(incidencia_id),),
    ).fetchone()

    conn.commit()
    conn.close()
    return dict(out) if out else {}


def update_incident_fire(incidencia_id: str, fire_remaining: float) -> None:
    conn = db()
    cur = conn.cursor()
    cur.execute(
        "UPDATE incidents SET fire_remaining = ? WHERE incidencia_id = ?",
        (float(fire_remaining), str(incidencia_id)),
    )
    conn.commit()
    conn.close()


def clear_incident_assignment(incidencia_id: str) -> None:
    conn = db()
    cur = conn.cursor()

    cur.execute(
        """
        DELETE FROM incident_assignments
        WHERE incidencia_id = ?
        """,
        (incidencia_id,),
    )

    cur.execute(
        """
        UPDATE incidents
        SET assigned_camion_id = NULL,
            eta_s = NULL,
            assigned_ts = NULL
        WHERE incidencia_id = ?
        """,
        (incidencia_id,),
    )

    conn.commit()
    conn.close()


def get_base_latlon(base_id: str):
    conn = db()
    cur = conn.cursor()
    row = cur.execute(
        "SELECT lat, lon FROM bases WHERE base_id = ?",
        (base_id,),
    ).fetchone()
    conn.close()
    if not row:
        return None
    return float(row["lat"]), float(row["lon"])


def sync_bases_from_csv() -> None:
    if not BASES_CSV.exists():
        return

    conn = db()
    cur = conn.cursor()

    with BASES_CSV.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            base_id = (row.get("base_id") or "").strip()
            if not base_id:
                continue

            nombre = (row.get("nombre") or "").strip()
            lat = _safe_float(row.get("lat"))
            lon = _safe_float(row.get("lon"))
            direccion = row.get("direccion")
            capacidad = _safe_int(row.get("capacidad"))

            if lat is None or lon is None:
                continue

            cur.execute(
                """
                INSERT INTO bases (base_id, nombre, lat, lon, direccion, capacidad)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(base_id) DO UPDATE SET
                    nombre=excluded.nombre,
                    lat=excluded.lat,
                    lon=excluded.lon,
                    direccion=excluded.direccion,
                    capacidad=excluded.capacidad
                """,
                (base_id, nombre, float(lat), float(lon), direccion, capacidad),
            )

    conn.commit()
    conn.close()


def _safe_str(v: Any) -> Optional[str]:
    if v is None:
        return None
    s = str(v).strip()
    return s if s else None


def _safe_int(v: Any) -> Optional[int]:
    if v is None:
        return None
    s = str(v).strip().replace(",", ".")
    if s == "" or s.lower() == "nan":
        return None
    try:
        return int(float(s))
    except Exception:
        return None


def _safe_float(v: Any) -> Optional[float]:
    if v is None:
        return None
    s = str(v).strip().replace(",", ".")
    if s == "" or s.lower() == "nan":
        return None
    try:
        return float(s)
    except Exception:
        return None


def _parse_ts(v: Any) -> str:
    if v is None:
        return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    s = str(v).strip()
    if not s:
        return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s

    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M"):
        try:
            dt = datetime.strptime(s, fmt)
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            pass

    return s


def _table_count(table: str) -> int:
    conn = db()
    cur = conn.cursor()
    n = cur.execute(f"SELECT COUNT(1) AS n FROM {table}").fetchone()["n"]
    conn.close()
    return int(n)


def get_base_latlon(base_id: str) -> Optional[Tuple[float, float]]:
    conn = db()
    cur = conn.cursor()
    row = cur.execute("SELECT lat, lon FROM bases WHERE base_id = ?", (base_id,)).fetchone()
    conn.close()
    if not row:
        return None
    return float(row["lat"]), float(row["lon"])


def _upsert_state_sql(cur: sqlite3.Cursor, payload: Dict[str, Any], insert_event: bool = True) -> None:
    camion_id = str(payload["camion_id"])
    ts = _parse_ts(payload.get("timestamp") or payload.get("ts") or datetime.utcnow().isoformat())

    lat = float(payload["lat"])
    lon = float(payload["lon"])

    agua_pct = _safe_int(payload.get("agua_pct"))
    velocidad_kmh = _safe_float(payload.get("velocidad_kmh"))
    combustible_pct = _safe_int(payload.get("combustible_pct"))

    estado_vehiculo = payload.get("estado_vehiculo")
    tipo_camion = payload.get("tipo_camion")
    base_id = payload.get("base_id")
    source = payload.get("source")
    snap_dist_m = _safe_float(payload.get("snap_dist_m"))

    if insert_event:
        cur.execute(
            """
            INSERT INTO telemetry_events (
                camion_id, ts, lat, lon,
                agua_pct, velocidad_kmh, combustible_pct,
                estado_vehiculo, tipo_camion, base_id,
                source, snap_dist_m
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                camion_id,
                ts,
                lat,
                lon,
                agua_pct,
                velocidad_kmh,
                combustible_pct,
                estado_vehiculo,
                tipo_camion,
                base_id,
                source,
                snap_dist_m,
            ),
        )

    cur.execute(
        """
        INSERT INTO truck_state (
            camion_id, ts, lat, lon,
            agua_pct, velocidad_kmh, combustible_pct,
            estado_vehiculo, tipo_camion, base_id,
            source, snap_dist_m
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(camion_id) DO UPDATE SET
            ts=excluded.ts,
            lat=excluded.lat,
            lon=excluded.lon,
            agua_pct=excluded.agua_pct,
            velocidad_kmh=excluded.velocidad_kmh,
            combustible_pct=excluded.combustible_pct,
            estado_vehiculo=excluded.estado_vehiculo,
            tipo_camion=excluded.tipo_camion,
            base_id=excluded.base_id,
            source=excluded.source,
            snap_dist_m=excluded.snap_dist_m
        """,
        (
            camion_id,
            ts,
            lat,
            lon,
            agua_pct,
            velocidad_kmh,
            combustible_pct,
            estado_vehiculo,
            tipo_camion,
            base_id,
            source,
            snap_dist_m,
        ),
    )


def upsert_state(payload: Dict[str, Any], insert_event: bool = True) -> None:
    conn = db()
    cur = conn.cursor()
    _upsert_state_sql(cur, payload, insert_event=insert_event)
    conn.commit()
    conn.close()


def get_state(camion_id: Optional[str] = None) -> Dict[str, Any]:
    conn = db()
    cur = conn.cursor()

    if camion_id:
        row = cur.execute(
            "SELECT * FROM truck_state WHERE camion_id = ?",
            (camion_id,),
        ).fetchone()
        conn.close()
        return {"ok": True, "data": dict(row) if row else None}

    rows = cur.execute("SELECT * FROM truck_state").fetchall()
    conn.close()
    return {"ok": True, "data": [dict(r) for r in rows]}


def get_events(camion_id: Optional[str] = None, limit: int = 500) -> Dict[str, Any]:
    conn = db()
    cur = conn.cursor()

    if camion_id:
        rows = cur.execute(
            """
            SELECT * FROM telemetry_events
            WHERE camion_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (camion_id, limit),
        ).fetchall()
    else:
        rows = cur.execute(
            """
            SELECT * FROM telemetry_events
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    conn.close()
    return {"ok": True, "data": [dict(r) for r in rows]}


def get_bases() -> Dict[str, Any]:
    conn = db()
    cur = conn.cursor()
    rows = cur.execute("SELECT * FROM bases ORDER BY base_id").fetchall()
    conn.close()
    return {"ok": True, "data": [dict(r) for r in rows]}


def get_trucks() -> Dict[str, Any]:
    conn = db()
    cur = conn.cursor()
    rows = cur.execute("SELECT * FROM trucks ORDER BY camion_id").fetchall()
    conn.close()
    return {"ok": True, "data": [dict(r) for r in rows]}


def _is_solved_incident(estado: Any) -> bool:
    e = str(estado or "").strip().lower()
    return e in {"resuelta", "solucionada", "cerrada", "cerrado"}


def insert_or_update_incident(data: Dict[str, Any]) -> None:
    conn = db()
    cur = conn.cursor()

    created_at = data.get("created_at") or _utc_now_iso()
    resolved_at = data.get("resolved_at")
    resolution_seconds = data.get("resolution_seconds")

    cur.execute(
        """
        INSERT INTO incidents (
            incidencia_id, tipo, prioridad, estado, descripcion, ts, lat, lon, source,
            fire_total, fire_remaining, work_total, work_remaining,
            created_at, resolved_at, resolution_seconds
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(incidencia_id) DO UPDATE SET
            tipo=excluded.tipo,
            prioridad=excluded.prioridad,
            estado=excluded.estado,
            descripcion=excluded.descripcion,
            ts=excluded.ts,
            lat=excluded.lat,
            lon=excluded.lon,
            source=excluded.source,
            fire_total=excluded.fire_total,
            fire_remaining=excluded.fire_remaining,
            work_total=excluded.work_total,
            work_remaining=excluded.work_remaining,
            created_at=COALESCE(incidents.created_at, excluded.created_at),
            resolved_at=excluded.resolved_at,
            resolution_seconds=excluded.resolution_seconds
        """,
        (
            data["incidencia_id"],
            data.get("tipo", ""),
            data.get("prioridad", ""),
            data.get("estado", ""),
            data.get("descripcion", ""),
            data.get("timestamp", ""),
            float(data["lat"]),
            float(data["lon"]),
            data.get("source", "ui"),
            float(data.get("fire_total") or 0.0),
            float(data.get("fire_remaining") or 0.0),
            float(data.get("work_total") or 0.0),
            float(data.get("work_remaining") or 0.0),
            created_at,
            resolved_at,
            resolution_seconds,
        ),
    )
    conn.commit()
    conn.close()


def list_incidents(active_only: bool = False, limit: int = 500) -> Dict[str, Any]:
    conn = db()
    cur = conn.cursor()

    if active_only:
        rows = cur.execute(
            """
            SELECT * FROM incidents
            WHERE lower(estado) NOT IN ('resuelta','solucionada','cerrada','cerrado')
            ORDER BY ts DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    else:
        rows = cur.execute(
            """
            SELECT * FROM incidents
            ORDER BY ts DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    conn.close()

    out: List[Dict[str, Any]] = []
    for r in rows:
        out.append(
            {
                "incidencia_id": r["incidencia_id"],
                "tipo": r["tipo"],
                "prioridad": r["prioridad"],
                "estado": r["estado"],
                "descripcion": r["descripcion"],
                "timestamp": r["ts"],
                "lat": r["lat"],
                "lon": r["lon"],
                "source": r["source"],
                "assigned_camion_id": r["assigned_camion_id"],
                "eta_s": r["eta_s"],
                "assigned_ts": r["assigned_ts"],
                "fire_total": r["fire_total"],
                "fire_remaining": r["fire_remaining"],
                "work_total": r["work_total"],
                "work_remaining": r["work_remaining"],
                "created_at": r["created_at"],
                "resolved_at": r["resolved_at"],
                "resolution_seconds": r["resolution_seconds"],
            }
        )

    return {"ok": True, "data": out}


def delete_incident_db(incidencia_id: str) -> bool:
    inc_id = _safe_str(incidencia_id)
    if not inc_id:
        return False

    conn = db()
    cur = conn.cursor()
    row = cur.execute("SELECT 1 FROM incidents WHERE incidencia_id = ?", (inc_id,)).fetchone()
    if not row:
        conn.close()
        return False

    cur.execute("DELETE FROM incidents WHERE incidencia_id = ?", (inc_id,))
    conn.commit()
    conn.close()
    return True


def _get_candidate_trucks(cur: sqlite3.Cursor, incident_tipo: str) -> List[Dict[str, Any]]:
    rows = cur.execute(
        """
        SELECT camion_id, lat, lon, estado_vehiculo, tipo_camion, agua_pct, combustible_pct
        FROM truck_state
        WHERE lower(estado_vehiculo) = 'libre'
          AND lat IS NOT NULL AND lon IS NOT NULL
        """
    ).fetchall()

    trucks = [dict(r) for r in rows]
    _ = (incident_tipo or "").strip().lower()
    return trucks


def mark_truck_occupied(camion_id: str, assigned_ts: str) -> None:
    conn = db()
    cur = conn.cursor()

    cur.execute(
        """
        UPDATE truck_state
        SET estado_vehiculo = 'ocupado', ts = ?
        WHERE camion_id = ?
        """,
        (assigned_ts, camion_id),
    )

    conn.commit()
    conn.close()


def add_incident_assignment(
    incidencia_id: str,
    camion_id: str,
    eta_s: int,
    assigned_ts: str,
) -> None:
    conn = db()
    cur = conn.cursor()

    cur.execute(
        """
        INSERT OR IGNORE INTO incident_assignments (
            incidencia_id, camion_id, eta_s, assigned_ts
        )
        VALUES (?, ?, ?, ?)
        """,
        (incidencia_id, camion_id, int(eta_s), assigned_ts),
    )

    conn.commit()
    conn.close()


def get_incident_assignments(incidencia_id: str) -> List[Dict[str, Any]]:
    conn = db()
    cur = conn.cursor()

    rows = cur.execute(
        """
        SELECT incidencia_id, camion_id, eta_s, assigned_ts
        FROM incident_assignments
        WHERE incidencia_id = ?
        ORDER BY eta_s ASC, camion_id ASC
        """,
        (incidencia_id,),
    ).fetchall()

    conn.close()
    return [dict(r) for r in rows]


def mark_truck_occupied_and_set_incident_assignment(
    incidencia_id: str, camion_id: str, eta_s: int, assigned_ts: str
) -> None:
    conn = db()
    cur = conn.cursor()

    cur.execute(
        """
        UPDATE incidents
        SET assigned_camion_id = ?, eta_s = ?, assigned_ts = ?
        WHERE incidencia_id = ?
        """,
        (camion_id, int(eta_s), assigned_ts, incidencia_id),
    )

    cur.execute(
        """
        UPDATE truck_state
        SET estado_vehiculo = 'ocupado', ts = ?
        WHERE camion_id = ?
        """,
        (assigned_ts, camion_id),
    )

    conn.commit()
    conn.close()


def load_bases_from_csv_if_empty() -> None:
    if _table_count("bases") > 0:
        return
    if not BASES_CSV.exists():
        return

    conn = db()
    cur = conn.cursor()

    with BASES_CSV.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            base_id = (row.get("base_id") or "").strip()
            if not base_id:
                continue

            nombre = (row.get("nombre") or "").strip()
            lat = _safe_float(row.get("lat"))
            lon = _safe_float(row.get("lon"))
            direccion = row.get("direccion")
            capacidad = _safe_int(row.get("capacidad"))

            if lat is None or lon is None:
                continue

            cur.execute(
                """
                INSERT INTO bases (base_id, nombre, lat, lon, direccion, capacidad)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (base_id, nombre, float(lat), float(lon), direccion, capacidad),
            )

    conn.commit()
    conn.close()


def load_trucks_from_csv_if_empty() -> None:
    if _table_count("trucks") > 0:
        return
    if not TRUCKS_CSV.exists():
        return

    conn = db()
    cur = conn.cursor()

    with TRUCKS_CSV.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            camion_id = (row.get("camion_id") or "").strip()
            if not camion_id:
                continue

            base_id = (row.get("base_id") or "").strip() or None
            lat = _safe_float(row.get("lat"))
            lon = _safe_float(row.get("lon"))

            agua_max = _safe_int(row.get("agua_pct_max"))
            comb_max = _safe_int(row.get("combustible_pct_max"))
            ultima = (row.get("ultima_actualizacion") or "").strip() or None
            tipo = (row.get("tipo_camion") or "").strip() or None

            cur.execute(
                """
                INSERT INTO trucks (
                    camion_id, base_id, lat, lon,
                    agua_pct_max, combustible_pct_max,
                    ultima_actualizacion, tipo_camion
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    camion_id,
                    base_id,
                    float(lat) if lat is not None else None,
                    float(lon) if lon is not None else None,
                    agua_max,
                    comb_max,
                    ultima,
                    tipo,
                ),
            )

    conn.commit()
    conn.close()


def seed_initial_state_from_trucks_if_empty() -> None:
    conn = db()
    cur = conn.cursor()

    existing = cur.execute("SELECT COUNT(1) AS n FROM truck_state").fetchone()
    if existing and int(existing["n"]) > 0:
        conn.close()
        return

    rows = cur.execute(
        "SELECT camion_id, base_id, tipo_camion, agua_pct_max, combustible_pct_max FROM trucks"
    ).fetchall()

    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

    for r in rows:
        camion_id = str(r["camion_id"])
        base_id = str(r["base_id"]) if r["base_id"] is not None else ""
        tipo = str(r["tipo_camion"]) if r["tipo_camion"] is not None else None

        agua = r["agua_pct_max"]
        combustible = r["combustible_pct_max"]

        latlon = get_base_latlon(base_id) if base_id else None

        if not latlon:
            row_ll = cur.execute(
                "SELECT lat, lon FROM trucks WHERE camion_id = ?",
                (camion_id,),
            ).fetchone()
            if row_ll and row_ll["lat"] is not None and row_ll["lon"] is not None:
                latlon = (float(row_ll["lat"]), float(row_ll["lon"]))

        if not latlon:
            continue

        lat, lon = latlon

        payload = {
            "camion_id": camion_id,
            "timestamp": now,
            "lat": lat,
            "lon": lon,
            "agua_pct": agua,
            "velocidad_kmh": 0.0,
            "combustible_pct": combustible,
            "estado_vehiculo": "libre",
            "tipo_camion": tipo,
            "base_id": base_id,
            "source": "seed",
            "snap_dist_m": None,
        }

        _upsert_state_sql(cur, payload, insert_event=False)

    conn.commit()
    conn.close()


def validate_capacity() -> None:
    conn = db()
    cur = conn.cursor()

    caps = {
        r["base_id"]: r["capacidad"]
        for r in cur.execute("SELECT base_id, capacidad FROM bases").fetchall()
    }
    counts: Dict[str, int] = {}
    for r in cur.execute("SELECT base_id FROM trucks WHERE base_id IS NOT NULL").fetchall():
        b = str(r["base_id"])
        counts[b] = counts.get(b, 0) + 1

    for b, n in counts.items():
        cap = caps.get(b)
        if cap is not None and n > int(cap):
            print(f"WARNING: base {b} tiene {n} camiones asignados pero capacidad={cap}")

    conn.close()


def load_hydrants_from_csv_if_empty() -> None:
    if _table_count("hydrants") > 0:
        return
    if not HIDRANTS_CSV.exists():
        return

    conn = db()
    cur = conn.cursor()

    with HIDRANTS_CSV.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            hidrante_id = (row.get("hidrante_id") or "").strip()
            if not hidrante_id:
                continue

            lat = _safe_float(row.get("lat"))
            lon = _safe_float(row.get("lon"))
            caudal = _safe_float(row.get("caudal_l_min"))

            if lat is None or lon is None:
                continue

            cur.execute(
                """
                INSERT OR REPLACE INTO hydrants (hidrante_id, lat, lon, caudal_l_min)
                VALUES (?, ?, ?, ?)
                """,
                (hidrante_id, float(lat), float(lon), caudal),
            )

    conn.commit()
    conn.close()


def load_gas_stations_from_csv_if_empty() -> None:
    if _table_count("gas_stations") > 0:
        return
    if not GAS_STATIONS_CSV.exists():
        return

    conn = db()
    cur = conn.cursor()

    with GAS_STATIONS_CSV.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            gas_id = (row.get("gasolinera_id") or "").strip()
            if not gas_id:
                continue

            nombre = (row.get("nombre") or "").strip() or None
            lat = _safe_float(row.get("lat"))
            lon = _safe_float(row.get("lon"))

            if lat is None or lon is None:
                continue

            cur.execute(
                """
                INSERT OR REPLACE INTO gas_stations (gasolinera_id, nombre, lat, lon)
                VALUES (?, ?, ?, ?)
                """,
                (gas_id, nombre, float(lat), float(lon)),
            )

    conn.commit()
    conn.close()


def get_nearest_hydrant(lat: float, lon: float) -> Optional[Dict[str, Any]]:
    conn = db()
    cur = conn.cursor()
    rows = cur.execute(
        "SELECT hidrante_id, lat, lon, caudal_l_min FROM hydrants WHERE lat IS NOT NULL AND lon IS NOT NULL"
    ).fetchall()
    conn.close()

    if not rows:
        return None

    best = None
    best_d = None

    for r in rows:
        d = float(haversine_m(float(lat), float(lon), float(r["lat"]), float(r["lon"])))
        if best_d is None or d < best_d:
            best_d = d
            best = r

    if best is None:
        return None

    return {
        "hidrante_id": best["hidrante_id"],
        "lat": float(best["lat"]),
        "lon": float(best["lon"]),
        "caudal_l_min": float(best["caudal_l_min"]) if best["caudal_l_min"] is not None else None,
        "dist_m": float(round(best_d or 0.0, 2)),
    }


def get_active_incident_for_truck(camion_id: str) -> Optional[Dict[str, Any]]:
    cam_id = _safe_str(camion_id)
    if not cam_id:
        return None

    conn = db()
    cur = conn.cursor()

    row = cur.execute(
        """
        SELECT DISTINCT i.*
        FROM incidents i
        LEFT JOIN incident_assignments ia
            ON ia.incidencia_id = i.incidencia_id
        WHERE (
            i.assigned_camion_id = ?
            OR ia.camion_id = ?
        )
        AND lower(i.estado) NOT IN ('resuelta','solucionada','cerrada','cerrado')
        ORDER BY i.ts DESC
        LIMIT 1
        """,
        (cam_id, cam_id),
    ).fetchone()

    conn.close()

    if not row:
        return None

    return {
        "incidencia_id": row["incidencia_id"],
        "tipo": row["tipo"],
        "prioridad": row["prioridad"],
        "estado": row["estado"],
        "descripcion": row["descripcion"],
        "timestamp": row["ts"],
        "lat": float(row["lat"]) if row["lat"] is not None else None,
        "lon": float(row["lon"]) if row["lon"] is not None else None,
        "dest_lat": float(row["lat"]) if row["lat"] is not None else None,
        "dest_lon": float(row["lon"]) if row["lon"] is not None else None,
        "source": row["source"],
        "assigned_camion_id": row["assigned_camion_id"],
        "eta_s": row["eta_s"],
        "assigned_ts": row["assigned_ts"],
        "fire_total": row["fire_total"],
        "fire_remaining": row["fire_remaining"],
        "work_total": row["work_total"],
        "work_remaining": row["work_remaining"],
    }


def get_nearest_gas_station(lat: float, lon: float) -> Optional[Dict[str, Any]]:
    conn = db()
    cur = conn.cursor()
    rows = cur.execute(
        "SELECT gasolinera_id, nombre, lat, lon FROM gas_stations WHERE lat IS NOT NULL AND lon IS NOT NULL"
    ).fetchall()
    conn.close()

    if not rows:
        return None

    best = None
    best_d = None

    for r in rows:
        d = float(haversine_m(float(lat), float(lon), float(r["lat"]), float(r["lon"])))
        if best_d is None or d < best_d:
            best_d = d
            best = r

    if best is None:
        return None

    return {
        "gasolinera_id": best["gasolinera_id"],
        "nombre": best["nombre"],
        "lat": float(best["lat"]),
        "lon": float(best["lon"]),
        "dist_m": float(round(best_d or 0.0, 2)),
    }


def update_incident_fire(incidencia_id: str, fire_remaining: float) -> None:
    conn = db()
    cur = conn.cursor()
    cur.execute(
        "UPDATE incidents SET fire_remaining = ? WHERE incidencia_id = ?",
        (float(fire_remaining), str(incidencia_id)),
    )
    conn.commit()
    conn.close()
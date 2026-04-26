from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

PROJECT_DIR = Path(__file__).resolve().parents[2]
DB_PATH = PROJECT_DIR / "twin.db"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_kafka_twin_tables() -> None:
    conn = db()
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS telemetry_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            camion_id TEXT NOT NULL,
            ts TEXT NOT NULL,
            lat REAL NOT NULL,
            lon REAL NOT NULL,
            agua_pct INTEGER,
            velocidad_kmh REAL,
            combustible_pct INTEGER,
            estado_vehiculo TEXT,
            tipo_camion TEXT,
            base_id TEXT,
            source TEXT,
            snap_dist_m REAL
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS truck_state (
            camion_id TEXT PRIMARY KEY,
            ts TEXT NOT NULL,
            lat REAL NOT NULL,
            lon REAL NOT NULL,
            agua_pct INTEGER,
            velocidad_kmh REAL,
            combustible_pct INTEGER,
            estado_vehiculo TEXT,
            tipo_camion TEXT,
            base_id TEXT,
            source TEXT,
            snap_dist_m REAL
        )
        """
    )

    conn.commit()
    conn.close()


def vehicle_to_state_payload(vehicle: Dict[str, Any]) -> Dict[str, Any]:
    level = vehicle.get("fuel_level", vehicle.get("battery_level", 1))
    combustible_pct = int(float(level) * 100) if level is not None else None

    return {
        "camion_id": vehicle["id"],
        "timestamp": utc_now(),
        "lat": float(vehicle["latitude"]),
        "lon": float(vehicle["longitude"]),
        "agua_pct": 100 if vehicle.get("service") == "fire" else None,
        "velocidad_kmh": 0,
        "combustible_pct": combustible_pct,
        "estado_vehiculo": "libre" if vehicle.get("status") == "idle" else vehicle.get("status"),
        "tipo_camion": vehicle.get("type"),
        "base_id": vehicle.get("base_id"),
        "source": "kafka_seed",
        "snap_dist_m": None,
    }


def upsert_vehicle_state(payload: Dict[str, Any], insert_event: bool = True) -> None:
    conn = db()
    cur = conn.cursor()

    camion_id = str(payload["camion_id"])
    ts = str(payload.get("timestamp") or payload.get("ts") or utc_now())
    lat = float(payload["lat"])
    lon = float(payload["lon"])

    agua_pct = payload.get("agua_pct")
    velocidad_kmh = payload.get("velocidad_kmh")
    combustible_pct = payload.get("combustible_pct")
    estado_vehiculo = payload.get("estado_vehiculo")
    tipo_camion = payload.get("tipo_camion")
    base_id = payload.get("base_id")
    source = payload.get("source")
    snap_dist_m = payload.get("snap_dist_m")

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

    conn.commit()
    conn.close()


def seed_vehicles_from_json(vehicles_payload: Dict[str, Any]) -> None:
    init_kafka_twin_tables()

    for vehicle in vehicles_payload.get("vehicles", []):
        payload = vehicle_to_state_payload(vehicle)
        upsert_vehicle_state(payload, insert_event=False)


def get_vehicle_state() -> Dict[str, Any]:
    init_kafka_twin_tables()

    conn = db()
    cur = conn.cursor()
    rows = cur.execute("SELECT * FROM truck_state ORDER BY camion_id").fetchall()
    conn.close()

    return {"ok": True, "data": [dict(row) for row in rows]}
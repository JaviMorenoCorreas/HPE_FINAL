from __future__ import annotations

import asyncio
import json
import math
import random
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict

from .state import KafkaMapState
from .ws_manager import WSManager
from pathlib import Path

from .digital_twin_store import upsert_vehicle_state

KAFKA_BOOTSTRAP_SERVERS = ["10.10.48.30:9092"]
INPUT_TOPICS = ["aruba.events", "aruba.weather"]

TEAM_ID = "cyberqueens"
TEAM_TOPIC = "aruba.team.cyberqueens"
TELEMETRY_INTERVAL_SECONDS = 5

KAFKA_SECURITY_CONFIG = {
    "security_protocol": "SASL_PLAINTEXT",
    "sasl_mechanism": "SCRAM-SHA-256",
    "sasl_plain_username": "cyberqueens",
    "sasl_plain_password": "2c5233ea9ba57233a407c5a3c1343ea3",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, value))


def make_fleet_telemetry(
    vehicle_id: str,
    vehicle_type: str,
    unit_name: str,
    lat: float,
    lon: float,
    speed_kmh: float,
    heading: float,
) -> Dict[str, Any]:
    return {
        "schema_version": "1.0.0",
        "message_type": "fleet_telemetry",
        "team_id": TEAM_ID,
        "sent_at": utc_now(),
        "vehicle": {
            "vehicle_id": vehicle_id,
            "vehicle_type": vehicle_type,
            "unit_name": unit_name,
        },
        "telemetry": {
            "position": {
                "lat": round(clamp(lat, -90, 90), 6),
                "lon": round(clamp(lon, -180, 180), 6),
            },
            "speed": {
                "value": round(max(0, speed_kmh), 2),
                "unit": "kmh",
            },
            "heading": round(heading % 360, 2),
        },
        "operational_status": {
            "state": "patrolling",
            "availability": "available",
            "priority": None,
        },
        "incident": None,
        "costs": None,
        "specialty_data": {},
        "metadata": {
            "trace_id": str(uuid.uuid4()),
            "producer": "mapa_kafka_telemetry_simulator",
        },
    }


def start_kafka_consumer(loop: asyncio.AbstractEventLoop, state: KafkaMapState, ws: WSManager) -> None:
    def run() -> None:
        try:
            from kafka import KafkaConsumer
        except Exception as exc:
            print(f"[kafka] No se pudo importar kafka-python: {exc}")
            return

        while True:
            try:
                consumer = KafkaConsumer(
                    "aruba.events",
                    "aruba.weather",
                    bootstrap_servers=KAFKA_BOOTSTRAP_SERVERS,
                    group_id=f"debug-{uuid.uuid4()}",
                    auto_offset_reset="latest",
                    enable_auto_commit=False,
                    request_timeout_ms=30000,
                    session_timeout_ms=10000,
                    consumer_timeout_ms=20000,
                    value_deserializer=lambda m: json.loads(m.decode("utf-8")),
                    **KAFKA_SECURITY_CONFIG,
                )

                print(f"[kafka] Consumidor conectado a {INPUT_TOPICS}")

                for message in consumer:
                    data = message.value

                    if message.topic == "aruba.events":
                        future = asyncio.run_coroutine_threadsafe(state.add_event(data), loop)
                    else:
                        future = asyncio.run_coroutine_threadsafe(state.add_weather(data), loop)

                    payload = future.result(timeout=5)
                    asyncio.run_coroutine_threadsafe(ws.broadcast(payload), loop)

            except Exception as exc:
                print(f"[kafka] Error en consumidor: {exc}. Reintentando en 5s")
                time.sleep(5)

    threading.Thread(target=run, daemon=True).start()


def start_demo_telemetry_producer(enabled: bool = True) -> None:
    if not enabled:
        print("[kafka] Productor de telemetria demo desactivado")
        return

    def run() -> None:
        try:
            from kafka import KafkaProducer
        except Exception as exc:
            print(f"[kafka] No se pudo importar kafka-python: {exc}")
            return

        vehicles_path = Path(__file__).resolve().parent / "vehicles.json"

        with open(vehicles_path, encoding="utf-8") as f:
            data = json.load(f)

        vehicles = data["vehicles"]

        for vehicle in vehicles:
            vehicle["angle"] = random.uniform(0, 2 * math.pi)

        while True:
            producer = None

            try:
                producer = KafkaProducer(
                    bootstrap_servers=KAFKA_BOOTSTRAP_SERVERS,
                    value_serializer=lambda v: json.dumps(v).encode("utf-8"),
                    **KAFKA_SECURITY_CONFIG,
                )

                print(f"[kafka] Productor conectado a {TEAM_TOPIC}")

                while True:
                    for vehicle in vehicles:
                        vehicle["angle"] = (vehicle["angle"] + random.uniform(0.02, 0.08)) % (2 * math.pi)

                        vehicle["latitude"] += random.uniform(-0.0005, 0.0005)
                        vehicle["longitude"] += random.uniform(-0.0005, 0.0005)

                        speed_kmh = random.uniform(10, 65)
                        heading = math.degrees(vehicle["angle"]) % 360

                        msg = make_fleet_telemetry(
                            vehicle_id=vehicle["id"],
                            vehicle_type=vehicle["type"],
                            unit_name=vehicle["id"],
                            lat=vehicle["latitude"],
                            lon=vehicle["longitude"],
                            speed_kmh=speed_kmh,
                            heading=heading,
                        )

                        producer.send(TEAM_TOPIC, msg)

                        upsert_vehicle_state(
                            {
                                "camion_id": vehicle["id"],
                                "timestamp": msg["sent_at"],
                                "lat": msg["telemetry"]["position"]["lat"],
                                "lon": msg["telemetry"]["position"]["lon"],
                                "velocidad_kmh": msg["telemetry"]["speed"]["value"],
                                "estado_vehiculo": "libre",
                                "tipo_camion": vehicle["type"],
                                "base_id": vehicle.get("base_id"),
                                "source": "kafka_telemetry",
                            },
                            insert_event=True,
                        )

                        print(
                            "[kafka] Telemetria enviada "
                            f"{vehicle['id']} "
                            f"lat={msg['telemetry']['position']['lat']} "
                            f"lon={msg['telemetry']['position']['lon']}"
                        )

                    producer.flush()
                    time.sleep(TELEMETRY_INTERVAL_SECONDS)

            except Exception as exc:
                if producer is not None:
                    try:
                        producer.close()
                    except Exception:
                        pass

                print(f"[kafka] Error en productor: {exc}. Reintentando en 5s")
                time.sleep(5)

    threading.Thread(target=run, daemon=True).start()
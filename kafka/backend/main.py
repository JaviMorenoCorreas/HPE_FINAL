from __future__ import annotations

import os
from typing import Any, Dict, List

import requests
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from .kafka_bridge import start_demo_telemetry_producer, start_kafka_consumer
from .state import KafkaMapState
from .ws_manager import WSManager
import json

from .digital_twin_store import get_vehicle_state, init_kafka_twin_tables, seed_vehicles_from_json

ARUBA_INVENTORY_BASE = "http://10.10.48.30:8080"

app = FastAPI(title="Mapa Kafka Aruba", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

state = KafkaMapState()
ws_manager = WSManager(state)


def extract_items(payload: Any) -> List[Dict[str, Any]]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for key in ("data", "items", "results", "stations", "pois", "roads"):
            value = payload.get(key)
            if isinstance(value, list):
                return [x for x in value if isinstance(x, dict)]
    return []

init_kafka_twin_tables()

@app.on_event("startup")
async def startup() -> None:
    import asyncio

    init_kafka_twin_tables()

    with open("backend/vehicles.json", encoding="utf-8") as f:
        data = json.load(f)

    seed_vehicles_from_json(data)

    loop = asyncio.get_running_loop()
    start_kafka_consumer(loop, state, ws_manager)

    enabled = os.getenv("KAFKA_DEMO_PRODUCER", "true").lower() not in {"0", "false", "no"}
    start_demo_telemetry_producer(enabled=enabled)


@app.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok", "service": "mapa-kafka"}


@app.get("/kafka/snapshot")
async def kafka_snapshot() -> Dict[str, Any]:
    return await state.snapshot()


@app.get("/inventory/stations")
def inventory_stations() -> Dict[str, Any]:
    response = requests.get(f"{ARUBA_INVENTORY_BASE}/api/v1/stations", timeout=10)
    response.raise_for_status()
    payload = response.json()
    return {"items": extract_items(payload), "raw": payload}


@app.get("/inventory/pois")
def inventory_pois() -> Dict[str, Any]:
    response = requests.get(f"{ARUBA_INVENTORY_BASE}/api/v1/pois", params={"limit": 300}, timeout=10)
    response.raise_for_status()
    payload = response.json()
    return {"items": extract_items(payload), "raw": payload}

@app.get("/kafka/vehicles")
def kafka_vehicles() -> Dict[str, Any]:
    return get_vehicle_state()

@app.websocket("/ws/kafka")
async def kafka_ws(ws: WebSocket) -> None:
    await ws_manager.connect(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(ws)

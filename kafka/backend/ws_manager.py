from __future__ import annotations

import json
from typing import Any, Dict, Set

from fastapi import WebSocket

from .state import KafkaMapState


class WSManager:
    def __init__(self, state: KafkaMapState) -> None:
        self.state = state
        self.clients: Set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)
        await ws.send_text(json.dumps(await self.state.snapshot()))

    def disconnect(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    async def broadcast(self, payload: Dict[str, Any]) -> None:
        if not self.clients:
            return

        message = json.dumps(payload)
        dead_clients = []
        for ws in list(self.clients):
            try:
                await ws.send_text(message)
            except Exception:
                dead_clients.append(ws)

        for ws in dead_clients:
            self.disconnect(ws)

'''
Definir la clase WSManager para gestionar las conexiones WebSocket, incluyendo métodos para conectar, desconectar
y enviar mensajes a todos los clientes conectados.
'''

import json
from typing import Any, Dict, List

from fastapi import WebSocket

class WSManager:
    def __init__(self) -> None:
        self.clients: List[WebSocket] = []

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.append(ws)

    def disconnect(self, ws: WebSocket) -> None:
        if ws in self.clients:
            self.clients.remove(ws)

    async def broadcast(self, message: Dict[str, Any]) -> None:
        dead: List[WebSocket] = []
        payload = json.dumps(message, ensure_ascii=False)
        for ws in self.clients:
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)

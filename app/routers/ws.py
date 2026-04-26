import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.db.queries import get_state, list_incidents

router = APIRouter()

@router.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    from app.main import ws_manager  # import tardio para evitar circular

    await ws_manager.connect(ws)
    try:
        snapshot = get_state()
        await ws.send_text(json.dumps({"type": "snapshot", "data": snapshot["data"]}, ensure_ascii=False))

        inc = list_incidents(active_only=False, limit=500)
        await ws.send_text(json.dumps({"type": "incidents_snapshot", "data": inc["data"]}, ensure_ascii=False))

        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(ws)
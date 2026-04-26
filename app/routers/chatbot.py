from typing import Any, Dict

from fastapi import APIRouter, Body

from app.services.chatbot_service import process_chat_message

router = APIRouter()


@router.post("/chat/citizen")
async def chat_citizen(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    from app.main import ws_manager

    message = str(payload.get("message", ""))
    result = await process_chat_message(message, ws_manager, bot="citizen")

    return {
        "ok": result.get("ok"),
        "intent": result.get("intent"),
        "reply": result.get("reply")
    }


@router.post("/chat/operator")
async def chat_operator(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    from app.main import ws_manager

    message = str(payload.get("message", ""))
    result = await process_chat_message(message, ws_manager, bot="operator")

    return {
        "ok": result.get("ok"),
        "intent": result.get("intent"),
        "reply": result.get("reply")
    }


@router.post("/chat")
async def chat(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    from app.main import ws_manager

    message = str(payload.get("message", ""))
    return await process_chat_message(message, ws_manager, bot="citizen")
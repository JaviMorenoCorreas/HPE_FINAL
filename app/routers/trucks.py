from typing import Any, Dict, Optional

from fastapi import APIRouter

from app.db.queries import get_trucks, get_state, get_events

router = APIRouter()

@router.get("/trucks")
def list_trucks() -> Dict[str, Any]:
    return get_trucks()

@router.get("/state")
def state(camion_id: Optional[str] = None) -> Dict[str, Any]:
    return get_state(camion_id=camion_id)

@router.get("/events")
def events(camion_id: Optional[str] = None, limit: int = 500) -> Dict[str, Any]:
    return get_events(camion_id=camion_id, limit=limit)
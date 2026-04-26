from typing import Any, Dict
from fastapi import APIRouter

from app.db.queries import get_bases

router = APIRouter()

@router.get("/bases")
def list_bases() -> Dict[str, Any]:
    return get_bases()
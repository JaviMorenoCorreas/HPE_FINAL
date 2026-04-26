import json
from pathlib import Path

from fastapi import APIRouter, HTTPException


router = APIRouter()

BASE_DIR = Path(__file__).resolve().parents[2]
RAW_API_DIR = BASE_DIR / "data" / "raw" / "apis"


def load_json(path: Path):
    if not path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"File not found: {path}"
        )

    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


@router.get("/weather-stations")
async def get_weather_stations():
    return load_json(RAW_API_DIR / "weather_stations.json")


@router.get("/weather-stations/{station_id}/reading")
async def get_weather_station_reading(station_id: str):
    filename = f"weather_station_{station_id}_reading.json"
    return load_json(RAW_API_DIR / filename)
    
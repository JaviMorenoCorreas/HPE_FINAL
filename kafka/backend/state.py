from __future__ import annotations

import asyncio
from typing import Any, Dict, List


class KafkaMapState:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self.events: List[Dict[str, Any]] = []
        self.weather_by_station: Dict[str, Dict[str, Any]] = {}
        self.max_events = 300

    async def add_event(self, event: Dict[str, Any]) -> Dict[str, Any]:
        async with self._lock:
            self.events.insert(0, event)
            self.events = self.events[: self.max_events]
        return {"type": "event", "data": event}

    async def add_weather(self, weather: Dict[str, Any]) -> Dict[str, Any]:
        station_id = str(weather.get("station_id", "unknown"))
        async with self._lock:
            self.weather_by_station[station_id] = weather
        return {"type": "weather", "data": weather}

    async def snapshot(self) -> Dict[str, Any]:
        async with self._lock:
            return {
                "type": "snapshot",
                "events": list(self.events),
                "weather": list(self.weather_by_station.values()),
            }

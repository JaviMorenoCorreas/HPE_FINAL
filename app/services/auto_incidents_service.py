import asyncio
import random
from datetime import datetime
from typing import Any, Dict, Optional

from app.services.incidents_service import create_incident
from app.ws.manager import WSManager


TIPOS = ["incendio", "accidente", "inundacion", "rescate", "otros"]
PRIORIDADES = ["baja", "media", "alta"]

DESCS = {
    "incendio": [
        "Humo visible en la zona.",
        "Aviso por olor a quemado.",
        "Fuego en contenedor urbano.",
    ],
    "accidente": [
        "Colisión con posible herido.",
        "Vehículo inmovilizado en la vía.",
        "Accidente reportado por ciudadano.",
    ],
    "inundacion": [
        "Acumulación de agua en calzada.",
        "Entrada de agua en sótano.",
        "Balsa de agua tras lluvia intensa.",
    ],
    "rescate": [
        "Persona atrapada en ascensor.",
        "Asistencia en altura.",
        "Aviso de rescate urbano.",
    ],
    "otros": [
        "Aviso general no clasificado.",
        "Petición preventiva de revisión.",
        "Incidencia detectada por sistema.",
    ],
}

# Área aproximada de Madrid: (north, west, south, east)
DEFAULT_AREA = (40.52, -3.82, 40.33, -3.55)


class AutoIncidentsService:
    def __init__(self) -> None:
        self._enabled: bool = False
        self._task: Optional[asyncio.Task] = None
        self._interval_s: float = 20.0
        self._jitter_s: float = 8.0
        self._max_active: int = 6
        self._area = DEFAULT_AREA

    def is_running(self) -> bool:
        return self._enabled and self._task is not None and not self._task.done()

    def status(self) -> Dict[str, Any]:
        return {
            "enabled": self._enabled,
            "running": self.is_running(),
            "interval_s": self._interval_s,
            "jitter_s": self._jitter_s,
            "max_active": self._max_active,
            "area": self._area,
        }

    def _rand_latlon(self) -> Dict[str, float]:
        north, west, south, east = self._area
        lat = random.uniform(float(south), float(north))
        lon = random.uniform(float(west), float(east))
        return {"lat": lat, "lon": lon}

    def _build_payload(self) -> Dict[str, Any]:
        tipo = random.choice(TIPOS)
        pr = random.choices(PRIORIDADES, weights=[0.25, 0.55, 0.20], k=1)[0]
        desc = random.choice(DESCS.get(tipo, ["Incidencia detectada."]))
        p = self._rand_latlon()

        return {
            "tipo": tipo,
            "prioridad": pr,
            "estado": "abierta",
            "descripcion": desc,
            "timestamp": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
            "lat": float(p["lat"]),
            "lon": float(p["lon"]),
            "source": "auto",
        }

    async def _count_active_incidents(self) -> int:
        # Import tardío para evitar imports circulares
        from app.db.queries import list_incidents
        j = list_incidents(active_only=True, limit=1000)
        return len(j.get("data") or [])

    async def _loop(self, ws_manager: WSManager) -> None:
        try:
            while self._enabled:
                try:
                    active_count = await self._count_active_incidents()

                    if active_count < int(self._max_active):
                        payload = self._build_payload()
                        await create_incident(payload, ws_manager)

                except Exception as e:
                    print("AUTO_INCIDENTS loop error:", e)

                wait_s = max(2.0, float(self._interval_s) + random.uniform(-float(self._jitter_s), float(self._jitter_s)))
                await asyncio.sleep(wait_s)

        except asyncio.CancelledError:
            pass
        finally:
            self._task = None

    def start(
        self,
        ws_manager: WSManager,
        interval_s: Optional[float] = None,
        jitter_s: Optional[float] = None,
        max_active: Optional[int] = None,
    ) -> Dict[str, Any]:
        if interval_s is not None:
            self._interval_s = max(3.0, float(interval_s))
        if jitter_s is not None:
            self._jitter_s = max(0.0, float(jitter_s))
        if max_active is not None:
            self._max_active = max(1, int(max_active))

        if self.is_running():
            return {"ok": True, "status": self.status(), "message": "Ya estaba activo"}

        self._enabled = True
        self._task = asyncio.create_task(self._loop(ws_manager))
        return {"ok": True, "status": self.status(), "message": "Auto-incidencias activadas"}

    def stop(self) -> Dict[str, Any]:
        self._enabled = False

        if self._task and not self._task.done():
            self._task.cancel()

        self._task = None
        return {"ok": True, "status": self.status(), "message": "Auto-incidencias desactivadas"}


auto_incidents_service = AutoIncidentsService()
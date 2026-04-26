import re
from datetime import datetime
from typing import Any, Dict, Optional, Tuple
import unicodedata

from app.db.queries import get_bases, get_state, list_incidents
from app.services.incidents_service import create_incident
from app.services.intent_service import detect_intent


ARUBA_PLACES = {
    "oranjestad": (12.5196, -70.0371),
    "noord": (12.5686, -70.0417),
    "san nicolas": (12.4362, -69.9071),
    "savaneta": (12.4503, -69.9381),
    "paradera": (12.5351, -69.9989),
    "santa cruz": (12.5116, -69.9870),
}


def _normalize(message: str) -> str:
    text = str(message or "").lower().strip()
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return text


def _extract_location(message: str) -> Optional[Tuple[float, float, str]]:
    msg = _normalize(message)

    nums = re.findall(r"-?\d+(?:\.\d+)?", msg)

    if len(nums) >= 2:
        lat = float(nums[0])
        lon = float(nums[1])

        if -90 <= lat <= 90 and -180 <= lon <= 180:
            return lat, lon, "coordenadas"

    for place, coords in ARUBA_PLACES.items():
        if place in msg:
            lat, lon = coords
            return lat, lon, place.title()

    return None


def _classify_incident(message: str) -> Dict[str, Any]:
    msg = _normalize(message)

    tipo = "otros"
    prioridad = "media"
    vehiculo_recomendado = "camion_bomberos"
    motivo = "Aviso ciudadano registrado para revisión operativa."

    fire_words = [
        "fuego", "incendio", "humo", "quemando", "llamas",
        "explosion", "explosión", "gas", "chispa",
        "corto circuito", "cortocircuito",
    ]

    accident_words = [
        "accidente", "choque", "colision", "colisión", "atropello",
        "vuelco", "carretera", "vehiculo", "vehículo", "moto", "coche",
    ]

    rescue_words = [
        "atrapado", "atrapada", "rescate", "derrumbe",
        "persona encerrada", "ascensor", "caida", "caída",
    ]

    flood_words = [
        "inundacion", "inundación", "agua", "lluvia",
        "desbordado", "fuga de agua", "calle inundada",
    ]

    high_words = [
        "grave", "urgente", "mucho", "muchas", "heridos", "herido",
        "personas dentro", "niños", "ancianos", "explosion", "explosión",
        "peligro", "rapido", "rápido", "emergencia", "alta",
    ]

    low_words = [
        "leve", "pequeño", "pequeno", "controlado",
        "sin heridos", "poco", "baja",
    ]

    if any(w in msg for w in fire_words):
        tipo = "incendio"
        motivo = "Se detectan palabras relacionadas con fuego, humo o explosión."

    elif any(w in msg for w in accident_words):
        tipo = "accidente"
        motivo = "Se detecta un accidente donde bomberos pueden intervenir por rescate o seguridad."

    elif any(w in msg for w in rescue_words):
        tipo = "rescate"
        motivo = "Se detecta una situación de rescate o persona atrapada."

    elif any(w in msg for w in flood_words):
        tipo = "inundacion"
        motivo = "Se detecta una incidencia relacionada con agua o inundación."

    if any(w in msg for w in high_words):
        prioridad = "alta"
    elif any(w in msg for w in low_words):
        prioridad = "baja"

    if tipo == "incendio" and any(
        w in msg
        for w in [
            "edificio", "casa", "hotel", "gas",
            "explosion", "explosión", "personas dentro",
        ]
    ):
        prioridad = "alta"

    if tipo == "accidente" and any(
        w in msg for w in ["herido", "heridos", "atrapado", "atrapada", "vuelco"]
    ):
        prioridad = "alta"

    return {
        "tipo": tipo,
        "prioridad": prioridad,
        "vehiculo_recomendado": vehiculo_recomendado,
        "motivo": motivo,
    }


async def _create_citizen_incident(message: str, ws_manager=None) -> Dict[str, Any]:
    location = _extract_location(message)

    if location is None:
        return {
            "ok": False,
            "intent": "citizen_create_incident",
            "action": "missing_location",
            "reply": (
                "Puedo crear la incidencia, pero necesito la ubicación. "
                "Ejemplo: 'Hay humo en Oranjestad' o "
                "'Hay un accidente grave en 12.5196, -70.0371'."
            ),
        }

    lat, lon, location_name = location
    classification = _classify_incident(message)

    payload = {
        "tipo": classification["tipo"],
        "prioridad": classification["prioridad"],
        "estado": "abierta",
        "lat": lat,
        "lon": lon,
        "descripcion": message,
        "source": "chatbot_ciudadano",
        "timestamp": datetime.utcnow().isoformat(),
    }

    result = await create_incident(payload, ws_manager)

    if not result.get("ok"):
        return {
            "ok": False,
            "intent": "citizen_create_incident",
            "action": "create_incident_failed",
            "reply": "He entendido la incidencia, pero no se ha podido crear en el sistema.",
            "classification": classification,
            "data": result,
        }

    inc = result.get("data", {})

    return {
        "ok": True,
        "intent": "citizen_create_incident",
        "action": "incident_created",
        "reply": (
            "Incidencia creada correctamente desde el aviso ciudadano.\n"
            f"ID: {inc.get('incidencia_id')}\n"
            f"Tipo detectado: {classification['tipo']}\n"
            f"Prioridad detectada: {classification['prioridad']}\n"
            f"Vehículo recomendado: {classification['vehiculo_recomendado']}\n"
            f"Ubicación: {location_name} ({lat}, {lon})\n"
            f"Motivo: {classification['motivo']}"
        ),
        "classification": classification,
        "incident": inc,
        "data": result,
    }


def _get_trucks_from_state():
    data = get_state()
    trucks = data.get("data", data) if isinstance(data, dict) else data

    if isinstance(trucks, dict):
        trucks = trucks.get("items", [])

    if trucks is None:
        trucks = []

    return trucks


def _get_operator_truck_status(mode: str) -> Dict[str, Any]:
    trucks = _get_trucks_from_state()

    if not trucks:
        return {
            "ok": True,
            "intent": "operator_status",
            "reply": "No hay camiones registrados actualmente.",
            "data": [],
        }

    rows = []

    for t in trucks:
        camion_id = t.get("camion_id", "-")
        tipo = t.get("tipo_camion", "-")
        base = t.get("base_id", "-")
        estado = str(t.get("estado_vehiculo", "-")).lower().strip()
        agua = t.get("agua_pct", t.get("agua_pct_max", "-"))
        combustible = t.get("combustible_pct", t.get("combustible_pct_max", "-"))
        velocidad = t.get("velocidad_kmh", "-")
        lat = t.get("lat", "-")
        lon = t.get("lon", "-")
        timestamp = t.get("timestamp", t.get("ultima_actualizacion", "-"))

        if mode == "libres":
            if estado in ["ocupado", "ocupada", "en_servicio", "en servicio"]:
                continue
            rows.append(f"- Camión {camion_id} | Tipo: {tipo}")

        elif mode == "ocupados":
            if estado not in ["ocupado", "ocupada", "en_servicio", "en servicio"]:
                continue
            rows.append(f"- Camión {camion_id} | Tipo: {tipo}")

        elif mode == "agua":
            rows.append(f"- Camión {camion_id} | Agua disponible: {agua} L")

        elif mode == "combustible":
            rows.append(f"- Camión {camion_id} | Combustible disponible: {combustible}%")

        elif mode == "ubicacion":
            rows.append(f"- Camión {camion_id} | Ubicación: {lat}, {lon}")

        else:
            rows.append(
                f"- Camión {camion_id} | Tipo: {tipo} | Base: {base} | "
                f"Estado: {estado} | Agua: {agua} L | Combustible: {combustible}% | "
                f"Velocidad: {velocidad} km/h | Posición: {lat}, {lon} | "
                f"Última actualización: {timestamp}"
            )

    if not rows:
        return {
            "ok": True,
            "intent": "operator_status",
            "reply": "No he encontrado camiones que cumplan esa condición.",
            "data": [],
        }

    titles = {
        "libres": "Camiones libres:",
        "ocupados": "Camiones ocupados:",
        "agua": "Agua disponible por camión:",
        "combustible": "Combustible disponible por camión:",
        "ubicacion": "Ubicación de los camiones:",
        "general": "Estado físico general de los camiones:",
    }

    return {
        "ok": True,
        "intent": "operator_status",
        "action": f"operator_{mode}",
        "reply": titles.get(mode, titles["general"]) + "\n" + "\n".join(rows),
        "data": trucks,
    }


def _list_active_incidents() -> Dict[str, Any]:
    data = list_incidents(active_only=True, limit=100)
    items = data.get("items", data if isinstance(data, list) else [])

    if not items:
        return {
            "ok": True,
            "intent": "list_incidents",
            "reply": "No hay incidencias activas ahora mismo.",
            "data": data,
        }

    lines = []
    for inc in items:
        lines.append(
            f"- {inc.get('incidencia_id')} | "
            f"{inc.get('tipo')} | "
            f"{inc.get('prioridad')} | "
            f"{inc.get('estado')}"
        )

    return {
        "ok": True,
        "intent": "list_incidents",
        "reply": "Incidencias activas:\n" + "\n".join(lines),
        "data": data,
    }


def _list_bases() -> Dict[str, Any]:
    data = get_bases()

    return {
        "ok": True,
        "intent": "list_bases",
        "reply": "Estas son las bases registradas en Nexora.",
        "data": data,
    }


async def process_chat_message(
    message: str,
    ws_manager=None,
    bot: str = "citizen",
) -> Dict[str, Any]:
    msg = _normalize(message)

    if not msg:
        return {
            "ok": False,
            "intent": "empty",
            "reply": "Escribe qué necesitas consultar o qué incidencia quieres reportar.",
        }

    intent = detect_intent(message, bot=bot)

    if bot == "operator":
        if intent == "operator_trucks_available":
            return _get_operator_truck_status("libres")

        if intent == "operator_trucks_occupied":
            return _get_operator_truck_status("ocupados")

        if intent == "operator_truck_water":
            return _get_operator_truck_status("agua")

        if intent == "operator_truck_fuel":
            return _get_operator_truck_status("combustible")

        if intent == "operator_truck_location":
            return _get_operator_truck_status("ubicacion")

        if intent == "operator_general_status":
            return _get_operator_truck_status("general")

        if "incidencia" in msg and (
            "lista" in msg or "ver" in msg or "mostrar" in msg or "activas" in msg
        ):
            return _list_active_incidents()

        if "base" in msg or "bases" in msg:
            return _list_bases()

        return {
            "ok": True,
            "intent": "operator_help",
            "reply": (
                "Modo operador. Puedes pedir:\n"
                "- Camiones libres\n"
                "- Camiones ocupados\n"
                "- Agua de los camiones\n"
                "- Combustible de los camiones\n"
                "- Ubicación de los camiones\n"
                "- Estado físico de todos los sistemas\n"
                "- Incidencias activas\n"
                "- Bases"
            ),
        }

    if bot == "citizen":
        if intent == "citizen_create_incident":
            return await _create_citizen_incident(message, ws_manager)

        return {
            "ok": True,
            "intent": "citizen_help",
            "reply": (
                "Modo ciudadano. Puedes reportar una emergencia escribiendo qué ocurre y dónde.\n"
                "Ejemplos:\n"
                "- Hay humo en Oranjestad\n"
                "- Ha habido un accidente grave en Noord\n"
                "- Hay una persona atrapada en San Nicolas\n"
                "- Hay fuego en 12.5196, -70.0371"
            ),
        }

    return {
        "ok": False,
        "intent": "invalid_bot",
        "reply": "Modo de chatbot no válido. Usa citizen u operator.",
    }
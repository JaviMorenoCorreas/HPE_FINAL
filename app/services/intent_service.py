from sentence_transformers import SentenceTransformer
import numpy as np


model = SentenceTransformer("paraphrase-multilingual-MiniLM-L12-v2")


INTENTS = [
    {
        "bot": "citizen",
        "intent": "citizen_create_incident",
        "examples": [
            "hay un incendio",
            "veo humo",
            "hay fuego",
            "ha habido un accidente",
            "hay una persona atrapada",
            "hay una inundacion",
            "hay una inundación",
            "necesito ayuda",
            "quiero reportar una emergencia",
            "ha pasado algo grave",
            "hay una fuga de gas",
            "hay una explosion",
            "hay una explosión",
        ],
    },
    {
        "bot": "operator",
        "intent": "operator_trucks_available",
        "examples": [
            "camiones libres",
            "camiones disponibles",
            "vehiculos disponibles",
            "vehículos disponibles",
            "unidades libres",
            "unidades disponibles",
            "camiones que no estan ocupados",
            "camiones que no están ocupados",
            "recursos disponibles",
        ],
    },
    {
        "bot": "operator",
        "intent": "operator_trucks_occupied",
        "examples": [
            "camiones ocupados",
            "vehiculos ocupados",
            "vehículos ocupados",
            "unidades ocupadas",
            "camiones en servicio",
            "recursos ocupados",
        ],
    },
    {
        "bot": "operator",
        "intent": "operator_truck_water",
        "examples": [
            "agua de los camiones",
            "carga de agua",
            "nivel de agua",
            "agua disponible",
            "cuanta agua tiene cada camion",
            "cuánta agua tiene cada camión",
        ],
    },
    {
        "bot": "operator",
        "intent": "operator_truck_fuel",
        "examples": [
            "gasolina de los camiones",
            "combustible de los camiones",
            "nivel de combustible",
            "combustible disponible",
            "cuanta gasolina tiene cada camion",
            "cuánto combustible tiene cada camión",
        ],
    },
    {
        "bot": "operator",
        "intent": "operator_truck_location",
        "examples": [
            "ubicacion de los camiones",
            "ubicación de los camiones",
            "posicion de los vehiculos",
            "posición de los vehículos",
            "donde estan los camiones",
            "dónde están los camiones",
        ],
    },
    {
        "bot": "operator",
        "intent": "operator_general_status",
        "examples": [
            "estado fisico de los sistemas",
            "estado físico de los sistemas",
            "estado de todos los camiones",
            "telemetria completa",
            "telemetría completa",
            "estado general de la flota",
        ],
    },
]


examples = []
labels = []
bots = []

for item in INTENTS:
    for example in item["examples"]:
        examples.append(example)
        labels.append(item["intent"])
        bots.append(item["bot"])


example_embeddings = model.encode(examples, normalize_embeddings=True)


def detect_intent(message: str, bot: str) -> str:
    query_embedding = model.encode([message], normalize_embeddings=True)[0]
    scores = np.dot(example_embeddings, query_embedding)

    best_idx = None
    best_score = -1.0

    for idx, score in enumerate(scores):
        if bots[idx] != bot:
            continue

        if float(score) > best_score:
            best_score = float(score)
            best_idx = idx

    if best_idx is None:
        return "unknown"

    if best_score < 0.45:
        return "unknown"

    return labels[best_idx]
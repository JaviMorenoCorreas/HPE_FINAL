import json
from pathlib import Path

import requests


BASE_URL = "http://10.10.48.30:17380"
OUTPUT_DIR = Path("data/raw/apis")

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def guardar_json(nombre_archivo, data):
    ruta = OUTPUT_DIR / nombre_archivo

    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

    print(f"[OK] Guardado: {ruta}")


def guardar_texto(nombre_archivo, texto):
    ruta = OUTPUT_DIR / nombre_archivo

    with open(ruta, "w", encoding="utf-8") as f:
        f.write(texto)

    print(f"[OK] Guardado: {ruta}")


def get_json(endpoint):
    url = f"{BASE_URL}{endpoint}"
    print(f"Descargando: {url}")

    response = requests.get(url, timeout=10)
    print(f"  Código HTTP: {response.status_code}")

    response.raise_for_status()
    return response.json()


def get_text(endpoint):
    url = f"{BASE_URL}{endpoint}"
    print(f"Descargando: {url}")

    response = requests.get(url, timeout=10)
    print(f"  Código HTTP: {response.status_code}")

    response.raise_for_status()
    return response.text


def extraer_id_station(station):
    posibles_claves = ["id", "station_id", "stationId", "uuid"]

    for clave in posibles_claves:
        if isinstance(station, dict) and clave in station:
            return station[clave]

    return None


def main():
    print("=== Descarga de datos reales API HPE ===")

    try:
        health = get_json("/health")
        guardar_json("hpe_health.json", health)
    except Exception as e:
        print(f"[ERROR] /health: {e}")

    try:
        openapi = get_text("/openapi.yaml")
        guardar_texto("hpe_openapi.yaml", openapi)
    except Exception as e:
        print(f"[ERROR] /openapi.yaml: {e}")

    stations = []

    try:
        stations_data = get_json("/weather-stations")
        guardar_json("weather_stations.json", stations_data)

        if isinstance(stations_data, list):
            stations = stations_data
        elif isinstance(stations_data, dict):
            for clave in ["stations", "weather_stations", "data", "items", "results"]:
                if clave in stations_data and isinstance(stations_data[clave], list):
                    stations = stations_data[clave]
                    break

    except Exception as e:
        print(f"[ERROR] /weather-stations: {e}")

    for station in stations:
        station_id = extraer_id_station(station)

        if station_id is None:
            print(f"[AVISO] No se ha encontrado ID para estación: {station}")
            continue

        try:
            reading = get_json(f"/weather-stations/{station_id}/reading")
            guardar_json(f"weather_station_{station_id}_reading.json", reading)
        except Exception as e:
            print(f"[ERROR] /weather-stations/{station_id}/reading: {e}")

    print("=== Descarga finalizada ===")


if __name__ == "__main__":
    main()
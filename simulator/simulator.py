'''
simulator.py
Nota: comentarios sin acentos, segun tu preferencia

1. Leer los CSV: Fuente repetible de los datos sin camiones reales

2. Ordenación de los evento: Simular el orden real y un flujo realista

3. Construcción del payload: Enviar los campos en el formato esperado

4. Envío http: Enviar telemetría como si fuera real

5. Control de velocidad: Simular un escenario real

6. Manejo de errores: Falta de agua, combustible...

''' 

import time
import pandas as pd
import requests
from pathlib import Path

API_URL = "http://127.0.0.1:8000/telemetry"

BASE_DIR = Path(__file__).resolve().parent
CSV_PATH = BASE_DIR / "data" / "telemetria.csv"

# 1 evento cada 0.2 segundos aprox
SPEED = 5.0

def main() -> None:
    df = pd.read_csv(CSV_PATH)

    if "timestamp" not in df.columns:
        raise ValueError("telemetria.csv debe tener columna 'timestamp'")

    df = df.sort_values(["timestamp", "camion_id"])

    rows = df.to_dict(orient="records")

    for r in rows:
        payload = {
            "camion_id": r["camion_id"],
            "base_id": r.get("base_id"),
            "timestamp": str(r["timestamp"]),
            "lat": float(r["lat"]),
            "lon": float(r["lon"]),
            "agua_pct": int(r["agua_pct"]) if pd.notna(r.get("agua_pct")) else None,
            "velocidad_kmh": float(r["velocidad_kmh"]) if pd.notna(r.get("velocidad_kmh")) else None,
            "combustible_pct": int(r["combustible_pct"]) if pd.notna(r.get("combustible_pct")) else None,
            "tipo_camion": r.get("tipo_camion"),
            "estado_vehiculo": r.get("estado_vehiculo", "libre"),
            "source": "simulator",
        }

        try:
            resp = requests.post(API_URL, json=payload, timeout=30)
            if resp.status_code != 200:
                print("Error:", resp.status_code, resp.text)
        except requests.exceptions.RequestException as e:
            print("Request failed:", e)

        time.sleep(1.0 / SPEED)

if __name__ == "__main__":
    main()
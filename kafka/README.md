# Mapa Kafka independiente

Esta carpeta esta separada del backend y frontend originales para no tocar el mapa existente.

## Que contiene

```text
kafka/
  backend/
    main.py          # FastAPI independiente
    kafka_bridge.py  # consume aruba.events/aruba.weather y publica telemetria demo
    state.py         # estado en memoria
    ws_manager.py    # WebSocket hacia el mapa
  frontend/
    mapa_kafka.html
    assets/
      app_kafka.js
      styles.css
  requirements.txt
```

## Kafka usado

- Broker: `10.10.48.30:9092`
- Consumer:
  - `aruba.events`
  - `aruba.weather`
- Producer demo:
  - `aruba.team.cyberqueens`

Si vuestro equipo no es `cyberqueens`, cambia en `backend/kafka_bridge.py`:

```python
TEAM_ID = "cyberqueens"
TEAM_TOPIC = "aruba.team.cyberqueens"
```

## Como ejecutarlo
Descargar requirements.txt en carpeta kafka: 'python -m pip install -r requirements.txt'

EN EL SSH, abrir un virtual environment $python3 -m venv venv
Una vez activado, desde la carpeta Fase2hpe/kafka, python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8010

Crea un tunel ssh desde el ordenador: ssh -L 8010:127.0.0.1:8010 cbqueens@10.10.48.24
En una terminal ejecutar en la carpeta Fase2hpe/kafka/frontend: python -m http.server 5501
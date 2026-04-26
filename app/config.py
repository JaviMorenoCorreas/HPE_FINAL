'''
Configuración de las rutas necesarias para este proyecto y de los endpoints externos que se van a usar.

'''

from pathlib import Path
import os

## Configuraión de las rutas
BASE_DIR = Path(__file__).resolve().parent # */app
PROYECT_DIR = BASE_DIR.parent # FASE2HPE

FRONTEND_DIR = PROYECT_DIR / "frontend" # *frontend

DATA_DIR = FRONTEND_DIR / "data" # */frontend/data
BASES_CSV = DATA_DIR / "bases.csv" # */frontend/data/bases.csv
TRUCKS_CSV = DATA_DIR / "camiones.csv" # */frontend/data/camiones.csv
HIDRANTS_CSV = DATA_DIR / "hidrantes.csv" # */frontend/data/hidrantes.csv
GAS_STATIONS_CSV = DATA_DIR / "gasolineras.csv" # */frontend/data/gasolineras.csv

# Database que se va a usar
DB_PATH = str(PROYECT_DIR / "twin.db") # Se almacena en: */twin.db

# Endpoints externos
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
OSRM_URL = os.getenv("OSRM_URL", "http://127.0.0.1:5000")

INCIDENT_BASE_FLOW_LPS = 50.0   # litros/segundo (prioridad media)
INCIDENT_FLOW_MULT_ALTA = 1.35
INCIDENT_FLOW_MULT_BAJA = 0.85
FIRE_EXTINGUISH_EFF = 0.90      # 0-1, cuanto del agua realmente apaga
MIN_WATER_TO_WORK_L = 50.0 
ACCIDENT_BASE_FLOW_LPS = 6.0    # litros/segundo (lavado/espuma/aseguramiento)
ACCIDENT_FLOW_MULT_ALTA = 1.15
ACCIDENT_FLOW_MULT_BAJA = 0.85
ACCIDENT_EXTINGUISH_EFF = 0.45  # el agua "reduce riesgo" mas lento que en fuego
LOW_FUEL_THRESHOLD = 15      
LOW_WATER_THRESHOLD = 20     
REFUEL_TIME_SECONDS = 30
REFILL_TIME_SECONDS = 40
SIM_TIME_SCALE = 60.0
SIM_DT_S = 1.0 
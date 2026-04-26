'''
Inicializar algunos de los comportamientos de la base de datos, como cargar datos iniciales o validar ciertas condiciones.
'''

from app.db.queries import (
    sync_bases_from_csv,
    load_trucks_from_csv_if_empty,
    validate_capacity,
    seed_initial_state_from_trucks_if_empty,
    load_hydrants_from_csv_if_empty,
    load_gas_stations_from_csv_if_empty
)

def seed_all() -> None:
    sync_bases_from_csv()
    load_trucks_from_csv_if_empty()
    validate_capacity()
    seed_initial_state_from_trucks_if_empty()
    load_hydrants_from_csv_if_empty()
    load_gas_stations_from_csv_if_empty()
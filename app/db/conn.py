'''
Función para definir la apertura de la conexión a la base de datos.

'''
import sqlite3
from app.config import DB_PATH

def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn
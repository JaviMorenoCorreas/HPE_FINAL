'''
Creacion de las distintas bases de datos necesarias.
'''

from app.db.conn import db


def _safe_add_column(cur, table: str, column_def: str) -> None:
    try:
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {column_def}")
    except Exception:
        pass


def init_db() -> None:
    conn = db()
    cur = conn.cursor()

    # Bases
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS bases (
            base_id TEXT PRIMARY KEY,
            nombre TEXT,
            lat REAL NOT NULL,
            lon REAL NOT NULL,
            direccion TEXT,
            capacidad INTEGER
        )
        """
    )

    # Camiones
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS trucks (
            camion_id TEXT PRIMARY KEY,
            base_id TEXT,
            lat REAL,
            lon REAL,
            agua_pct_max INTEGER,
            combustible_pct_max INTEGER,
            ultima_actualizacion TEXT,
            tipo_camion TEXT,
            FOREIGN KEY(base_id) REFERENCES bases(base_id)
        )
        """
    )

    # Incidencias
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS incidents (
            incidencia_id TEXT PRIMARY KEY,
            tipo TEXT,
            prioridad TEXT,
            estado TEXT,
            descripcion TEXT,
            ts TEXT NOT NULL,
            lat REAL NOT NULL,
            lon REAL NOT NULL,
            source TEXT,
            assigned_camion_id TEXT,
            eta_s INTEGER,
            assigned_ts TEXT,
            fire_total REAL,
            fire_remaining REAL,
            work_total REAL,
            work_remaining REAL,
            created_at TEXT NOT NULL,
            resolved_at TEXT,
            resolution_seconds INTEGER
        )
        """
    )

    # Compatibilidad con bases ya creadas antes
    _safe_add_column(cur, "incidents", "fire_total REAL")
    _safe_add_column(cur, "incidents", "fire_remaining REAL")
    _safe_add_column(cur, "incidents", "work_total REAL")
    _safe_add_column(cur, "incidents", "work_remaining REAL")
    _safe_add_column(cur, "incidents", "created_at TEXT")
    _safe_add_column(cur, "incidents", "resolved_at TEXT")
    _safe_add_column(cur, "incidents", "resolution_seconds INTEGER")

    # Asignaciones multiples de camiones por incidencia
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS incident_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            incidencia_id TEXT NOT NULL,
            camion_id TEXT NOT NULL,
            eta_s INTEGER,
            assigned_ts TEXT,
            UNIQUE(incidencia_id, camion_id)
        )
        """
    )

    # Telemetry events (historico)
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS telemetry_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            camion_id TEXT NOT NULL,
            ts TEXT NOT NULL,
            lat REAL NOT NULL,
            lon REAL NOT NULL,
            agua_pct INTEGER,
            velocidad_kmh REAL,
            combustible_pct INTEGER,
            estado_vehiculo TEXT,
            tipo_camion TEXT,
            base_id TEXT,
            source TEXT,
            snap_dist_m REAL
        )
        """
    )

    # truck_state (estado actual)
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS truck_state (
            camion_id TEXT PRIMARY KEY,
            ts TEXT NOT NULL,
            lat REAL NOT NULL,
            lon REAL NOT NULL,
            agua_pct INTEGER,
            velocidad_kmh REAL,
            combustible_pct INTEGER,
            estado_vehiculo TEXT,
            tipo_camion TEXT,
            base_id TEXT,
            source TEXT,
            snap_dist_m REAL
        )
        """
    )

    # Recursos auxiliares
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS hydrants (
            hidrante_id TEXT PRIMARY KEY,
            lat REAL NOT NULL,
            lon REAL NOT NULL,
            caudal_l_min REAL
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS gas_stations (
            gasolinera_id TEXT PRIMARY KEY,
            nombre TEXT,
            lat REAL NOT NULL,
            lon REAL NOT NULL
        )
        """
    )

    # Eventos de seguridad
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS security_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            event_type TEXT NOT NULL,
            severity TEXT NOT NULL,
            source TEXT NOT NULL,
            camion_id TEXT,
            incidencia_id TEXT,
            description TEXT NOT NULL,
            raw_payload TEXT,
            status TEXT NOT NULL DEFAULT 'active',
            detected_at TEXT,
            reviewed_at TEXT,
            resolved_at TEXT,
            archived_at TEXT,
            reviewed_by TEXT,
            resolved_by TEXT,
            resolution_notes TEXT,
            resolution_code TEXT,
            parent_event_id INTEGER
        )
        """
    )

    # Compatibilidad con security_events ya creadas antes
    _safe_add_column(cur, "security_events", "detected_at TEXT")
    _safe_add_column(cur, "security_events", "reviewed_at TEXT")
    _safe_add_column(cur, "security_events", "resolved_at TEXT")
    _safe_add_column(cur, "security_events", "archived_at TEXT")
    _safe_add_column(cur, "security_events", "reviewed_by TEXT")
    _safe_add_column(cur, "security_events", "resolved_by TEXT")
    _safe_add_column(cur, "security_events", "resolution_notes TEXT")
    _safe_add_column(cur, "security_events", "resolution_code TEXT")
    _safe_add_column(cur, "security_events", "parent_event_id INTEGER")

    # Auditoria encadenada
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chain_index INTEGER UNIQUE,
            ts TEXT NOT NULL,
            action TEXT NOT NULL,
            entity_type TEXT NOT NULL,
            entity_id TEXT,
            incidencia_id TEXT,
            camion_id TEXT,
            security_event_id INTEGER,
            origin TEXT NOT NULL,
            actor_type TEXT NOT NULL DEFAULT 'system',
            actor_id TEXT,
            status TEXT NOT NULL,
            details TEXT,
            event_data TEXT,
            prev_hash TEXT,
            hash TEXT,
            sealed INTEGER NOT NULL DEFAULT 0,
            sealed_at TEXT
        )
        """
    )

    # Compatibilidad con audit_logs ya creadas antes
    _safe_add_column(cur, "audit_logs", "chain_index INTEGER")
    _safe_add_column(cur, "audit_logs", "incidencia_id TEXT")
    _safe_add_column(cur, "audit_logs", "camion_id TEXT")
    _safe_add_column(cur, "audit_logs", "security_event_id INTEGER")
    _safe_add_column(cur, "audit_logs", "actor_type TEXT NOT NULL DEFAULT 'system'")
    _safe_add_column(cur, "audit_logs", "actor_id TEXT")
    _safe_add_column(cur, "audit_logs", "event_data TEXT")
    _safe_add_column(cur, "audit_logs", "prev_hash TEXT")
    _safe_add_column(cur, "audit_logs", "hash TEXT")
    _safe_add_column(cur, "audit_logs", "sealed INTEGER NOT NULL DEFAULT 0")
    _safe_add_column(cur, "audit_logs", "sealed_at TEXT")

    # Sellos de auditoria
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS audit_seals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            seal_type TEXT NOT NULL,
            target_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            start_log_id INTEGER,
            end_log_id INTEGER,
            record_count INTEGER,
            final_hash TEXT NOT NULL,
            notes TEXT
        )
        """
    )

    # Indices
    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_incidents_estado
        ON incidents(estado)
        """
    )

    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_incidents_prioridad
        ON incidents(prioridad)
        """
    )

    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_incident_assignments_incidencia
        ON incident_assignments(incidencia_id)
        """
    )

    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_incident_assignments_camion
        ON incident_assignments(camion_id)
        """
    )

    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_telemetry_events_camion_ts
        ON telemetry_events(camion_id, ts)
        """
    )

    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_security_events_status
        ON security_events(status)
        """
    )

    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_security_events_incidencia
        ON security_events(incidencia_id)
        """
    )

    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_security_events_camion
        ON security_events(camion_id)
        """
    )

    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_security_events_ts
        ON security_events(ts)
        """
    )

    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_audit_logs_chain_index
        ON audit_logs(chain_index)
        """
    )

    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_audit_logs_ts
        ON audit_logs(ts)
        """
    )

    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_audit_logs_incidencia
        ON audit_logs(incidencia_id)
        """
    )

    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_audit_logs_camion
        ON audit_logs(camion_id)
        """
    )

    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_audit_logs_security_event
        ON audit_logs(security_event_id)
        """
    )

    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_audit_logs_action
        ON audit_logs(action)
        """
    )

    conn.commit()
    conn.close()
import json
from datetime import datetime, timezone
from typing import Any, Optional

from app.db.conn import db
from app.services.audit_logger import log_audit_event


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _json_to_str(data: Optional[Any]) -> Optional[str]:
    if data is None:
        return None
    if isinstance(data, str):
        return data
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def create_security_event(
    event_type: str,
    severity: str,
    source: str,
    description: str,
    camion_id: Optional[str] = None,
    incidencia_id: Optional[str] = None,
    raw_payload: Optional[Any] = None,
    status: str = "active",
    parent_event_id: Optional[int] = None,
) -> int:
    conn = db()
    cur = conn.cursor()

    ts = _utc_now_iso()
    raw_payload_str = _json_to_str(raw_payload)

    cur.execute(
        """
        INSERT INTO security_events (
            ts,
            event_type,
            severity,
            source,
            camion_id,
            incidencia_id,
            description,
            raw_payload,
            status,
            detected_at,
            reviewed_at,
            resolved_at,
            archived_at,
            reviewed_by,
            resolved_by,
            resolution_notes,
            resolution_code,
            parent_event_id
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ts,
            event_type,
            severity,
            source,
            camion_id,
            incidencia_id,
            description,
            raw_payload_str,
            status,
            ts,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            parent_event_id,
        ),
    )

    event_id = cur.lastrowid
    conn.commit()
    conn.close()

    log_audit_event(
        action="security_event_detected",
        entity_type="security_event",
        entity_id=str(event_id),
        incidencia_id=incidencia_id,
        camion_id=camion_id,
        security_event_id=event_id,
        origin=source,
        actor_type="system",
        status=severity,
        details={
            "event_type": event_type,
            "description": description,
            "security_status": status,
        },
        event_data=raw_payload,
    )

    return event_id


def get_security_events(limit: int = 100) -> list[dict]:
    conn = db()
    cur = conn.cursor()

    cur.execute(
        """
        SELECT
            id,
            ts,
            event_type,
            severity,
            source,
            camion_id,
            incidencia_id,
            description,
            raw_payload,
            status,
            detected_at,
            reviewed_at,
            resolved_at,
            archived_at,
            reviewed_by,
            resolved_by,
            resolution_notes,
            resolution_code,
            parent_event_id
        FROM security_events
        ORDER BY id DESC
        LIMIT ?
        """,
        (limit,),
    )

    rows = cur.fetchall()
    conn.close()

    return [
        {
            "id": row[0],
            "ts": row[1],
            "event_type": row[2],
            "severity": row[3],
            "source": row[4],
            "camion_id": row[5],
            "incidencia_id": row[6],
            "description": row[7],
            "raw_payload": row[8],
            "status": row[9],
            "detected_at": row[10],
            "reviewed_at": row[11],
            "resolved_at": row[12],
            "archived_at": row[13],
            "reviewed_by": row[14],
            "resolved_by": row[15],
            "resolution_notes": row[16],
            "resolution_code": row[17],
            "parent_event_id": row[18],
        }
        for row in rows
    ]


def get_security_event_by_id(event_id: int) -> Optional[dict]:
    conn = db()
    cur = conn.cursor()

    cur.execute(
        """
        SELECT
            id,
            ts,
            event_type,
            severity,
            source,
            camion_id,
            incidencia_id,
            description,
            raw_payload,
            status,
            detected_at,
            reviewed_at,
            resolved_at,
            archived_at,
            reviewed_by,
            resolved_by,
            resolution_notes,
            resolution_code,
            parent_event_id
        FROM security_events
        WHERE id = ?
        LIMIT 1
        """,
        (event_id,),
    )

    row = cur.fetchone()
    conn.close()

    if row is None:
        return None

    return {
        "id": row[0],
        "ts": row[1],
        "event_type": row[2],
        "severity": row[3],
        "source": row[4],
        "camion_id": row[5],
        "incidencia_id": row[6],
        "description": row[7],
        "raw_payload": row[8],
        "status": row[9],
        "detected_at": row[10],
        "reviewed_at": row[11],
        "resolved_at": row[12],
        "archived_at": row[13],
        "reviewed_by": row[14],
        "resolved_by": row[15],
        "resolution_notes": row[16],
        "resolution_code": row[17],
        "parent_event_id": row[18],
    }


def review_security_event(
    event_id: int,
    reviewed_by: str = "operator",
    notes: Optional[str] = None,
) -> bool:
    conn = db()
    cur = conn.cursor()

    reviewed_at = _utc_now_iso()

    cur.execute(
        """
        SELECT camion_id, incidencia_id, status, event_type, severity
        FROM security_events
        WHERE id = ?
        """,
        (event_id,),
    )
    row = cur.fetchone()

    if row is None:
        conn.close()
        return False

    camion_id = row[0]
    incidencia_id = row[1]
    previous_status = row[2]
    event_type = row[3]
    severity = row[4]

    if previous_status not in ("active",):
        conn.close()
        return False

    cur.execute(
        """
        UPDATE security_events
        SET status = 'reviewed',
            reviewed_at = ?,
            reviewed_by = ?,
            resolution_notes = COALESCE(?, resolution_notes)
        WHERE id = ?
        """,
        (reviewed_at, reviewed_by, notes, event_id),
    )

    conn.commit()
    conn.close()

    log_audit_event(
        action="security_event_reviewed",
        entity_type="security_event",
        entity_id=str(event_id),
        incidencia_id=incidencia_id,
        camion_id=camion_id,
        security_event_id=event_id,
        origin="security_review",
        actor_type="human",
        actor_id=reviewed_by,
        status=severity,
        details={
            "event_type": event_type,
            "previous_status": previous_status,
            "new_status": "reviewed",
            "notes": notes,
        },
    )

    return True


def resolve_security_event(
    event_id: int,
    resolved_by: str = "operator",
    resolution_notes: Optional[str] = None,
    resolution_code: Optional[str] = None,
) -> bool:
    conn = db()
    cur = conn.cursor()

    resolved_at = _utc_now_iso()

    cur.execute(
        """
        SELECT camion_id, incidencia_id, status, event_type, severity
        FROM security_events
        WHERE id = ?
        """,
        (event_id,),
    )
    row = cur.fetchone()

    if row is None:
        conn.close()
        return False

    camion_id = row[0]
    incidencia_id = row[1]
    previous_status = row[2]
    event_type = row[3]
    severity = row[4]

    if previous_status not in ("active", "reviewed"):
        conn.close()
        return False

    cur.execute(
        """
        UPDATE security_events
        SET status = 'resolved',
            resolved_at = ?,
            resolved_by = ?,
            resolution_notes = ?,
            resolution_code = ?
        WHERE id = ?
        """,
        (resolved_at, resolved_by, resolution_notes, resolution_code, event_id),
    )

    conn.commit()
    conn.close()

    log_audit_event(
        action="security_event_resolved",
        entity_type="security_event",
        entity_id=str(event_id),
        incidencia_id=incidencia_id,
        camion_id=camion_id,
        security_event_id=event_id,
        origin="security_resolution",
        actor_type="human",
        actor_id=resolved_by,
        status=severity,
        details={
            "event_type": event_type,
            "previous_status": previous_status,
            "new_status": "resolved",
            "resolution_notes": resolution_notes,
            "resolution_code": resolution_code,
        },
    )

    return True


def archive_security_event(
    event_id: int,
    actor_id: str = "system",
    actor_type: str = "system",
) -> bool:
    conn = db()
    cur = conn.cursor()

    archived_at = _utc_now_iso()

    cur.execute(
        """
        SELECT camion_id, incidencia_id, status, event_type, severity
        FROM security_events
        WHERE id = ?
        """,
        (event_id,),
    )
    row = cur.fetchone()

    if row is None:
        conn.close()
        return False

    camion_id = row[0]
    incidencia_id = row[1]
    previous_status = row[2]
    event_type = row[3]
    severity = row[4]

    if previous_status not in ("resolved",):
        conn.close()
        return False

    cur.execute(
        """
        UPDATE security_events
        SET status = 'archived',
            archived_at = ?
        WHERE id = ?
        """,
        (archived_at, event_id),
    )

    conn.commit()
    conn.close()

    log_audit_event(
        action="security_event_archived",
        entity_type="security_event",
        entity_id=str(event_id),
        incidencia_id=incidencia_id,
        camion_id=camion_id,
        security_event_id=event_id,
        origin="security_archive",
        actor_type=actor_type,
        actor_id=actor_id,
        status=severity,
        details={
            "event_type": event_type,
            "previous_status": previous_status,
            "new_status": "archived",
        },
    )

    return True


def get_security_summary() -> dict:
    conn = db()
    cur = conn.cursor()

    cur.execute("SELECT COUNT(*) FROM security_events")
    total_events = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM security_events WHERE status = 'active'")
    active_events = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM security_events WHERE severity = 'HIGH'")
    high_events = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM security_events WHERE severity = 'MEDIUM'")
    medium_events = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM security_events WHERE severity = 'LOW'")
    low_events = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM security_events WHERE status = 'reviewed'")
    reviewed_events = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM security_events WHERE status = 'resolved'")
    resolved_events = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM security_events WHERE status = 'archived'")
    archived_events = cur.fetchone()[0]

    conn.close()

    return {
        "total_events": total_events,
        "active_events": active_events,
        "reviewed_events": reviewed_events,
        "resolved_events": resolved_events,
        "archived_events": archived_events,
        "high_events": high_events,
        "medium_events": medium_events,
        "low_events": low_events,
    }


def simulate_security_event(kind: str = "gps") -> dict:
    event_id = None

    if kind == "gps":
        event_id = create_security_event(
            event_type="telemetry_gps_anomaly",
            severity="HIGH",
            source="simulation",
            camion_id="truck_01",
            description="Salto GPS imposible detectado en telemetria simulada",
            raw_payload={"from": [39.4699, -0.3763], "to": [40.4168, -3.7038]},
        )
    elif kind == "rate":
        event_id = create_security_event(
            event_type="rate_limit_alert",
            severity="HIGH",
            source="simulation",
            camion_id="truck_02",
            description="Rafaga anomala de peticiones sobre /telemetry",
            raw_payload={"requests_in_5s": 25},
        )
    elif kind == "unknown_truck":
        event_id = create_security_event(
            event_type="unknown_device_alert",
            severity="MEDIUM",
            source="simulation",
            camion_id="truck_X99",
            description="Recepcion de telemetria desde camion no registrado",
            raw_payload={"camion_id": "truck_X99"},
        )
    else:
        event_id = create_security_event(
            event_type="generic_security_event",
            severity="LOW",
            source="simulation",
            description="Evento generico de seguridad simulado",
            raw_payload={"kind": kind},
        )

    return {"ok": True, "simulated": kind, "event_id": event_id}
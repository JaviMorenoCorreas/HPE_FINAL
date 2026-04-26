import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Optional

from app.db.conn import db


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _json_dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _normalize_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value)


def _details_to_str(details: Optional[Any]) -> Optional[str]:
    if details is None:
        return None
    if isinstance(details, str):
        return details
    return _json_dumps(details)


def _event_data_to_str(event_data: Optional[Any]) -> Optional[str]:
    if event_data is None:
        return None
    if isinstance(event_data, str):
        return event_data
    return _json_dumps(event_data)


def _get_last_chain_state(cur) -> tuple[int, Optional[str]]:
    cur.execute(
        """
        SELECT chain_index, hash
        FROM audit_logs
        WHERE chain_index IS NOT NULL
        ORDER BY chain_index DESC
        LIMIT 1
        """
    )
    row = cur.fetchone()
    if row is None:
        return 0, None
    return int(row[0]), row[1]


def _build_hash_payload(
    chain_index: int,
    ts: str,
    action: str,
    entity_type: str,
    entity_id: Optional[str],
    incidencia_id: Optional[str],
    camion_id: Optional[str],
    security_event_id: Optional[int],
    origin: str,
    actor_type: str,
    actor_id: Optional[str],
    status: str,
    details: Optional[str],
    event_data: Optional[str],
    prev_hash: Optional[str],
) -> str:
    payload = {
        "chain_index": chain_index,
        "ts": _normalize_text(ts),
        "action": _normalize_text(action),
        "entity_type": _normalize_text(entity_type),
        "entity_id": _normalize_text(entity_id),
        "incidencia_id": _normalize_text(incidencia_id),
        "camion_id": _normalize_text(camion_id),
        "security_event_id": _normalize_text(security_event_id),
        "origin": _normalize_text(origin),
        "actor_type": _normalize_text(actor_type),
        "actor_id": _normalize_text(actor_id),
        "status": _normalize_text(status),
        "details": _normalize_text(details),
        "event_data": _normalize_text(event_data),
        "prev_hash": _normalize_text(prev_hash),
    }
    return _json_dumps(payload)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def log_audit_event(
    action: str,
    entity_type: str,
    origin: str,
    status: str = "INFO",
    entity_id: Optional[str] = None,
    details: Optional[Any] = None,
    incidencia_id: Optional[str] = None,
    camion_id: Optional[str] = None,
    security_event_id: Optional[int] = None,
    actor_type: str = "system",
    actor_id: Optional[str] = None,
    event_data: Optional[Any] = None,
) -> None:
    conn = db()
    cur = conn.cursor()

    ts = _utc_now_iso()
    details_str = _details_to_str(details)
    event_data_str = _event_data_to_str(event_data)

    last_chain_index, last_hash = _get_last_chain_state(cur)
    new_chain_index = last_chain_index + 1
    prev_hash = last_hash

    hash_payload = _build_hash_payload(
        chain_index=new_chain_index,
        ts=ts,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        incidencia_id=incidencia_id,
        camion_id=camion_id,
        security_event_id=security_event_id,
        origin=origin,
        actor_type=actor_type,
        actor_id=actor_id,
        status=status,
        details=details_str,
        event_data=event_data_str,
        prev_hash=prev_hash,
    )
    current_hash = _sha256(hash_payload)

    cur.execute(
        """
        INSERT INTO audit_logs (
            chain_index,
            ts,
            action,
            entity_type,
            entity_id,
            incidencia_id,
            camion_id,
            security_event_id,
            origin,
            actor_type,
            actor_id,
            status,
            details,
            event_data,
            prev_hash,
            hash,
            sealed,
            sealed_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL)
        """,
        (
            new_chain_index,
            ts,
            action,
            entity_type,
            entity_id,
            incidencia_id,
            camion_id,
            security_event_id,
            origin,
            actor_type,
            actor_id,
            status,
            details_str,
            event_data_str,
            prev_hash,
            current_hash,
        ),
    )

    conn.commit()
    conn.close()


def get_audit_logs(limit: int = 100) -> list[dict]:
    conn = db()
    cur = conn.cursor()

    cur.execute(
        """
        SELECT
            id,
            chain_index,
            ts,
            action,
            entity_type,
            entity_id,
            incidencia_id,
            camion_id,
            security_event_id,
            origin,
            actor_type,
            actor_id,
            status,
            details,
            event_data,
            prev_hash,
            hash,
            sealed,
            sealed_at
        FROM audit_logs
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
            "chain_index": row[1],
            "ts": row[2],
            "action": row[3],
            "entity_type": row[4],
            "entity_id": row[5],
            "incidencia_id": row[6],
            "camion_id": row[7],
            "security_event_id": row[8],
            "origin": row[9],
            "actor_type": row[10],
            "actor_id": row[11],
            "status": row[12],
            "details": row[13],
            "event_data": row[14],
            "prev_hash": row[15],
            "hash": row[16],
            "sealed": bool(row[17]),
            "sealed_at": row[18],
        }
        for row in rows
    ]


def get_audit_logs_by_incident(incidencia_id: str, limit: int = 500) -> list[dict]:
    conn = db()
    cur = conn.cursor()

    cur.execute(
        """
        SELECT
            id,
            chain_index,
            ts,
            action,
            entity_type,
            entity_id,
            incidencia_id,
            camion_id,
            security_event_id,
            origin,
            actor_type,
            actor_id,
            status,
            details,
            event_data,
            prev_hash,
            hash,
            sealed,
            sealed_at
        FROM audit_logs
        WHERE incidencia_id = ?
        ORDER BY chain_index ASC
        LIMIT ?
        """,
        (incidencia_id, limit),
    )

    rows = cur.fetchall()
    conn.close()

    return [
        {
            "id": row[0],
            "chain_index": row[1],
            "ts": row[2],
            "action": row[3],
            "entity_type": row[4],
            "entity_id": row[5],
            "incidencia_id": row[6],
            "camion_id": row[7],
            "security_event_id": row[8],
            "origin": row[9],
            "actor_type": row[10],
            "actor_id": row[11],
            "status": row[12],
            "details": row[13],
            "event_data": row[14],
            "prev_hash": row[15],
            "hash": row[16],
            "sealed": bool(row[17]),
            "sealed_at": row[18],
        }
        for row in rows
    ]


def get_audit_logs_by_security_event(security_event_id: int, limit: int = 500) -> list[dict]:
    conn = db()
    cur = conn.cursor()

    cur.execute(
        """
        SELECT
            id,
            chain_index,
            ts,
            action,
            entity_type,
            entity_id,
            incidencia_id,
            camion_id,
            security_event_id,
            origin,
            actor_type,
            actor_id,
            status,
            details,
            event_data,
            prev_hash,
            hash,
            sealed,
            sealed_at
        FROM audit_logs
        WHERE security_event_id = ?
        ORDER BY chain_index ASC
        LIMIT ?
        """,
        (security_event_id, limit),
    )

    rows = cur.fetchall()
    conn.close()

    return [
        {
            "id": row[0],
            "chain_index": row[1],
            "ts": row[2],
            "action": row[3],
            "entity_type": row[4],
            "entity_id": row[5],
            "incidencia_id": row[6],
            "camion_id": row[7],
            "security_event_id": row[8],
            "origin": row[9],
            "actor_type": row[10],
            "actor_id": row[11],
            "status": row[12],
            "details": row[13],
            "event_data": row[14],
            "prev_hash": row[15],
            "hash": row[16],
            "sealed": bool(row[17]),
            "sealed_at": row[18],
        }
        for row in rows
    ]


def seal_audit_logs_for_incident(incidencia_id: str) -> int:
    conn = db()
    cur = conn.cursor()

    sealed_at = _utc_now_iso()

    cur.execute(
        """
        UPDATE audit_logs
        SET sealed = 1,
            sealed_at = ?
        WHERE incidencia_id = ?
          AND sealed = 0
        """,
        (sealed_at, incidencia_id),
    )

    updated = cur.rowcount
    conn.commit()
    conn.close()
    return updated


def seal_audit_logs_for_security_event(security_event_id: int) -> int:
    conn = db()
    cur = conn.cursor()

    sealed_at = _utc_now_iso()

    cur.execute(
        """
        UPDATE audit_logs
        SET sealed = 1,
            sealed_at = ?
        WHERE security_event_id = ?
          AND sealed = 0
        """,
        (sealed_at, security_event_id),
    )

    updated = cur.rowcount
    conn.commit()
    conn.close()
    return updated


def verify_audit_chain() -> dict:
    conn = db()
    cur = conn.cursor()

    cur.execute(
        """
        SELECT
            id,
            chain_index,
            ts,
            action,
            entity_type,
            entity_id,
            incidencia_id,
            camion_id,
            security_event_id,
            origin,
            actor_type,
            actor_id,
            status,
            details,
            event_data,
            prev_hash,
            hash
        FROM audit_logs
        WHERE chain_index IS NOT NULL
        ORDER BY chain_index ASC
        """
    )

    rows = cur.fetchall()
    conn.close()

    previous_hash = None
    checked_records = 0

    for row in rows:
        log_id = row[0]
        chain_index = row[1]
        ts = row[2]
        action = row[3]
        entity_type = row[4]
        entity_id = row[5]
        incidencia_id = row[6]
        camion_id = row[7]
        security_event_id = row[8]
        origin = row[9]
        actor_type = row[10]
        actor_id = row[11]
        status = row[12]
        details = row[13]
        event_data = row[14]
        prev_hash = row[15]
        stored_hash = row[16]

        if prev_hash != previous_hash and checked_records > 0:
            return {
                "valid": False,
                "checked_records": checked_records,
                "first_invalid_log_id": log_id,
                "reason": "prev_hash no coincide con el hash anterior",
            }

        payload = _build_hash_payload(
            chain_index=chain_index,
            ts=ts,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            incidencia_id=incidencia_id,
            camion_id=camion_id,
            security_event_id=security_event_id,
            origin=origin,
            actor_type=actor_type,
            actor_id=actor_id,
            status=status,
            details=details,
            event_data=event_data,
            prev_hash=prev_hash,
        )
        recalculated_hash = _sha256(payload)

        if recalculated_hash != stored_hash:
            return {
                "valid": False,
                "checked_records": checked_records,
                "first_invalid_log_id": log_id,
                "reason": "hash recalculado distinto del almacenado",
            }

        previous_hash = stored_hash
        checked_records += 1

    return {
        "valid": True,
        "checked_records": checked_records,
        "first_invalid_log_id": None,
        "reason": None,
    }
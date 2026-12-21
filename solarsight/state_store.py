"""SQLite state store for persistent event status and analyst investigation notes."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from solarsight.config import PROCESSED_DIR

STATE_DB_PATH = PROCESSED_DIR / "app_state.db"


def _connect(db_path: Path = STATE_DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path))
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS event_actions (
            event_id TEXT PRIMARY KEY,
            status TEXT NOT NULL DEFAULT 'open',
            analyst_note TEXT NOT NULL DEFAULT '',
            updated_at_utc TEXT NOT NULL
        )
        """
    )
    con.commit()
    return con


def get_event_state(event_id: str, db_path: Path = STATE_DB_PATH) -> dict[str, Any]:
    con = _connect(db_path)
    try:
        row = con.execute(
            "SELECT event_id, status, analyst_note, updated_at_utc FROM event_actions WHERE event_id = ?",
            (event_id,),
        ).fetchone()
    finally:
        con.close()
    if row is None:
        return {"event_id": event_id, "status": "open", "analyst_note": "", "updated_at_utc": ""}
    return {
        "event_id": row[0],
        "status": row[1],
        "analyst_note": row[2],
        "updated_at_utc": row[3],
    }


def get_all_event_states(db_path: Path = STATE_DB_PATH) -> dict[str, dict[str, Any]]:
    con = _connect(db_path)
    try:
        rows = con.execute(
            "SELECT event_id, status, analyst_note, updated_at_utc FROM event_actions"
        ).fetchall()
    finally:
        con.close()
    return {
        r[0]: {
            "event_id": r[0],
            "status": r[1],
            "analyst_note": r[2],
            "updated_at_utc": r[3],
        }
        for r in rows
    }


def upsert_event_state(
    event_id: str,
    status: str,
    analyst_note: str,
    db_path: Path = STATE_DB_PATH,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    con = _connect(db_path)
    try:
        con.execute(
            """
            INSERT INTO event_actions (event_id, status, analyst_note, updated_at_utc)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(event_id) DO UPDATE SET
                status = excluded.status,
                analyst_note = excluded.analyst_note,
                updated_at_utc = excluded.updated_at_utc
            """,
            (event_id, status, analyst_note.strip(), now),
        )
        con.commit()
    finally:
        con.close()
    return {
        "event_id": event_id,
        "status": status,
        "analyst_note": analyst_note.strip(),
        "updated_at_utc": now,
    }

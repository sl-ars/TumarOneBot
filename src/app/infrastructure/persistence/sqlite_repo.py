# src/app/infrastructure/persistence/sqlite_repo.py
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator, Optional

from app.application.snapshot_hash import snapshot_hash
from app.domain.models import Report, Seriousness, UserSnapshot, Vulnerability


def _ensure_parent_dir(db_path: str) -> None:
    parent = os.path.dirname(db_path)
    if parent and not os.path.exists(parent):
        os.makedirs(parent, exist_ok=True)


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso_utc(s: str) -> datetime:
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt


class SQLiteRepo:
    def __init__(self, path: str = "state/state.db") -> None:
        self._path = path
        _ensure_parent_dir(path)
        with self._conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS user_state (
                  username      TEXT PRIMARY KEY,
                  snapshot_json TEXT NOT NULL,
                  snapshot_hash TEXT NOT NULL,
                  updated_at    TEXT NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS user_state_hash_idx ON user_state(snapshot_hash)")

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._path)
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            yield conn
            conn.commit()
        finally:
            conn.close()

    def get_hash(self, username: str) -> Optional[str]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT snapshot_hash FROM user_state WHERE username = ?",
                (username,),
            ).fetchone()
            return row[0] if row else None

    def get(self, username: str) -> Optional[UserSnapshot]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT snapshot_json, updated_at FROM user_state WHERE username = ?",
                (username,),
            ).fetchone()
            if not row:
                return None
            snapshot_json, updated_at_s = row

        data = json.loads(snapshot_json)

        reports_data = list(data.get("reports") or [])
        reports: list[Report] = []
        for item in reports_data:
            created_at = _parse_iso_utc(str(item["created_at"]))
            seriousness_raw = str(item["seriousness"])
            status = str(item["status"])
            point = int(item["point"])
            sig = str(item["sig"])
            vuln_id = int(item["vulnerability"]["id"])
            vuln_name = str(item["vulnerability"]["name"])
            try:
                seriousness = Seriousness(seriousness_raw)
            except ValueError:
                seriousness = Seriousness.UNKNOWN
            reports.append(
                Report(
                    sig=sig,
                    created_at=created_at,
                    seriousness=seriousness,
                    status=status,
                    point=point,
                    vulnerability=Vulnerability(id=vuln_id, name=vuln_name),
                )
            )

        fetched_at = _parse_iso_utc(str(updated_at_s))

        snapshot = UserSnapshot(
            username=str(data["username"]),
            score_total=int(data["score_total"]),
            place=int(data["place"]),
            total_count=int(data["total_count"]),
            reports=reports,
            fetched_at=fetched_at,
        )
        return snapshot

    def save(self, snapshot: UserSnapshot) -> None:
        payload = {
            "username": snapshot.username,
            "score_total": int(snapshot.score_total),
            "place": int(snapshot.place),
            "total_count": int(snapshot.total_count),
            "reports": [
                {
                    "sig": r.sig,
                    "created_at": r.created_at.isoformat(),
                    "seriousness": r.seriousness.value,
                    "status": r.status,
                    "point": int(r.point),
                    "vulnerability": {"id": int(r.vulnerability.id), "name": r.vulnerability.name},
                }
                for r in snapshot.reports
            ],
        }

        h = snapshot_hash(snapshot)
        now_iso = _utcnow_iso()

        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO user_state (username, snapshot_json, snapshot_hash, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(username) DO UPDATE SET
                  snapshot_json = excluded.snapshot_json,
                  snapshot_hash = excluded.snapshot_hash,
                  updated_at    = excluded.updated_at
                """,
                (snapshot.username, json.dumps(payload, ensure_ascii=False), h, now_iso),
            )

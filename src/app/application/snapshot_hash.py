# src/app/application/snapshot_hash.py
from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List

from app.domain.models import Report, UserSnapshot


def _normalize_snapshot(s: UserSnapshot) -> Dict[str, Any]:
    reports: List[Dict[str, Any]] = []
    for r in sorted(s.reports, key=lambda x: x.sig):
        reports.append(
            {
                "sig": r.sig,
                "created_at": r.created_at.isoformat(),
                "seriousness": r.seriousness.value,
                "status": r.status,
                "point": int(r.point),
                "vulnerability": {"id": int(r.vulnerability.id), "name": r.vulnerability.name},
            }
        )
    return {
        "username": s.username,
        "score_total": int(s.score_total),
        "place": int(s.place),
        "total_count": int(s.total_count),
        "reports": reports,
    }


def snapshot_hash(s: UserSnapshot) -> str:
    normalized = _normalize_snapshot(s)
    raw = json.dumps(normalized, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()

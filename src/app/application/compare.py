# src/app/application/compare.py
from __future__ import annotations

from typing import Optional

from app.application.snapshot_hash import snapshot_hash
from app.domain.models import ChangeSet, Report, UserSnapshot


def diff(old: Optional[UserSnapshot], new: UserSnapshot) -> ChangeSet:
    if old is None:
        return ChangeSet(
            username=new.username,
            delta_score=new.score_total,
            delta_place=0,
            delta_total_count=new.total_count,
            new_reports=list(new.reports),
            changed_reports={},
            has_changes=True,
        )

    if snapshot_hash(old) == snapshot_hash(new):
        return ChangeSet(
            username=new.username,
            delta_score=0,
            delta_place=0,
            delta_total_count=0,
            new_reports=[],
            changed_reports={},
            has_changes=False,
        )

    old_map = {r.sig: r for r in old.reports}
    new_map = {r.sig: r for r in new.reports}

    new_reports = [r for sig, r in new_map.items() if sig not in old_map]

    changed_reports: dict[Report, Report] = {}
    for sig, r in new_map.items():
        if sig in old_map:
            prev = old_map[sig]
            if prev.status != r.status or prev.point != r.point or prev.seriousness != r.seriousness:
                changed_reports[prev] = r

    delta_score = new.score_total - old.score_total
    delta_place = new.place - old.place
    delta_total = new.total_count - old.total_count

    has = bool(delta_score or delta_place or delta_total or new_reports or changed_reports)

    return ChangeSet(
        username=new.username,
        delta_score=delta_score,
        delta_place=delta_place,
        delta_total_count=delta_total,
        new_reports=new_reports,
        changed_reports=changed_reports,
        has_changes=has,
    )

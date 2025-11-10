# src/app/domain/models.py
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Seriousness(StrEnum):
    LOW = "LOW"
    MIDDLE = "MIDDLE"
    HIGH = "HIGH"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class Vulnerability:
    id: int
    name: str


@dataclass(frozen=True)
class Report:
    sig: str
    created_at: datetime
    seriousness: Seriousness
    status: str
    point: int
    vulnerability: Vulnerability


@dataclass(frozen=True)
class UserSnapshot:
    #id: int
    username: str
    score_total: int
    place: int
    total_count: int
    reports: list[Report]
    fetched_at: datetime


@dataclass(frozen=True)
class ChangeSet:
    username: str
    delta_score: int
    delta_place: int
    delta_total_count: int
    new_reports: list[Report]
    changed_reports: dict[Report, Report]
    has_changes: bool

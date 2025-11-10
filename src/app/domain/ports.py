from __future__ import annotations

from datetime import datetime, tzinfo
from typing import Protocol, runtime_checkable

from app.domain.models import UserSnapshot


@runtime_checkable
class ProfileProvider(Protocol):
    """
    Reads a user's public profile from tumar.one

    Contract:
    - If `limit` is None, the implementation SHOULD perform a two-step fetch:
        1) request totalCount;
        2) request details with limit = totalCount.
    - Must return a fully populated UserSnapshot (UTC-aware datetimes).
    """

    async def fetch(self, username: str, limit: int | None = None) -> UserSnapshot:
        ...


@runtime_checkable
class StateRepo(Protocol):
    """
    Persistence for the last-notified snapshot.
    Exactly one row per username is stored.

    Typical read flow:
      h = repo.get_hash(user)
      if h is None: first run
      elif h == snapshot_hash(new): no-op
      else: old = repo.get(user) -> diff(old, new)

    Save only AFTER a successful notification.
    """

    def get_hash(self, username: str) -> str | None:
        """Return the stored snapshot hash for username, or None if not found."""
        ...

    def get(self, username: str) -> UserSnapshot | None:
        """Return the stored snapshot for username, or None if not found."""
        ...

    def save(self, snapshot: UserSnapshot) -> None:
        """Upsert the snapshot for its username (single row per username)."""
        ...


@runtime_checkable
class Notifier(Protocol):
    """
    Sends user-visible messages (e.g., Telegram).
    Text is expected to be preformatted (MarkdownV2 or plain), as agreed.
    """

    async def send_markdown(self, text: str) -> None:
        ...


@runtime_checkable
class Clock(Protocol):
    """
    Time abstraction (handy later for scheduling and testability).
    """

    def now(self) -> datetime:
        ...

    def tz(self) -> tzinfo:
        ...

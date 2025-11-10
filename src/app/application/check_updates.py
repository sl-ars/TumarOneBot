from __future__ import annotations

from app.application.build_message import build_messages
from app.application.compare import diff
from app.application.snapshot_hash import snapshot_hash
from app.domain.models import UserSnapshot
from app.domain.ports import Notifier, ProfileProvider, StateRepo


async def run_for_user(
    username: str,
    *,
    limit: int | None,
    provider: ProfileProvider,
    repo: StateRepo,
    notifier: Notifier,
    notify_on_first: bool = False,
) -> bool:
    current: UserSnapshot = await provider.fetch(username=username, limit=limit)
    old_hash = repo.get_hash(username)

    if old_hash is None:
        if notify_on_first:
            changes = diff(None, current)
            if changes.has_changes:
                for m in build_messages(changes, current):
                    await notifier.send_markdown(m)
        repo.save(current)
        return False

    new_hash = snapshot_hash(current)
    if old_hash == new_hash:
        return False

    previous = repo.get(username)
    changes = diff(previous, current)
    if not changes.has_changes:
        return False

    for m in build_messages(changes, current):
        await notifier.send_markdown(m)
    repo.save(current)
    return True

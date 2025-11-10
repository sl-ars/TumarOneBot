from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime
from typing import Sequence

from app.application.check_updates import run_for_user
from app.config.env import AppConfig, load_config
from app.infrastructure.http.graphql_tumar import TumarProvider
from app.infrastructure.notify.telegram import TelegramNotifier
from app.infrastructure.notify.telegram_polling import TelegramHealthcheckPoller
from app.infrastructure.persistence.sqlite_repo import SQLiteRepo
from app.schedule.schedule import Schedule


async def _run_loop(cfg: AppConfig, usernames: Sequence[str], schedule_path: str, poll_every_sec: int) -> None:
    sched = Schedule.from_toml(schedule_path)

    http_timeout_sec = int(getattr(cfg, "http_timeout_sec", 15))
    http_max_retries = int(getattr(cfg, "http_max_retries", 3))
    http_retry_sleep_sec = float(getattr(cfg, "http_retry_sleep_sec", 0.2))
    tg_max_retries = int(getattr(cfg, "tg_max_retries", http_max_retries))
    tg_retry_sleep_sec = float(getattr(cfg, "tg_retry_sleep_sec", http_retry_sleep_sec))

    repo = SQLiteRepo(path="state/state.db")
    provider = TumarProvider(
        timeout_sec=http_timeout_sec,
        max_retries=http_max_retries,
        retry_sleep_sec=http_retry_sleep_sec,
    )
    notifier = TelegramNotifier(
        bot_token=cfg.tg_bot_token,
        chat_id=cfg.tg_chat_id,
        http_timeout_sec=http_timeout_sec,
        max_retries=tg_max_retries,
        retry_sleep_sec=tg_retry_sleep_sec,
    )

    try:
        while True:
            now = datetime.now(sched.tz)
            if not sched.is_open(now):
                delay = sched.seconds_until_next_open(now)
                sleep_s = delay if delay > 0 else 60
                print(f"[scheduler] closed — sleep {sleep_s}s")
                await asyncio.sleep(sleep_s)
                continue

            for username in usernames:
                try:
                    did_send = await run_for_user(
                        username=username,
                        limit=None,
                        provider=provider,
                        repo=repo,
                        notifier=notifier,
                    )
                    print(f"{username}: {'NOTIFIED' if did_send else 'no changes'}")
                except Exception as e:
                    print(f"{username}: ERROR {e}", file=sys.stderr)

            print(f"[scheduler] pass done; sleep {poll_every_sec}s")
            await asyncio.sleep(poll_every_sec)
    finally:
        await provider.aclose()
        await notifier.aclose()


async def _run_all(cfg: AppConfig, usernames: Sequence[str], schedule_path: str, poll_every_sec: int) -> None:
    poller = TelegramHealthcheckPoller(
        bot_token=cfg.tg_bot_token,
        chat_id=cfg.tg_chat_id,
        long_poll_timeout=50,
    )
    try:
        await asyncio.gather(
            _run_loop(cfg, usernames, schedule_path, poll_every_sec),
            poller.run(),
        )
    finally:
        await poller.aclose()


def main() -> None:
    cfg = load_config()
    cli_usernames = sys.argv[1:]
    usernames = cli_usernames or getattr(cfg, "tumar_users", None) or getattr(cfg, "tumar_one_users", [])
    if not usernames:
        print("No usernames configured. Set TUMAR_USERS/TUMAR_ONE_USERS or pass CLI args.", file=sys.stderr)
        sys.exit(2)

    schedule_path = os.getenv("SCHEDULE_PATH", "schedule.toml")
    poll_every_sec = int(os.getenv("POLL_EVERY_SEC", "7200"))

    try:
        asyncio.run(_run_all(cfg, usernames, schedule_path, poll_every_sec))
    except KeyboardInterrupt:
        print("\nInterrupted.")


if __name__ == "__main__":
    main()

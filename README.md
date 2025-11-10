# TumarBot

A small, clean-architecture Python bot that polls **tumar.one** for public user updates and sends **Telegram** notifications when something changes.

* HTTP/2 GraphQL client (two-step: get `totalCount` → fetch details with `limit`).
* Diff snapshots; send compact **MarkdownV2** messages (summary + per-report blocks).
* First run initializes state **without** notifying (opt-in available).
* Pluggable schedule (time windows per weekday) and constant interval (no backoff).
* SQLite persistence: **one row per username** with TEXT JSON + deterministic hash.
* Designed for gradual growth (tests, CI/CD, Docker, scheduler).

---

## Contents

* [How it works](#how-it-works)
* [Project structure](#project-structure)
* [Requirements](#requirements)
* [Setup (uv)](#setup-uv)
* [Configuration](#configuration)

  * [.env variables](#env-variables)
  * [`schedule.toml`](#scheduletoml)
* [Run locally](#run-locally)
* [Docker](#docker)
* [Message format](#message-format)
* [Storage model](#storage-model)
* [Notes & troubleshooting](#notes--troubleshooting)
* [Security tips](#security-tips)
* [License](#license)

---

## How it works

1. For each username the bot:

   * Calls tumar.one GraphQL to get `reports.totalCount`.
   * Calls again with `limit=totalCount` to fetch `score.total`, `place`, `reports.recent[...]`.
2. Builds a **UserSnapshot** and computes a deterministic **snapshot hash** (ignores timestamps that cause noise).
3. Compares with stored state:

   * If first time → saves baseline and **does not notify** (configurable).
   * If hash unchanged → skip.
   * If changed → computes diffs (new reports, changed ones; deltas for score/place/total), sends Telegram messages, then saves the new snapshot.
4. Runs on a simple loop:

   * Checks if current time is inside any active window from `schedule.toml`.
   * If closed → sleeps until next window.
   * If open → runs one pass, then sleeps **`POLL_EVERY_SEC`**.

---

## Project structure

```
src/
  app/
    application/
      build_message.py        # rendering MarkdownV2 (summary + per-report blocks)
      check_updates.py        # orchestration: fetch → diff → notify → persist
      compare.py              # snapshot diff
      report_sig.py           # compact report signature generator
      snapshot_hash.py        # deterministic hash over business fields
    config/
      env.py                  # reads .env into AppConfig (environs)
    domain/
      models.py               # pure dataclasses
      ports.py                # Protocol ports: ProfileProvider, StateRepo, Notifier
    infrastructure/
      http/
        graphql_tumar.py      # tumar.one provider (HTTP/2, retries, UA)
      notify/
        telegram.py           # Telegram Notifier (MarkdownV2)
      persistence/
        sqlite_repo.py        # SQLite repo (one row per username)
    schedule/
      schedule.py             # schedule windows parser/evaluator
main.py                      # entrypoint with scheduler loop
schedule.toml                # configurable windows (timezone aware)
pyproject.toml               # deps/tooling
uv.lock                      # lockfile
```

---

## Requirements

* **Python** 3.12+
* **uv** (Astral) for dependency management
* **httpx[http2]** (brings `h2`), **fake-useragent**
* Linux tzdata (for `zoneinfo`), already handled in Dockerfile

---

## Setup (uv)

```bash
# create and sync env
uv venv .venv
uv sync

# (optional) dev deps
uv add --group dev pytest pytest-asyncio respx
```

---

## Configuration

### `.env` variables

Create a `.env` in the project root:

```
# Telegram
TG_BOT_TOKEN=123456:ABCD...
TG_CHAT_ID=123456789

# Users (comma-separated)
TUMAR_ONE_USERS=thetimeloop,anotheruser

# Optional poll + retry knobs (fallbacks exist)
# HTTP_TIMEOUT_SEC=15
# HTTP_MAX_RETRIES=3
# HTTP_RETRY_SLEEP_SEC=0.2
# TG_MAX_RETRIES=3
# TG_RETRY_SLEEP_SEC=0.2

# Scheduler
SCHEDULE_PATH=./schedule.toml
POLL_EVERY_SEC=7200
```

> The app prefers `TUMAR_ONE_USERS` from `.env`. You can pass usernames as CLI args too.

### `schedule.toml`

```toml
timezone = "Asia/Almaty"

[defaults]
windows = ["07:00-22:00"]

[weekdays.monday]
enabled = true

[weekdays.tuesday]
enabled = true

[weekdays.wednesday]
enabled = true

[weekdays.thursday]
enabled = true

[weekdays.friday]
enabled = true

[weekdays.saturday]
enabled = true

[weekdays.sunday]
enabled = true
```

* Windows: `"HH:MM-HH:MM"`. Multiple windows allowed per day.
* If a day omits `windows`, it inherits from `[defaults]`.

---

## Run locally

```bash
# Ensure .env and schedule.toml exist
uv run python -m app.main
```

* To limit run to specific users in this session:

  ```bash
  uv run python -m app.main thetimeloop anotheruser
  ```
* The process runs a loop based on `schedule.toml` and sleeps `POLL_EVERY_SEC` seconds between passes.

---

## Docker

Build:

```bash
docker build -t tumarbot:latest .
```

Run:

```bash
docker run --rm \
  -e TG_BOT_TOKEN=123456:ABCD... \
  -e TG_CHAT_ID=123456789 \
  -e TUMAR_ONE_USERS=TestUser,anotheruser \
  -e SCHEDULE_PATH=/bot/schedule.toml \
  -e POLL_EVERY_SEC=7200 \
  -v "$PWD/state":/bot/state \
  tumarbot:latest
```

* The image sets `PYTHONPATH=/bot/src` and runs `python -m app.main`.
* Mount `state/` to persist the SQLite DB across container restarts.

---

## Message format

**Summary (first message)**

* Username
* Points (with deltas)
* Place (with **⬆️/⬇️** arrow)
* Report total (with deltas)
* Counts: **New** / **Changes**

**Per-item messages**

* **New report**: full info (created, vuln id/name, seriousness, status, points).
* **Changed report**: only the fields that actually changed (seriousness/status/points).
  No “old→new” lines if the value didn’t change.

All messages are Telegram **MarkdownV2** safe (reserved characters escaped).

---

## Storage model

* SQLite file: `state/state.db`
* Table: `user_state(username PK, snapshot_json TEXT, snapshot_hash TEXT, updated_at TEXT)`
* Exactly **one row per username**.
* `snapshot_hash` is a SHA-256 over a normalized JSON of business fields (stable ordering; excludes volatile timestamps).
* Each **Report** has a compact signature `sig`:

  * `sha256(created_at_utc_iso + "|" + vuln_id)` → **truncated to 128 bits** and **base64url** (default, 22 chars).
    See `application/report_sig.py` for options.

**First run**: baseline is saved; **no notification** by default (can be enabled with `notify_on_first=True` in `run_for_user` call).

---



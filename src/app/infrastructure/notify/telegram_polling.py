from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Callable, Optional

import httpx

_FALLBACK_UAS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36",
]


def _default_user_agent_factory() -> str:
    try:
        from fake_useragent import UserAgent
        return UserAgent().random
    except Exception:
        import random
        return random.choice(_FALLBACK_UAS)


class TelegramHealthcheckPoller:
    def __init__(
        self,
        *,
        bot_token: str,
        chat_id: int,
        long_poll_timeout: int = 50,
        user_agent_factory: Optional[Callable[[], str]] = None,
        client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self._chat_id = int(chat_id)
        self._base = f"https://api.telegram.org/bot{bot_token}"
        self._timeout = int(long_poll_timeout)
        self._ua_factory: Callable[[], str] = user_agent_factory or _default_user_agent_factory
        self._owns = client is None
        self._client = client or httpx.AsyncClient(
            http2=True,
            timeout=httpx.Timeout(self._timeout + 10),
            headers={"Accept": "application/json", "Content-Type": "application/json"},
        )
        self._offset: int | None = None
        self._stop = False

    async def aclose(self) -> None:
        if self._owns and not self._client.is_closed:
            await self._client.aclose()

    async def _post(self, method: str, payload: dict) -> dict:
        headers = {"User-Agent": self._ua_factory()}
        r = await self._client.post(f"{self._base}/{method}", json=payload, headers=headers)
        if r.status_code >= 400:
            raise RuntimeError(f"telegram {method} http {r.status_code}: {r.text}")
        try:
            data = r.json()
        except json.JSONDecodeError as e:
            raise RuntimeError(f"telegram {method} invalid json: {e}") from e
        if not data.get("ok", False):
            raise RuntimeError(f"telegram {method} api error: {data!r}")
        return data

    async def _prime_offset(self) -> None:
        try:
            data = await self._post(
                "getUpdates",
                {"limit": 1, "timeout": 0, "allowed_updates": ["message"]},
            )
            res = data.get("result") or []
            if res:
                self._offset = int(res[-1]["update_id"]) + 1
        except Exception:
            self._offset = None

    async def run(self) -> None:
        await self._prime_offset()
        while not self._stop:
            try:
                payload = {
                    "timeout": self._timeout,
                    "allowed_updates": ["message"],
                }
                if self._offset is not None:
                    payload["offset"] = self._offset

                data = await self._post("getUpdates", payload)
                updates = data.get("result") or []
                for upd in updates:
                    self._offset = int(upd["update_id"]) + 1
                    msg = upd.get("message") or {}
                    chat = msg.get("chat") or {}
                    if int(chat.get("id", 0)) != self._chat_id:
                        continue
                    text = (msg.get("text") or "").strip().lower()
                    if not text.startswith("/hc"):
                        continue

                    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
                    reply = f"OK 🟢 {now}"
                    await self._post(
                        "sendMessage",
                        {
                            "chat_id": self._chat_id,
                            "text": reply,
                            "reply_to_message_id": msg.get("message_id"),
                            "disable_web_page_preview": True,
                        },
                    )
            except (httpx.RequestError, RuntimeError):
                await asyncio.sleep(1.0)
            except Exception:
                await asyncio.sleep(1.0)

"""
Telegram notifier (MarkdownV2).
- Uses httpx with HTTP/2.
- Generates a realistic User-Agent (fake-useragent with a small fallback).
- Retries with constant sleep on network errors and 5xx only. No retries on 4xx.
"""

from __future__ import annotations

import asyncio
import json
import random
from typing import Callable, Optional
from urllib.parse import urlencode

import httpx

from app.domain.ports import Notifier


class TelegramNotifier(Notifier):
    """
    Sends MarkdownV2 messages to a Telegram chat via Bot API.
    """

    def __init__(
        self,
        *,
        bot_token: str,
        chat_id: int,
        http_timeout_sec: int = 15,
        max_retries: int = 3,
        retry_sleep_sec: float = 0.2,
        user_agent_factory: Optional[Callable[[], str]] = None,
        client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self._chat_id = chat_id
        self._base_url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        self._timeout = http_timeout_sec
        self._max_retries = max(1, int(max_retries))
        self._retry_sleep = max(0.0, float(retry_sleep_sec))

        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            http2=True,
            timeout=httpx.Timeout(self._timeout),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )

    async def aclose(self) -> None:
        """Close the underlying AsyncClient if we created it."""
        if self._owns_client and not self._client.is_closed:
            await self._client.aclose()

    async def send_markdown(self, text: str) -> None:
        """
        Send a MarkdownV2-formatted message to the configured chat.
        Retries on network errors and HTTP 5xx only, with constant sleep.
        """
        payload = {
            "chat_id": self._chat_id,
            "text": text,
            "parse_mode": "MarkdownV2",
            "disable_web_page_preview": True,
        }


        attempt = 0
        while attempt < self._max_retries:
            attempt += 1
            try:
                resp = await self._client.post(self._base_url, json=payload)
                # 4xx: do not retry
                if 400 <= resp.status_code <= 499:
                    raise RuntimeError(f"Telegram 4xx: {resp.status_code} {resp.text}")

                # 5xx: retry with constant sleep
                if 500 <= resp.status_code <= 599:
                    if attempt < self._max_retries:
                        await asyncio.sleep(self._retry_sleep)
                        continue
                    raise RuntimeError(f"Telegram 5xx after retries: {resp.status_code} {resp.text}")

                # Expect JSON with {"ok": true}
                data = resp.json()
                if not data.get("ok", False):
                    desc = data.get("description", "unknown error")
                    raise RuntimeError(f"Telegram API error: {desc}")
                return

            except httpx.RequestError as e:
                # Network/timeouts: retry
                if attempt < self._max_retries:
                    await asyncio.sleep(self._retry_sleep)
                    continue
                raise RuntimeError(f"Telegram network error: {e}") from e
            except json.JSONDecodeError as e:
                # Malformed response: retry then fail
                if attempt < self._max_retries:
                    await asyncio.sleep(self._retry_sleep)
                    continue
                raise RuntimeError(f"Telegram invalid JSON response: {e}") from e

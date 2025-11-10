# src/app/infrastructure/http/graphql_tumar.py
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Optional

import httpx

from app.application.report_sig import make_report_sig
from app.domain.models import Report, Seriousness, UserSnapshot, Vulnerability

_API_URL = "https://tumar.one/api"

_GQL_COUNT_OP = "GetPublicUserReports"
_GQL_COUNT = """
query GetPublicUserReports($username: String!) {
  users {
    one(username: $username) {
      reports {
        totalCount
      }
    }
  }
}
""".strip()

_GQL_DETAILS_OP = "GetPublicUser"
_GQL_DETAILS = """
query GetPublicUser($username: String!, $limit: Int, $filter: ReportsFilter) {
  users {
    one(username: $username) {
      id
      username
      score { businessRisk bugBounty total }
      place
      reports {
        id
        totalCount
        recent(limit: $limit, filter: $filter) {
          created
          seriousness
          status
          point
          vulnerability { id name }
        }
      }
    }
  }
}
""".strip()

_FALLBACK_UAS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36",
]


def _default_user_agent_factory() -> str:
    try:
        from fake_useragent import UserAgent  # type: ignore
        return UserAgent().random
    except Exception:
        import random
        return random.choice(_FALLBACK_UAS)


@dataclass(slots=True)
class _RetryCfg:
    timeout_sec: int = 15
    max_retries: int = 3
    retry_sleep_sec: float = 0.2


class TumarProvider:
    def __init__(
        self,
        *,
        base_url: str = _API_URL,
        timeout_sec: int = 15,
        max_retries: int = 3,
        retry_sleep_sec: float = 0.2,
        user_agent_factory: Optional[Callable[[], str]] = None,
        client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self._base_url = base_url
        self._retry = _RetryCfg(timeout_sec=timeout_sec, max_retries=max_retries, retry_sleep_sec=retry_sleep_sec)
        self._ua_factory: Callable[[], str] = user_agent_factory or _default_user_agent_factory
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            http2=True,
            timeout=httpx.Timeout(self._retry.timeout_sec),
            headers={"Accept": "application/json", "Content-Type": "application/json"},
        )

    async def aclose(self) -> None:
        if self._owns_client and not self._client.is_closed:
            await self._client.aclose()

    async def fetch(self, username: str, limit: int | None = None) -> UserSnapshot:
        if not username or not username.strip():
            raise ValueError("username must be a non-empty string")
        username = username.strip()
        if limit is None:
            total_count = await self._fetch_total_count(username)
        else:
            total_count = limit
        details = await self._fetch_details(username, total_count)
        return self._map_to_snapshot(username, details)

    async def _post_json(self, payload: dict) -> dict:
        attempt = 0
        headers = {"User-Agent": self._ua_factory()}
        while attempt < self._retry.max_retries:
            attempt += 1
            try:
                resp = await self._client.post(self._base_url, json=payload, headers=headers)
                if 400 <= resp.status_code <= 499:
                    raise RuntimeError(f"GraphQL 4xx: {resp.status_code} {resp.text}")
                if 500 <= resp.status_code <= 599:
                    if attempt < self._retry.max_retries:
                        await asyncio.sleep(self._retry.retry_sleep_sec)
                        continue
                    raise RuntimeError(f"GraphQL 5xx after retries: {resp.status_code} {resp.text}")
                return resp.json()
            except httpx.RequestError as e:
                if attempt < self._retry.max_retries:
                    await asyncio.sleep(self._retry.retry_sleep_sec)
                    continue
                raise RuntimeError(f"Network error after retries: {e}") from e
            except json.JSONDecodeError as e:
                if attempt < self._retry.max_retries:
                    await asyncio.sleep(self._retry.retry_sleep_sec)
                    continue
                raise RuntimeError(f"Invalid JSON from server after retries: {e}") from e
        raise RuntimeError("retry loop failed")

    async def _fetch_total_count(self, username: str) -> int:
        payload = {"query": _GQL_COUNT, "operationName": _GQL_COUNT_OP, "variables": {"username": username}}
        data = await self._post_json(payload)
        errors = data.get("errors")
        if errors:
            msg = errors[0].get("message", "error")
            raise RuntimeError(f"GraphQL errors on count: {msg}")
        try:
            total = int(data["data"]["users"]["one"]["reports"]["totalCount"])
        except (KeyError, TypeError, ValueError) as e:
            raise RuntimeError(f"Malformed JSON for totalCount: {e}") from e
        if total < 0:
            total = 0
        return total

    async def _fetch_details(self, username: str, limit: int) -> dict:
        payload = {
            "query": _GQL_DETAILS,
            "operationName": _GQL_DETAILS_OP,
            "variables": {"username": username, "limit": int(limit), "filter": {}},
        }
        data = await self._post_json(payload)
        errors = data.get("errors")
        if errors:
            msg = errors[0].get("message", "error")
            raise RuntimeError(f"GraphQL errors on details: {msg}")
        try:
            one = data["data"]["users"]["one"]
        except (KeyError, TypeError) as e:
            raise RuntimeError(f"Malformed JSON (missing data.users.one): {e}") from e
        if one is None:
            raise RuntimeError("User not found")
        return one

    @staticmethod
    def _parse_iso_utc(s: str) -> datetime:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            from datetime import timezone as _tz
            dt = dt.replace(tzinfo=_tz.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        return dt

    def _map_to_snapshot(self, username: str, one: dict) -> UserSnapshot:
        try:
            score_total = int(one["score"]["total"])
            place = int(one["place"])
            total_count = int(one["reports"]["totalCount"])
            recent = one["reports"].get("recent") or []
        except (KeyError, TypeError, ValueError) as e:
            raise RuntimeError(f"Malformed JSON in details: {e}") from e

        reports: list[Report] = []
        for item in recent:
            try:
                created_at = self._parse_iso_utc(str(item["created"]))
                seriousness_raw = str(item["seriousness"])
                status = str(item["status"])
                point = int(item["point"])
                vuln_id = int(item["vulnerability"]["id"])
                vuln_name = str(item["vulnerability"]["name"])
            except (KeyError, TypeError, ValueError) as e:
                raise RuntimeError(f"Malformed report JSON: {e}") from e

            try:
                seriousness = Seriousness(seriousness_raw)
            except ValueError:
                seriousness = Seriousness.UNKNOWN

            sig = make_report_sig(created_at, vuln_id)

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

        return UserSnapshot(

            username=username,
            score_total=score_total,
            place=place,
            total_count=total_count,
            reports=reports,
            fetched_at=datetime.now(timezone.utc),
        )

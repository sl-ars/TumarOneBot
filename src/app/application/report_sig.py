from __future__ import annotations

import base64
import hashlib
from datetime import datetime, timezone


def make_report_sig(created_at: datetime, vuln_id: int, *, bits: int = 128, encoding: str = "b64") -> str:
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    created_iso = created_at.astimezone(timezone.utc).isoformat()
    raw = f"{created_iso}|{int(vuln_id)}".encode("utf-8")

    digest = hashlib.sha256(raw).digest()
    if bits % 8 != 0 or bits <= 0 or bits > 256:
        raise ValueError("bits must be a positive multiple of 8 up to 256")
    out = digest[: bits // 8]

    if encoding == "hex":
        return out.hex()
    if encoding == "b64":
        return base64.urlsafe_b64encode(out).rstrip(b"=").decode("ascii")
    raise ValueError("encoding must be 'b64' or 'hex'")

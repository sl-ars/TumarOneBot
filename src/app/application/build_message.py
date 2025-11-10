from __future__ import annotations

from datetime import timezone

from app.domain.models import ChangeSet, Report, Seriousness, UserSnapshot


def _esc(s: str) -> str:
    if not s:
        return s
    s = s.replace("\\", "\\\\")
    for ch in "_*[]()~`>#+-=|{}.!":
        s = s.replace(ch, f"\\{ch}")
    return s


def _fmt_ts(dt) -> str:
    return _esc(dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M"))


def _fmt_num(n: int) -> str:
    return _esc(str(n))


def _fmt_delta(n: int) -> str:
    return _esc(f"{n:+d}" if n >= 0 else f"{n}")


def _sev_text(s: Seriousness) -> str:
    if s == Seriousness.HIGH:
        return f"🔴 {_esc(s.value)}"
    if s == Seriousness.MIDDLE:
        return f"🟠 {_esc(s.value)}"
    if s == Seriousness.LOW:
        return f"🟢 {_esc(s.value)}"
    return f"⚪ {_esc(s.value)}"


def _value_line_points(current: int, old: int | None, delta: int) -> str:
    if old is None or delta == 0:
        return f"🧮 Points: {_fmt_num(current)}"
    return (
        f"🧮 Points: {_fmt_num(current)}  "
        f"\\({_fmt_num(old)}→{_fmt_num(current)}, {_fmt_delta(delta)}\\)"
    )


def _value_line_place(current: int, old: int | None, delta: int) -> str:
    if old is None or delta == 0:
        return f"🏁 Place: {_fmt_num(current)}"
    arrow = "⬆️" if delta < 0 else "⬇️"
    return (
        f"🏁 Place: {_fmt_num(current)}  "
        f"{arrow} \\({_fmt_num(old)}→{_fmt_num(current)}, {_fmt_delta(delta)}\\)"
    )


def _value_line_total(current: int, old: int | None, delta: int) -> str:
    if old is None or delta == 0:
        return f"🗂 Report total: {_fmt_num(current)}"
    return (
        f"🗂 Report total: {_fmt_num(current)}  "
        f"\\({_fmt_num(old)}→{_fmt_num(current)}, {_fmt_delta(delta)}\\)"
    )


def _summary(ch: ChangeSet, cur: UserSnapshot) -> str:
    old_score = cur.score_total - ch.delta_score
    old_place = cur.place - ch.delta_place
    old_total = cur.total_count - ch.delta_total_count

    lines = []
    lines.append("✨ *Update*")
    lines.append(f"👤 User: `{_esc(cur.username)}`")
    lines.append(_value_line_points(cur.score_total, old_score, ch.delta_score))
    lines.append(_value_line_place(cur.place, old_place, ch.delta_place))
    lines.append(_value_line_total(cur.total_count, old_total, ch.delta_total_count))
    lines.append(f"🆕 New: {len(ch.new_reports)}   🔄 Changes: {len(ch.changed_reports)}")
    return "\n".join(lines)


def _new_report_block(username: str, r: Report) -> str:
    lines = []
    lines.append("🆕 *New report*")
    lines.append(f"👤 User: `{_esc(username)}`")
    lines.append(f"🕒 {_fmt_ts(r.created_at)}")
    lines.append(f"🐞 {_esc(r.vulnerability.name)} \\(id\\={_fmt_num(r.vulnerability.id)}\\)")
    lines.append(f"⚖️ {_sev_text(r.seriousness)}")
    lines.append(f"🏷 {_esc(r.status)}")
    lines.append(f"🧮 {_fmt_delta(r.point)}")
    return "\n".join(lines)


def _changed_report_block(username: str, old: Report, new: Report) -> str:
    lines = []
    lines.append("🔄 *Changed report*")
    lines.append(f"👤 User: `{_esc(username)}`")
    lines.append(f"🕒 {_fmt_ts(new.created_at)}")
    lines.append(f"🐞 {_esc(new.vulnerability.name)} \\(id\\={_fmt_num(new.vulnerability.id)}\\)")

    seriousness_line = f"⚖️ {_sev_text(old.seriousness)}"
    if old.seriousness != new.seriousness:
        seriousness_line += f" → {_sev_text(new.seriousness)}"
    lines.append(seriousness_line)

    status_line = f"🏷 {_esc(old.status)}"
    if old.status != new.status:
        status_line += f" → {_esc(new.status)}"
    lines.append(status_line)

    point_line = f"🧮 {_fmt_num(old.point)}"
    if old.point != new.point:
        delta = new.point - old.point
        point_line += f" → {_fmt_num(new.point)}  \\({_fmt_delta(delta)}\\)"
    lines.append(point_line)

    return "\n".join(lines)


def build_messages(changes: ChangeSet, current: UserSnapshot) -> list[str]:
    out: list[str] = []
    out.append(_summary(changes, current))

    if changes.new_reports:
        for r in sorted(changes.new_reports, key=lambda x: (x.created_at, x.vulnerability.id, x.sig)):
            out.append(_new_report_block(current.username, r))

    if changes.changed_reports:
        pairs = sorted(
            changes.changed_reports.items(),
            key=lambda kv: (kv[1].created_at, kv[1].vulnerability.id, kv[1].sig),
        )
        for old, new in pairs:
            out.append(_changed_report_block(current.username, old, new))

    return out

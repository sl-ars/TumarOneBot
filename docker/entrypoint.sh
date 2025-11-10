#!/usr/bin/env sh
set -eu

STATE_DIR="${STATE_DIR:-/bot/state}"
FALLBACK_UID="${FALLBACK_UID:-65534}"
FALLBACK_GID="${FALLBACK_GID:-65534}"

mkdir -p "$STATE_DIR"

MUID="$(stat -c %u "$STATE_DIR" 2>/dev/null || echo 0)"
MGID="$(stat -c %g "$STATE_DIR" 2>/dev/null || echo 0)"

[ "$MUID" -eq 0 ] && MUID="$FALLBACK_UID"
[ "$MGID" -eq 0 ] && MGID="$FALLBACK_GID"

if ! gosu "$MUID:$MGID" sh -c "touch '$STATE_DIR/.perm_test' 2>/dev/null && rm -f '$STATE_DIR/.perm_test'"; then
  chown -R "$MUID:$MGID" "$STATE_DIR" 2>/dev/null || true
fi

cd /bot
exec gosu "$MUID:$MGID" python /bot/main.py

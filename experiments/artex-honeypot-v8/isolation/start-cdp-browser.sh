#!/usr/bin/env bash
set -Eeuo pipefail

CHROME="${HOME}/.cache/puppeteer/chrome/linux-157.0.8103.50/chrome-linux64/chrome"
PROFILE="${HOME}/.cache/artex-chrome-mcp-profile"
export LD_LIBRARY_PATH="${HOME}/.local/share/chrome-devtools-deps/root/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
[[ -x "$CHROME" ]] || { echo "Chrome for Testing not found: $CHROME" >&2; exit 1; }

mkdir -p "$PROFILE"
echo "Launching a dedicated WSLg Chrome profile with CDP bound to localhost only."
echo "Sign in to ARTEX in the Chrome window; do not share your password or cookies."

exec "$CHROME" \
  --user-data-dir="$PROFILE" \
  --remote-debugging-address=127.0.0.1 \
  --remote-debugging-port=9222 \
  --no-first-run \
  --no-default-browser-check \
  --disable-background-networking \
  --disable-sync \
  --disable-component-update \
  --host-resolver-rules="MAP * ~NOTFOUND, EXCLUDE 127.0.0.1" \
  http://127.0.0.1:18787/function/traffic/

#!/usr/bin/env bash
# Retake every docs screenshot: starts a fresh server, a stand-in model and the sample apps, then drives Chromium
# with the extension loaded. Needs the server's Python requirements, tesseract, Node with Playwright, and xvfb-run
# (Chrome extensions need a headed browser). Usage: docs/screenshots/run.sh [only-these-shots...]
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; repo="$(cd "$here/../.." && pwd)"
data="$(mktemp -d)"; pids=()
cleanup() { kill "${pids[@]}" 2>/dev/null || true; rm -rf "$data"; }
trap cleanup EXIT
python3 "$here/stand-in-model.py" 11435 0.6 & pids+=($!)
python3 -m http.server 8301 --bind 127.0.0.1 -d "$here/sample-apps" >/dev/null 2>&1 & pids+=($!)
python3 -m http.server 8302 --bind 127.0.0.1 -d "$here/sample-apps" >/dev/null 2>&1 & pids+=($!)
(cd "$repo/server" && TRAILMARK_DATA="$data" TRAILMARK_TOKEN=docs-setup-key TRAILMARK_PUBLIC_URL=http://localhost:8099 \
  OLLAMA_URL=http://127.0.0.1:11435 exec python3 -m uvicorn app.main:app --port 8099 --log-level warning) & pids+=($!)
for i in $(seq 50); do curl -sf http://127.0.0.1:8099/healthz >/dev/null && break; sleep 0.2; done
xvfb-run -a -s "-screen 0 1600x1200x24" node "$here/make.mjs" "$@"

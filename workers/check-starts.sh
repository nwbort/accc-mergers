#!/usr/bin/env bash
# Start one Worker in the local Workers runtime and check that it answers.
#
#   bash workers/check-starts.sh workers/<worker-name>
#
# `wrangler deploy --dry-run` only bundles, so a Worker the runtime refuses to
# load (a constant exported from the entry module, a throw at the top level)
# gets past it. Run by workers-test.yml; needs `npm ci` first, but no Cloudflare
# login.
#
# Any HTTP status passes: accc-register-watcher only handles email, so it
# answers 500 for having no fetch handler, and has still started. A Worker that
# can't start gets no answer, because `wrangler dev` exits.
set -uo pipefail
# Job control, so the background job below gets a process group of its own and
# the cleanup reaches workerd as well as wrangler.
set -m

TIMEOUT=60 # seconds; both Workers normally answer in under 10

cd "${1:?usage: check-starts.sh <worker directory>}" || exit 1
worker="$(basename "$PWD")"

# A port nothing else holds, so the answer can only have come from this Worker.
port="$(node -e 'const s = require("net").createServer().listen(0, "127.0.0.1", () => { console.log(s.address().port); s.close(); })')" || exit 1
log="$(mktemp)"

node_modules/.bin/wrangler dev --local --ip 127.0.0.1 --port "$port" --inspector-port 0 \
  >"$log" 2>&1 </dev/null &
pid=$!
trap 'kill -- "-$pid" 2>/dev/null; wait "$pid" 2>/dev/null; rm -f "$log"' EXIT

deadline=$((SECONDS + TIMEOUT))
while ((SECONDS < deadline)); do
  if status="$(curl -s --noproxy '*' --max-time 5 -o /dev/null -w '%{http_code}' "http://127.0.0.1:$port/")"; then
    echo "$worker started (GET / answered $status)"
    exit 0
  fi
  if ! kill -0 "$pid" 2>/dev/null; then
    cat "$log"
    echo "$worker failed to start: wrangler dev exited" >&2
    exit 1
  fi
  sleep 0.5
done

cat "$log"
echo "$worker gave no answer within ${TIMEOUT}s" >&2
exit 1

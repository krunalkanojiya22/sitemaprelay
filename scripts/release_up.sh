#!/bin/sh
# Bring up a FRESH release-candidate stack (new volumes) beside any other stack.
#   scripts/release_up.sh up      create volumes, download the model, start everything
#   scripts/release_up.sh down    remove the stack and its volumes (destroys its data)
# Port RC_PORT (default 8030). Search limits are raised for benchmarking only.
set -eu
cd "$(dirname "$0")/.."
P="${RC_PROJECT:-sitemaprelay-rc}"
PORT="${RC_PORT:-8030}"
mkdir -p .release
[ -f .release/dns.json ] || echo '{}' > .release/dns.json
[ -f .release/metrics-token ] || (umask 077; openssl rand -hex 24 > .release/metrics-token)

export COMPOSE_PROJECT_NAME="$P" WEB_PORT="$PORT" PUBLIC_ORIGIN="http://localhost:$PORT"
export METRICS_TOKEN="$(cat .release/metrics-token)"
export SEARCH_LIMIT_PER_CALLER=100000 SEARCH_LIMIT_PER_SITE=100000

case "${1:-}" in
up)
  docker compose --profile model run --rm ollama-pull
  docker compose up -d --build --wait db web worker embedder ollama
  docker rm -f "$P-stubdns" >/dev/null 2>&1 || true
  docker run -d --name "$P-stubdns" --network "${P}_internal" \
    -v "$PWD/.release:/data:ro" -v "$PWD/scripts/stub_dns.py:/stub_dns.py:ro" \
    python:3.13-slim python /stub_dns.py /data/dns.json >/dev/null
  ip="$(docker inspect -f "{{(index .NetworkSettings.Networks \"${P}_internal\").IPAddress}}" "$P-stubdns")"
  echo "$ip" > .release/dns-ip
  DNS_NAMESERVERS="$ip" docker compose up -d --wait web
  echo "release stack ready at $PUBLIC_ORIGIN (stub DNS $ip)"
  ;;
down)
  docker rm -f "$P-stubdns" >/dev/null 2>&1 || true
  docker compose down -v --remove-orphans
  ;;
*)
  echo "usage: $0 up|down" >&2
  exit 2
  ;;
esac

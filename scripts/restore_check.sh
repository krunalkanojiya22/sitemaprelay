#!/bin/sh
# Restore a dump into a FRESH stack (new volumes) so it can be exercised:
#   scripts/restore_check.sh backups/FILE.dump [up|down]
# Project sitemaprelay-restore on port RESTORE_PORT (default 8031). By default only the
# database and web run, with hybrid search off (keyword results; the model server is not
# started). Set RESTORE_WITH_MODEL=1 to also start the model and embedder, which reuse
# the model volume MODEL_VOLUME.
set -eu
cd "$(dirname "$0")/.."
dump="${1:?usage: restore_check.sh FILE.dump [up|down]}"
P="${RESTORE_PROJECT:-sitemaprelay-restore}"
PORT="${RESTORE_PORT:-8031}"
export COMPOSE_PROJECT_NAME="$P" WEB_PORT="$PORT" PUBLIC_ORIGIN="http://localhost:$PORT"
if [ "${RESTORE_WITH_MODEL:-0}" = 1 ]; then
  mkdir -p .release
  cat > .release/compose.restore.yaml <<EOT
volumes:
  ollama-models:
    external: true
    name: ${MODEL_VOLUME:-sitemaprelay-rc_ollama-models}
EOT
  export COMPOSE_FILE="compose.yaml:.release/compose.restore.yaml"
  services="web worker embedder ollama"
else
  export HYBRID_ENABLED=false
  services="web"
fi
case "${2:-up}" in
up)
  docker compose up -d --build --wait db
  # --clean keeps this safe to repeat; the target is an empty database.
  docker compose exec -T db pg_restore -U sitemaprelay -d sitemaprelay \
    --no-owner --clean --if-exists < "$dump"
  # shellcheck disable=SC2086
  docker compose up -d --build --wait $services
  echo "restored stack ready at $PUBLIC_ORIGIN"
  ;;
down)
  docker compose down -v --remove-orphans
  ;;
esac

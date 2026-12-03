#!/bin/sh
# Create .env with a random database password and metrics token. Safe to run repeatedly.
set -eu
cd "$(dirname "$0")/.."
if [ -f .env ]; then
  echo ".env already exists; leaving it unchanged"
  exit 0
fi
umask 077
password="$(openssl rand -hex 24)"
metrics="$(openssl rand -hex 24)"
sed -e "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=${password}/" \
  -e "s/^METRICS_TOKEN=.*/METRICS_TOKEN=${metrics}/" .env.example > .env
echo "created .env"

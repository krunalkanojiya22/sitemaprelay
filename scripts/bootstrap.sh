#!/bin/sh
# Create .env with a random database password. Safe to run repeatedly.
set -eu
cd "$(dirname "$0")/.."
if [ -f .env ]; then
  echo ".env already exists; leaving it unchanged"
  exit 0
fi
umask 077
password="$(openssl rand -hex 24)"
sed "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=${password}/" .env.example > .env
echo "created .env"

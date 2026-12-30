#!/bin/sh
set -eu

DATA_DIR="/app/data_persist"

if [ "$(id -u)" -eq 0 ]; then
  mkdir -p "${DATA_DIR}"
  chown -R polymd:polymd "${DATA_DIR}"
  exec setpriv \
    --reuid="$(id -u polymd)" \
    --regid="$(id -g polymd)" \
    --init-groups \
    -- "$@"
fi

mkdir -p "${DATA_DIR}" 2>/dev/null || true
exec "$@"

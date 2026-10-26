#!/usr/bin/env sh
set -e

# If running as root (Docker default), ensure /data permissions and step down to coordinator user
if [ "$(id -u)" = "0" ]; then
    mkdir -p /data
    chown -R coordinator:coordinator /data 2>/dev/null || true
    chmod 775 /data 2>/dev/null || true
    exec gosu coordinator python -m app.main "$@"
fi

exec python -m app.main "$@"

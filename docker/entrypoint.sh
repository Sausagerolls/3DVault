#!/bin/sh
# Runs the API and the background worker. Drops to PUID:PGID when given so
# files written to the NAS shares belong to the right user.
set -e

# Home Assistant add-on: the Supervisor writes the add-on's options to /data/options.json.
if [ -n "$SUPERVISOR_TOKEN" ] && [ -f /data/options.json ]; then
  eval "$(python /app/ha_options.py /data/options.json)"
  mkdir -p "$VAULT_LIBRARY" "$VAULT_INBOX" "$VAULT_DATA"
  # So the 3DVault integration in Home Assistant finds this add-on by itself.
  python /app/ha_discovery.py &
fi

PORT="${VAULT_PORT:-8000}"
RUN=""
if [ -n "$PUID" ] && [ -n "$PGID" ] && [ "$(id -u)" = "0" ]; then
  chown -R "$PUID:$PGID" "$VAULT_DATA"
  chown "$PUID:$PGID" "$VAULT_LIBRARY" "$VAULT_INBOX" 2>/dev/null || true
  # Keep access to USB cameras passed in with --device, which belong to their own group.
  VIDEO_GIDS="$(stat -c %g /dev/video* 2>/dev/null | sort -un | paste -sd, -)"
  if [ -n "$VIDEO_GIDS" ]; then
    RUN="setpriv --reuid=$PUID --regid=$PGID --groups=$VIDEO_GIDS"
  else
    RUN="setpriv --reuid=$PUID --regid=$PGID --clear-groups"
  fi
fi
umask "${UMASK:-002}"

# Keep the worker alive; it is safe to restart at any time.
(
  while true; do
    $RUN python -m app.worker || echo "worker exited ($?), restarting in 5s"
    sleep 5
  done
) &

exec $RUN uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --proxy-headers --forwarded-allow-ips='*' --timeout-keep-alive 75

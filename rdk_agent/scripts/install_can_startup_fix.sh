#!/usr/bin/env bash
set -euo pipefail

RESTART=0

for arg in "$@"; do
    case "$arg" in
        --restart)
            RESTART=1
            ;;
        -h|--help)
            echo "Usage: $0 [--restart]"
            exit 0
            ;;
        *)
            echo "ERROR: unknown argument: $arg" >&2
            echo "Usage: $0 [--restart]" >&2
            exit 1
            ;;
    esac
done

DROPIN_DIR="/etc/systemd/system/hg-agent.service.d"
DROPIN_FILE="$DROPIN_DIR/10-can-reset-before-start.conf"

echo "===== Install CAN startup reset fix ====="
echo "Drop-in: $DROPIN_FILE"

sudo mkdir -p "$DROPIN_DIR"

sudo tee "$DROPIN_FILE" >/dev/null <<'EOF'
[Service]
PermissionsStartOnly=true
ExecStartPre=
ExecStartPre=/bin/bash -lc 'ip link set can0 down 2>/dev/null || true; sleep 1; ip link set can0 up type can bitrate 500000; sleep 3'
EOF

sudo systemctl daemon-reload

echo "Installed CAN startup reset drop-in."
echo "systemctl daemon-reload completed."

if [ "$RESTART" -eq 1 ]; then
    echo "Restarting hg-agent.service..."
    sudo systemctl restart hg-agent.service
    echo "Restart requested and completed."
else
    echo "Not restarting hg-agent.service. Reboot or run this script with --restart when ready."
fi

#!/usr/bin/env bash
set -euo pipefail

SERVICE="${HG_AGENT_SERVICE:-hg-agent.service}"
SYSFS_ROOT="${PWM_SYSFS_ROOT:-/sys/class/pwm}"
DEFAULT_PERIOD_NS="${HG_LED_PWM_DEFAULT_PERIOD_NS:-20000000}"
HELPER="/usr/local/sbin/hg-agent-led-pwm-permissions.sh"
DROPIN_DIR="/etc/systemd/system/${SERVICE}.d"
DROPIN_FILE="$DROPIN_DIR/20-led-pwm-permissions.conf"
PREPARE_ONLY=0

for arg in "$@"; do
    case "$arg" in
        --prepare-only)
            PREPARE_ONLY=1
            ;;
        -h|--help)
            echo "Usage: $0 [--prepare-only]"
            exit 0
            ;;
        *)
            echo "ERROR: unknown argument: $arg" >&2
            echo "Usage: $0 [--prepare-only]" >&2
            exit 1
            ;;
    esac
done

as_root() {
    if [ "$(id -u)" -eq 0 ]; then
        "$@"
    else
        sudo "$@"
    fi
}

write_sysfs() {
    local value="$1"
    local path="$2"

    if [ "$(id -u)" -eq 0 ]; then
        printf "%s" "$value" >"$path"
    else
        printf "%s" "$value" | sudo tee "$path" >/dev/null
    fi
}

read_service_user() {
    local user
    user="$(systemctl show -p User --value "$SERVICE" 2>/dev/null || true)"
    if [ -z "$user" ]; then
        user="${HG_AGENT_USER:-sunrise}"
        echo "WARN: $SERVICE has no explicit User=; preparing PWM files for $user." >&2
    fi
    echo "$user"
}

read_service_group() {
    local user="$1"
    local group
    group="$(systemctl show -p Group --value "$SERVICE" 2>/dev/null || true)"
    if [ -z "$group" ]; then
        group="$(id -gn "$user" 2>/dev/null || true)"
    fi
    if [ -z "$group" ]; then
        group="$user"
    fi
    echo "$group"
}

chip_identity() {
    local chip="$1"

    printf "%s\n" "$chip"
    readlink -f "$chip" 2>/dev/null || true
    readlink -f "$chip/device" 2>/dev/null || true

    for file in \
        "$chip/name" \
        "$chip/uevent" \
        "$chip/device/uevent" \
        "$chip/device/of_node/full_name" \
        "$chip/device/of_node/name" \
        "$chip/device/modalias"
    do
        if [ -r "$file" ]; then
            cat "$file" 2>/dev/null || true
            printf "\n"
        fi
    done
}

find_pwm_chip() {
    local controller="$1"
    local chip

    for chip in "$SYSFS_ROOT"/pwmchip*; do
        [ -d "$chip" ] || continue
        if [[ "$(chip_identity "$chip")" == *"$controller"* ]]; then
            echo "$chip"
            return 0
        fi
    done

    return 1
}

prepare_pwm_channel() {
    local label="$1"
    local controller="$2"
    local channel="$3"
    local user="$4"
    local group="$5"

    local chip
    if ! chip="$(find_pwm_chip "$controller")"; then
        echo "ERROR: PWM controller $controller for $label not found under $SYSFS_ROOT" >&2
        exit 1
    fi

    local pwm="$chip/pwm$channel"
    if [ ! -d "$pwm" ]; then
        if ! write_sysfs "$channel" "$chip/export"; then
            sleep 0.1
        fi
        for _ in $(seq 1 20); do
            [ -d "$pwm" ] && break
            sleep 0.05
        done
    fi

    if [ ! -d "$pwm" ]; then
        echo "ERROR: failed to export $label controller=$controller channel=$channel" >&2
        exit 1
    fi

    local period
    period="$(cat "$pwm/period" 2>/dev/null || echo 0)"
    if ! printf "%s" "$period" | grep -Eq '^[0-9]+$'; then
        period=0
    fi

    if [ "$period" -le 0 ]; then
        write_sysfs 0 "$pwm/enable" || true
        write_sysfs 0 "$pwm/duty_cycle"
        write_sysfs "$DEFAULT_PERIOD_NS" "$pwm/period"
    fi

    local file
    for file in "$pwm/enable" "$pwm/duty_cycle" "$pwm/period" "$pwm/polarity"; do
        if [ -e "$file" ]; then
            as_root chown "$user:$group" "$file"
            as_root chmod u+rw,go-rwx "$file"
        fi
    done

    echo "Prepared $label: $chip pwm$channel owner=$user:$group"
}

prepare_all() {
    if [ ! -d "$SYSFS_ROOT" ]; then
        echo "ERROR: PWM sysfs root not found: $SYSFS_ROOT" >&2
        exit 1
    fi

    local user
    local group
    user="$(read_service_user)"
    if ! id -u "$user" >/dev/null 2>&1; then
        echo "ERROR: service user does not exist: $user" >&2
        exit 1
    fi

    group="$(read_service_group "$user")"
    if ! getent group "$group" >/dev/null 2>&1; then
        echo "ERROR: service group does not exist: $group" >&2
        exit 1
    fi

    prepare_pwm_channel "LED1" "34140000" "0" "$user" "$group"
    prepare_pwm_channel "LED2" "34140000" "1" "$user" "$group"
    prepare_pwm_channel "LED3" "34170000" "0" "$user" "$group"
}

install_dropin() {
    as_root install -m 0755 "$0" "$HELPER"
    as_root mkdir -p "$DROPIN_DIR"

    local tmp
    tmp="$(mktemp)"
    cat >"$tmp" <<EOF
[Service]
PermissionsStartOnly=true
ExecStartPre=+$HELPER --prepare-only
EOF

    as_root install -m 0644 "$tmp" "$DROPIN_FILE"
    rm -f "$tmp"
    as_root systemctl daemon-reload

    echo "Installed LED PWM systemd drop-in: $DROPIN_FILE"
    echo "Installed LED PWM helper: $HELPER"
}

echo "===== Install LED PWM permission setup ====="

if [ "$PREPARE_ONLY" -eq 0 ]; then
    install_dropin
fi

prepare_all

echo "LED PWM permission setup completed."

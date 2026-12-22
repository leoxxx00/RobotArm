#!/usr/bin/env bash
set -euo pipefail

project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
robot_service=Adeept_Robot.service
hotspot_service=wifi-hotspot-manager.service
unit_dir=/etc/systemd/system
state_dir=/var/lib/adeept-robot
hotspot_dir=/usr/local/libexec/adeept-robot
hotspot_config=/etc/adeept-robot-hotspot.conf
enable_hotspot=false

case "${1:-}" in
    --hotspot) enable_hotspot=true ;;
    -h|--help)
        printf 'Usage: sudo bash %s [--hotspot]\n' "$0"
        printf 'Install and enable the Raspberry Pi robot service. Add --hotspot for Wi-Fi fallback.\n'
        exit 0
        ;;
    '') ;;
    *) printf 'Unknown option: %s\n' "$1" >&2; exit 2 ;;
esac

if (( $# > 1 )); then
    printf 'Pass at most one option.\n' >&2
    exit 2
fi

if (( EUID != 0 )) || [[ -z ${SUDO_USER:-} || $SUDO_USER == root ]]; then
    printf 'Run this script with sudo from the Raspberry Pi user account.\n' >&2
    exit 1
fi

if ! command -v raspi-config >/dev/null || [[ ! -d /run/systemd/system ]]; then
    printf 'This installer requires Raspberry Pi OS with systemd.\n' >&2
    exit 1
fi

robot_user=$SUDO_USER
user_record=$(getent passwd "$robot_user")
IFS=: read -r _ _ _ _ _ robot_home _ <<< "$user_record"
venv="$robot_home/.local/share/adeept-robot/venv"
server="$project_dir/Server/WebServer.py"
if ! runuser -u "$robot_user" -- test -r "$server"; then
    printf 'The Raspberry Pi user must be able to read %s\n' "$server" >&2
    exit 1
fi
if systemctl is-enabled --quiet "$hotspot_service"; then
    enable_hotspot=true
fi
if $enable_hotspot; then
    if ! command -v nmcli >/dev/null || ! systemctl is-enabled --quiet NetworkManager.service; then
        printf 'Hotspot fallback requires an enabled NetworkManager service.\n' >&2
        exit 1
    fi
fi

apt-get update
apt-get install -y python3-venv python3-gpiozero python3-lgpio python3-smbus \
    python3-libgpiod i2c-tools
runuser -u "$robot_user" -- python3 -m venv --system-site-packages "$venv"
runuser -u "$robot_user" -- "$venv/bin/python" -m pip install \
    'Flask>=3.1,<4' 'websockets>=13.1,<16' psutil adafruit-blinka \
    adafruit-circuitpython-motor adafruit-circuitpython-pca9685
raspi-config nonint do_i2c 0

install -d -o "$robot_user" -m 0750 "$state_dir"
if [[ ! -e "$state_dir/plan.json" ]]; then
    seed="$project_dir/Server/plan.json"
    # Older versions saved relative to their working directory, usually the user's home.
    if [[ -f "$robot_home/plan.json" ]]; then
        seed="$robot_home/plan.json"
    fi
    runuser -u "$robot_user" -- install -m 0600 "$seed" "$state_dir/plan.json"
fi

staging_dir=$(mktemp -d)
trap 'rm -rf -- "$staging_dir"' EXIT

# systemd expands both percent specifiers and dollar variables in ExecStart.
unit_argument() {
    local value=$1
    value=${value//%/%%}
    value=${value//\$/\$\$}
    value=${value//\\/\\\\}
    value=${value//\"/\\\"}
    printf '"%s"' "$value"
}

if $enable_hotspot; then
    install -d "$hotspot_dir"
    install -o root -g root -m 0755 "$project_dir/wifi_hotspot_manager.sh" "$hotspot_dir/"
    if [[ ! -e "$hotspot_config" ]]; then
        password=$(python3 -c 'import secrets; print(secrets.token_urlsafe(18))')
        printf 'HOTSPOT_PASSWORD=%s\n' "$password" > "$staging_dir/hotspot.conf"
        install -o root -g root -m 0600 "$staging_dir/hotspot.conf" "$hotspot_config"
    fi
    cat > "$staging_dir/$hotspot_service" <<UNIT
[Unit]
Description=Adeept Wi-Fi hotspot fallback
After=NetworkManager.service
Wants=NetworkManager.service

[Service]
Type=oneshot
EnvironmentFile=$hotspot_config
ExecStart=$hotspot_dir/wifi_hotspot_manager.sh
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
UNIT
    install -m 0644 "$staging_dir/$hotspot_service" "$unit_dir/"
fi

cat > "$staging_dir/$robot_service" <<UNIT
[Unit]
Description=Adeept robot arm controller
After=network.target $hotspot_service

[Service]
Type=simple
User=$robot_user
SupplementaryGroups=i2c gpio
Environment=GPIOZERO_PIN_FACTORY=lgpio
ExecStart=$(unit_argument "$venv/bin/python") $(unit_argument "$server") --plan-file $state_dir/plan.json
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
UNIT
install -m 0644 "$staging_dir/$robot_service" "$unit_dir/"
systemctl daemon-reload
if $enable_hotspot; then
    systemctl enable "$hotspot_service"
    printf 'Hotspot password is stored in %s.\n' "$hotspot_config"
fi
systemctl enable "$robot_service"

printf '\nInstalled %s. It will start at next boot.\n' "$robot_service"
printf 'On a wired and powered Arm HAT, start it manually with: sudo systemctl start %s\n' "$robot_service"
printf 'Open http://<pi-ip>:5000 from a trusted local network.\n'

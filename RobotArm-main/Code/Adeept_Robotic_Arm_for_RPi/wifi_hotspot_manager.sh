#!/usr/bin/env bash
set -euo pipefail

hotspot_ssid=Adeept_Robot
interface=${HOTSPOT_INTERFACE:-wlan0}
wifi_gateway=192.168.4.1

for (( attempt=0; attempt<15; attempt++ )); do
    if nmcli --wait 2 general status >/dev/null 2>&1; then
        break
    fi
    sleep 1
done

hotspot_uuid=$(nmcli -g connection.uuid connection show id "$hotspot_ssid" 2>/dev/null || true)
if [[ $hotspot_uuid == *$'\n'* ]]; then
    printf 'Multiple NetworkManager profiles use the name %s.\n' "$hotspot_ssid" >&2
    exit 1
fi
active_profiles=$(nmcli -t -f UUID,TYPE,DEVICE connection show --active)
while IFS=: read -r uuid type device; do
    if [[ $type == 802-11-wireless && $device == "$interface" && $uuid != "$hotspot_uuid" ]]; then
        if [[ $(nmcli -g 802-11-wireless.mode connection show uuid "$uuid") != ap ]]; then
            printf 'Wi-Fi is already connected on %s.\n' "$interface"
            exit 0
        fi
    fi
done <<< "$active_profiles"

profiles=$(nmcli -t -f UUID,TYPE connection show)
while IFS=: read -r uuid type; do
    [[ $type == 802-11-wireless && $uuid != "$hotspot_uuid" ]] || continue
    mode=$(nmcli -g 802-11-wireless.mode connection show uuid "$uuid")
    [[ -z $mode || $mode == infrastructure ]] || continue
    if nmcli --wait 15 connection up uuid "$uuid" ifname "$interface"; then
        exit 0
    fi
done <<< "$profiles"

if [[ -z ${HOTSPOT_PASSWORD:-} || ${#HOTSPOT_PASSWORD} -lt 8 || ${#HOTSPOT_PASSWORD} -gt 63 ]]; then
    printf 'Set HOTSPOT_PASSWORD to 8–63 characters before starting the hotspot.\n' >&2
    exit 1
fi

if [[ -z $hotspot_uuid ]]; then
    nmcli connection add type wifi con-name "$hotspot_ssid" ifname "$interface" \
        ssid "$hotspot_ssid" connection.autoconnect no
    hotspot_uuid=$(nmcli -g connection.uuid connection show id "$hotspot_ssid")
fi
nmcli connection modify uuid "$hotspot_uuid" \
    connection.autoconnect no wifi.mode ap wifi-sec.key-mgmt wpa-psk \
    wifi-sec.psk "$HOTSPOT_PASSWORD" ipv4.addresses "$wifi_gateway/24" \
    ipv4.method shared ipv6.method disabled
nmcli --wait 20 connection up uuid "$hotspot_uuid" ifname "$interface"
printf 'Hotspot %s is ready at %s.\n' "$hotspot_ssid" "$wifi_gateway"

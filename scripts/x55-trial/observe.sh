#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
set -eu

[ "$(uname -r)" = 6.16.7-op8-x55 ] || exit 1
tr '\000' '\n' </proc/device-tree/compatible | grep -qx 'oneplus,instantnoodle' || exit 1
boot_id=$(cat /proc/sys/kernel/random/boot_id)
log="/var/log/oneplus8-x55/$boot_id.log"
umask 022
exec >>"$log" 2>&1

phase() {
    printf '%s %s\n' "$(cut -d ' ' -f1 /proc/uptime)" "$*"
    sync -f "$log"
}

phase 'Trial boot reached Debian.'
endpoint=
for pci in /sys/bus/pci/devices/*; do
    [ -r "$pci/vendor" ] || continue
    [ "$(cat "$pci/vendor" "$pci/device" "$pci/subsystem_vendor" "$pci/subsystem_device" | tr '\n' ' ')" = '0x17cb 0x0306 0x17cb 0x010c ' ] || continue
    if [ -n "$endpoint" ]; then
        phase 'Multiple matching PCI endpoints. Stopping.'
        exit 1
    fi
    endpoint=$pci
done
if [ -z "$endpoint" ] || [ -L "$endpoint/driver" ] || [ -d /sys/module/mhi_pci_generic ]; then
    phase 'Expected one unbound X55 endpoint and an unloaded driver. Stopping.'
    exit 1
fi
firmware=/run/oneplus8-x55/firmware/qcom/instantnoodle/sdx55m/sbl1.mbn
printf '%s  %s\n' edd6d21e27302f88969ce00c78d66c042e06ff85b78e4609826655b5e4617d99 "$firmware" |
    sha256sum --status -c || { phase 'Firmware checksum failed. Stopping.'; exit 1; }

remaining=90
while ! ip -o route show default | grep -Eq '[[:space:]]dev wl[^[:space:]]+' ||
      ! systemctl is-active --quiet ssh.service; do
    if [ "$remaining" -le 0 ]; then
        phase 'Wi-Fi default route or SSH service did not come up. Driver left unloaded.'
        exit 1
    fi
    sleep 3
    remaining=$((remaining - 3))
done

address=${endpoint##*/}
mhi_messages="$address:.*(MHI PCI device found|experimental OnePlus 8|failed to power up|probe with driver)|mhi[^:]*:.*(BHI|AMSS|firmware|execution environment|power up|SYS ERROR|SBL|timeout)"
/usr/bin/timeout 60 /usr/bin/dmesg --follow-new --color=never 2>/dev/null |
    grep --line-buffered -Ei "$mhi_messages" &
phase 'Wi-Fi has a default route and SSH is active. Loading the X55 driver.'
if /usr/bin/timeout -k 5 40 /usr/sbin/modprobe mhi_pci_generic instantnoodle_sdx55_firmware=1; then
    phase 'modprobe completed.'
else
    phase "modprobe returned $?."
fi
sleep 5
if [ -L "$endpoint/driver" ]; then
    phase "Driver bound: $(basename "$(readlink -f "$endpoint/driver")")."
    real_endpoint=$(readlink -f "$endpoint")
    for device in /sys/bus/mhi/devices/*; do
        [ -e "$device" ] || continue
        case "$(readlink -f "$device")" in
            "$real_endpoint"/*) phase "MHI device: ${device##*/}" ;;
        esac
    done
else
    phase 'Driver is unbound after probe.'
fi
if ip -o route show default | grep -Eq '[[:space:]]dev wl[^[:space:]]+'; then
    phase 'Wi-Fi default route still present.'
else
    phase 'Wi-Fi default route lost during the probe.'
fi

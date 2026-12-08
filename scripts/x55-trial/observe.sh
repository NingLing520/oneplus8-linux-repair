#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
set -eu

release=$(uname -r)
case "$release" in
    6.16.7-op8-x55|6.16.7-op8-x55-sahara|6.16.7-op8-x55-sahara-hello|6.16.7-op8-x55-sahara-resume|6.16.7-op8-x55-sahara-efs|6.16.7-op8-x55-sahara-runtime|6.16.7-op8-x55-sahara-nv|6.16.7-op8-x55-sahara-sync|6.16.7-op8-x55-sahara-ims) ;;
    *) exit 1 ;;
esac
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
if [ "$release" != 6.16.7-op8-x55 ]; then
    if ! (cd /usr/lib/firmware/qcom/instantnoodle/sdx55m &&
          printf '%s  SHA256SUMS\n' b5e65d47d0c9e4b9f99033bb4615fcf1e7fc4ccd52d46f4c4aaa98a9de2daf9d |
              sha256sum --status -c &&
          sha256sum --status -c SHA256SUMS); then
        phase 'The verified F.74 Sahara firmware set is missing or changed. Stopping.'
        exit 1
    fi
fi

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
mhi_messages="$address:.*(MHI PCI device found|experimental OnePlus 8|failed to power up|probe with driver)|mhi[^:]*:.*(BHI|AMSS|firmware|execution environment|power up|SYS ERROR|SBL|timeout|Sahara|image)"
probe_timeout=40
trace_instance=
set -- instantnoodle_sdx55_firmware=1
if [ "$release" != 6.16.7-op8-x55 ]; then
    if [ "$release" = 6.16.7-op8-x55-sahara-efs ] ||
       [ "$release" = 6.16.7-op8-x55-sahara-runtime ] ||
       [ "$release" = 6.16.7-op8-x55-sahara-nv ] ||
       [ "$release" = 6.16.7-op8-x55-sahara-sync ] ||
       [ "$release" = 6.16.7-op8-x55-sahara-ims ]; then
        /usr/sbin/modprobe mhi_oneplus_x55_sahara local_efs=1
    else
        /usr/sbin/modprobe mhi_oneplus_x55_sahara
    fi ||
        { phase 'Sahara firmware service failed to load. Stopping.'; exit 1; }
    set -- "$@" instantnoodle_sdx55_sahara=1
    probe_timeout=140
    trace=/sys/kernel/tracing/instances/oneplus8-x55
    if [ -d "${trace%/*}" ] && mkdir "$trace" 2>/dev/null; then
        trace_instance=$trace
        trap 'rmdir "$trace_instance" 2>/dev/null || true' EXIT
        for event in mhi_intvec_states mhi_pm_st_transition; do
            control="$trace_instance/events/mhi_host/$event/enable"
            if [ -w "$control" ]; then
                printf '1\n' >"$control" || true
            fi
        done
    fi
fi
/usr/bin/timeout "$((probe_timeout + 20))" /usr/bin/dmesg --follow-new --color=never 2>/dev/null |
    grep --line-buffered -Ei "$mhi_messages" &
phase 'Wi-Fi has a default route and SSH is active. Loading the X55 driver.'
if /usr/bin/timeout -k 5 "$probe_timeout" /usr/sbin/modprobe mhi_pci_generic "$@"; then
    phase 'modprobe completed.'
else
    phase "modprobe returned $?."
fi
sleep 5
if [ -n "$trace_instance" ]; then
    cat "$trace_instance/trace" || true
fi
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

#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Read-only OnePlus 8 external SDX55 diagnostic.
set -eu

endpoint=
for candidate in /sys/bus/pci/devices/*; do
    [ -r "$candidate/vendor" ] || continue
    [ "$(cat "$candidate/vendor")" = 0x17cb ] || continue
    [ "$(cat "$candidate/device")" = 0x0306 ] || continue
    [ "$(cat "$candidate/subsystem_vendor")" = 0x17cb ] || continue
    [ "$(cat "$candidate/subsystem_device")" = 0x010c ] || continue
    if [ -n "$endpoint" ]; then
        printf '%s\n' 'Multiple matching SDX55 endpoints; inspect individually.'
        exit 2
    fi
    endpoint=$candidate
done

printf 'Kernel: %s\n' "$(uname -r)"
if [ -z "$endpoint" ]; then
    printf '%s\n' 'OnePlus SDX55 PCIe endpoint: not visible'
    exit 1
fi
address=${endpoint##*/}
printf 'OnePlus SDX55 PCIe endpoint: %s\n' "$address"
for attribute in enable power_state current_link_speed current_link_width; do
    if [ -r "$endpoint/$attribute" ]; then
        printf '%s: %s\n' "$attribute" "$(cat "$endpoint/$attribute")"
    fi
done
if [ -L "$endpoint/driver" ]; then
    printf 'Driver: %s\n' "$(basename "$(readlink -f "$endpoint/driver")")"
else
    printf '%s\n' 'Driver: unbound'
fi

printf '%s\n' 'MHI devices below this PCIe endpoint:'
real_endpoint=$(readlink -f "$endpoint")
found=no
for channel in /sys/bus/mhi/devices/*; do
    [ -e "$channel" ] || continue
    case "$(readlink -f "$channel")" in
        "$real_endpoint"/*)
            basename "$channel"
            found=yes
            ;;
    esac
done
[ "$found" = yes ] || printf '%s\n' '(none)'

printf '%s\n' 'Relevant kernel entries:'
if messages=$(dmesg 2>/dev/null); then
    printf '%s\n' "$messages" | grep -E "$address:.*(MHI PCI device found|experimental OnePlus 8|failed to power up|probe with driver)" | tail -12 || true
    printf '%s\n' "$messages" | grep -E 'mhi[^:]*:.*(No firmware image defined|Direct firmware load for qcom/instantnoodle/sdx55m/|Error loading firmware)' | tail -6 || true
else
    printf '%s\n' '(not readable by current account)'
fi

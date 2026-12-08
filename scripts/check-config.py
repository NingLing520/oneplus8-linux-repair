#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
import re
import sys
from pathlib import Path

OPTION = re.compile(r"(CONFIG_\w+)=(.*)|# (CONFIG_\w+) is not set")
EXPECTED = {
    "CONFIG_ANDROID_BINDERFS": ("n", "y"),
    "CONFIG_DMABUF_HEAPS_SYSTEM": ("n", "y"),
    "CONFIG_USB_UAS": ("n", "m"),
    "CONFIG_USB_RTL8152": ("n", "m"),
    "CONFIG_LOCALVERSION": ('"-op8-baseline"', '"-op8-repaired"'),
}


def options(path):
    result = {}
    for line in Path(path).read_text().splitlines():
        match = OPTION.fullmatch(line)
        if match:
            enabled, value, disabled = match.groups()
            result[enabled or disabled] = value if enabled else "n"
    return result


def main():
    base, repair = map(options, sys.argv[1:])
    changes = {}
    for key in sorted(base.keys() | repair.keys()):
        pair = base.get(key, "n"), repair.get(key, "n")
        if pair[0] != pair[1]:
            changes[key] = pair
    if changes != EXPECTED:
        for key in sorted(changes.keys() | EXPECTED.keys()):
            if changes.get(key) != EXPECTED.get(key):
                print(f"{key}: expected {EXPECTED.get(key)}, got {changes.get(key)}", file=sys.stderr)
        return 1
    for key, (before, after) in changes.items():
        print(f"{key}: {before} -> {after}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

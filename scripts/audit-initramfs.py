#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compare a private Linux boot template against an already-verified module archive."""

import argparse
import gzip
import io
import re
import struct
import subprocess
from pathlib import Path, PurePosixPath

MODULE_FILE = re.compile(r"^(.+)\.ko(?:\.(?:gz|xz|zst))?$")


def local_module(name):
    parts = PurePosixPath(name.removeprefix("./")).parts
    for prefix in (("usr", "lib", "modules"), ("lib", "modules")):
        if parts[:len(prefix)] != prefix or len(parts) < len(prefix) + 2:
            continue
        release = parts[len(prefix)]
        match = MODULE_FILE.fullmatch("/".join(parts[len(prefix) + 1:]))
        if match:
            return release, match[1]
    return None


def cpio_names(data):
    cursor = 0
    while cursor + 110 <= len(data):
        if data[cursor:cursor + 6] not in (b"070701", b"070702"):
            raise ValueError(f"Unexpected CPIO header at offset {cursor}")
        fields = [int(data[cursor + 6 + 8 * field:cursor + 14 + 8 * field], 16)
                  for field in range(13)]
        size, name_size = fields[6], fields[11]
        end_of_name = cursor + 110 + name_size
        if not name_size or data[end_of_name - 1:end_of_name] != b"\x00":
            raise ValueError("Invalid CPIO member name")
        name = data[cursor + 110:end_of_name - 1].decode()
        payload_offset = (end_of_name + 3) & ~3
        if payload_offset + size > len(data):
            raise ValueError(f"Incomplete CPIO member: {name}")
        cursor = (payload_offset + size + 3) & ~3
        if name == "TRAILER!!!":
            if any(data[cursor:]):
                raise ValueError("This audit only supports one CPIO archive")
            return
        yield name
    raise ValueError("Missing CPIO trailer")


def read_template(path):
    with path.open("rb") as boot:
        header = boot.read(48)
        if len(header) != 48 or header[:8] != b"ANDROID!":
            raise ValueError("Expected an Android boot header")
        kernel_size, _, ramdisk_size, _, second_size, _, _, page, version, _ = (
            struct.unpack_from("<10I", header, 8))
        if version != 0 or page != 4096 or second_size or not kernel_size or not ramdisk_size:
            raise ValueError("Expected the existing v0 4096-byte-page Linux boot layout")
        ramdisk_offset = page + ((kernel_size + page - 1) // page) * page
        if ramdisk_offset + ramdisk_size > path.stat().st_size or ramdisk_size > 96 * 1024 * 1024:
            raise ValueError("Ramdisk length falls outside the template")
        boot.seek(ramdisk_offset)
        compressed = boot.read(ramdisk_size)
    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as ramdisk:
        data = ramdisk.read(256 * 1024 * 1024 + 1)
    if len(data) > 256 * 1024 * 1024:
        raise ValueError("Ramdisk is too large for this audit")
    return list(cpio_names(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("boot", type=Path, help="Existing local 6.16.7_boot.img")
    parser.add_argument("--modules", type=Path, help="Verified modules.tar.zst from Actions")
    args = parser.parse_args()
    try:
        names = read_template(args.boot)
        original = {module for name in names if (module := local_module(name))}
        if not original:
            raise ValueError("No early-boot kernel modules found in the template")
        releases = sorted({release for release, _ in original})
        print(f"Initramfs: {len(names)} entries, {len(original)} early modules")
        print(f"Early module releases: {', '.join(releases)}")
        if not args.modules:
            return 0

        inventory = subprocess.run(["tar", "-tf", str(args.modules)], check=True,
                                   text=True, capture_output=True).stdout
        available = {module for name in inventory.splitlines() if (module := local_module(name))}
        if not available:
            raise ValueError("No modules found in the candidate archive")
        print(f"Candidate module releases: {', '.join(sorted({r for r, _ in available}))}")
        missing = sorted({name for _, name in original} - {name for _, name in available})
        if missing:
            print(f"Early module paths needing review ({len(missing)}):")
            for item in missing:
                print(f"  {item}")
            print("A missing path may have moved or become built-in; check the new config.")
            return 1
        print("All existing early module paths are present in the candidate archive.")
        print("The new initramfs still needs the matching modules and regenerated dependency indexes.")
        return 0
    except (OSError, UnicodeError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Boot audit failed: {error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

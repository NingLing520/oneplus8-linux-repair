#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compare a private Linux boot template against an already-verified module archive."""

import argparse
import re
import subprocess
from pathlib import Path, PurePosixPath

from prepare_boot import cpio_entries, inflate_ramdisk, unpack_template, unused_reference_module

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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("boot", type=Path, help="Existing local 6.16.7_boot.img")
    parser.add_argument("--modules", type=Path, help="Verified modules.tar.zst from Actions")
    args = parser.parse_args()
    try:
        _, dtb, ramdisk, _ = unpack_template(args.boot)
        names = [name for name, _, _ in cpio_entries(inflate_ramdisk(ramdisk))]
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
        absent = {name for _, name in original} - {name for _, name in available}
        built_in = set()
        for name in inventory.splitlines():
            if name.endswith("/modules.builtin"):
                result = subprocess.run(["tar", "-xOf", str(args.modules), name], check=True,
                                        text=True, capture_output=True)
                built_in.update(result.stdout.splitlines())
        omitted = {name for name in absent if unused_reference_module(name + ".ko", dtb, built_in)}
        missing = sorted(absent - omitted - {path.removesuffix(".ko") for path in built_in})
        for name in sorted(omitted):
            print(f"Unused reference panel module: {name}")
        if missing:
            print(f"Early module paths needing review ({len(missing)}):")
            for item in missing:
                print(f"  {item}")
            print("A missing path may have moved or become built-in; check the new config.")
            return 1
        print("All required early modules are accounted for by the module archive and built-ins.")
        print("The candidate preparation tool rebuilds the ramdisk with this release’s module tree and dependency indexes.")
        return 0
    except (OSError, UnicodeError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Boot audit failed: {error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

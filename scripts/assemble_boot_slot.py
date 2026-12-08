#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Reproduce the local boot_a image without touching a device or signing keys."""

import argparse
import hashlib
import re
import struct
from pathlib import Path

from prepare_boot import BOOT_PARTITION_BYTES, PAGE, unpack_template

DIGEST = re.compile(r"[0-9a-fA-F]{64}")


def checked_file(path, expected):
    if not DIGEST.fullmatch(expected):
        raise ValueError("Expected a complete SHA-256 digest")
    if not path.is_file() or path.stat().st_size > BOOT_PARTITION_BYTES:
        raise ValueError(f"File exceeds the OnePlus 8 boot partition: {path.name}")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected.lower():
        raise ValueError(f"SHA-256 mismatch: {path.name}")
    return data


def assemble(reference, trial):
    if len(reference) != BOOT_PARTITION_BYTES or reference[:8] != b"ANDROID!":
        raise ValueError("Expected the complete backed-up OnePlus 8 boot partition")
    footer = reference[-64:]
    if footer[:4] != b"AVBf":
        raise ValueError("Reference AVB footer was not found")
    origin, metadata_offset, metadata_size = struct.unpack_from(">QQQ", footer, 12)
    if (not PAGE <= len(trial) <= origin <= metadata_offset
            or not 256 <= metadata_size <= len(reference) - 64 - metadata_offset
            or reference[metadata_offset:metadata_offset + 4] != b"AVB0"):
        raise ValueError("Reference boot and AVB dimensions do not match the recovered layout")
    # Preserve the rest of the backed-up partition, including its existing AVB metadata.
    # This does not create a valid signature for the changed kernel or ramdisk.
    return trial + reference[len(trial):]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slot_backup", type=Path)
    parser.add_argument("tested_candidate", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--backup-sha256", required=True)
    parser.add_argument("--candidate-sha256", required=True)
    args = parser.parse_args()
    try:
        reference = checked_file(args.slot_backup, args.backup_sha256)
        trial = checked_file(args.tested_candidate, args.candidate_sha256)
        unpack_template(args.tested_candidate)
        content = assemble(reference, trial)
        with args.output.open("xb") as stream:
            stream.write(content)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(hashlib.sha256(content).hexdigest(), args.output)


if __name__ == "__main__":
    main()

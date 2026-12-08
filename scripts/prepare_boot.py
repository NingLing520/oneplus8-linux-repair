#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Prepare an offline OnePlus 8 boot candidate from a private v0 template and verified CI output."""

import argparse
import gzip
import hashlib
import io
import re
import struct
import tarfile
import zlib
from pathlib import Path, PurePosixPath

PAGE = 4096
BOOT_PARTITION_BYTES = 96 * 1024 * 1024
MAX_RAMDISK_BYTES = 256 * 1024 * 1024
RELEASE = re.compile(r"6\.16\.7-op8-(baseline|repaired|x55|x55-sahara(?:-hello|-resume|-efs|-runtime|-nv|-sync|-ims)?)")
NOVATEK_PANEL = "kernel/drivers/gpu/drm/panel/panel-novatek-nt36523.ko"
ONEPLUS_PANEL = "kernel/drivers/gpu/drm/panel/panel-samsung-amb655uv01.ko"
WIFI_FIRMWARE = frozenset({
    "ath11k/QCA6390/hw2.0/amss.bin",
    "ath11k/QCA6390/hw2.0/board-2.bin",
    "ath11k/QCA6390/hw2.0/m3.bin",
})
BLUETOOTH_FIRMWARE = frozenset({"qca/htbtfw20.tlv", "qca/htnv20.bin"})
X55_SBL_PATH = "usr/lib/firmware/qcom/instantnoodle/sdx55m/sbl1.mbn"
# Verified from the OnePlus 8 F.74 modem partition. Do not substitute the similarly named file in Debian.
X55_SBL_SHA256 = "edd6d21e27302f88969ce00c78d66c042e06ff85b78e4609826655b5e4617d99"
# Device tree from the verified PCIe2 MBI-only OnePlus 8 boot test.
X55_MSI_DTB_SHA256 = "03a5b5d672d9a5b2d20051941c75651dd770f72dc34acf366aa8362c2d03683a"
# Same tree with only the two F.74 AP2MDM output pins described as GPIO hogs.
X55_AP2MDM_DTB_SHA256 = "ed985ee5677f71a07c96bcb3ae5838ac6530826489d87e42645e65b4a333df46"


def unused_reference_module(path, dtb, built_in):
    # The reference ramdisk also bundled a Xiaomi/Lenovo-specific panel module.
    return (path == NOVATEK_PANEL and b"samsung,amb655uv01\0" in dtb
            and ONEPLUS_PANEL in built_in)


def align(length, boundary):
    return -(-length // boundary) * boundary


def unpack_template(path):
    if path.stat().st_size > BOOT_PARTITION_BYTES:
        raise ValueError("Reference boot image exceeds the confirmed partition capacity")
    content = path.read_bytes()
    if len(content) < PAGE or content[:8] != b"ANDROID!":
        raise ValueError("Reference is not an Android boot image")
    header = bytearray(content[:PAGE])
    fields = struct.unpack_from("<10I", header, 8)
    kernel_size, _, ramdisk_size, _, second_size, _, _, page_size, version, _ = fields
    if page_size != PAGE or version != 0 or second_size or not kernel_size or not ramdisk_size:
        raise ValueError("Reference does not have the supported OnePlus 8 Linux v0 layout")
    ramdisk_start = PAGE + align(kernel_size, PAGE)
    ramdisk_end = ramdisk_start + ramdisk_size
    if ramdisk_end > len(content) or any(content[PAGE + kernel_size:ramdisk_start]) or any(content[ramdisk_end:]):
        raise ValueError("Reference has unexpected boot padding, trailer, or footer")
    kernel = content[PAGE:PAGE + kernel_size]
    ramdisk = content[ramdisk_start:ramdisk_end]
    decoder = zlib.decompressobj(31)
    decoder.decompress(kernel, MAX_RAMDISK_BYTES)
    dtb = decoder.unused_data
    if (not decoder.eof or len(dtb) < 40 or dtb[:4] != b"\xd0\x0d\xfe\xed" or
            struct.unpack_from(">I", dtb, 4)[0] != len(dtb) or b"oneplus,instantnoodle\0" not in dtb):
        raise ValueError("Reference does not contain one appended instantnoodle DTB")
    image_id = bytes(header[576:608])
    if any(image_id) and image_id != boot_id(kernel, ramdisk):
        raise ValueError("Reference uses an unsupported boot image ID")
    return header, dtb, ramdisk, len(content)


def boot_id(kernel, ramdisk):
    digest = hashlib.sha1()
    for segment in (kernel, ramdisk, b""):
        digest.update(segment)
        digest.update(struct.pack("<I", len(segment)))
    return digest.digest() + bytes(12)


def cpio_entries(data):
    position = 0
    while position + 110 <= len(data):
        if data[position:position + 6] != b"070701":
            raise ValueError("Unsupported CPIO entry")
        fields = [int(data[position + 6 + 8 * j:position + 14 + 8 * j], 16) for j in range(13)]
        end_of_name = position + 110 + fields[11]
        if not fields[11] or data[end_of_name - 1:end_of_name] != b"\0":
            raise ValueError("Invalid CPIO entry name")
        name = data[position + 110:end_of_name - 1].decode().removeprefix("./")
        end = align(align(end_of_name, 4) + fields[6], 4)
        if end > len(data):
            raise ValueError("Truncated CPIO entry")
        if name == "TRAILER!!!":
            if any(data[end:]):
                raise ValueError("A concatenated initramfs is outside this tool's scope")
            return
        yield name, fields[0], data[position:end]
        position = end
    raise ValueError("Missing CPIO trailer")


def add_cpio(bundle, name, inode, mode=0, content=b""):
    name_bytes = name.encode() + b"\0"
    fields = (inode, mode, 0, 0, 1, 0, len(content), 0, 0, 0, 0, len(name_bytes), 0)
    bundle.extend(b"070701" + "".join(f"{value:08x}" for value in fields).encode() + name_bytes)
    bundle.extend(bytes(align(len(bundle), 4) - len(bundle)))
    bundle.extend(content)
    bundle.extend(bytes(align(len(bundle), 4) - len(bundle)))


def verify_artifact(directory):
    checks = {}
    for line in (directory / "SHA256SUMS").read_text().splitlines():
        checksum, name = line.split(maxsplit=1)
        checks[name.strip()] = checksum
    for name in ("Image.gz", "modules.tar.zst", "BUILD-INFO.txt"):
        with (directory / name).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != checks.get(name):
                raise ValueError(f"Artifact checksum failed: {name}")
    lines = (directory / "BUILD-INFO.txt").read_text().splitlines()
    release = next((line.partition("=")[2] for line in lines if line.startswith("kernel_release=")), "")
    if not RELEASE.fullmatch(release):
        raise ValueError("Unexpected candidate release")
    image = (directory / "Image.gz").read_bytes()
    raw = gzip.decompress(image)
    if raw[56:60] != b"ARM\x64" or f"Linux version {release} ".encode() not in raw:
        raise ValueError("ARM64 image and recorded version do not match")
    return release, image


def inflate_ramdisk(compressed):
    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as original:
        data = original.read(MAX_RAMDISK_BYTES + 1)
    if len(data) > MAX_RAMDISK_BYTES:
        raise ValueError("Reference initramfs is too large to stage")
    return data


def append_private_file(archive, path, payload, preserved, inode, mode=0o644):
    if path.as_posix() in preserved:
        raise ValueError(f"Conflicting private initramfs entry: {path}")
    for parent in reversed(path.parents):
        name = parent.as_posix()
        if name == ".":
            continue
        if name in preserved and preserved[name] != 0o040000:
            raise ValueError(f"Private file parent path is not a directory: {name}")
        if name not in preserved:
            inode += 1
            add_cpio(archive, name, inode, 0o040755)
            preserved[name] = 0o040000
    inode += 1
    add_cpio(archive, path.as_posix(), inode, 0o100000 | mode, payload)
    preserved[path.as_posix()] = 0o100000
    return inode


def append_wifi_firmware(archive, firmware_archive, preserved, inode):
    with tarfile.open(firmware_archive, "r:") as bundle:
        members = bundle.getmembers()
        paths = {member.name for member in members}
        if len(paths) != len(members) or paths not in (WIFI_FIRMWARE, WIFI_FIRMWARE | BLUETOOTH_FIRMWARE):
            raise ValueError("Expected the QCA6390 firmware and, optionally, its Bluetooth firmware pair")
        for member in members:
            if not member.isfile() or not 0 < member.size <= 8 * 1024 * 1024:
                raise ValueError(f"Unexpected Wi-Fi firmware entry: {member.name}")
            with bundle.extractfile(member) as stream:
                payload = stream.read()
            path = PurePosixPath("usr/lib/firmware") / member.name
            inode = append_private_file(archive, path, payload, preserved, inode)
    return inode


def append_x55_trial(archive, sbl_path, preserved, inode, deferred=False):
    if sbl_path.stat().st_size != 547_904:
        raise ValueError("Unexpected length for the OnePlus F.74 SDX55 SBL")
    payload = sbl_path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != X55_SBL_SHA256:
        raise ValueError("SDX55 SBL does not match the OnePlus F.74 file")
    option = b"options mhi_pci_generic instantnoodle_sdx55_firmware=1\n"
    inode = append_private_file(archive, PurePosixPath(X55_SBL_PATH), payload, preserved, inode)
    if deferred:
        return inode
    return append_private_file(archive, PurePosixPath("etc/modprobe.d/oneplus8-x55-trial.conf"),
                               option, preserved, inode)


def replace_modules(compressed, module_archive, release, dtb, firmware_archive=None, x55_sbl=None,
                    x55_deferred=False):
    import zstandard

    data = inflate_ramdisk(compressed)
    archive = bytearray()
    preserved = {}
    old_module_paths = set()
    root = "usr/lib/modules"
    old_prefix = f"{root}/6.16.7"
    max_inode = 0
    init_bottom_order = None
    for name, inode, raw in cpio_entries(data):
        max_inode = max(max_inode, inode)
        if x55_deferred and name == "scripts/init-bottom/ORDER":
            offset = align(110 + int(raw[94:102], 16), 4)
            init_bottom_order = raw[offset:offset + int(raw[54:62], 16)]
            continue
        if name == old_prefix or name.startswith(old_prefix + "/"):
            if name.endswith(".ko"):
                old_module_paths.add(name.removeprefix(old_prefix + "/"))
            continue
        if name.startswith("lib/modules/6.16.7"):
            raise ValueError("Reference module layout differs from the tested usr-merged initramfs")
        archive.extend(raw)
        preserved[name] = int(raw[14:22], 16) & 0o170000
    if not old_module_paths:
        raise ValueError("Reference has no expected early 6.16.7 modules")

    prefix = PurePosixPath("lib", "modules", release)
    written = set()
    built_in = set()
    root_present = False
    with module_archive.open("rb") as stream, zstandard.ZstdDecompressor().stream_reader(stream) as decompressed:
        with tarfile.open(fileobj=decompressed, mode="r|") as modules:
            for member in modules:
                path = PurePosixPath(member.name)
                if (path.is_absolute() or any(p == ".." for p in path.parts)
                        or any("\\" in p for p in path.parts)):
                    raise ValueError("Unsafe module archive path")
                if path == PurePosixPath("lib", "modules"):
                    continue
                if not path.is_relative_to(prefix) or not (member.isdir() or member.isfile()):
                    raise ValueError(f"Unexpected module archive member: {path}")
                relative = path.relative_to(prefix).as_posix()
                if relative in written:
                    raise ValueError(f"Duplicate module archive member: {path}")
                written.add(relative)
                root_present |= relative == "." and member.isdir()
                if member.size > 32 * 1024 * 1024:
                    raise ValueError(f"Oversized module archive member: {path}")
                payload = modules.extractfile(member).read() if member.isfile() else b""
                if relative == "modules.builtin":
                    built_in.update(payload.decode().splitlines())
                max_inode += 1
                mode = (0o040000 if member.isdir() else 0o100000) | (member.mode & 0o777)
                add_cpio(archive, f"usr/{path}", max_inode, mode, payload)
                if len(archive) > MAX_RAMDISK_BYTES:
                    raise ValueError("Candidate initramfs exceeds staging memory limit")

    absent = old_module_paths - written - built_in
    omitted = {path for path in absent if unused_reference_module(path, dtb, built_in)}
    missing = sorted(absent - omitted)
    if missing:
        raise ValueError("Missing existing early module paths: " + ", ".join(missing))
    for path in sorted(omitted):
        print(f"Omitting the unused reference panel module: {path}")
    if not root_present or not {"modules.dep.bin", "modules.builtin"} <= written:
        raise ValueError("Candidate archive lacks release directory or kernel module indexes")
    if firmware_archive is not None:
        max_inode = append_wifi_firmware(archive, firmware_archive, preserved, max_inode)
    if x55_sbl is not None:
        max_inode = append_x55_trial(archive, x55_sbl, preserved, max_inode, x55_deferred)
    if x55_deferred:
        if init_bottom_order is None:
            raise ValueError("Reference has no initramfs-tools init-bottom order")
        trial = Path(__file__).with_name("x55-trial")
        hook = PurePosixPath("scripts/init-bottom/oneplus8-x55")
        max_inode = append_private_file(archive, hook, (trial / "init-bottom.sh").read_bytes(),
                                        preserved, max_inode, mode=0o755)
        order = init_bottom_order.rstrip(b"\n") + b'\n/scripts/init-bottom/oneplus8-x55 "$@"\n'
        max_inode = append_private_file(archive, hook.with_name("ORDER"), order,
                                        preserved, max_inode, mode=0o755)
        for name in ("oneplus8-x55.service", "observe.sh"):
            max_inode = append_private_file(archive, PurePosixPath("conf/oneplus8-x55") / name,
                                            (trial / name).read_bytes(), preserved, max_inode)
    if len(archive) > MAX_RAMDISK_BYTES:
        raise ValueError("Candidate initramfs exceeds staging memory limit")
    add_cpio(archive, "TRAILER!!!", max_inode + 1)
    return gzip.compress(archive, compresslevel=6, mtime=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("artifact_directory", type=Path)
    parser.add_argument("output", type=Path, help="A new local candidate file, never a device path")
    parser.add_argument("--wifi-firmware", type=Path, help="Private tar archive of known-good QCA6390 firmware")
    parser.add_argument("--x55-sbl", type=Path, help="Opt in to a RAM-only test using the exact local F.74 SDX55 SBL")
    parser.add_argument("--x55-deferred", action="store_true",
                        help="Load the modem driver after reaching Debian and capture persistent logs")
    trees = parser.add_mutually_exclusive_group()
    trees.add_argument("--x55-msi-dtb", type=Path,
                       help="The exact OnePlus 8 DTB verified during the PCIe2 MSI-only test")
    trees.add_argument("--x55-ap2mdm-dtb", type=Path,
                       help="The PCIe2 MSI test DTB with both original AP-to-modem GPIOs defined")
    args = parser.parse_args()
    if args.output.exists() or args.output.suffix != ".img":
        parser.error("Output must be a new local .img file")
    try:
        header, dtb, original_ramdisk, original_size = unpack_template(args.reference)
        release, kernel = verify_artifact(args.artifact_directory)
        sahara = release.startswith("6.16.7-op8-x55-sahara")
        if ((release.endswith("-x55") or sahara) != (args.x55_sbl is not None)
                or (args.x55_sbl is not None and args.wifi_firmware is None)):
            raise ValueError("X55 test artifacts require the explicit local SBL and the verified Wi-Fi archive")
        trial_dtb = args.x55_msi_dtb or args.x55_ap2mdm_dtb
        if sahara != (trial_dtb is not None) or (sahara and not args.x55_deferred):
            raise ValueError("X55 Sahara requires deferred loading and the verified PCIe2 MSI device tree")
        if sahara:
            dtb = trial_dtb.read_bytes()
            expected = X55_AP2MDM_DTB_SHA256 if args.x55_ap2mdm_dtb else X55_MSI_DTB_SHA256
            if hashlib.sha256(dtb).hexdigest() != expected:
                raise ValueError("Device tree does not match the selected OnePlus 8 X55 trial")
        if args.x55_deferred:
            if args.x55_sbl is None:
                raise ValueError("Deferred loading requires an X55 trial")
            cmdline = header[64:576].split(b"\0", 1)[0]
            if cmdline != b"root=/dev/sda24 rw console=tty0 loglevel=3" or any(header[608:1632]):
                raise ValueError("Deferred loading requires the original OnePlus 8 Debian command line")
            cmdline += (b" modprobe.blacklist=mhi_pci_generic"
                        b" firmware_class.path=/run/oneplus8-x55/firmware")
            header[64:576] = cmdline.ljust(512, b"\0")
        kernel += dtb
        ramdisk = replace_modules(original_ramdisk, args.artifact_directory / "modules.tar.zst",
                                  release, dtb, args.wifi_firmware, args.x55_sbl, args.x55_deferred)
        struct.pack_into("<I", header, 8, len(kernel))
        struct.pack_into("<I", header, 16, len(ramdisk))
        if any(header[576:608]):
            header[576:608] = boot_id(kernel, ramdisk)
        size = PAGE + align(len(kernel), PAGE) + align(len(ramdisk), PAGE)
        size = max(original_size, size)
        if size > BOOT_PARTITION_BYTES:
            raise ValueError("Candidate does not fit the confirmed OnePlus 8 boot partition")
        stream = args.output.open("xb")
        try:
            with stream:
                stream.write(header)
                stream.write(kernel)
                stream.write(bytes(align(len(kernel), PAGE) - len(kernel)))
                stream.write(ramdisk)
                stream.truncate(size)
        except OSError:
            args.output.unlink(missing_ok=True)
            raise
        print(f"{release}: {size:,} bytes")
        with args.output.open("rb") as stream:
            print("SHA-256:", hashlib.file_digest(stream, "sha256").hexdigest())
        print("Offline candidate only. Device recovery and Debian root module staging remain necessary.")
        return 0
    except (OSError, ValueError, KeyError, ImportError, tarfile.TarError) as error:
        print(f"Candidate preparation failed: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

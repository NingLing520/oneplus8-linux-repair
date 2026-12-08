#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
set -euo pipefail

if [[ $# != 3 || ! ${2} =~ ^(baseline|repaired)$ ]]; then
    printf 'Usage: %s ARTIFACT_DIR baseline|repaired LOG\n' "$0" >&2
    exit 2
fi

artifact=$(realpath "$1")
variant=$2
log=$(realpath -m "$3")
project=$(cd "$(dirname "$0")/.." && pwd)
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT

(cd "$artifact" && sha256sum --check --strict SHA256SUMS)
gzip -dc "$artifact/Image.gz" > "$scratch/Image"
mkdir -p "$scratch/initramfs/dev" "$scratch/initramfs/proc" \
    "$scratch/initramfs/binder1" "$scratch/initramfs/binder2"
aarch64-linux-gnu-gcc -static -O2 -Wall -Wextra -Werror \
    "$project/scripts/smoke-init.c" -o "$scratch/initramfs/init"
(cd "$scratch/initramfs" && find . -print0 | cpio --null --quiet -o -H newc | gzip -n) \
    > "$scratch/initramfs.cpio.gz"

timeout 210 qemu-system-aarch64 -M virt,gic-version=3 -cpu cortex-a57 \
    -m 768 -smp 2 -nic none -display none -monitor none -serial stdio -no-reboot \
    -kernel "$scratch/Image" -initrd "$scratch/initramfs.cpio.gz" \
    -append "console=ttyAMA0 rdinit=/init panic=1 op8_variant=$variant" \
    2>&1 | tr -d '\r' | tee "$log"
grep -Fx "OP8_SMOKE_PASS $variant" "$log"

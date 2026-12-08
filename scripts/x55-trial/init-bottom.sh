#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
set -eu

case "${1:-}" in
    prereqs) exit 0 ;;
esac

runtime=/run/oneplus8-x55
firmware=qcom/instantnoodle/sdx55m/sbl1.mbn
units=/run/systemd/system
name=oneplus8-x55.service
mkdir -p "$runtime/firmware/${firmware%/*}" "$units/multi-user.target.wants"
cp "/usr/lib/firmware/$firmware" "$runtime/firmware/$firmware"
cp /conf/oneplus8-x55/observe.sh "$runtime/observe.sh"
cp "/conf/oneplus8-x55/$name" "$units/$name"
ln -s "../$name" "$units/multi-user.target.wants/$name"

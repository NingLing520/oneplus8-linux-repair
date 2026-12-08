#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
set -euo pipefail

if [[ $# != 4 || ! ${4} =~ ^(baseline|repaired|x55|x55-sahara(-hello|-resume|-efs|-runtime|-nv|-sync|-ims)?)$ ]]; then
    printf 'Usage: %s SOURCE BUILD_DIR ARTIFACT_DIR baseline|repaired|x55|x55-sahara-efs|x55-sahara-runtime|x55-sahara-nv|x55-sahara-sync|x55-sahara-ims\n' "$0" >&2
    exit 2
fi

project_dir=$(cd "$(dirname "$0")/.." && pwd)
source_dir=$(realpath "$1")
build_dir=$(realpath -m "$2")
artifact_dir=$(realpath -m "$3")
variant=$4
revision=$(<"$project_dir/source-commit.txt")
test "$(git -C "$source_dir" rev-parse HEAD)" = "$revision"
experiment="$project_dir/patches/experimental/0001-instantnoodle-sdx55-boot.patch"
experiment_patches=()
if [[ $variant == x55* ]]; then
    experiment_patches=("$experiment")
fi
if [[ $variant == x55-sahara* ]]; then
    experiment_patches+=(
        "$project_dir/patches/experimental/0002-instantnoodle-sdx55-sahara-profile.patch"
        "$project_dir/patches/experimental/0003-instantnoodle-sdx55-sahara-loader.patch"
    )
    if [[ $variant == x55-sahara-runtime || $variant == x55-sahara-nv || $variant == x55-sahara-sync || $variant == x55-sahara-ims ]]; then
        experiment_patches+=(
            "$project_dir/patches/experimental/0004-instantnoodle-sdx55-ipcr-rings.patch"
            "$project_dir/patches/experimental/0005-instantnoodle-sdx55-runtime-pm.patch"
        )
        # The runtime patches modify the profile; the workflow checked the
        # original profile before applying it.
        first_check=2
        if [[ $variant == x55-sahara-sync || $variant == x55-sahara-ims ]]; then
            experiment_patches+=("$project_dir/patches/experimental/0006-instantnoodle-sdx55-volatile-efs-sync.patch")
            # The sync patch extends the Sahara loader.
            first_check=3
        fi
        if [[ $variant == x55-sahara-ims ]]; then
            experiment_patches+=("$project_dir/patches/experimental/0007-instantnoodle-sdx55-mhi-net.patch")
        fi
    else
        first_check=1
    fi
    for patch_file in "${experiment_patches[@]:first_check}"; do
        git -C "$source_dir" apply --reverse --check "$patch_file"
    done
elif [[ $variant == x55 ]]; then
    git -C "$source_dir" apply --reverse --check "$experiment"
fi
mkdir -p "$build_dir" "$artifact_dir"

export ARCH=arm64
export CROSS_COMPILE=${CROSS_COMPILE:-aarch64-linux-gnu-}
# Prevent a shallow checkout from appending an implicit "+" to kernelrelease.
export LOCALVERSION=
export KBUILD_BUILD_USER=kernel-ci
export KBUILD_BUILD_HOST=oneplus8
export KBUILD_BUILD_VERSION=1
export KBUILD_BUILD_TIMESTAMP
KBUILD_BUILD_TIMESTAMP=$(git -C "$source_dir" show -s --format=%cD "$revision")
export LC_ALL=C

# Use the same toolchain and debug-info settings for both sides of the comparison.
for side in baseline repaired; do
    config_dir="$build_dir/$side"
    mkdir -p "$config_dir"
    cp "$project_dir/configs/linux-6.16.7-baseline.config" "$config_dir/.config"
    if [[ $side == repaired ]]; then
        patch --batch --forward --directory "$config_dir" -p1 \
            < "$project_dir/patches/0001-binderfs-dmabuf-usb.patch"
    fi
    "$source_dir/scripts/config" --file "$config_dir/.config" \
        --enable DEBUG_INFO_NONE --disable LOCALVERSION_AUTO \
        --set-str LOCALVERSION "-op8-$side"
    make -C "$source_dir" O="$config_dir" olddefconfig
done

python3 "$project_dir/scripts/check-config.py" \
    "$build_dir/baseline/.config" "$build_dir/repaired/.config"
"$source_dir/scripts/diffconfig" "$build_dir/baseline/.config" \
    "$build_dir/repaired/.config" | tee "$artifact_dir/config-diff.txt"

selected="$build_dir/$variant"
if [[ $variant == x55* ]]; then
    mkdir -p "$selected"
    cp "$build_dir/repaired/.config" "$selected/.config"
    "$source_dir/scripts/config" --file "$selected/.config" --set-str LOCALVERSION "-op8-$variant"
    if [[ $variant == x55-sahara* ]]; then
        "$source_dir/scripts/config" --file "$selected/.config" --module MHI_BUS_ONEPLUS_X55_SAHARA
    fi
    if [[ $variant == x55-sahara-ims ]]; then
        "$source_dir/scripts/config" --file "$selected/.config" \
            --enable ETHERNET --enable NET_VENDOR_QUALCOMM --module MHI_NET --module RMNET
    fi
    make -C "$source_dir" O="$selected" olddefconfig
    experiment_diff=$("$source_dir/scripts/diffconfig" "$build_dir/repaired/.config" "$selected/.config")
    expected_diff=" LOCALVERSION \"-op8-repaired\" -> \"-op8-$variant\""
    if [[ $variant == x55-sahara* ]]; then
        grep -Fx 'CONFIG_MHI_BUS_ONEPLUS_X55_SAHARA=m' "$selected/.config"
        expected_diff+=$'\n MHI_BUS_ONEPLUS_X55_SAHARA n -> m'
    fi
    if [[ $variant == x55-sahara-ims ]]; then
        for setting in CONFIG_ETHERNET=y CONFIG_NET_VENDOR_QUALCOMM=y CONFIG_MHI_NET=m CONFIG_RMNET=m; do
            grep -Fx "$setting" "$selected/.config"
        done
        # Enabling ETHERNET exposes the vendor menus and RMNET selects GRO_CELLS.
        guarded_diff=$(printf '%s\n' "$experiment_diff" | awk '!/^ (ETHERNET|GRO_CELLS|MHI_NET) / && !/^\+(NET_VENDOR_[A-Z0-9_]+|RMNET|GRO_CELLS) / && !/^\+[A-Z0-9_]+ n$/')
        test "$guarded_diff" = "$expected_diff"
    else
        test "$experiment_diff" = "$expected_diff"
    fi
    printf '%s\n' "$experiment_diff" | tee "$artifact_dir/x55-config-diff.txt"
fi
fdt=arch/arm64/boot/dts/qcom/sm8250-oneplus-instantnoodle.dtb
make -C "$source_dir" O="$selected" -j"$(nproc)" prepare
release=$(make -s -C "$source_dir" O="$selected" kernelrelease)
if [[ $release != "6.16.7-op8-$variant" ]]; then
    printf 'Expected release 6.16.7-op8-%s; got %s\n' "$variant" "$release" >&2
    exit 1
fi
printf 'Verified release: %s\n' "$release"
if [[ $variant == x55-sahara* ]]; then
    make -C "$source_dir" O="$selected" -j"$(nproc)" modules_prepare
    make -C "$source_dir" O="$selected" -j"$(nproc)" \
        drivers/bus/mhi/host/pci_generic.o drivers/bus/mhi/host/oneplus_x55_sahara.o
fi
make -C "$source_dir" O="$selected" -j"$(nproc)" Image Image.gz qcom/sm8250-oneplus-instantnoodle.dtb
test -s "$selected/arch/arm64/boot/Image"
test -s "$selected/$fdt"
gzip -t "$selected/arch/arm64/boot/Image.gz"
fdtget -t s "$selected/$fdt" / compatible | grep -qw oneplus,instantnoodle
make -C "$source_dir" O="$selected" -j"$(nproc)" modules

module_dir="$build_dir/module-install"
make -C "$source_dir" O="$selected" INSTALL_MOD_PATH="$module_dir" INSTALL_MOD_STRIP=1 modules_install
depmod -b "$module_dir" "$release"
module_tree="$module_dir/lib/modules/$release"
test -s "$module_tree/modules.dep"
if [[ $variant != baseline ]]; then
    checked_modules=(uas r8152)
    if [[ $variant == x55* ]]; then checked_modules+=(mhi_pci_generic); fi
    if [[ $variant == x55-sahara* ]]; then checked_modules+=(mhi_oneplus_x55_sahara); fi
    if [[ $variant == x55-sahara-ims ]]; then checked_modules+=(mhi_net rmnet); fi
    for module in "${checked_modules[@]}"; do
        vermagic=$(modinfo -b "$module_dir" -k "$release" -F vermagic "$module")
        [[ ${vermagic%% *} == "$release" ]] || {
            printf 'Unexpected vermagic for %s: %s\n' "$module" "$vermagic" >&2
            exit 1
        }
    done
fi
# The Kbuild-created build/source symlinks point to job-local folders.
find "$module_tree" -maxdepth 1 -type l \( -name build -o -name source \) -exec unlink {} \;

cp "$selected/arch/arm64/boot/Image.gz" "$selected/$fdt" "$artifact_dir/"
cp "$selected/.config" "$artifact_dir/kernel.config"
tar -C "$module_dir" -cf - lib/modules | zstd -q -T0 -o "$artifact_dir/modules.tar.zst"
zstd -qt "$artifact_dir/modules.tar.zst"
{
    printf 'variant=%s\nsource_commit=%s\nkernel_release=%s\n' "$variant" "$revision" "$release"
    printf 'configuration_source=embedded Linux 6.16.7 IKCONFIG\n'
    printf 'debug_symbols=disabled for all variants\n'
    for patch_file in "${experiment_patches[@]}"; do
        printf 'patch_%s_sha256=%s\n' "${patch_file##*/}" "$(sha256sum "$patch_file" | cut -d ' ' -f 1)"
    done
    "${CROSS_COMPILE}gcc" --version | sed -n '1p'
} > "$artifact_dir/BUILD-INFO.txt"
files=(BUILD-INFO.txt Image.gz config-diff.txt kernel.config modules.tar.zst sm8250-oneplus-instantnoodle.dtb)
if [[ $variant == x55* ]]; then files+=(x55-config-diff.txt); fi
(cd "$artifact_dir" && sha256sum "${files[@]}" > SHA256SUMS && sha256sum -c SHA256SUMS)

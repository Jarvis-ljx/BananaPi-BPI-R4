#!/bin/bash
# BPI-R4 2.5GE (PoE) variant of MedyMa's immortalwrt/diy-part6.sh.
#
# Two changes against upstream:
#   1. device gate is DEVICE_bananapi_bpi-r4-poe (upstream hard-codes the 4G board);
#   2. the upstream CONFIG_TARGET_PROFILE check is dropped. immortalwrt 25.12 is
#      apk-based and no longer emits CONFIG_TARGET_PROFILE at all, so that grep
#      can never pass on this branch (verified: resolved .config has no
#      CONFIG_TARGET_PROFILE line). The device gate plus the package gates below
#      cover the same intent.
set -e

configure_official_25_12() {
    local selected_device

    [ -r .config ] || { echo 'Missing ordinary 25.12 .config' >&2; return 1; }
    make defconfig

    selected_device="$(sed -n '/^CONFIG_TARGET_.*_DEVICE_.*=y$/p' .config)"
    if [ "$selected_device" != 'CONFIG_TARGET_mediatek_filogic_DEVICE_bananapi_bpi-r4-poe=y' ]; then
        echo "25.12 must select only BPI-R4 2.5GE PoE; resolved devices: $selected_device" >&2
        return 1
    fi

    for required in \
        'CONFIG_TARGET_mediatek_filogic=y' \
        'CONFIG_TARGET_ROOTFS_INITRAMFS=y' \
        'CONFIG_TARGET_ROOTFS_TARGZ=y' \
        'CONFIG_PACKAGE_kmod-mt7996e=y' \
        'CONFIG_PACKAGE_kmod-mt7990-firmware=y' \
        'CONFIG_PACKAGE_kmod-nvme=y' \
        'CONFIG_PACKAGE_kmod-mhi-pci-generic=y' \
        'CONFIG_PACKAGE_kmod-mhi-wwan-ctrl=y' \
        'CONFIG_PACKAGE_kmod-mhi-net=y' \
        'CONFIG_PACKAGE_mmc-utils=y' \
        'CONFIG_PACKAGE_cfdisk=y' \
        'CONFIG_PACKAGE_kmod-fs-f2fs=y'; do
        grep -qxF "$required" .config || {
            echo "BPI-R4 PoE profile lost a required setting: $required" >&2
            return 1
        }
    done
}

case "${1:-}" in
    --configure) configure_official_25_12; exit ;;
    "") configure_official_25_12 ;;
    *) echo "Unknown DIY mode: $1" >&2; exit 2 ;;
esac

# LAN IP 192.168.1.1 -> 192.168.2.1, same as upstream
sed -i 's/192.168.1.1/192.168.2.1/g' package/base-files/files/bin/config_generate

# Enabling CONFIG_TARGET_ROOTFS_INITRAMFS makes the stock BPI-R4 sdcard recipe
# stuff initramfs-recovery.itb into the 12M-44M install area with
# `check-size 44m`. With a full rootfs that itb is ~182 MB, so the image build
# dies. Rename the standalone output to -initramfs-kernel.bin (the name used on
# the openwrt.ai page) and drop the embedding stage, keeping the SD layout (and
# therefore the 8 GB injection offsets) byte-for-byte unchanged.
python3 "$GITHUB_WORKSPACE/tools/patch-bpi-r4-initramfs.py" || {
    echo 'failed to adapt the BPI-R4 initramfs image recipe' >&2
    exit 1
}

# The helloworld feed ships its own tuic-client whose upstream tarball is gone
# (all mirrors return 404 since 2026-11-30), and it shadows the core-feed copy.
# tuic-client is not required by any selected luci app (ssr-plus builds with
# INCLUDE_Tuic_Client=n), so drop the duplicate directory and keep the build
# tree from picking it up at any later stage.
rm -rf package/community/helloworld/tuic-client package/community/helloworld/tuic-server

validate_and_apply_mt76_patch() {
    local patch_file="$1"

    [ -f "$patch_file" ] || {
        echo "Missing patch file: $patch_file" >&2
        return 2
    }

    perl -0pi -e 's/\r\n/\n/g; s/\r/\n/g' "$patch_file"

    if (cd package/kernel/mt76 && patch -p1 -R --dry-run < "$patch_file" >/dev/null 2>&1); then
        echo "Patch already applied: $patch_file"
        return 0
    fi

    if ! (cd package/kernel/mt76 && patch -p1 --dry-run < "$patch_file" >/dev/null); then
        echo "Patch does not apply cleanly to the current mt76 Makefile: $patch_file" >&2
        return 1
    fi

    (cd package/kernel/mt76 && patch -p1 < "$patch_file")
}

MT76_PATCH="1007-mt76-makefile-wed-enable.patch"

validate_and_apply_mt76_patch \
  "$GITHUB_WORKSPACE/patches/filogic/mt76/$MT76_PATCH"

# BPI-R4-NIC-BE14 modules ship with EEPROM tx_power tables filled with zeros
# for 2.4/5 GHz, which caps the radios far below their rated power. immortalwrt
# already carries the fix (patches/100-wifi-mt76-mt7996-Use-tx_power-from-default-fw-if-EEP.patch);
# this guard keeps the fix from silently disappearing on a future branch bump,
# and falls back to our own copy if upstream ever drops it.
ensure_mt7996_tx_power_patch() {
    local patch_dir='package/kernel/mt76/patches'
    local fallback="$GITHUB_WORKSPACE/patches/filogic/mt76/1008-mt76-mt7996-tx-power-from-default-fw.patch"

    if grep -rqs 'eeprom_fixup_tx_power' "$patch_dir" 2>/dev/null; then
        echo '[DIY] mt7996 Zero-EEPROM tx_power fix inherited from immortalwrt'
        return 0
    fi

    [ -f "$fallback" ] || {
        echo 'mt7996 tx_power fix missing upstream and no fallback patch in repo' >&2
        return 1
    }

    mkdir -p "$patch_dir"
    perl -0pi -e 's/\r\n/\n/g; s/\r/\n/g' "$fallback"
    cp "$fallback" "$patch_dir/100-wifi-mt76-mt7996-Use-tx_power-from-default-fw-if-EEP.patch"
    echo '[DIY] restored the mt7996 Zero-EEPROM tx_power fix from the repo copy'
}

ensure_mt7996_tx_power_patch

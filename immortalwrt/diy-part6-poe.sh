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
        'CONFIG_PACKAGE_kmod-mt7996e=y' \
        'CONFIG_PACKAGE_kmod-mt7990-firmware=y' \
        'CONFIG_PACKAGE_kmod-nvme=y' \
        'CONFIG_PACKAGE_kmod-mhi-pci-generic=y' \
        'CONFIG_PACKAGE_kmod-mhi-wwan-ctrl=y' \
        'CONFIG_PACKAGE_kmod-mhi-net=y'; do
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

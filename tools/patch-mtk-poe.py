#!/usr/bin/env python3
"""Extend the MTK tree's minimal SD recovery profile to the BPI-R4 2.5GE (PoE) device.

The recovery feature is gated on the plain `bananapi_bpi-r4` device:

    config TARGET_BPI_R4_SD_RECOVERY
        bool "Minimal Banana Pi R4 SD recovery system"
        depends on TARGET_mediatek_filogic_a73_DEVICE_bananapi_bpi-r4
        depends on TARGET_ROOTFS_INITRAMFS_SEPARATE && EXTERNAL_CPIO = ""

Both devices share Device/bananapi_bpi-r4-common, so the minimal recovery
ramdisk (target/linux/mediatek/image/bpi-r4-sd-recovery.mk) works for the PoE
board as well. This script widens the dependency; it is idempotent and exits
non-zero when the anchor text is gone.
"""

import re
import sys

ANCHOR = 'bool "Minimal Banana Pi R4 SD recovery system"'
BASE_DEP = "depends on TARGET_mediatek_filogic_a73_DEVICE_bananapi_bpi-r4"
POE_DEP = "depends on TARGET_mediatek_filogic_a73_DEVICE_bananapi_bpi-r4-poe"


def main() -> int:
    path = "config/Config-images.in"
    try:
        text = open(path, encoding="utf-8").read()
    except FileNotFoundError:
        sys.exit("ERROR: %s not found (run from the OpenWrt source root)" % path)

    if POE_DEP in text:
        print("[poe] recovery dependency already covers the PoE device")
        return 0

    anchor = text.find(ANCHOR)
    if anchor < 0:
        sys.exit("ERROR: recovery Kconfig anchor not found in %s" % path)

    window = text[anchor:anchor + 300]
    match = re.search(r"(?:^|\n)([ \t]*)" + re.escape(BASE_DEP) + r"\n", window)
    if not match:
        sys.exit("ERROR: recovery device dependency line not found near the anchor")

    indent = match.group(1)
    old = match.group(0)
    new = "\n" + indent + BASE_DEP + " || " + POE_DEP.split("depends on ")[1] + "\n"
    text = text[:anchor] + window.replace(old, new, 1) + text[anchor + 300:]
    open(path, "w", encoding="utf-8").write(text)

    # Re-read and prove the edit landed.
    if POE_DEP.split("depends on ")[1] not in open(path, encoding="utf-8").read():
        sys.exit("ERROR: dependency rewrite did not stick")
    print("[poe] TARGET_BPI_R4_SD_RECOVERY now also allows bananapi_bpi-r4-poe")
    return 0


if __name__ == "__main__":
    sys.exit(main())

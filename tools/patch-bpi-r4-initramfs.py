#!/usr/bin/env python3
"""Keep the BPI-R4 SD-card layout intact while still producing an initramfs.

Why this exists
---------------
Enabling CONFIG_TARGET_ROOTFS_INITRAMFS on bananapi_bpi-r4-* makes the
sdcard.img.gz recipe append initramfs-recovery.itb into the 12M-44M "install"
area and run `check-size 44m`. With a full 639-package rootfs the recovery itb
is ~182 MB, so check-size fails and the image build dies:

    WARNING: Image file ...-sdcard.img.gz is too big: 194314240 > 46137344
    make[5]: *** [.../...-sdcard.img.gz] Error 1

What this script changes
------------------------
Only inside `define Device/bananapi_bpi-r4-common` (the block shared by
bananapi_bpi-r4 and bananapi_bpi-r4-poe):

1. KERNEL_INITRAMFS_SUFFIX := -recovery.itb -> -kernel.bin
   so the standalone image is named ...-initramfs-kernel.bin, matching the
   openwrt.ai/Kwrt download name for this board.
2. Drop the `$(if $(CONFIG_TARGET_ROOTFS_INITRAMFS), pad-to 12M |
   append-image-stage initramfs-recovery.itb | check-size 44m )` stage, so the
   SD card keeps the exact partition offsets the 8 GB injection relies on
   (17k bl2, 6656k fip, 44M snand, 51M/52M emmc, 56M gpt, 64M production).

Everything else in filogic.mk is left untouched; the script fails loudly if the
upstream block no longer has the expected shape.
"""

import re
import sys

PATH = "target/linux/mediatek/image/filogic.mk"
BLOCK = "define Device/bananapi_bpi-r4-common"

SUFFIX_OLD = "KERNEL_INITRAMFS_SUFFIX := -recovery.itb"
SUFFIX_NEW = "KERNEL_INITRAMFS_SUFFIX := -kernel.bin"
STAGE = re.compile(
    r"[ \t]*\$\(if \$\(CONFIG_TARGET_ROOTFS_INITRAMFS\),\\\n"
    r"(?:[ \t]*.*\n)*?"
    r"[ \t]*\) \\\n",
    re.M,
)


def main() -> int:
    with open(PATH, encoding="utf-8") as fh:
        src = fh.read()

    start = src.find(BLOCK)
    if start < 0:
        print(f"[initramfs-patch] {BLOCK!r} not found", file=sys.stderr)
        return 1

    end = src.find("\nendef", start)
    if end < 0:
        print("[initramfs-patch] block end not found", file=sys.stderr)
        return 1

    block = src[start:end]
    if SUFFIX_NEW in block and "append-image-stage initramfs-recovery.itb" not in block:
        print("[initramfs-patch] already applied")
        return 0

    if SUFFIX_OLD not in block:
        print(f"[initramfs-patch] {SUFFIX_OLD!r} missing from the bpi-r4 block", file=sys.stderr)
        return 1

    new_block = block.replace(SUFFIX_OLD, SUFFIX_NEW)

    if "append-image-stage initramfs-recovery.itb" in new_block:
        new_block, n = STAGE.subn("", new_block, count=1)
        if n != 1:
            print("[initramfs-patch] failed to strip the sdcard initramfs stage", file=sys.stderr)
            return 1
        print("[initramfs-patch] stripped the sdcard install stage")

    if "initramfs-recovery.itb" in new_block:
        print("[initramfs-patch] recovery.itb still present in the bpi-r4 block", file=sys.stderr)
        return 1

    dst = src[:start] + new_block + src[end:]

    with open(PATH, "w", encoding="utf-8") as fh:
        fh.write(dst)

    print(f"[initramfs-patch] suffix -> {SUFFIX_NEW}; sdcard install stage dropped")
    return 0


if __name__ == "__main__":
    sys.exit(main())

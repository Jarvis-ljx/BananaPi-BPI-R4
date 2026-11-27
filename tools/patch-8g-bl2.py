#!/usr/bin/env python3
"""Replace the 4 GB BL2 preloader of freshly built BPI-R4 2.5GE images with
the vendor 8 GB (DDR4 4BG) preloader, in place.

Usage: patch-8g-bl2.py <bin/targets/mediatek/filogic directory>

Layout references (target/linux/mediatek/image/filogic.mk, Device/bananapi_bpi-r4-common):

  sdcard.img   pad-to 17k  | mt7988-bl2 sdmmc-comb        -> 17,408
               pad-to 44M  | mt7988-bl2 spim-nand-ubi-comb -> 44 MiB
               pad-to 51M  | mt7988-bl2 emmc-comb          -> 51 MiB
  emmc-img.bin pad-to 17k  | mt7988-bl2 emmc-comb          -> 17,408
  snand-img.bin            | mt7988-bl2 spim-nand-ubi-comb -> 0

Nothing else is touched: FIT payload, GPT, U-Boot (BL31) stay byte-identical.
"""
import gzip
import hashlib
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BL2_DIR = os.path.join(HERE, "bl2")

SD_BLOB = os.path.join(BL2_DIR, "preloader8g-sd.bin")      # 254,288 B, SDMMC_BOOT header
EMMC_BLOB = os.path.join(BL2_DIR, "preloader8g-emmc.bin")  # 180,509 B
SNAND_BLOB = os.path.join(BL2_DIR, "preloader8g-snand.bin")  # 197,444 B

M = 1024 * 1024


def load(path):
    with open(path, "rb") as f:
        data = f.read()
    if b"4BG" not in data:
        sys.exit("REFUSING: %s does not look like a DDR4 4BG preloader" % path)
    return data


def sha(data):
    return hashlib.sha256(data).hexdigest()


def patch_region(fh, offset, end, blob, label):
    """Write blob at offset and zero-fill the rest of the [offset, end) window."""
    fh.seek(offset)
    original = fh.read(end - offset)
    if len(original) < end - offset:
        sys.exit("ERROR: image shorter than expected at %s (%d < %d)"
                 % (label, len(original), end - offset))
    if len(blob) > end - offset:
        sys.exit("ERROR: blob larger than the %s window" % label)
    fh.seek(offset)
    fh.write(blob)
    fh.write(b"\x00" * (end - offset - len(blob)))
    fh.seek(offset)
    back = fh.read(len(blob))
    if back != blob:
        sys.exit("ERROR: readback mismatch at %s" % label)
    print("  %-28s offset 0x%08x  blob %7d B  sha256 %s  OK"
          % (label, offset, len(blob), sha(back)[:16]))


def patch_image(path, regions):
    tmp = path + ".8g"
    shutil.copyfile(path, tmp)
    with open(tmp, "r+b") as fh:
        for offset, end, blob, label in regions:
            patch_region(fh, offset, end, blob, label)
    os.replace(tmp, path)


def gunzip_to(src, dst):
    with gzip.open(src, "rb") as fin, open(dst, "wb") as fout:
        shutil.copyfileobj(fin, fout)


def gzip_in_place(img, gz):
    if os.path.exists(gz):
        os.remove(gz)
    with open(img, "rb") as fin, gzip.GzipFile(gz, "wb", compresslevel=6, mtime=0) as fout:
        shutil.copyfileobj(fin, fout)
    os.remove(img)


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    bindir = sys.argv[1]
    if not os.path.isdir(bindir):
        sys.exit("not a directory: %s" % bindir)

    sd = load(SD_BLOB)
    emmc = load(EMMC_BLOB)
    snand = load(SNAND_BLOB)

    names = os.listdir(bindir)
    print("target dir: %s" % bindir)
    print("files: %s" % ", ".join(sorted(names)))

    # 1) sdcard.img(.gz) — three BL2 copies
    sdcard = next((n for n in names if n.endswith("sdcard.img")), None)
    sdcard_gz = next((n for n in names if n.endswith("sdcard.img.gz")), None)
    work = None
    if sdcard:
        work = os.path.join(bindir, sdcard)
    elif sdcard_gz:
        work = os.path.join(bindir, "sdcard.tmp.img")
        gunzip_to(os.path.join(bindir, sdcard_gz), work)

    if work:
        print("[sdcard] patching %s" % os.path.basename(work))
        patch_image(work, [
            (17408, 6656 * 1024, sd, "sdmmc-comb @17k"),
            (44 * M, 45 * M, snand, "spim-nand-ubi-comb @44M"),
            (51 * M, 52 * M, emmc, "emmc-comb @51M"),
        ])
        if sdcard_gz and not sdcard:
            gzip_in_place(work, os.path.join(bindir, sdcard_gz))
            print("[sdcard] recompressed -> %s" % sdcard_gz)

    # 2) emmc-img.bin — one BL2 copy at 17k
    emmc_img = next((n for n in names if n.endswith("emmc-img.bin")), None)
    if emmc_img:
        print("[emmc] patching %s" % emmc_img)
        patch_image(os.path.join(bindir, emmc_img), [
            (17408, 6656 * 1024, emmc, "emmc-comb @17k"),
        ])

    # 3) snand-img.bin — BL2 at offset 0, padded to 2 MiB by the ubinize rule
    snand_img = next((n for n in names if n.endswith("snand-img.bin")), None)
    if snand_img:
        print("[snand] patching %s" % snand_img)
        patch_image(os.path.join(bindir, snand_img), [
            (0, 2048 * 1024, snand, "spim-nand-ubi-comb @0"),
        ])

    # 4) eMMC boot0 image for a blank eMMC (4 MiB window, preloader + zeros)
    boot0 = os.path.join(bindir, "emmc-boot0-8g.bin")
    with open(boot0, "wb") as f:
        f.write(emmc)
        f.write(b"\x00" * (4 * M - len(emmc)))
    print("[boot0] wrote %s (%d B)" % (os.path.basename(boot0), 4 * M))

    print("\nDone. Re-check on the board after flashing:")
    print("  dmesg | grep -i 'DDR4 4BG\\|Detected DRAM size'")
    print("  free -m     # expect MemTotal ~8127 MB")


if __name__ == "__main__":
    main()

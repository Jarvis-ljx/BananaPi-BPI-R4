#!/usr/bin/env python3
"""Write the minimal recovery FIT into the SD card image's recovery partition.

`append-image-stage initramfs-recovery.itb` silently leaves the 12 MiB..44 MiB
window empty on this target line: the standalone *-initramfs-recovery.itb is
produced, the GPT declares the partition, but the payload never lands. Without
it `boot_recovery` reads zeros and bootm aborts with "Wrong Image Type", then
falls through to TFTP.

Usage: patch-recovery.py <bin/targets/mediatek/filogic_a73 directory>

The recovery partition is already described by the GPT (start 12 MiB), so the
bytes are written in place and the FIT is read back byte for byte afterwards.
"""

import gzip
import hashlib
import os
import shutil
import sys

OFFSET = 12 * 1024 * 1024
REGION = 32 * 1024 * 1024          # recovery partition: 12 MiB .. 44 MiB
FIT_MAGIC = b"\xd0\x0d\xfe\xed"


def sha(data):
    return hashlib.sha256(data).hexdigest()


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

    names = sorted(os.listdir(bindir))
    cards = [n for n in names if n.endswith("-sdcard.img.gz")]
    fits = [n for n in names if n.endswith("-initramfs-recovery.itb")]
    if len(cards) != 1 or len(fits) != 1:
        sys.exit("expected one sdcard image and one recovery FIT, found %s / %s" % (cards, fits))

    fit_path = os.path.join(bindir, fits[0])
    card_gz = os.path.join(bindir, cards[0])
    data = open(fit_path, "rb").read()
    if data[:4] != FIT_MAGIC:
        sys.exit("REFUSING: %s is not a FIT image" % fits[0])
    if len(data) > REGION:
        sys.exit("REFUSING: recovery FIT (%d B) exceeds the 32 MiB window" % len(data))

    print("[recovery] %s -> %d B, sha256 %s" % (fits[0], len(data), sha(data)[:16]))

    work = os.path.join(bindir, "sdcard.recovery.tmp.img")
    gunzip_to(card_gz, work)
    with open(work, "r+b") as fh:
        fh.seek(OFFSET)
        current = fh.read(REGION)
        if current[:4] == FIT_MAGIC and current[:len(data)] == data:
            print("[recovery] already in place, nothing to do")
        else:
            if any(current):
                # Something else lives there; never overwrite unknown payloads.
                if current[:4] != FIT_MAGIC:
                    sys.exit("REFUSING: recovery window holds non-FIT data")
                print("[recovery] replacing a stale recovery FIT")
            fh.seek(OFFSET)
            fh.write(data)
            fh.write(b"\x00" * (REGION - len(data)))
            fh.seek(OFFSET)
            back = fh.read(len(data))
            if back != data:
                sys.exit("ERROR: readback mismatch in the recovery window")
            print("  recovery     @ 0x%08x  %7d B  sha256 %s  OK"
                  % (OFFSET, len(data), sha(back)[:16]))

    gzip_in_place(work, card_gz)
    print("[recovery] recompressed -> %s (%d B)" % (cards[0], os.path.getsize(card_gz)))


if __name__ == "__main__":
    main()

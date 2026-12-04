#!/usr/bin/env python3
"""Check the recovery boot chain in the BPI-R4 2.5GE (PoE) SD release artifact.

Same checks as verify-r4-sd-recovery.py, adapted for the PoE device:
  * FIT device tree config node is config-mt7988a-bananapi-bpi-r4-poe
  * the SD overlay stays mt7988a-bananapi-bpi-r4-sd (shared by both boards)
"""

import gzip
import hashlib
import stat
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path


def require(condition, message):
    if not condition:
        sys.exit(f"SD recovery check failed: {message}")


def read_partitions(sd):
    sd.seek(512)
    header = bytearray(sd.read(512))
    require(header[:8] == b"EFI PART", "missing primary GPT")
    size, checksum = struct.unpack_from("<II", header, 12)
    header[16:20] = bytes(4)
    require(92 <= size <= 512 and zlib.crc32(header[:size]) == checksum, "GPT header CRC")
    table_lba, count, stride, checksum = struct.unpack_from("<QIII", header, 72)
    require(0 < count <= 4096 and 128 <= stride <= 512, "invalid GPT entry dimensions")
    sd.seek(table_lba * 512)
    table = sd.read(count * stride)
    require(len(table) == count * stride and zlib.crc32(table) == checksum, "GPT entries CRC")
    parts = {}
    for pos in range(0, len(table), stride):
        if not any(table[pos:pos + 16]):
            continue
        name = table[pos + 56:pos + 128].decode("utf-16-le").rstrip("\0")
        first, last = struct.unpack_from("<QQ", table, pos + 32)
        require(name not in parts and first <= last, f"invalid GPT entry {name}")
        parts[name] = (first * 512, (last + 1) * 512)
    return parts


def verify_sd(card):
    """Validate GPT/U-Boot/recovery layout and return the embedded recovery FIT."""
    mib = 1024 * 1024
    with gzip.open(card, "rb") as sd:
        parts = read_partitions(sd)
        require(parts.get("recovery") == (12 * mib, 44 * mib), "unexpected recovery partition")
        require(parts.get("production", (0,))[0] == 64 * mib, "unexpected production offset")
        start, end = parts["fip"]
        sd.seek(start)
        env = sd.read(end - start).split(b"\0")
        boot_recovery = next((l for l in env if l.startswith(b"boot_recovery=")), b"")
        require(boot_recovery, "missing boot_recovery in the SD U-Boot environment")
        require(b"sdmmc_read_recovery" in boot_recovery,
                "boot_recovery does not read the recovery partition")
        require(b"bootm $loadaddr#$bootconf#" in boot_recovery,
                "boot_recovery does not hand the FIT config to bootm")
        overlay = boot_recovery.split(b"#$bootconf#")[-1].strip(b" ")
        print("boot_recovery overlay: %s" % overlay.decode(errors="replace"))
        start, end = parts["recovery"]
        sd.seek(start)
        embedded = sd.read(end - start)
        require(0 < len(embedded) <= 32 * mib, "recovery FIT does not fit")
        require(embedded[:4] == b"\xd0\x0d\xfe\xed", "recovery FIT magic")
        sd.seek(parts["production"][0])
        require(sd.read(4) == b"\xd0\x0d\xfe\xed", "production FIT magic")
        padded = embedded.rstrip(b"\x00")
        require(padded and padded[:4] == b"\xd0\x0d\xfe\xed", "recovery FIT payload missing")
    return embedded


def check_cpio(blob):
    expected = {"init", "sbin/init", "sbin/sysupgrade", "usr/sbin/fitblk",
                "lib/upgrade/platform.sh", "lib/upgrade/fit.sh", "bin/busybox", "dev/console", "dev/null"}
    entries = {}
    pos = 0
    while True:
        require(blob[pos:pos + 6] == b"070701", "invalid newc archive")
        fields = [int(blob[i:i + 8], 16) for i in range(pos + 6, pos + 110, 8)]
        mode, size, major, minor, namesize = (fields[i] for i in (1, 6, 9, 10, 11))
        pos += 110
        require(0 < namesize <= len(blob) - pos and blob[pos + namesize - 1] == 0, "invalid cpio name")
        name = blob[pos:pos + namesize - 1].decode().removeprefix("./")
        pos = (pos + namesize + 3) & ~3
        require(pos + size <= len(blob), "truncated cpio payload")
        if name == "TRAILER!!!":
            break
        if name in expected:
            entries[name] = (mode, major, minor)
        pos = (pos + size + 3) & ~3
    require(expected <= entries.keys(), f"missing from recovery: {sorted(expected - entries.keys())}")
    for name, device in (("dev/console", (5, 1)), ("dev/null", (1, 3))):
        mode, major, minor = entries[name]
        require(stat.S_ISCHR(mode) and (major, minor) == device, name)
    for name in ("init", "sbin/init", "sbin/sysupgrade", "usr/sbin/fitblk", "bin/busybox"):
        require(entries[name][0] & 0o111, f"{name} is not executable")


def fdt(*args):
    return subprocess.check_output(["fdtget", *args], text=True).strip()


def verify_fit(fit, work):
    overlay = "/configurations/mt7988a-bananapi-bpi-r4-sd"
    config = "/configurations/config-mt7988a-bananapi-bpi-r4-poe"
    images = fdt("-l", fit, "/images").splitlines()
    for prop, node, kind in (("kernel", config, "kernel"), ("ramdisk", config, "ramdisk"),
                              ("fdt", config, "flat_dt"), ("fdt", overlay, "flat_dt")):
        image = fdt(fit, node, prop)
        require(fdt(fit, "/images/" + image, "type") == kind, f"wrong {prop} type")
        require(fdt(fit, "/images/" + image, "arch") == "arm64", f"wrong {prop} architecture")
        dest = work / (prop if node == config else "sd.dtbo")
        subprocess.run(["dumpimage", "-T", "flat_dt", "-p", str(images.index(image)),
                        "-o", dest, fit], check=True, stdout=subprocess.DEVNULL)
        data = dest.read_bytes()
        hashes = [n for n in fdt("-l", fit, "/images/" + image).splitlines() if n.startswith("hash")]
        require(hashes, f"missing FIT hash for {image}")
        for name in hashes:
            path = f"/images/{image}/{name}"
            algo = fdt(fit, path, "algo")
            digest = (struct.pack(">I", zlib.crc32(data)) if algo == "crc32"
                      else hashlib.new(algo, data).digest())
            stored = bytes(int(n, 16) for n in fdt("-t", "bx", fit, path, "value").split())
            require(digest == stored, f"{image} {algo} hash")
    combined = work / "combined.dtb"
    subprocess.run(["fdtoverlay", "-i", work / "fdt", "-o", combined, work / "sd.dtbo"], check=True)
    require(int(fdt("-t", "x", combined, "/chosen", "rootdisk-sd"), 16) > 0, "missing SD rootdisk")
    check_cpio(gzip.decompress((work / "ramdisk").read_bytes()))


def main():
    card = Path(sys.argv[1])
    suffix = "-sdcard.img.gz"
    require(card.name.endswith(suffix), f"unexpected image name {card.name}")
    embedded = verify_sd(card)

    standalone = card.with_name(card.name.removesuffix(suffix) + "-initramfs-recovery.itb")
    if standalone.exists():
        data = standalone.read_bytes()
        require(embedded[:len(data)] == data, "embedded recovery differs from the published FIT")
        require(not any(embedded[len(data):]), "recovery partition holds data past the FIT")
        fit = standalone
    else:
        # The recovery FIT stays a build intermediate on this target line; read it
        # straight out of the card so the gate still covers its payload.
        fit = Path(tempfile.mkdtemp()) / "initramfs-recovery.itb"
        fit.write_bytes(embedded.rstrip(b"\x00"))

    with tempfile.TemporaryDirectory() as work:
        verify_fit(fit, Path(work))
    print(f"{card.name}: SD U-Boot, GPT, recovery image, SD overlay and recovery tools verified")


if __name__ == "__main__":
    main()

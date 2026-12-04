#!/usr/bin/env python3
"""Fold the vendor MTK menu into Network and pin the Network page order.

Runs over the LuCI menu definitions in the source tree, so the layout ends up
baked into the firmware instead of being applied by hand on a running board.

Rules, all keyed on the menu path rather than on file names:

  * the ``admin/mtk`` parent node is removed
  * every node under ``admin/mtk/<page>`` moves to ``admin/network/<page>``;
    the hidden alias an app registers for its old URL is dropped when it would
    end up aliasing itself, and follows the move otherwise
  * the fan control page lives under ``admin/system/fan``
  * the Network pages carry a fixed, collision free order

Usage:
    patch-luci-menu.py            apply the rewrite in place
    patch-luci-menu.py --check    verify the tree already looks right
"""

import json
import sys
import collections
from pathlib import Path

OLD_PARENT = "admin/mtk"
NEW_PARENT = "admin/network"
FAN_FROM = "admin/network/fan"
FAN_TO = "admin/system/fan"

ORDERS = {
    "admin/network/network": 10,
    "admin/network/switch": 20,
    "admin/network/wireless": 30,
    "admin/network/routes": 40,
    "admin/network/dhcp": 50,
    "admin/network/dns": 60,
    "admin/network/firewall": 70,
    "admin/network/traffic": 80,
    "admin/network/hqos": 90,
    "admin/network/turboacc": 100,
    "admin/network/unifi": 110,
    "admin/network/diagnostics": 120,
    "admin/network/sqm": 130,
}

ROOTS = ("package", "feeds", "target")


def menu_files(root):
    for base in ROOTS:
        start = Path(root) / base
        if not start.exists():
            continue
        for path in sorted(start.rglob("menu.d/*.json")):
            yield path


def is_alias(node):
    return isinstance(node, dict) and (node.get("action") or {}).get("type") == "alias"


def alias_path(node):
    return (node.get("action") or {}).get("path") or ""


def move_key(data, src, dst):
    node = data.pop(src)
    if dst in data:
        if "title" not in data[dst] and "title" in node:
            data[dst] = node
        return
    data[dst] = node


def transform(data):
    """Return the rewritten mapping; the input mapping is consumed."""

    data.pop(OLD_PARENT, None)

    for key in [k for k in data if k.startswith(OLD_PARENT + "/")]:
        move_key(data, key, NEW_PARENT + key[len(OLD_PARENT):])

    for key, node in list(data.items()):
        if not is_alias(node):
            continue
        path = alias_path(node)
        if path.startswith(OLD_PARENT + "/"):
            path = NEW_PARENT + path[len(OLD_PARENT):]
            node["action"]["path"] = path
        if path == key:
            del data[key]

    if FAN_FROM in data:
        move_key(data, FAN_FROM, FAN_TO)
    for node in data.values():
        if is_alias(node) and alias_path(node) == FAN_FROM:
            node["action"]["path"] = FAN_TO

    for key, order in ORDERS.items():
        if key in data:
            data[key]["order"] = order

    return data


def stale_keys(data):
    return [k for k in data if k == OLD_PARENT or k.startswith(OLD_PARENT + "/")]


def main():
    check_only = "--check" in sys.argv
    root = Path(__file__).resolve().parent.parent / "immortalwrt"
    if not (root / "package").exists() and not (root / "feeds").exists():
        root = Path.cwd()

    files = 0
    changed = 0
    bad = []
    seen = set()

    for path in menu_files(root):
        files += 1
        try:
            data = json.loads(path.read_text(encoding="utf-8"),
                              object_pairs_hook=collections.OrderedDict)
        except json.JSONDecodeError as exc:
            print(f"WARNING: {path} is not valid JSON ({exc}); left untouched", file=sys.stderr)
            continue

        if check_only:
            seen.update(data.keys())
            for key in stale_keys(data):
                bad.append(f"{path}: {key}")
            for key, order in ORDERS.items():
                if key in data and data[key].get("order") != order:
                    bad.append(f"{path}: {key} order {data[key].get('order')} != {order}")
            continue

        data = transform(data)
        seen.update(data.keys())
        if not data:
            path.unlink()
            changed += 1
            continue
        if json.dumps(data, ensure_ascii=False, indent="\t") + "\n" != path.read_text(encoding="utf-8"):
            changed += 1
            with path.open("w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent="\t")
                fh.write("\n")

    missing = [k for k in ORDERS if k not in seen]

    print(f"menu.d files: {files}, updated: {changed}")
    if missing:
        print("Network pages absent from this tree: " + ", ".join(missing))

    if bad:
        print(f"{label}: " + ", ".join(sorted(set(bad))), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())

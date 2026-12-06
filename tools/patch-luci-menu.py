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
  * legacy Lua controllers that register a Network page get an order that does
    not collide with the pinned ones (``luci-app-socat`` hardcodes 100, which
    is the same value as "Network Acceleration" and lands the page in the
    middle of the list)

A file counts as a menu definition when it parses as a JSON object holding at
least one ``admin/...`` key, so packages that ship their menu fragment outside
``menu.d`` (the vendor MTK parent lives in ``files/luci-app-mtk.json``) are
caught as well.  ``luasrc/controller/*.lua`` files are scanned separately for
``entry({"admin", "network", ...})`` calls.

Usage:
    patch-luci-menu.py            apply the rewrite in place
    patch-luci-menu.py --check    verify the tree already looks right
"""

import json
import re
import sys
import collections
from pathlib import Path

OLD_PARENT = "admin/mtk"
NEW_PARENT = "admin/network"
FAN_FROM = "admin/network/fan"
FAN_TO = "admin/system/fan"
MAX_BYTES = 256 * 1024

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
TAIL_ORDER = 140

ENTRY_RE = re.compile(r'entry\(\s*\{"admin",\s*"network",\s*"([^"]+)"\}.*,\s*(\d+)\s*\)')


def candidate_files(root):
    for base in ROOTS:
        start = Path(root) / base
        if not start.exists():
            continue
        for path in sorted(start.rglob("*.json")):
            try:
                if not path.is_file() or path.stat().st_size > MAX_BYTES:
                    continue
            except OSError:
                continue
            yield path


def load_menu(path):
    """Return the menu mapping, or None when this file is not a menu fragment."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    if '"admin' not in text:
        return None
    try:
        data = json.loads(text, object_pairs_hook=collections.OrderedDict)
    except json.JSONDecodeError as exc:
        print(f"WARNING: {path} looks like a menu but is not valid JSON ({exc})", file=sys.stderr)
        return None
    if not isinstance(data, dict) or not any(k.startswith("admin") for k in data):
        return None
    return data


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


def lua_controllers(root):
    """Yield the LuCI Lua controllers that may register a Network page."""
    for base in ("feeds", "package"):
        start = Path(root) / base
        if not start.exists():
            continue
        for path in sorted(start.rglob("controller/*.lua")):
            try:
                if path.is_file() and path.stat().st_size <= MAX_BYTES:
                    yield path
            except OSError:
                continue


def lua_network_entries(root):
    """Return [(path, lineno, page, order)] for admin/network entries in Lua."""
    found = []
    for path in lua_controllers(root):
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for lineno, line in enumerate(lines, 1):
            match = ENTRY_RE.search(line)
            if match:
                found.append((path, lineno, match.group(1), int(match.group(2))))
    return found


def patch_lua_orders(root, check_only):
    """Give legacy Network entries orders that do not collide with ORDERS."""
    pinned = set(ORDERS.values())
    entries = lua_network_entries(root)

    tail = TAIL_ORDER
    targets = {}
    for path, lineno, page, order in sorted(entries, key=lambda e: (e[2], e[0].as_posix())):
        if page in targets:
            continue
        if page in ORDERS:
            targets[page] = ORDERS[page]
        elif order in pinned:
            while tail in pinned:
                tail += 1
            targets[page] = tail
            tail += 1
        else:
            targets[page] = order

    # One page can be registered from several copies of the same app in the
    # tree; every copy has to agree, which is why the target is per page.
    plan = {}
    for path, lineno, page, order in entries:
        plan[(path, lineno)] = (page, order, targets[page])

    bad = []
    for (path, lineno), (page, order, want) in plan.items():
        if order == want:
            continue
        bad.append(f"{path}:{lineno}: admin/network/{page} order {order} != {want}")

    if check_only:
        seen_files = {e[0] for e in entries}
        for path in lua_controllers(root):
            if "socat" in path.name and path not in seen_files:
                bad.append(f"{path}: no admin/network entry found, the order guard is not effective")
        return bad, len(entries)

    changed = 0
    for (path, lineno), (page, order, want) in plan.items():
        if order == want:
            continue
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines(keepends=True)
        line = lines[lineno - 1]
        old_num = f", {order})"
        new_num = f", {want})"
        cut = line.rfind(old_num)
        if cut < 0:
            continue
        lines[lineno - 1] = line[:cut] + new_num + line[cut + len(old_num):]
        if lines[lineno - 1] != line:
            path.write_text("".join(lines), encoding="utf-8")
            changed += 1

    return changed, len(entries)


def main():
    check_only = "--check" in sys.argv
    root = Path(__file__).resolve().parent.parent / "immortalwrt"
    if not (root / "package").exists() and not (root / "feeds").exists():
        root = Path.cwd()

    files = 0
    changed = 0
    bad = []
    seen = set()

    for path in candidate_files(root):
        data = load_menu(path)
        if data is None:
            continue

        files += 1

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

        # An emptied fragment still has to be a valid file: several packages
        # install their menu JSON through an explicit copy, and a missing file
        # fails the package build.
        if not data:
            data = collections.OrderedDict()

        text = json.dumps(data, ensure_ascii=False, indent="\t") + "\n"
        if text != path.read_text(encoding="utf-8"):
            changed += 1
            with path.open("w", encoding="utf-8") as fh:
                fh.write(text)

    missing = [k for k in ORDERS if k not in seen]

    if check_only:
        lua_bad, lua_entries = patch_lua_orders(root, True)
        bad.extend(lua_bad)
        print(f"menu files: {files}, lua network entries: {lua_entries}")
    else:
        lua_changed, lua_entries = patch_lua_orders(root, False)
        print(f"menu files: {files}, updated: {changed}, "
              f"lua network entries: {lua_entries}, updated: {lua_changed}")

    if missing:
        print("Network pages absent from this tree: " + ", ".join(missing))

    if bad:
        print("stale menu paths: " + ", ".join(sorted(set(bad))), file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
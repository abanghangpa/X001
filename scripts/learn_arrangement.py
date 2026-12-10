#!/usr/bin/env python3
"""
Learns a hand-made arrangement of TV.m3u, so the next rebuild keeps it.

TV.m3u is rebuilt by arrange_library.py after every sync. Edit it by hand (on GitHub or
anywhere) and the rebuild workflow runs this first: it compares your edited TV.m3u with
the version just before your edit and records what you did in two settings files that
arrange_library.py applies on every rebuild:

  arrange_layout.csv    folder,shown
      * the sidebar order: your folders, in the order they appear in your file
      * a folder you emptied completely is merged into the folder most of its channels
        went to ("Events · Football" -> "Sports"), so channels arriving there later
        follow your choice too
      * a folder you renamed (all its channels moved to one new name) is renamed
  arrange_overrides.csv link,name,folder
      * each channel you moved somewhere its old folder doesn't go
      * each channel you deleted ("-": left out from now on)

Not learned: the order of channels inside a folder (folders stay A–Z), renamed channels
and channels you add by hand (a channel only comes from the source lists).

Usage:
  learn_arrangement.py --before OLD_TV.m3u --after EDITED_TV.m3u \\
                       --layout scripts/arrange_layout.csv --overrides scripts/arrange_overrides.csv
Python 3 standard library only.
"""
import argparse
import csv
import importlib.util
import io
import os
import sys
from collections import Counter, OrderedDict


def _load(name):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_al = _load("arrange_library")
parse_m3u, split_extinf, link_key = _al.parse_m3u, _al.split_extinf, _al.link_key
load_layout, load_overrides = _al.load_layout, _al.load_overrides
DROP = _al.DROP


def rows(text):
    """-> OrderedDict {(link key, name): folder} in file order (first copy wins)."""
    _, entries = parse_m3u(text)
    out = OrderedDict()
    for e in entries:
        attrs, name = split_extinf(e["extinf"])
        key = (link_key(e["url"]), name.strip())
        if key not in out:
            out[key] = attrs.get("group-title", "").strip()
    return out


def top_of(folder):
    return folder.split(" · ", 1)[0]


def learn(before, after, layout, layout_order, overrides):
    """before/after: {(link, name): folder}. Returns (layout, order, overrides, report)."""
    report = Counter()
    kept = [k for k in before if k in after]
    if not kept:
        raise SystemExit("ERROR: the edited TV.m3u shares no channel with the one before it")

    # 1. folders you emptied: merge each into where most of its channels went
    after_folders = set(after.values())
    moved_to = {}
    for f in OrderedDict.fromkeys(before[k] for k in kept):
        if f in after_folders:
            continue
        dest = Counter(after[k] for k in kept if before[k] == f).most_common(1)[0][0]
        moved_to[f] = dest
    if moved_to:
        # what pointed at a merged folder now points at its new home ...
        for src, dst in list(layout.items()):
            if dst in moved_to:
                layout[src] = moved_to[dst]
        # ... and the folder itself (and, through its top folder, any future sub-folder)
        for f, dest in moved_to.items():
            layout[f] = dest
            report[f"folder {f} -> {dest}"] += 1
        tops_gone = {top_of(f) for f in moved_to} - {top_of(f) for f in after_folders}
        for t in tops_gone:
            # e.g. every "Events · …" went to Sports: a new "Events · Tennis" will too
            dests = Counter(moved_to[f] for f in moved_to if top_of(f) == t)
            layout[t] = dests.most_common(1)[0][0]
        for key, folder in list(overrides.items()):
            if folder in moved_to:
                overrides[key] = moved_to[folder]

    def expected(folder):
        return moved_to.get(folder, folder)

    # 2. channels you moved somewhere their folder doesn't go: remember each one
    for k in kept:
        if after[k] != expected(before[k]):
            overrides[k] = after[k]
            report["channel placed by hand"] += 1
        elif k in overrides and overrides[k] != after[k]:
            del overrides[k]  # back where the rules put it

    # 3. channels you deleted
    for k in before:
        if k not in after:
            overrides[k] = DROP
            report["channel removed by hand"] += 1
    for k in after:
        if k not in before:
            report["channel not in the previous file (renamed or added by hand; not learned)"] += 1

    # 4. the sidebar order: yours, then any folder you didn't show (kept for later)
    order = list(OrderedDict.fromkeys(top_of(f) for f in after.values()))
    gone = {top_of(f) for f in moved_to}
    order += [t for t in layout_order if t not in order and t not in gone]
    return layout, order, overrides, report


def write_layout(path, layout, order):
    """Rows grouped by their shown folder, groups in sidebar order (which sets the order)."""
    groups = OrderedDict((t, []) for t in order)
    for src, dst in sorted(layout.items()):
        groups.setdefault(top_of(dst), []).append((src, dst))
    buf = io.StringIO()
    buf.write("# Your arrangement of TV.m3u, kept on every rebuild (see learn_arrangement.py).\n"
              "# folder = what the rules in arrange_map.csv give; shown = the folder it appears in.\n"
              "# A top folder (\"Events\") covers its sub-folders too. The sidebar follows the order\n"
              "# in which the shown folders first appear below. Edit TV.m3u by hand and this file\n"
              "# is updated for you; you can also edit it directly.\n")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["folder", "shown"])
    for top, pairs in groups.items():
        if not pairs:
            w.writerow(["", top])  # keeps the folder's place in the order
        for src, dst in pairs:
            w.writerow([src, dst])
    _write(path, buf.getvalue())


def write_overrides(path, overrides):
    buf = io.StringIO()
    buf.write("# Channels you placed by hand in TV.m3u (folder \"-\": removed). Matched by link and\n"
              "# name. Kept on every rebuild; updated for you when you edit TV.m3u again.\n")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["link", "name", "folder"])
    for (link, name), folder in sorted(overrides.items(), key=lambda kv: (kv[1], kv[0][1], kv[0][0])):
        w.writerow([link, name, folder])
    _write(path, buf.getvalue())


def _write(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", required=True, help="TV.m3u as it was before the hand edit")
    ap.add_argument("--after", required=True, help="TV.m3u as edited by hand")
    ap.add_argument("--layout", required=True)
    ap.add_argument("--overrides", required=True)
    a = ap.parse_args(argv)
    with open(a.before, encoding="utf-8", errors="replace") as f:
        before = rows(f.read())
    with open(a.after, encoding="utf-8", errors="replace") as f:
        after = rows(f.read())
    layout, order = load_layout(a.layout)
    overrides = load_overrides(a.overrides)
    layout, order, overrides, report = learn(before, after, dict(layout), order, overrides)
    write_layout(a.layout, layout, order)
    write_overrides(a.overrides, overrides)
    print(f"learned from the hand edit: {len(order)} folders in your order")
    for k in sorted(report):
        print(f"  {k}: {report[k]}")


if __name__ == "__main__":
    main()

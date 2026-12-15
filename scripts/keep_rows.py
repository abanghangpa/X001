#!/usr/bin/env python3
"""Keep only some rows of a playlist: those whose group matches --group, or whose
channel name matches --name (both regexes, case ignored). Used for big multi-country
lists that X001 mirrors only for their Malaysian / Astro channels.

    keep_rows.py --in norm.m3u --out ip13.m3u --group '马来西亚' --name '^\\s*astro'

A row is its #EXTINF line with every line up to the next #EXTINF (options, keys, URL).
Refuses to write fewer than --min rows, so a broken upstream leaves the old file.
"""

import argparse
import os
import re
import sys
import tempfile


def split(text):
    header, rows, cur = [], [], None
    for line in text.lstrip("﻿").splitlines():
        if line.startswith("#EXTINF"):
            if cur:
                rows.append(cur)
            cur = [line]
        elif cur is None:
            header.append(line)
        else:
            cur.append(line)
    if cur:
        rows.append(cur)
    return header, rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--group", default="", help="regex for group-title to keep")
    ap.add_argument("--name", default="", help="regex for channel names to keep")
    ap.add_argument("--min", type=int, default=10)
    a = ap.parse_args()

    group_re = re.compile(a.group, re.IGNORECASE) if a.group else None
    name_re = re.compile(a.name, re.IGNORECASE) if a.name else None
    with open(a.src, encoding="utf-8", errors="replace") as f:
        header, rows = split(f.read())

    kept = []
    for row in rows:
        m = re.search(r'group-title="([^"]*)"', row[0])
        group = m.group(1) if m else ""
        name = row[0].rsplit(",", 1)[-1].strip()
        if (group_re and group_re.search(group)) or (name_re and name_re.search(name)):
            kept.append(row)

    if len(kept) < a.min:
        sys.exit(f"Only {len(kept)} rows kept (minimum {a.min}); output unchanged.")

    m3u = next((h for h in reversed(header) if h.startswith("#EXTM3U")), "#EXTM3U")
    out = m3u + "\n" + "".join("\n".join(r).rstrip("\n") + "\n" for r in kept)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(a.out)) or ".")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(out)
    os.replace(tmp, a.out)
    print(f"Kept {len(kept)} of {len(rows)} rows.")


if __name__ == "__main__":
    main()

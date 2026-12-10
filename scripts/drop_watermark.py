#!/usr/bin/env python3
"""
Removes watermark rows from a downloaded playlist, in place.

Some upstream lists start with a fake channel such as
  #EXTINF:-1 ... group-title="1 Pix Media",Brought to you by 1 Pix Media
  http://1pixmedia.better-than.tv/video.mp4
which shows up in the app as a "1 Pix Media" group. This drops every entry
(its #EXTINF line, any tag lines after it, and its link) whose group is
"1 Pix Media" or whose name starts with "Brought to you by". Every other line
is written back exactly as it was.

Usage:
  drop_watermark.py FILE [FILE ...]
Python 3 standard library only.
"""
import os
import re
import sys
import tempfile

GROUP = re.compile(r'group-title\s*=\s*"\s*1\s*pix\s*media\s*"', re.IGNORECASE)
EXTINF = re.compile(r"^\s*#?EXTINF", re.IGNORECASE)


def is_watermark(extinf):
    """True for the #EXTINF line of a watermark row."""
    if GROUP.search(extinf):
        return True
    # the name is what follows the last comma outside quotes
    name, quoted = "", False
    for i, ch in enumerate(extinf):
        if ch == '"':
            quoted = not quoted
        elif ch == "," and not quoted:
            name = extinf[i + 1:]
    return name.strip().lower().startswith("brought to you by")


def drop(text):
    """-> (text without watermark entries, how many were dropped)"""
    out, dropped, skipping = [], 0, False
    for line in text.splitlines(keepends=True):
        s = line.strip()
        if EXTINF.match(s):
            skipping = is_watermark(s)
            if skipping:
                dropped += 1
                continue
        elif skipping:
            if s and not s.startswith("#"):
                skipping = False  # that was the watermark's link
            continue
        out.append(line)
    return "".join(out), dropped


def main(paths):
    if not paths:
        print("usage: drop_watermark.py FILE [FILE ...]", file=sys.stderr)
        return 2
    for path in paths:
        with open(path, encoding="utf-8", errors="surrogateescape", newline="") as f:
            text = f.read()
        new, n = drop(text)
        if n:
            d = os.path.dirname(os.path.abspath(path))
            fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
                f.write(new)
            os.replace(tmp, path)
        print(f"{path}: dropped {n} watermark row(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

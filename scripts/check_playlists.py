#!/usr/bin/env python3
"""Structural sanity check for the .m3u / .m3u8 playlists in this repo.

Checks (offline, no network):
  * the file starts with #EXTM3U
  * every #EXTINF has a channel name after the comma
  * every #EXTINF is followed by a URL line
  * stray lines and unplayable / repeated URLs are reported as warnings

Errors (always fail): structural problems that break any player.
Warnings (reported, don't fail): stray lines, URLs that are not http(s)/rtmp/...,
repeated URLs. With --strict, warnings become errors too.

Usage:
  python scripts/check_playlists.py [--strict] [FILE ...]

With no arguments, every *.m3u / *.m3u8 in the repo root is checked.
Exits 1 if any file has errors, 0 otherwise. Python 3 standard library only.
"""
import glob
import os
import re
import sys

URL_RE = re.compile(r"^(https?|rtmp|rtsp|udp|rtp)://", re.IGNORECASE)
EXTINF = "#EXTINF"


def check_file(path, strict=False):
    """-> (errors list, warnings list, channel count)"""
    errors, warnings = [], []
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = [l.strip() for l in f]

    if not lines or not lines[0].upper().startswith("#EXTM3U"):
        errors.append("missing #EXTM3U header on the first line")

    channels = 0
    urls = {}
    pending = False  # an #EXTINF waiting for its URL
    pending_line = 0
    for n, line in enumerate(lines[1:], 2):
        if not line:
            continue
        if line.upper().startswith(EXTINF):
            if pending:
                errors.append(f"line {pending_line}: #EXTINF without a URL line")
            pending, pending_line = True, n
            if "," not in line:
                errors.append(f"line {n}: #EXTINF has no channel name (missing ',')")
            elif not line.rsplit(",", 1)[1].strip():
                errors.append(f"line {n}: #EXTINF has an empty channel name")
            channels += 1
        elif line.startswith("#"):
            continue  # options (#EXTVLCOPT, #KODIPROP ...) sit between EXTINF and URL
        else:
            if not pending:
                (errors if strict else warnings).append(
                    f"line {n}: URL without a preceding #EXTINF: {line[:60]}")
            if not URL_RE.match(line):
                (errors if strict else warnings).append(
                    f"line {n}: not a playable URL: {line[:60]}")
            if line in urls:
                (errors if strict else warnings).append(
                    f"line {n}: repeated URL (first seen on line {urls[line]})")
            else:
                urls[line] = n
            pending = False

    if pending:
        errors.append(f"line {pending_line}: #EXTINF without a URL line")
    return errors, warnings, channels


def main():
    args = sys.argv[1:]
    strict = "--strict" in args
    paths = [a for a in args if a != "--strict"]
    if not paths:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        paths = sorted(glob.glob(os.path.join(root, "*.m3u")) +
                       glob.glob(os.path.join(root, "*.m3u8")))
    if not paths:
        print("no playlist files found")
        return 1

    bad = 0
    for path in paths:
        errors, warnings, channels = check_file(path, strict=strict)
        name = os.path.basename(path)
        if errors:
            bad += 1
            print(f"FAIL {name}: {channels} channels, {len(errors)} problem(s)")
            for e in errors[:10]:
                print(f"  {e}")
            if len(errors) > 10:
                print(f"  ... and {len(errors) - 10} more")
        else:
            print(f"ok   {name}: {channels} channels" +
                  (f" ({len(warnings)} warning(s))" if warnings else ""))
            for w in warnings[:3]:
                print(f"  warn: {w}")
            if len(warnings) > 3:
                print(f"  ... and {len(warnings) - 3} more warnings")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

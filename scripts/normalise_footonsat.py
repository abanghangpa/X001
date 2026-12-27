#!/usr/bin/env python3
"""
Cleans the FootOnSat match list before it is saved as ip7.m3u, the same way
normalise_pluto.py cleans the Pluto list into ip8.m3u.

What it does:
  * puts every channel in one folder "FootOnSat · <Match>" (the app shows "FootOnSat"
    as a single sidebar folder, like the Pluto list), where <Match> is
    "<DD/MM> <HH:MM> | Team A vs Team B"
  * puts the date before the time in match labels so the app's alphabetical sort
    comes out chronological: "22:30 10/12 | A vs B" becomes "10/12 22:30 | A vs B"
  * tidies channel names: "BA┃ ARENA SPORT 3 HD" -> "BA | ARENA SPORT 3 HD",
    drops the stray trailing "|" the source appends, keeps HD/4K/8K for the app's
    quality badges
  * keeps the #EXTVLCOPT / #KODIPROP lines of every channel (the auth headers)
  * drops a link only when it repeats inside the *same* match; a channel that
    airs several matches stays under each match, which is the point of the list
  * sorts matches chronologically, channels by name
  * leaves the rest of the entry (tvg-id, logo, ...) as the source wrote it

Safety: nothing is written unless the result looks sane (enough channels, not a
sudden drop vs the previous file). On failure it exits with an error and the
existing ip7.m3u is left untouched.

A source that is in order but nearly empty (it runs dry now and then, for hours) is
no failure: the existing ip7.m3u is kept, with a warning on the run instead of an error.

Usage:
  normalise_footonsat.py --in RAW.m3u --out ip7.m3u
Python 3 standard library only (reuses the playlist helpers from normalise_pluto.py).
"""
import argparse
import importlib.util
import os
import re
import sys
import tempfile
import ipaddress
from urllib.parse import urlsplit
from collections import Counter

# reuse the battle-tested playlist helpers next to this file
_HELPERS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "normalise_pluto.py")
_spec = importlib.util.spec_from_file_location("normalise_pluto", _HELPERS)
_pluto = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_pluto)

parse_m3u = _pluto.parse_m3u
split_extinf = _pluto.split_extinf
build_extinf = _pluto.build_extinf
name_key = _pluto.name_key
count_channels = _pluto.count_channels
fail = _pluto.fail

FOLDER = "FootOnSat"
SEP = " · "  # the app's folder separator (Library.SEP)

# The source is a rolling list of upcoming matches, so its size follows the fixture
# calendar (450+ links on a busy weekend, ~100 on a Monday). The shrink check
# therefore only compares matches that are in both the previous file and the new
# list: finished matches may drop off, but the same matches losing more than half
# of their links means the source broke.
MIN_KEEP_RATIO = 0.5
MIN_CHANNELS = 20

# "22:30 10/12 | Kairat Almaty vs Universitatea Craiova" at the start of a group
GROUP_RE = re.compile(r"^(\d{2}):(\d{2})\s+(\d{2}/\d{2})\s*\|\s*(.+)$")


def clean_name(name):
    """'BA┃ ARENA SPORT 3 HD' -> 'BA | ARENA SPORT 3 HD'; 'X |' -> 'X'."""
    n = name.replace("┃", "|")
    n = re.sub(r"\s+", " ", n).strip()
    n = re.sub(r"\s*\|\s*", " | ", n)      # tidy spacing around pipes
    n = re.sub(r"(\s*\|\s*)+$", "", n)     # no dangling trailing pipe
    return n.strip()


def group_label(group):
    """'22:30 10/12 | A vs B' -> '10/12 22:30 | A vs B' (date first so A-Z = time order)."""
    g = group.strip()
    m = GROUP_RE.match(g)
    if not m:
        return g
    hh, mm, date, match = m.groups()
    return f"{date} {hh}:{mm} | {match.strip()}"


def group_sort_key(label):
    """(month, day, hh, mm) for a label made by group_label(); unknown shapes sort last."""
    m = re.match(r"^(\d{2})/(\d{2})\s+(\d{2}):(\d{2})\s*\|", label)
    if not m:
        return (99, 99, 99, 99, label)
    dd, mo, hh, mm = (int(x) for x in m.groups())
    return (mo, dd, hh, mm, label)


def previous_match_counts(path):
    """{match label: links} from an existing ip7.m3u; {} if there is none."""
    counts = Counter()
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            _, entries = parse_m3u(f.read())
    except OSError:
        return counts
    prefix = FOLDER + SEP
    for e in entries:
        group = split_extinf(e["extinf"])[0].get("group-title", "").strip()
        counts[group[len(prefix):] if group.startswith(prefix) else group] += 1
    return counts


def ran_dry(text, usable):
    """Is the source itself this short, rather than a list we could no longer read?

    Every channel it lists is counted, readable or not, so a changed format (many
    listed, few usable) and a page that is no playlist still count as broken.
    """
    if not re.match(r"^\ufeff?\s*#?EXTM3U", text, re.IGNORECASE):
        return False
    listed = len(re.findall(r"^\s*#?EXTINF", text, re.IGNORECASE | re.MULTILINE))
    return listed < MIN_CHANNELS and (listed == 0 or usable > 0)


def keep_existing(count):
    print(f"::warning title=FootOnSat has almost no links::The source lists only {count} usable "
          f"channels right now (at least {MIN_CHANNELS} are needed); keeping the existing ip7.m3u")


def is_local_endpoint(url):
    """Reject loopback/unspecified hosts that only work on the source machine."""
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return True
    if not host or host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        address = ipaddress.ip_address(host)
        return address.is_loopback or address.is_unspecified
    except ValueError:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    with open(a.src, encoding="utf-8", errors="replace") as f:
        text = f.read()
    header, entries = parse_m3u(text)
    have_old = count_channels(a.out) if os.path.exists(a.out) else 0
    if not entries:
        if have_old and ran_dry(text, 0):
            return keep_existing(0)
        fail("the downloaded list has no channels")

    report = Counter()
    seen_in_group, out = set(), []
    for e in entries:
        attrs, name = split_extinf(e["extinf"])
        if not name.strip():
            report["dropped: no name"] += 1
            continue
        url = e["url"]
        if not re.match(r"^https?://", url):
            report["dropped: not a web link"] += 1
            continue
        if is_local_endpoint(url):
            report["dropped: local-only URL"] += 1
            continue
        raw_group = attrs.get("group-title", "").strip()
        if not raw_group:
            report["dropped: no match group"] += 1
            continue
        label = group_label(raw_group)
        key = (label, url)
        if key in seen_in_group:
            report["dropped: repeated link inside a match"] += 1
            continue
        seen_in_group.add(key)

        name = clean_name(name)
        if not name:
            report["dropped: name empty after cleanup"] += 1
            continue
        attrs["group-title"] = FOLDER + SEP + label
        if name != split_extinf(e["extinf"])[1]:
            report["name tidied"] += 1
        out.append((label, name_key(name), name, attrs, e["opts"], url))

    # chronological sort; months below the earliest one roll to next year so the
    # 31/12 -> 01/01 wrap of a "next 2 days" list still sorts in order
    keys = {}
    for label, *_ in out:
        keys.setdefault(label, group_sort_key(label))
    months = [k[0] for k in keys.values() if k[0] != 99]
    base = min(months) if months else 0

    def sort_key(t):
        k = keys[t[0]]
        if k[0] == 99:
            return k  # unknown shape: after everything, alphabetical by label
        return (k[0] + (12 if k[0] < base else 0), k[1], k[2], k[3], t[0])

    out.sort(key=lambda t: (sort_key(t), t[1], t[2]))

    prev = count_channels(a.out)
    if len(out) < MIN_CHANNELS:
        if have_old and ran_dry(text, len(out)):
            return keep_existing(len(out))
        fail(f"only {len(out)} channels came out; keeping the existing file")
    old_counts = previous_match_counts(a.out)
    new_counts = Counter(t[0] for t in out)
    shared = set(old_counts) & set(new_counts)
    old_shared = sum(old_counts[m] for m in shared)
    new_shared = sum(new_counts[m] for m in shared)
    if old_shared and new_shared < old_shared * MIN_KEEP_RATIO:
        fail(f"{new_shared} links vs {old_shared} last time for the {len(shared)} matches "
             f"in both lists; keeping the existing file")

    lines = ["#EXTM3U"]
    for _, _, name, attrs, opts, url in out:
        lines.append(build_extinf(attrs, name))
        lines.extend(opts)
        lines.append(url)
    # write next to the target, then swap, so a crash never leaves half a file
    d = os.path.dirname(os.path.abspath(a.out))
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, a.out)

    matches = {t[0] for t in out}
    print(f"{len(entries)} in, {len(out)} out (previous file: {prev})")
    print(f"  {len(matches)} match groups under '{FOLDER}'")
    for k in sorted(report):
        print(f"  {k}: {report[k]}")


if __name__ == "__main__":
    main()

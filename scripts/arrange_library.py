#!/usr/bin/env python3
"""
Arranges every playlist in this repo into one curated library, TV.m3u.

The lists are loaded into abah2jer as a single playlist, so everything shares one
sidebar. This script gives every channel one home:

  * one folder grammar everywhere: "Top" or "Top · Sub" (the app's Library.SEP),
    tops in a fixed order (Malaysia TV … Music & Radio), Pluto TV US passes through
    untouched
  * one name grammar: tidy spaces/pipes, quality suffixes kept for the app's badges,
    watermark rows ("Brought to you by …") dropped
  * Events land in Events · Football / Basketball / Hockey / Fighting / College
    Sport / Motorsport / Other, from the sport words in the group or the name
  * exact repeats go: the same link under the same name is listed once (the copy
    with the most metadata — tvg-id, logo, quality — wins). The same link under
    other names stays: the app folds those copies into one row itself, and keeps
    favourites made under either name
  * the FootOnSat match guide (target "=MATCH") goes to Events · Football, one row per
    channel per match, named like the other match rows: "A vs B | CHANNEL (10/12 22:30)"
  * a group no rule matches goes to "Other · <file>" (e.g. Other · ip9) instead of
    being dropped, so a new list shows up at once; map it in arrange_map.csv later
  * rows sorted A–Z inside each folder (stable muscle memory)
  * every row says which list it came from (x-src="ip2.m3u8"): the Worker hands that
    on to the app, which folds one link found in two lists into one row

Safety: nothing is written unless the result looks sane (enough channels, not a
sudden drop vs the previous TV.m3u). On failure it exits with an error and the
existing TV.m3u is left untouched.

Usage:
  arrange_library.py --map scripts/arrange_map.csv --out TV.m3u FILE [FILE ...]
Python 3 standard library only (reuses the playlist helpers from the other scripts).
"""
import argparse
import csv
import importlib.util
import os
import re
import sys
import tempfile
from collections import Counter


def _load(name):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_pluto = _load("normalise_pluto")
_foot = _load("normalise_footonsat")

parse_m3u = _pluto.parse_m3u
split_extinf = _pluto.split_extinf
build_extinf = _pluto.build_extinf
name_key = _pluto.name_key
count_channels = _pluto.count_channels
fail = _pluto.fail
clean_name = _foot.clean_name

KEEP = "=KEEP"
MATCH = "=MATCH"  # a match guide: "<Folder> · <when> | <match>" groups, channels as names
DROP = "-"
MIN_KEEP_RATIO = 0.5
MIN_CHANNELS = 20

# sidebar order: the folders people open most come first
TOP_ORDER = ["Malaysia TV", "Indonesia TV", "Singapore & Brunei", "Thailand",
             "International", "News", "Movies & Series", "Sports", "Events",
             "Kids", "Music & Radio", "Religion & Lifestyle",
             "Pluto TV US", "Other"]

# sub-folder order inside Events (checked top to bottom; first hit wins)
EVENT_KEYWORDS = [
    ("College Sport", "ncaa", "college"),
    ("Fighting", "aew", "ufc", "boxing", "wwe", "fight", "mma", "wrestling", "impact wrestling"),
    ("Hockey", "hockey", "nhl", "shl", "khl", "liiga"),
    ("Basketball", "nba", "basketball", "euroleague", "fiba"),
    ("Football", "soccer", "football", "futbol", "fútbol", "uefa", "champions league", "europa",
     "conference league", "la liga", "liga", "betplay", "primera", "división", "division",
     "mundial", "league one", "apertura", "clausura", "serie a", "serie b", "bundesliga",
     "ligue", "premier", "championship", "segunda", "eredivisie", "super lig", "copa",
     "world cup", "mls"),
    ("Motorsport", "formula", "f1", "f2", "f3", "nascar", "motogp", "indy", "rally", "grand prix"),
]
EVENT_SUB_ORDER = [s for s, *_ in EVENT_KEYWORDS] + ["Other"]

WATERMARK = re.compile(r"^\s*brought to you by", re.IGNORECASE)


def load_rules(path):
    """arrange_map.csv -> [(source, compiled group pattern, target)] in file order."""
    rules = []
    with open(path, encoding="utf-8", newline="") as f:
        rows = [l for l in f if l.strip() and not l.lstrip().startswith("#")]
    for n, row in enumerate(csv.DictReader(rows), 1):
        src = (row.get("source") or "*").strip()
        pat = (row.get("group_pattern") or "").strip()
        tgt = (row.get("target") or "").strip()
        if not pat or not tgt:
            continue
        if tgt not in (KEEP, DROP, MATCH) and tgt not in TOP_ORDER and tgt.split(" · ")[0] not in TOP_ORDER:
            fail(f"map line {n}: unknown target '{tgt}'")
        try:
            rules.append((src, re.compile(pat, re.IGNORECASE), tgt))
        except re.error as e:
            fail(f"map line {n}: bad pattern '{pat}': {e}")
    return rules


def map_group(rules, source, group):
    """-> target folder, KEEP, or DROP (falls through all rules)."""
    for src, pat, tgt in rules:
        if src != "*" and src != source:
            continue
        if pat.search(group):
            return tgt
    return None


def event_sub(group, name):
    """'Events · Football' … 'Events · Other' from the sport words in group + name."""
    words = (group + " " + name).lower()
    for sub, *keys in EVENT_KEYWORDS:
        if any(k in words for k in keys):
            return "Events · " + sub
    return "Events · Other"


def match_row_name(group, channel):
    """'FootOnSat · 10/12 22:30 | A vs B' + 'NL | HBO 1' -> 'A vs B | NL | HBO 1 (10/12 22:30)'."""
    rest = group.split(" · ", 1)[1] if " · " in group else group
    when, sep, match = rest.partition(" | ")
    if not sep:
        return f"{rest} | {channel}" if rest else channel
    return f"{match.strip()} | {channel} ({when.strip()})"


def metadata_score(name, attrs):
    """Rows with an id, a logo and a quality tag describe a channel best."""
    s = 0
    if attrs.get("tvg-id"):
        s += 2
    if attrs.get("tvg-logo"):
        s += 2
    if re.search(r"\((\d{3,4}p|HD|SD|4K|8K)\)", name, re.IGNORECASE):
        s += 1
    return s


def link_key(url):
    """'http://H:80/a.m3u8|User-Agent=…' -> 'h/a.m3u8' (the same stream, its headers aside)."""
    u = url.split("|", 1)[0].strip()
    m = re.match(r"^(https?)://([^/]+)(/.*)$", u)
    if not m:
        return u
    scheme, host, rest = m.groups()
    host = host.lower()
    if (scheme == "http" and host.endswith(":80")) or (scheme == "https" and host.endswith(":443")):
        host = host.rsplit(":", 1)[0]
    return host + rest.rstrip("/")


def sort_key(top, sub, name):
    def pos(order, v):
        return order.index(v) if v in order else len(order)
    return (pos(TOP_ORDER, top), pos(EVENT_SUB_ORDER, sub) if top == "Events" else 0,
            sub, name_key(name), name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--min-channels", type=int, default=MIN_CHANNELS,
                    help="refuse to write fewer than this many channels (default %(default)s)")
    ap.add_argument("files", nargs="+")
    a = ap.parse_args()

    rules = load_rules(a.map)
    out_real = os.path.realpath(a.out)
    files = [f for f in a.files if os.path.realpath(f) != out_real]  # never eat our own output
    if not files:
        fail("no input files (only the output?)")
    report = Counter()
    dropped = Counter()
    # global one-link-one-row bookkeeping (pass-through lists keep their own copies)
    best = {}   # link key -> (score, index placeholder) for rows we may replace
    out = []    # (top, sub, name, attrs, opts, url)

    for path in files:
        source = os.path.basename(path)
        with open(path, encoding="utf-8", errors="replace") as f:
            _, entries = parse_m3u(f.read())
        for e in entries:
            attrs, raw_name = split_extinf(e["extinf"])
            group = attrs.get("group-title", "").strip()
            name = clean_name(raw_name)
            if not name or WATERMARK.match(name):
                dropped["watermark or empty name"] += 1
                continue
            target = map_group(rules, source, group)
            if target is None:
                # a new list (or a new group in one): show it rather than lose it
                target = "Other · " + os.path.splitext(source)[0]
                report[f"no rule, shown under {target}: '{group}'"] += 1
            if target == MATCH:
                name = match_row_name(group, name)
                target = "Events · Football"
            if target == DROP:
                dropped["by map rule"] += 1
                continue
            keep_copies = target == KEEP
            if keep_copies:
                top, sub = group.split(" · ", 1) if " · " in group else (group, "")
            else:
                if target == "International" and "news" in name_key(name):
                    target = "News"  # news channels inside big country groups
                top, sub = target.split(" · ", 1) if " · " in target else (target, "")
                if top == "Events" and not sub:
                    top, sub = event_sub(group, raw_name).split(" · ", 1)
                attrs["group-title"] = top + (" · " + sub if sub else "")

            url = e["url"]
            if keep_copies:
                # a match guide repeats a channel under every match it airs: keep those
                key = ("keep", attrs["group-title"], link_key(url))
                if key in best:
                    dropped["repeated link inside a folder"] += 1
                    continue
                best[key] = True
            else:
                # same link AND same name: a repeat. Other names stay for the app to fold
                # (its favourites, recents and status are kept per name).
                key = ("row", link_key(url), name)
                score = metadata_score(name, attrs)
                if key in best:
                    prev_score, prev_i = best[key]
                    if score > prev_score:
                        out[prev_i] = None  # replaced below
                        report["row replaced: better metadata"] += 1
                    else:
                        dropped["same link and name already listed"] += 1
                        continue
                best[key] = (score, len(out))
            # which list the row came from: the Worker passes it on as x-list, so the app
            # still treats one link in two lists as one stream (and folds it), as before
            attrs.pop("x-src", None)
            attrs["x-src"] = source
            out.append((top, sub, name, attrs, e["opts"], url))

    out = [r for r in out if r is not None]
    out.sort(key=lambda r: sort_key(r[0], r[1], r[2]))

    prev = count_channels(a.out)
    if len(out) < a.min_channels:
        fail(f"only {len(out)} channels came out; keeping the existing file")
    if prev and len(out) < prev * MIN_KEEP_RATIO:
        fail(f"{len(out)} channels vs {prev} last time; keeping the existing file")

    lines = ["#EXTM3U"]
    for top, sub, name, attrs, opts, url in out:
        lines.append(build_extinf(attrs, name))
        lines.extend(opts)
        lines.append(url)
    d = os.path.dirname(os.path.abspath(a.out))
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, a.out)

    # the sidebar as the app will show it
    folders = Counter((r[0], r[1]) for r in out)
    print(f"{sum(folders.values())} channels in {len(folders)} folders (previous file: {prev})")
    last_top = None
    for (top, sub), n in sorted(folders.items(), key=lambda kv: sort_key(kv[0][0], kv[0][1], "")):
        if top != last_top:
            print(f"  {top}/")
            last_top = top
        print(f"    {sub + '/':<24} {n}")
    for k in sorted(report):
        print(f"  {k}: {report[k]}")
    for k in sorted(dropped):
        print(f"  dropped — {k}: {dropped[k]}")


if __name__ == "__main__":
    main()

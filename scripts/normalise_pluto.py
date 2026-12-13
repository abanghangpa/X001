#!/usr/bin/env python3
"""
Cleans the Pluto TV (US) list from iptv-org before it is saved as ip8.m3u.

What it does:
  * puts every channel in a group "Pluto TV US · <Group>"; the app shows that as one folder.
    The group comes from, in order: your rules file (pluto_groups.csv), Spanish as the channel's
    only language (En Español), iptv-org's channel categories (by tvg-id, or by name when the list
    gives no id), otherwise Other
  * fills in missing logos (database first, then Pluto's own logo for the channel)
  * drops repeated links and channels the database marks as adult
  * sorts by category, then name
  * leaves channel names as they are: the app reads "(720p)" / "HD" from them for quality

Safety: nothing is written unless the result looks sane (enough channels, every link usable).
On failure it exits with an error and the existing ip8.m3u is left untouched.

Usage:
  normalise_pluto.py --in RAW.m3u --channels channels.csv --feeds feeds.csv --logos logos.csv \
                     --rules pluto_groups.csv --out ip8.m3u
Python 3 standard library only.
"""
import argparse
import csv
import os
import re
import sys
import tempfile
import unicodedata
from collections import Counter

FOLDER = "Pluto TV US"
SEP = " · "  # the app's folder separator (Library.SEP)

# group label -> iptv-org categories, in sidebar order
GROUPS = [
    ("Movies", {"movies"}),
    ("Series", {"series"}),
    ("Entertainment", {"entertainment", "comedy", "classic", "family", "general", "interactive"}),
    ("True Crime", set()),
    ("News & Weather", {"news", "weather", "business", "legislative", "public"}),
    ("Sports", {"sports", "outdoor", "auto"}),
    ("Kids", {"kids", "animation"}),
    ("Music", {"music"}),
    ("Documentary & Science", {"documentary", "science", "education", "culture"}),
    ("Lifestyle", {"lifestyle", "cooking", "travel", "shop", "relax", "religious", "woman"}),
    ("En Español", set()),
]
OTHER = "Other"
ORDER = [g for g, _ in GROUPS] + [OTHER]
# when a channel has several categories, the more specific one wins
PRIORITY = ["kids", "news", "weather", "sports", "movies", "series", "music", "documentary",
            "science", "cooking", "travel", "comedy", "classic", "animation"]

MIN_KEEP_RATIO = 0.5   # refuse if fewer than half of the previous file's channels come out
MIN_CHANNELS = 20


def fail(msg):
    print("ERROR: " + msg, file=sys.stderr)
    sys.exit(1)


def name_key(s):
    """'48 Hours (720p) [Geo-blocked]' -> '48 hours'"""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s.lower())
    return s.strip()


def parse_m3u(text):
    """-> (header line, [entry]); entry = {'extinf', 'opts': [lines], 'url'}

    Tolerates tags missing their leading '#' (some sources write 'EXTINF:' or
    'EXTVLCOPT:' bare); the option lines are normalised back to '#…' on output.
    """
    header = "#EXTM3U"
    entries, cur_inf, opts = [], None, []
    tag = re.compile(r"^(EXTINF|EXTVLCOPT|KODIPROP|EXTGRP|EXT-X-)", re.IGNORECASE)
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if re.match(r"^#?EXTM3U", line, re.IGNORECASE):
            header = line if line.startswith("#") else "#" + line
        elif re.match(r"^#?EXTINF", line, re.IGNORECASE):
            cur_inf, opts = line, []
        elif line.startswith("#") or tag.match(line):
            if cur_inf is not None:
                opts.append(line if line.startswith("#") else "#" + line)
        elif cur_inf is not None and re.match(r"^https?://", line, re.IGNORECASE):
            # Only a real HTTP(S) URL can finish an entry. Some source lists wrap
            # long User-Agent values onto a bare continuation line; the old parser
            # treated that continuation as the stream URL and discarded the real URL.
            entries.append({"extinf": cur_inf, "opts": opts, "url": line})
            cur_inf, opts = None, []
        elif cur_inf is not None:
            # Preserve wrapped User-Agent values, and retain any other unexpected
            # bare data as a comment rather than misclassifying it as a stream URL.
            if opts and opts[-1].lower().startswith("#extvlcopt:http-user-agent="):
                opts[-1] += line
            else:
                opts.append("# SOURCE-ANOMALY-DATA: " + line)
    return header, entries


def split_extinf(line):
    """'#EXTINF:-1 a="b" c="d",Name' -> (attrs dict in order, name)"""
    in_q, comma = False, -1
    for i, ch in enumerate(line):
        if ch == '"':
            in_q = not in_q
        elif ch == "," and not in_q:
            comma = i
            break
    head = line[:comma] if comma >= 0 else line
    name = line[comma + 1:].strip() if comma >= 0 else ""
    attrs = dict(re.findall(r'([A-Za-z0-9_-]+)="([^"]*)"', head))
    return attrs, name


def build_extinf(attrs, name):
    parts = "".join(f' {k}="{v.replace(chr(34), chr(39))}"' for k, v in attrs.items())
    return f"#EXTINF:-1{parts},{name}"


def load_rules(path):
    """pluto_groups.csv -> [(compiled pattern, group)]; checks every group name."""
    rules = []
    with open(path, encoding="utf-8", newline="") as f:
        rows = [l for l in f if l.strip() and not l.lstrip().startswith("#")]
    for n, row in enumerate(csv.DictReader(rows), 1):
        pat, grp = (row.get("pattern") or "").strip(), (row.get("group") or "").strip()
        if not pat:
            continue
        if grp not in ORDER:
            fail(f"rules line {n}: unknown group '{grp}' (use one of: {', '.join(ORDER)})")
        try:
            rules.append((re.compile(pat, re.IGNORECASE), grp))
        except re.error as e:
            fail(f"rules line {n}: bad pattern '{pat}': {e}")
    return rules


def load_languages(feeds_csv):
    """channel id -> languages of its main feed ('eng', 'spa', 'eng;spa' ...)"""
    out = {}
    with open(feeds_csv, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r.get("is_main", "").upper() == "TRUE":
                out[r["channel"].lower()] = r.get("languages", "")
    return out


def load_db(channels_csv, logos_csv):
    by_id, by_name = {}, {}
    with open(channels_csv, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            by_id[r["id"].lower()] = r
            if not r["id"].lower().endswith(".us"):
                continue  # name matching only among US channels
            for n in [r["name"]] + [a for a in r.get("alt_names", "").split(";") if a]:
                k = name_key(n)
                if k:
                    # a name shared by two channels is ambiguous: don't use it
                    by_name[k] = None if k in by_name and by_name[k] is not r else r
    logos = {}
    with open(logos_csv, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r.get("in_use", "TRUE").upper() == "TRUE" and not r.get("feed"):
                logos.setdefault(r["channel"].lower(), r["url"])
    return by_id, by_name, logos


def pick_group(categories):
    cats = [c for c in categories.split(";") if c]
    if not cats:
        return OTHER
    ordered = sorted(cats, key=lambda c: PRIORITY.index(c) if c in PRIORITY else len(PRIORITY))
    for c in ordered:
        for label, members in GROUPS:
            if c in members:
                return label
    return OTHER


def pluto_logo(url):
    m = re.search(r"/plu-([0-9a-f]{24})", url)
    return f"https://images.pluto.tv/channels/{m.group(1)}/colorLogoPNG.png" if m else None


def count_channels(path):
    if not os.path.exists(path):
        return 0
    with open(path, encoding="utf-8", errors="replace") as f:
        return sum(1 for l in f if l.upper().startswith("#EXTINF"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--channels", required=True)
    ap.add_argument("--feeds", required=True)
    ap.add_argument("--logos", required=True)
    ap.add_argument("--rules", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    with open(a.src, encoding="utf-8", errors="replace") as f:
        header, entries = parse_m3u(f.read())
    if not entries:
        fail("the downloaded list has no channels")
    by_id, by_name, logos = load_db(a.channels, a.logos)
    languages = load_languages(a.feeds)
    rules = load_rules(a.rules)

    report = Counter()
    seen_urls, out = set(), []
    for e in entries:
        url = e["url"]
        if not re.match(r"^https?://", url):
            report["dropped: not a web link"] += 1
            continue
        if url in seen_urls:
            report["dropped: repeated link"] += 1
            continue
        seen_urls.add(url)
        attrs, name = split_extinf(e["extinf"])
        if not name:
            report["dropped: no name"] += 1
            continue
        tid = attrs.get("tvg-id", "").split("@")[0].lower()
        rec = by_id.get(tid) if tid else None
        how = "id"
        if rec is None:
            rec = by_name.get(name_key(name))
            how = "name" if rec else "none"
        report[f"matched by {how}"] += 1
        if rec and rec.get("is_nsfw", "").upper() == "TRUE":
            report["dropped: adult"] += 1
            continue
        group = next((g for p, g in rules if p.search(name)), None)
        if group:
            report["group from rules file"] += 1
        elif rec and languages.get(rec["id"].lower()) == "spa":
            group = "En Español"
            report["group from language"] += 1
        else:
            group = pick_group(rec["categories"]) if rec else OTHER
            report["group from database" if group != OTHER else "group: Other"] += 1
        if not attrs.get("tvg-id") and rec:
            attrs["tvg-id"] = rec["id"]  # lets the guide (EPG) find it
        if not attrs.get("tvg-logo"):
            logo = logos.get(rec["id"].lower()) if rec else None
            logo = logo or pluto_logo(url)
            if logo:
                attrs["tvg-logo"] = logo
                report["logo added"] += 1
        attrs["group-title"] = FOLDER + SEP + group
        out.append((ORDER.index(group), name_key(name), name, attrs, e["opts"], url))

    out.sort(key=lambda t: (t[0], t[1], t[2]))

    prev = count_channels(a.out)
    if len(out) < MIN_CHANNELS:
        fail(f"only {len(out)} channels came out; keeping the existing file")
    if prev and len(out) < prev * MIN_KEEP_RATIO:
        fail(f"{len(out)} channels vs {prev} last time; keeping the existing file")

    lines = [header]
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

    groups = Counter(ORDER[t[0]] for t in out)
    print(f"{len(entries)} in, {len(out)} out (previous file: {prev})")
    for g in ORDER:
        if groups[g]:
            print(f"  {FOLDER}{SEP}{g}: {groups[g]}")
    for k in sorted(report):
        print(f"  {k}: {report[k]}")


if __name__ == "__main__":
    main()

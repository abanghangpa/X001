#!/usr/bin/env python3
"""Give duplicate live-event feeds one stable event identity for Abah2jer."""
import argparse
import hashlib
import importlib.util
import os
import re
import sys

_spec = importlib.util.spec_from_file_location(
    "normalise_pluto", os.path.join(os.path.dirname(os.path.abspath(__file__)), "normalise_pluto.py")
)
_pluto = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_pluto)
build_extinf, parse_m3u, split_extinf = _pluto.build_extinf, _pluto.parse_m3u, _pluto.split_extinf

QUALITY_PREFIX = re.compile(r"^\s*\[(?:HD|FHD|UHD|4K|LIVE)\]\s*", re.I)
BRAND_PREFIX = re.compile(
    r"^\s*\[(?:UFC(?:\s+\d+)?|WWE(?:\s+WRESTLING)?|NHL|BOXEO|NBA|NFL|PFL|MMA)\]\s*", re.I
)
SOURCE_SUFFIX = re.compile(
    r"\s*\((?:source\s*\d+|strmx[^)]*|fawa|webcast|istrm[^)]*|espn|paramount[^)]*)\)\s*$", re.I
)
TIME_SUFFIX = re.compile(
    r"\s*(?:[—–-]\s*)?(?:"
    r"\d{1,2}:\d{2}\s*(?:AM|PM)\s*(?:ET|EST|EDT|UTC)?(?:\s+[A-Z]{2,4})?"
    r"(?:\s+[A-Z][a-z]{2}\s+\d{1,2})?|"
    r"(?:In Progress|Upcoming|Live Now)|"
    r"Dec\s+\d{1,2}\s*\([^)]*\)\s*(?:EST|ET)?"
    r")\s*$", re.I
)


def event_label(name):
    value = (name or "").strip()
    value = QUALITY_PREFIX.sub("", value)
    value = BRAND_PREFIX.sub("", value)
    value = re.sub(r"\s*\(Source\s*\d+\)\s*$", "", value, flags=re.I)
    value = re.sub(r"\s*\|\s*[^|]+$", "", value)
    value = SOURCE_SUFFIX.sub("", value)
    value = re.sub(r"\s*\[[^]]*(?:ET|EST|EDT|UTC)[^]]*\]\s*$", "", value, flags=re.I)
    value = TIME_SUFFIX.sub("", value)
    value = re.sub(r"\s*[—–-]\s*(?:In Progress|Upcoming|Live Now)\s*$", "", value, flags=re.I)
    value = re.sub(r"^WWE\s+", "", value, flags=re.I)
    value = re.sub(r"\s+", " ", value).strip(" -–—|")
    return value or (name or "").strip()


def event_key(group, name):
    label = event_label(name).casefold()
    label = re.sub(r"\bvs\.?\b", " vs ", label)
    label = re.sub(r"[^a-z0-9]+", " ", label)
    label = " ".join(label.split())
    return (group.casefold(), label) if label else None


def event_id(key):
    digest = hashlib.sha1(("x001-event|" + "|".join(key)).encode("utf-8")).hexdigest()[:16]
    return "x001.event." + digest


def merge_event_entries(entries):
    clusters = {}
    for index, entry in enumerate(entries):
        attrs, name = split_extinf(entry["extinf"])
        group = attrs.get("group-title", "").strip()
        if not group.casefold().startswith("events"):
            continue
        key = event_key(group, name)
        if key:
            clusters.setdefault(key, []).append((index, attrs, name))

    merged_clusters = normalized = 0
    for key, members in clusters.items():
        urls = {
            (entries[index].get("url") or "").strip()
            for index, _, _ in members
            if (entries[index].get("url") or "").strip().lower().startswith(("http://", "https://"))
        }
        if len(urls) < 2:
            continue
        merged_clusters += 1
        labels = [event_label(name) for _, _, name in members]
        label = sorted(set(labels), key=lambda s: (-len(s), s.casefold()))[0]
        identity = event_id(key)
        for index, attrs, _ in members:
            attrs["tvg-id"] = identity
            attrs["tvg-name"] = label
            entries[index]["extinf"] = build_extinf(attrs, label)
            normalized += 1
    return entries, merged_clusters, normalized


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("playlist", nargs="?", default="TV.m3u")
    args = ap.parse_args()
    with open(args.playlist, encoding="utf-8", errors="replace") as f:
        header, entries = parse_m3u(f.read())
    entries, clusters, normalized = merge_event_entries(entries)
    if not clusters:
        print("No duplicate event clusters found; playlist unchanged.")
        return
    lines = [header]
    for entry in entries:
        lines.append(entry["extinf"])
        lines.extend(entry["opts"])
        if entry.get("url"):
            lines.append(entry["url"])
    with open(args.playlist, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print(f"Duplicate event clusters merged: {clusters}")
    print(f"Event stream entries assigned a shared identity: {normalized}")


if __name__ == "__main__":
    main()

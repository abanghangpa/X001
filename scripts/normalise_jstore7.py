#!/usr/bin/env python3
"""Normalize Jstore7's M3U into ip11.m3u, preserving records and placeholdering DRM values."""
import argparse
import ipaddress
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

MIN_CHANNELS = 20
MIN_KEEP_RATIO = 0.50

def is_http_url(line):
    return line.strip().lower().startswith(("http://", "https://"))

def is_local_url(url):
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return True
    if not host or host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_loopback or ip.is_unspecified
    except ValueError:
        return False

def split_records(text):
    records, current = [], None
    for line in text.lstrip("\ufeff").splitlines():
        if line.startswith("#EXTINF:"):
            if current is not None:
                records.append(current)
            current = [line]
        elif current is not None:
            current.append(line)
    if current is not None:
        records.append(current)
    return records

def redact_drm(line):
    # Keep the property/field and its position, replacing only its value.
    return re.sub(
        r"(?i)(license[_-](?:type|key)\s*[=:]\s*)[^\s,]+",
        r"\1PLACEHOLDER",
        line,
    )

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="source", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    source = Path(args.source).read_text(encoding="utf-8-sig", errors="replace")
    if not source.lstrip().startswith("#EXTM3U"):
        raise SystemExit("Invalid M3U source; output unchanged.")
    records = split_records(source)
    if not records:
        raise SystemExit("No active EXTINF records; output unchanged.")

    output = []
    stats = {"no_url": 0, "non_http": 0, "local_url": 0, "drm_values_placeholdered": 0}
    for record in records:
        urls = [line.strip() for line in record if is_http_url(line)]
        if not urls:
            stats["no_url"] += 1
            continue
        if any(line.strip() and not line.lstrip().startswith("#") and not is_http_url(line)
               for line in record):
            stats["non_http"] += 1
            continue
        if any(is_local_url(url) for url in urls):
            stats["local_url"] += 1
            continue

        clean = []
        for line in record:
            if not line.strip():
                continue
            if re.search(r"(?i)license[_-](?:type|key)\s*[=:]", line):
                stats["drm_values_placeholdered"] += 1
            clean.append(redact_drm(line))
        output.append(clean)

    target = Path(args.out)
    previous = 0
    if target.exists():
        previous = sum(
            1 for line in target.read_text(encoding="utf-8", errors="replace").splitlines()
            if line.startswith("#EXTINF:")
        )
    if len(output) < MIN_CHANNELS:
        raise SystemExit(f"Only {len(output)} channels; minimum {MIN_CHANNELS}. Output unchanged.")
    if previous and len(output) < previous * MIN_KEEP_RATIO:
        raise SystemExit(f"{len(output)} channels vs {previous} previously; output unchanged.")

    playlist = "\n".join(["#EXTM3U"] + [line for record in output for line in record]) + "\n"
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(target.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(playlist)
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

    print(f"Source records: {len(records)}")
    print(f"Output records: {len(output)}")
    print(f"Filtered: {stats}")

if __name__ == "__main__":
    main()

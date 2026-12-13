#!/usr/bin/env python3
"""Normalise Jstore7 M3U syntax, retain source material, and redact DRM licence values."""
import argparse
import os
import re
import tempfile
from pathlib import Path

MIN_CHANNELS = 20
MIN_KEEP_RATIO = 0.50

def normalise_lines(lines):
    output = []
    repairs = {"prefix": 0, "joined": 0, "orphan_headers": 0}
    orphan = False
    for original in lines:
        line = original
        # Repair a VLC directive and the next channel header joined on one line.
        match = re.search(r"@+#EXTINF:|^\\*#EXTINF:", line, re.I)
        if match and match.start() > 0 and line[:match.start()].upper().startswith("#EXTVLCOPT:"):
            output.append(re.sub(r"@+$", "", line[:match.start()]))
            line = line[match.start():]
            repairs["joined"] += 1
        if re.match(r"^(?:@+#EXTINF:|\\*#EXTINF:)", line, re.I):
            line = re.sub(r"^@+|^\\*", "", line)
            repairs["prefix"] += 1
        if line.startswith("#EXTINF:") and "," not in line:
            output.append("# SOURCE-ANOMALY (incomplete header preserved): " + line)
            repairs["orphan_headers"] += 1
            orphan = True
            continue
        if orphan and re.match(r"^#(?:KODIPROP|EXTVLCOPT):", line, re.I):
            output.append("# SOURCE-ANOMALY-METADATA (orphaned metadata preserved): " + line)
            continue
        if line.startswith("#EXTINF:"):
            orphan = False
        output.append(line)
    return output, repairs

def redact_drm(line):
    return re.sub(r"(?i)(license[_-](?:type|key)\\s*[=:]).*$", r"\\1PLACEHOLDER", line)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--in", dest="source", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    source = Path(args.source).read_text(encoding="utf-8-sig", errors="replace")
    lines = source.splitlines()
    header_index = next((i for i, line in enumerate(lines[:5]) if line.strip().startswith("#EXTM3U")), None)
    if header_index is None:
        raise SystemExit("Invalid M3U source; output unchanged.")
    header = lines[header_index]
    body = [line for i, line in enumerate(lines) if i != header_index and line.strip()]
    normalised, repairs = normalise_lines(body)
    channel_count = sum(1 for line in normalised if line.startswith("#EXTINF:"))
    if channel_count < MIN_CHANNELS:
        raise SystemExit(f"Only {channel_count} channel records; minimum {MIN_CHANNELS}. Output unchanged.")
    target = Path(args.out)
    previous = 0
    if target.exists():
        previous = sum(1 for line in target.read_text(encoding="utf-8", errors="replace").splitlines() if line.startswith("#EXTINF:"))
    if previous and channel_count < previous * MIN_KEEP_RATIO:
        raise SystemExit(f"{channel_count} channels vs {previous} previously; output unchanged.")
    redacted = [redact_drm(line) for line in normalised]
    # Every active channel header must have a URL before the next active channel header.
    active = [i for i, line in enumerate(redacted) if line.startswith("#EXTINF:")]
    missing = []
    for pos, start in enumerate(active):
        end = active[pos + 1] if pos + 1 < len(active) else len(redacted)
        if not any(re.match(r"^https?://", line.strip(), re.I) for line in redacted[start + 1:end]):
            missing.append(start + 1)
    if missing:
        raise SystemExit(f"{len(missing)} channel headers lack their own URL; first output lines: {missing[:20]}")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(target.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\\n") as handle:
            handle.write("\\n".join([header] + redacted) + "\\n")
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print(f"Active channel records: {channel_count}")
    print(f"Repairs: {repairs}")
    print(f"DRM licence values replaced: {sum(1 for a,b in zip(normalised, redacted) if a != b)}")
    print("Validation: each active channel header has a URL before the next header")
    print("Output encoding: UTF-8")

if __name__ == "__main__":
    main()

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
    repairs = {"prefix": 0, "joined": 0, "orphan_headers": 0, "missing_url_channels": 0}
    orphan = False
    for original in lines:
        line = original
        # Separate a VLC option accidentally joined to the next channel header.
        match = re.search(r"@+#EXTINF:|^\*#EXTINF:", line, re.I)
        if match and match.start() > 0 and line[:match.start()].upper().startswith("#EXTVLCOPT:"):
            output.append(re.sub(r"@+$", "", line[:match.start()]))
            line = line[match.start():]
            repairs["joined"] += 1
        if re.match(r"^(?:@+#EXTINF:|\*#EXTINF:)", line, re.I):
            line = re.sub(r"^@+|^\*", "", line)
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
    return re.sub(r"(?i)(license[_-](?:type|key)\s*[=:]).*$", r"\1PLACEHOLDER", line)

def isolate_missing_url_channels(lines, repairs):
    """Keep malformed channel data as comments so it cannot attach to the next channel."""
    headers = [i for i, line in enumerate(lines) if line.startswith("#EXTINF:")]
    output = list(lines)
    missing = []
    for pos, start in enumerate(headers):
        end = headers[pos + 1] if pos + 1 < len(headers) else len(lines)
        if not any(re.match(r"^https?://", line.strip(), re.I) for line in lines[start + 1:end]):
            missing.append((start, end))
    for start, end in reversed(missing):
        output[start] = "# SOURCE-ANOMALY (channel has no active URL; preserved): " + output[start]
        for i in range(start + 1, end):
            if output[i].startswith("#"):
                output[i] = "# SOURCE-ANOMALY-METADATA (preserved): " + output[i]
            elif output[i].strip():
                output[i] = "# SOURCE-ANOMALY-DATA (preserved): " + output[i]
        repairs["missing_url_channels"] += 1
    return output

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
    redacted = [redact_drm(line) for line in normalised]
    redacted = isolate_missing_url_channels(redacted, repairs)
    active_headers = [i for i, line in enumerate(redacted) if line.startswith("#EXTINF:")]
    if len(active_headers) < MIN_CHANNELS:
        raise SystemExit(f"Only {len(active_headers)} playable-format channel records; minimum {MIN_CHANNELS}.")
    target = Path(args.out)
    previous = 0
    if target.exists():
        previous = sum(1 for line in target.read_text(encoding="utf-8", errors="replace").splitlines() if line.startswith("#EXTINF:"))
    if previous and len(active_headers) < previous * MIN_KEEP_RATIO:
        raise SystemExit(f"{len(active_headers)} channels vs {previous} previously; output unchanged.")
    # Hard validation: every active channel header owns an active HTTP(S) URL before the next header.
    for pos, start in enumerate(active_headers):
        end = active_headers[pos + 1] if pos + 1 < len(active_headers) else len(redacted)
        if not any(re.match(r"^https?://", line.strip(), re.I) for line in redacted[start + 1:end]):
            raise SystemExit(f"Active channel at output line {start + 2} has no URL.")
    licence_lines = [line for line in redacted if re.search(r"license[_-](?:type|key)\s*[=:]", line, re.I)]
    if any(not re.search(r"[=:]PLACEHOLDER$", line, re.I) for line in licence_lines):
        raise SystemExit("Unredacted DRM licence value detected; output unchanged.")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(target.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("\n".join([header] + redacted) + "\n")
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print(f"Active channel records: {len(active_headers)}")
    print(f"Repairs and anomalies: {repairs}")
    print(f"DRM licence fields placeholdered: {len(licence_lines)}")
    print("Validation: every active channel has its own active URL; no exposed licence values.")
    print("Output encoding: UTF-8")

if __name__ == "__main__":
    main()

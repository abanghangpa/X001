#!/usr/bin/env python3
"""Convert Jstore7's playlist to UTF-8 M3U, preserving all source entries and placeholdering DRM values."""
import argparse
import os
import re
import tempfile
from pathlib import Path

MIN_CHANNELS = 20
MIN_KEEP_RATIO = 0.50

def redact_drm(line):
    # Preserve DRM property names and layout, never copy original licence values.
    return re.sub(
        r"(?i)(license[_-](?:type|key)\s*[=:]\s*)[^\s,]+",
        r"\1PLACEHOLDER",
        line,
    )

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--in", dest="source", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    source = Path(args.source).read_text(encoding="utf-8-sig", errors="replace")
    lines = source.splitlines()
    if not lines or not any(line.strip().startswith("#EXTM3U") for line in lines[:5]):
        raise SystemExit("Invalid M3U source; output unchanged.")

    # Keep all source lines (header comments, EXTINF entries, options, URLs and
    # other metadata); normalize only the header and redact licence values.
    body = [line for line in lines if line.strip() and not line.strip().startswith("#EXTM3U")]
    channel_count = sum(1 for line in body if line.startswith("#EXTINF:"))
    if channel_count < MIN_CHANNELS:
        raise SystemExit(f"Only {channel_count} channel records; minimum {MIN_CHANNELS}. Output unchanged.")

    target = Path(args.out)
    previous = 0
    if target.exists():
        previous = sum(
            1 for line in target.read_text(encoding="utf-8", errors="replace").splitlines()
            if line.startswith("#EXTINF:")
        )
    if previous and channel_count < previous * MIN_KEEP_RATIO:
        raise SystemExit(f"{channel_count} channels vs {previous} previously; output unchanged.")

    redacted = [redact_drm(line) for line in body]
    replaced = sum(
        1 for before, after in zip(body, redacted)
        if before != after
    )
    playlist = "\n".join(["#EXTM3U"] + redacted) + "\n"

    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(target.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(playlist)
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

    print(f"Source channel records: {channel_count}")
    print(f"Output channel records: {channel_count}")
    print(f"Lines with DRM values replaced by PLACEHOLDER: {replaced}")
    print(f"Output encoding: UTF-8")

if __name__ == "__main__":
    main()

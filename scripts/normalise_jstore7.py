#!/usr/bin/env python3
"""
Normalise Jstore7 M3U syntax, preserve source data,
and optionally redact DRM licence values.
"""

import argparse
import os
import re
import tempfile
from pathlib import Path

# ==========================================
# CONFIGURATION
# ==========================================

MIN_CHANNELS = 20
MIN_KEEP_RATIO = 0.50

# True  = redact licence keys and licence types.
# False = preserve original licence keys and licence types.
REDACT_DRM = False


# ==========================================
# DRM REDACTION
# ==========================================

def redact(line):
    if REDACT_DRM:
        line = re.sub(
            r"(?i)(license[_-]key\s*[=:]).*$",
            r"\1PLACEHOLDER",
            line
        )

        line = re.sub(
            r"(?i)(license[_-]type\s*[=:]).*$",
            r"\1PLACEHOLDER",
            line
        )

    return line


# ==========================================
# M3U NORMALISATION
# ==========================================

def normalise_lines(lines):
    out = []

    repairs = {
        "prefix": 0,
        "joined": 0,
        "group_logo_headers_completed": 0,
        "orphan_headers": 0,
        "missing_url_channels": 0
    }

    logo = None
    meta = []

    def flush():
        nonlocal logo, meta

        if logo:
            out.append(
                "# SOURCE-ANOMALY (unmatched group-logo metadata preserved): "
                + logo
            )

            out.extend(
                "# SOURCE-ANOMALY-METADATA (preserved): " + x
                for x in meta
            )

            repairs["orphan_headers"] += 1

        logo = None
        meta = []

    for original in lines:
        line = original

        m = re.search(
            r"@+#EXTINF:|^\*#EXTINF:",
            line,
            re.I
        )

        if (
            m
            and m.start() > 0
            and line[:m.start()].upper().startswith("#EXTVLCOPT:")
        ):
            out.append(re.sub(r"@+$", "", line[:m.start()]))
            line = line[m.start()]
            repairs["joined"] += 1

        if re.match(r"^(?:@+#EXTINF:|\*#EXTINF:)", line, re.I):
            line = re.sub(r"^@+|^\*", "", line)
            repairs["prefix"] += 1

        if re.match(r'^#EXTINF:[^,]*group-logo=', line, re.I) and "," not in line:
            flush()
            logo = line
            continue

        if logo and re.match(r"^#(?:KODIPROP|EXTVLCOPT):", line, re.I):
            meta.append(line)
            continue

        if logo and line.startswith("#EXTINF:") and "," in line:
            lm = re.search(r'group-logo="([^"]*)"', logo, re.I)

            if lm and not re.search(r"\bgroup-logo=", line, re.I):
                ix = line.find(" ")

                if ix < 0:
                    line = line + ' group-logo="' + lm.group(1) + '"'
                else:
                    line = (
                        line[:ix]
                        + ' group-logo="' + lm.group(1) + '"'
                        + line[ix:]
                    )

            out.append(line)
            out.extend(meta)

            logo = None
            meta = []

            repairs["group_logo_headers_completed"] += 1
            continue

        if line.startswith("#EXTINF:") and "," not in line:
            out.append(
                "# SOURCE-ANOMALY (incomplete header preserved): " + line
            )

            repairs["orphan_headers"] += 1
            continue

        if logo:
            flush()

        out.append(line)

    flush()

    return out, repairs


# ==========================================
# MISSING URL ISOLATION
# ==========================================

def isolate_missing(lines, repairs):
    heads = [
        i for i, x in enumerate(lines)
        if x.startswith("#EXTINF:")
    ]

    out = list(lines)
    bad = []

    for p, start in enumerate(heads):
        end = heads[p + 1] if p + 1 < len(heads) else len(lines)

        if not any(
            re.match(r"^https?://", x.strip(), re.I)
            for x in lines[start + 1:end]
        ):
            bad.append((start, end))

    for start, end in reversed(bad):
        out[start] = (
            "# SOURCE-ANOMALY (channel has no active URL; preserved): "
            + out[start]
        )

        for i in range(start + 1, end):
            if out[i].startswith("#"):
                out[i] = (
                    "# SOURCE-ANOMALY-METADATA (preserved): " + out[i]
                )

            elif out[i].strip():
                out[i] = (
                    "# SOURCE-ANOMALY-DATA (preserved): " + out[i]
                )

        repairs["missing_url_channels"] += 1

    return out


# ==========================================
# DRM VALIDATION
# ==========================================

def validate_drm(lines):
    # When redaction is disabled, original DRM values are intentionally retained.
    if not REDACT_DRM:
        return

    # Validate each licence field independently so one placeholder cannot
    # accidentally mask another unredacted field on the same line.
    field_pattern = re.compile(
        r"(?i)license[_-](?:key|type)\s*[=:]\s*(.*)$"
    )

    for line in lines:
        match = field_pattern.search(line)

        if match and match.group(1).strip() != "PLACEHOLDER":
            raise SystemExit(
                "Unredacted DRM licence value detected."
            )


# ==========================================
# MAIN
# ==========================================

def main():
    ap = argparse.ArgumentParser()

    ap.add_argument("--in", dest="source", required=True)
    ap.add_argument("--out", required=True)

    a = ap.parse_args()

    raw = Path(a.source).read_text(
        encoding="utf-8-sig",
        errors="replace"
    ).splitlines()

    hi = next(
        (
            i for i, x in enumerate(raw[:5])
            if x.strip().startswith("#EXTM3U")
        ),
        None
    )

    if hi is None:
        raise SystemExit(
            "Invalid M3U source; output unchanged."
        )

    header = raw[hi]

    body = [
        x for i, x in enumerate(raw)
        if i != hi and x.strip()
    ]

    lines, repairs = normalise_lines(body)

    # Apply the configured DRM redaction.
    lines = [redact(x) for x in lines]

    lines = isolate_missing(lines, repairs)

    # Validate channel records.
    heads = [
        i for i, x in enumerate(lines)
        if x.startswith("#EXTINF:")
    ]

    if len(heads) < MIN_CHANNELS:
        raise SystemExit(
            f"Only {len(heads)} active channel records."
        )

    target = Path(a.out)
    prev = 0

    if target.exists():
        prev = sum(
            x.startswith("#EXTINF:")
            for x in target.read_text(
                encoding="utf-8",
                errors="replace"
            ).splitlines()
        )

    if prev and len(heads) < prev * MIN_KEEP_RATIO:
        raise SystemExit(
            "Channel-count safeguard triggered."
        )

    for p, start in enumerate(heads):
        end = heads[p + 1] if p + 1 < len(heads) else len(lines)

        if not any(
            re.match(r"^https?://", x.strip(), re.I)
            for x in lines[start + 1:end]
        ):
            raise SystemExit(
                f"Channel at line {start + 2} has no URL."
            )

    # Validate DRM according to configuration.
    validate_drm(lines)

    # Write safely using a temporary file.
    target.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    fd, tmp = tempfile.mkstemp(
        dir=str(target.parent),
        suffix=".tmp"
    )

    try:
        with os.fdopen(
            fd,
            "w",
            encoding="utf-8",
            newline="\n"
        ) as f:
            f.write(
                "\n".join([header] + lines) + "\n"
            )

        os.replace(tmp, target)

    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

    drm_count = sum(
        bool(re.search(
            r"(?i)license[_-](?:type|key)\s*[=:]\s*PLACEHOLDER",
            x
        ))
        for x in lines
    )

    print(
        f"Active channels: {len(heads)}; "
        f"repairs: {repairs}; "
        f"DRM placeholders: {drm_count}; "
        f"DRM redaction: {REDACT_DRM}"
    )


if __name__ == "__main__":
    main()

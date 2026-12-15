#!/usr/bin/env python3
"""Write a Kodi copy of TV.m3u that plays in Kodi 16 (Jarvis) and every later version.

TV.m3u stays as it is for the app and other players. The Kodi copy changes only the
lines between #EXTINF and the URL, so channel names, groups and order are identical:

  * HTTP headers. #EXTVLCOPT (http-user-agent, http-referrer/referer, http-origin),
    #EXTHTTP JSON and inputstream.adaptive.stream_headers are folded into Kodi's
    "url|Header=value&..." form, which every Kodi version reads. Channels played by
    InputStream Adaptive also get the same headers as stream_headers.
  * InputStream Adaptive (DASH, DRM, and any channel that asked for it) gets both
    "inputstreamaddon=" (Kodi 17-18) and "inputstream=" (Kodi 19+), plus manifest_type,
    which Kodi 20 and older require and later versions ignore.
  * ClearKey keys (JSON {"keys":[...]} in base64, {'kid':'key'} dicts, or kid:key hex)
    become one "inputstream.adaptive.drm_legacy=org.w3.clearkey|KID:KEY,..." line in hex,
    the only form Kodi 21+ accepts. A ClearKey license URL becomes drm_legacy too.
  * Widevine keeps license_type/license_key, which Kodi 18 to 22 read.
  * Other #EXTVLCOPT lines (VLC-only caching/deinterlace options) are dropped.

What older Kodi cannot do, no playlist can fix: Kodi 16 has no InputStream add-ons, so
DASH channels do not play there; inline ClearKey keys need Kodi 21 or later.

Usage:
  to_kodi.py IN.m3u OUT.m3u
Python 3 standard library only.
"""
import base64
import binascii
import json
import os
import re
import sys
from urllib.parse import quote, unquote

ISA = "inputstream.adaptive"
HEADER_NAMES = {"user-agent": "User-Agent", "referer": "Referer", "referrer": "Referer",
                "origin": "Origin", "cookie": "Cookie"}
VLC_HEADERS = {"http-user-agent": "User-Agent", "http-referrer": "Referer",
               "http-referer": "Referer", "http-origin": "Origin"}
# KODIPROP keys this script rewrites; any other KODIPROP passes through unchanged.
REWRITTEN = {"inputstreamaddon", "inputstream", f"{ISA}.manifest_type", f"{ISA}.stream_headers",
             f"{ISA}.license_type", f"{ISA}.license_key", f"{ISA}.drm_legacy"}
HEX32 = re.compile(r"^[0-9a-fA-F]{32}$")


# ---------- headers ----------

def clean_value(name, value):
    value = value.strip().strip('"').strip("'").strip()
    if name == "User-Agent" and value.startswith("(") and value.count("(") > value.count(")"):
        value = value[1:].strip()   # "(Mozilla/5.0 (..." -> "Mozilla/5.0 (..."
    return value


def add_header(headers, name, value):
    """First value seen for a header wins (URL pipe, then stream_headers, EXTHTTP, EXTVLCOPT)."""
    name = name.strip()
    if not name:
        return
    name = HEADER_NAMES.get(name.lower(), name)
    value = clean_value(name, value)
    if value and name.lower() not in {k.lower() for k in headers}:
        headers[name] = value


def parse_header_string(text, headers):
    """'a=1&b=2' or 'a=1|b=2'; values may already be URL-encoded."""
    for part in re.split(r"[&|]", text):
        if "=" in part:
            k, v = part.split("=", 1)
            add_header(headers, unquote(k), unquote(v))


def header_string(headers):
    return "&".join(f"{k}={quote(v, safe='/:;,()')}" for k, v in headers.items())


# ---------- ClearKey ----------

def to_hex(value):
    """32-char hex, or base64/base64url of 16 bytes -> hex. None if neither."""
    value = value.strip()
    if HEX32.match(value):
        return value.lower()
    b64 = value.replace("-", "+").replace("_", "/")
    b64 += "=" * (-len(b64) % 4)
    try:
        raw = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        return None
    return raw.hex() if len(raw) == 16 else None


def clearkey_pairs(key):
    """license_key text -> [(kid_hex, key_hex), ...], or None if it is not inline keys."""
    key = key.strip()
    pairs = []
    if key.startswith("{"):
        try:
            data = json.loads(key)
        except ValueError:
            try:
                data = json.loads(key.replace("'", '"'))
            except ValueError:
                return None
        if isinstance(data, dict) and isinstance(data.get("keys"), list):
            items = [(k.get("kid", ""), k.get("k", k.get("key", "")))
                     for k in data["keys"] if isinstance(k, dict)]
        elif isinstance(data, dict):
            items = list(data.items())
        else:
            return None
    else:
        items = [p.split(":", 1) for p in key.split(",") if ":" in p]
    for kid, k in items:
        kid_hex, key_hex = to_hex(str(kid)), to_hex(str(k))
        if not kid_hex or not key_hex:
            return None
        pairs.append((kid_hex, key_hex))
    return pairs or None


# ---------- records ----------

def manifest_of(url, declared):
    declared = (declared or "").strip().lower()
    if declared in ("dash", "mpd"):
        return "mpd"
    if declared in ("hls", "ism"):
        return declared
    path = url.split("|", 1)[0].split("?", 1)[0].lower()
    if path.endswith(".mpd"):
        return "mpd"
    if path.endswith(".m3u8"):
        return "hls"
    if path.endswith((".ism", "/manifest")):
        return "ism"
    return None


def convert_record(extinf, aux, url):
    """-> (lines, stats)"""
    stats = {}
    base, _, pipe = url.partition("|")
    headers = {}
    if pipe:
        parse_header_string(pipe, headers)

    props, vlc, exthttp, kept = {}, [], [], []
    for line in aux:
        if line.startswith("#KODIPROP:") and "=" in line:
            k, v = line[len("#KODIPROP:"):].split("=", 1)
            k = k.strip()
            if k in REWRITTEN:
                props.setdefault(k, []).append(v.strip())
            else:
                kept.append(line)
        elif line.startswith("#EXTVLCOPT:"):
            vlc.append(line[len("#EXTVLCOPT:"):])
        elif line.startswith("#EXTHTTP:"):
            exthttp.append(line[len("#EXTHTTP:"):])
        else:
            kept.append(line)          # comments and anything unknown stay as they were

    for v in props.get(f"{ISA}.stream_headers", []):
        parse_header_string(v, headers)
    for v in exthttp:
        try:
            data = json.loads(v)
        except ValueError:
            continue
        if isinstance(data, dict):
            for k, val in data.items():
                add_header(headers, str(k), str(val))
    for v in vlc:
        if "=" in v:
            k, val = v.split("=", 1)
            if k.strip().lower() in VLC_HEADERS:
                add_header(headers, VLC_HEADERS[k.strip().lower()], val)

    license_type = (props.get(f"{ISA}.license_type") or [""])[-1].lower()
    license_keys = [k for k in props.get(f"{ISA}.license_key", []) if k]
    widevine = "widevine" in license_type or "playready" in license_type
    # A ClearKey license_type with no key (common on plain TS/HLS links copied from other
    # lists) is noise: it must not push the channel through InputStream Adaptive.
    has_drm = bool(license_keys) or widevine or f"{ISA}.drm_legacy" in props
    manifest = manifest_of(base, (props.get(f"{ISA}.manifest_type") or [None])[-1])
    wants_isa = has_drm or any(k in props for k in ("inputstreamaddon", "inputstream"))
    use_isa = wants_isa or manifest in ("mpd", "ism")
    if use_isa and manifest is None and has_drm:
        manifest = "mpd"

    drm = []
    if f"{ISA}.drm_legacy" in props:
        drm = [f"#KODIPROP:{ISA}.drm_legacy={props[f'{ISA}.drm_legacy'][-1]}"]
    elif widevine:
        drm = [f"#KODIPROP:{ISA}.license_type={props[f'{ISA}.license_type'][-1]}"]
        drm += [f"#KODIPROP:{ISA}.license_key={k}" for k in license_keys]
        stats["widevine"] = 1
    elif license_keys:
        key = license_keys[-1]
        pairs = clearkey_pairs(key)
        if pairs:
            drm = [f"#KODIPROP:{ISA}.drm_legacy=org.w3.clearkey|"
                   + ",".join(f"{a}:{b}" for a, b in pairs)]
            stats["clearkey"] = 1
        elif key.lower().startswith("http"):
            drm = [f"#KODIPROP:{ISA}.drm_legacy=org.w3.clearkey|{key}"]
            stats["clearkey"] = 1
        else:                                   # unreadable keys: leave the original lines
            drm = [f"#KODIPROP:{ISA}.license_type={(props.get(f'{ISA}.license_type') or ['clearkey'])[-1]}"]
            drm += [f"#KODIPROP:{ISA}.license_key={k}" for k in license_keys]
            stats["unconverted"] = 1

    lines = [extinf] + kept
    hs = header_string(headers)
    if use_isa:
        lines += [f"#KODIPROP:inputstreamaddon={ISA}", f"#KODIPROP:inputstream={ISA}"]
        if manifest:
            lines.append(f"#KODIPROP:{ISA}.manifest_type={manifest}")
        if hs:
            lines.append(f"#KODIPROP:{ISA}.stream_headers={hs}")
        lines += drm
        stats["isa"] = 1
    lines.append(f"{base}|{hs}" if hs else base)
    if hs:
        stats["headers"] = 1
    return lines, stats


def convert(text):
    """Whole playlist text -> (kodi text, totals)."""
    out, totals = [], {}
    extinf, aux = None, []
    for raw in text.lstrip("﻿").splitlines():
        line = raw.strip()
        if extinf is None:
            if line.startswith("#EXTINF"):
                extinf, aux = line, []
            else:
                out.append(raw)          # #EXTM3U header, blank lines, stray comments
            continue
        if line.startswith("#EXTINF"):   # EXTINF without a URL: keep it as found
            out += [extinf] + aux
            extinf, aux = line, []
        elif not line:
            continue
        elif line.startswith("#"):
            aux.append(line)
        else:
            lines, stats = convert_record(extinf, aux, line)
            out += lines
            totals["channels"] = totals.get("channels", 0) + 1
            for k in stats:
                totals[k] = totals.get(k, 0) + 1
            extinf, aux = None, []
    if extinf is not None:
        out += [extinf] + aux
    return "\n".join(out) + "\n", totals


def main(argv):
    if len(argv) != 3:
        print(__doc__.strip().split("Usage:")[1], file=sys.stderr)
        return 2
    with open(argv[1], encoding="utf-8") as f:
        text, totals = convert(f.read())
    if not totals.get("channels"):
        print(f"{argv[1]}: no channels found, not writing {argv[2]}", file=sys.stderr)
        return 1
    os.makedirs(os.path.dirname(argv[2]) or ".", exist_ok=True)
    tmp = argv[2] + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, argv[2])
    print(f"{argv[2]}: {totals.get('channels', 0)} channels, "
          f"{totals.get('isa', 0)} via InputStream Adaptive, "
          f"{totals.get('clearkey', 0)} ClearKey to drm_legacy, "
          f"{totals.get('widevine', 0)} Widevine, "
          f"{totals.get('headers', 0)} with headers on the URL, "
          f"{totals.get('unconverted', 0)} ClearKey left as found")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

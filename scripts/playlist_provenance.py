#!/usr/bin/env python3
"""Safe, sidecar provenance and classification helpers for arrange_library.py.

The manifest deliberately contains no playback URLs, query values, cookies, DRM
keys, authorization values, or raw option lines. It records stable fingerprints
and source lineage so the playlist output can remain backward compatible.
"""
import hashlib
import json
import re
from urllib.parse import urlsplit


VERSION = 1
SENSITIVE = re.compile(
    r"(authorization|cookie|token|key|secret|password|signature|sig|"
    r"license|drm|credential|auth|jwt|session)", re.IGNORECASE
)
FIXTURE = re.compile(r"\b(.+?)\s+(?:vs\.?|v\.?|@)\s+(.+?)\b", re.IGNORECASE)


def _digest(value):
    return hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()


def _normalise_name(value):
    return " ".join(re.findall(r"[a-z0-9]+", (value or "").lower()))


def _safe_label(value):
    """Keep readable source labels while stripping accidentally embedded URLs/secrets."""
    text = str(value or "")
    text = re.sub(r"https?://[^\s,]+", "[url-redacted]", text, flags=re.IGNORECASE)
    text = re.sub(
        r"(?i)\b(authorization|cookie|token|key|secret|password|signature|license|auth)=([^\s&;,]+)",
        r"\1=[redacted]", text)
    return text


def _endpoint_parts(url):
    raw = (url or "").split("|", 1)[0].strip()
    try:
        parsed = urlsplit(raw)
        host = (parsed.hostname or "").lower()
        port = parsed.port
        if port and not ((parsed.scheme == "http" and port == 80) or
                         (parsed.scheme == "https" and port == 443)):
            host += ":" + str(port)
        path = re.sub(r"/+$", "", parsed.path or "")
        # Query values are intentionally omitted: they commonly contain rotating
        # credentials. Query parameter names are useful diagnostics but not identity.
        query_names = sorted({part.split("=", 1)[0] for part in parsed.query.split("&")
                              if part and part.split("=", 1)[0]})
        signature = host + path
        if host == "cdnlivetv.tv":
            signature = host + path
        return host, path, query_names, signature
    except (ValueError, TypeError):
        return "", "", [], raw


def _safe_options_fingerprint(options):
    """Fingerprint option structure without persisting sensitive values."""
    safe = []
    for raw in options or []:
        line = raw.lstrip("#")
        if not line:
            continue
        directive, _, payload = line.partition(":")
        fields = []
        for part in re.split(r"[|&;]", payload):
            if not part:
                continue
            key, sep, value = part.partition("=")
            key = key.strip()
            if not key:
                continue
            if SENSITIVE.search(key):
                fields.append((key.lower(), "[redacted]"))
            else:
                # Non-secret settings may distinguish playback profiles. Never
                # store the value itself in the manifest; only its digest.
                fields.append((key.lower(), _digest(value.strip()) if sep else ""))
        safe.append((directive.lower(), sorted(fields)))
    canonical = json.dumps(safe, sort_keys=True, separators=(",", ":"))
    return _digest(canonical), bool(safe)


def classify(source, group, name, target):
    """Conservative content classification; source structure outranks names."""
    g = (group or "").strip().lower()
    n = (name or "").strip()
    if target == "=MATCH" or g.startswith("footonsat") or "live events" in g:
        return "event", "high", "explicit_event_group"
    if target and (target == "Events" or target.startswith("Events · ")):
        return "event", "high", "mapped_to_events"
    if re.search(r"\b(ppv|live event|event|fixture|match day|matchday)\b", g):
        return "event", "medium", "event_group_keyword"
    if FIXTURE.search(n):
        return "event", "medium", "fixture_name_pattern"
    channel_folders = {
        "Malaysia TV", "Indonesia TV", "Singapore & Brunei", "Thailand", "News",
        "Sports", "Movies & Series", "Entertainment", "Kids", "Anime",
        "Music & Radio", "Documentary & Science", "True Crime",
        "Religion & Lifestyle", "Chinese", "Indian", "Korean",
        "International", "Spanish-language",
    }
    if (g in {"tv", "astro audio", "audio", "music", "radio"} or
            g.startswith("pluto tv us · ") or
            (target and target.split(" · ", 1)[0] in channel_folders)):
        return "channel", "medium", "channel_group_or_folder"
    if n and not re.search(r"\b(vs\.?|@)\b", n):
        return "unknown", "low", "no_reliable_content_signal"
    return "unknown", "low", "insufficient_evidence"


def make_record(source, index, attrs, name, group, url, options, target):
    host, path, query_names, endpoint_signature = _endpoint_parts(url)
    stream_id = _digest(endpoint_signature)
    options_id, has_options = _safe_options_fingerprint(options)
    content_type, confidence, reason = classify(source, group, name, target)
    tvg_id = (attrs or {}).get("tvg-id", "").strip()
    content_key = ("id:" + tvg_id.lower()) if tvg_id else (
        "name:" + _normalise_name(name))
    if content_type == "event":
        fixture_source = group
        if " | " in fixture_source:
            fixture_source = fixture_source.split(" | ", 1)[1]
        elif " · " in fixture_source:
            fixture_source = fixture_source.split(" · ", 1)[1]
        fixture = _normalise_name(fixture_source)
        if not FIXTURE.search(fixture_source):
            fixture = _normalise_name(name)
        content_key = "event:" + fixture if fixture else "event-group:" + _normalise_name(group)
    content_id = _digest(content_type + "|" + content_key)
    row_id = _digest(source + "|" + str(index) + "|" + stream_id + "|" + content_id)
    return {
        "row_id": row_id,
        "source_file": source,
        "source_entry": index,
        "original_name": _safe_label(name),
        "original_group": _safe_label(group),
        "content_id": content_id,
        "content_type": content_type,
        "confidence": confidence,
        "classification_reason": reason,
        "stream_id": stream_id,
        "endpoint_host": host,
        "endpoint_path_signature": _digest(path),
        "query_parameter_names": query_names,
        "playback_options_fingerprint": options_id,
        "has_playback_options": has_options,
        "disposition": "pending",
    }


def write_manifest(path, records, counts=None):
    payload = {
        "schema_version": VERSION,
        "generator": "scripts/arrange_library.py",
        "classification_version": VERSION,
        "summary": counts or {},
        "records": records,
        "security": {
            "raw_urls_included": False,
            "raw_playback_options_included": False,
            "query_values_included": False,
            "credentials_and_drm_values_included": False,
        },
    }
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")

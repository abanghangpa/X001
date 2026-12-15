#!/usr/bin/env python3
"""Check which links in an M3U playlist are streaming right now.

Run it on a machine in the country the streams are meant for (a Malaysian VPS for Astro),
because many links only answer from there. Needs only Python 3.6+, nothing to install.

    python3 check_streams.py                         # X001's TV.m3u, every link
    python3 check_streams.py --group Malaysia        # only the Malaysia folder
    python3 check_streams.py --name "premier league" # only channels whose name matches
    python3 check_streams.py --playlist ip10.m3u     # a local file or another URL

For each link it uses the headers the playlist gives it (#EXTVLCOPT, #EXTHTTP,
#KODIPROP stream_headers, or "url|User-Agent=..."), then:
  HLS (.m3u8)  the playlist must load; a master playlist's first variant must load and
               list segments, and the first segment must answer.
  DASH (.mpd)  the manifest must load and be an MPD (DRM keys are not tried).
  other        the URL must answer with data.

Results:
  OK      the stream answered as above
  DEAD    the server answered with an error (403, 404, 5xx, an empty or wrong file)
  TIMEOUT no answer within --timeout seconds
  ERROR   could not connect (DNS, refused, TLS)

It writes stream_report.csv (one row per link) and prints, per channel, how many of its
links work. Channels with no working link are listed at the end.
"""

import argparse
import concurrent.futures
import csv
import json
import re
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_PLAYLIST = "https://raw.githubusercontent.com/abanghangpa/X001/main/TV.m3u"
DEFAULT_UA = ("Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36")
READ_LIMIT = 512 * 1024  # never read more than this of any manifest
SEGMENT_PROBE = 64 * 1024


# ---------------------------------------------------------------------------
# Playlist parsing
# ---------------------------------------------------------------------------

def _header_pairs(text):
    """'User-Agent=a&Referer=b' (values may be URL-encoded) -> {name: value}."""
    out = {}
    for part in text.split("&"):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        k, v = urllib.parse.unquote(k).strip(), urllib.parse.unquote(v).strip()
        if k:
            out[k] = v
    return out


def parse_playlist(text):
    """-> list of entries: {group, name, url, headers, drm}."""
    entries, cur = [], None
    for raw in text.lstrip("﻿").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#EXTINF"):
            group = re.search(r'group-title="([^"]*)"', line)
            cur = {"group": group.group(1) if group else "",
                   "name": line.rsplit(",", 1)[-1].strip(),
                   "headers": {}, "drm": False}
            continue
        if cur is None:
            continue
        low = line.lower()
        if low.startswith("#extvlcopt:"):
            opt = line.split(":", 1)[1]
            if "=" in opt:
                k, v = opt.split("=", 1)
                k = k.strip().lower()
                name = {"http-user-agent": "User-Agent", "http-referrer": "Referer",
                        "http-referer": "Referer", "http-origin": "Origin"}.get(k)
                if name:
                    cur["headers"][name] = v.strip()
        elif low.startswith("#exthttp:"):
            try:
                data = json.loads(line.split(":", 1)[1])
                if isinstance(data, dict):
                    cur["headers"].update({str(k): str(v) for k, v in data.items()})
            except ValueError:
                pass
        elif low.startswith("#kodiprop:"):
            prop = line.split(":", 1)[1]
            if "stream_headers=" in prop:
                cur["headers"].update(_header_pairs(prop.split("stream_headers=", 1)[1]))
            if "license_key=" in prop or "license_type=" in prop:
                cur["drm"] = True
        elif not line.startswith("#"):
            url, _, extra = line.partition("|")
            entry = dict(cur, url=url.strip(), headers=dict(cur["headers"]))
            if extra:
                entry["headers"].update(_header_pairs(extra))
            entries.append(entry)
            cur = None
    return entries


# ---------------------------------------------------------------------------
# Checking one link
# ---------------------------------------------------------------------------

_CTX = ssl.create_default_context()
_CTX_NOVERIFY = ssl._create_unverified_context()  # many IPTV hosts have bad certificates


class Fail(Exception):
    """status: DEAD / TIMEOUT / ERROR. gone: the failure means the stream is gone for
    everyone (removed, broken, server gone), not just blocked where this check runs."""
    def __init__(self, status, detail, gone=False):
        Exception.__init__(self, detail)
        self.status, self.detail, self.gone = status, detail, gone


# Answers that mean "gone everywhere". 401/403/451/429 and 5xx are left out on purpose:
# geo-blocks and busy servers answer that way, and the stream may work from Malaysia.
GONE_HTTP = {404, 410}
_NO_HOST = re.compile(r"name or service not known|nodename nor servname|no address associated"
                      r"|getaddrinfo failed|name does not resolve|\[errno -2\]", re.IGNORECASE)
_REFUSED = re.compile(r"connection refused|\[errno 111\]", re.IGNORECASE)


def fetch(url, headers, timeout, limit=READ_LIMIT, byte_range=None):
    """-> (final url, http status, body bytes up to limit)."""
    h = {"User-Agent": DEFAULT_UA, "Accept": "*/*"}
    h.update(headers)
    if byte_range:
        h["Range"] = "bytes=0-%d" % (byte_range - 1)
    req = urllib.request.Request(url, headers=h)
    ctx = _CTX_NOVERIFY if url.lower().startswith("https") else None
    try:
        resp = urllib.request.urlopen(req, timeout=timeout, context=ctx)
        with resp:
            return resp.geturl(), resp.getcode(), resp.read(limit)
    except urllib.error.HTTPError as e:
        raise Fail("DEAD", "HTTP %d" % e.code, gone=e.code in GONE_HTTP)
    except (socket.timeout, TimeoutError):
        raise Fail("TIMEOUT", "no answer")
    except urllib.error.URLError as e:
        reason = e.reason
        if isinstance(reason, socket.timeout) or "timed out" in str(reason):
            raise Fail("TIMEOUT", "no answer")
        text = str(reason)
        raise Fail("ERROR", text[:80], gone=bool(_NO_HOST.search(text) or _REFUSED.search(text)))
    except (ConnectionError, ssl.SSLError, OSError, ValueError) as e:
        if "timed out" in str(e):
            raise Fail("TIMEOUT", "no answer")
        text = str(e)
        raise Fail("ERROR", text[:80] or type(e).__name__,
                   gone=bool(_NO_HOST.search(text) or _REFUSED.search(text)))


def _hls_uris(text, base):
    """Lines of an HLS playlist that are URIs, made absolute."""
    return [urllib.parse.urljoin(base, l.strip()) for l in text.splitlines()
            if l.strip() and not l.startswith("#")]


def check_link(entry, timeout):
    """-> (status, detail, ms, gone); gone is True only for failures that mean the
    stream is gone everywhere (see Fail)."""
    url, headers = entry["url"], entry["headers"]
    start = time.time()
    try:
        if not re.match(r"https?://", url, re.IGNORECASE):
            raise Fail("ERROR", "not an http(s) link", gone=True)
        final, code, body = fetch(url, headers, timeout)
        text = body.decode("utf-8", "replace")
        if "#EXTM3U" in text[:2048]:                       # HLS
            if "#EXT-X-STREAM-INF" in text:                # master -> first variant
                variants = _hls_uris(text, final)
                if not variants:
                    raise Fail("DEAD", "master playlist lists no variants", gone=True)
                final, code, body = fetch(variants[0], headers, timeout)
                text = body.decode("utf-8", "replace")
                if "#EXTM3U" not in text[:2048]:
                    raise Fail("DEAD", "variant playlist did not load", gone=True)
            segments = _hls_uris(text, final)
            if not segments:
                raise Fail("DEAD", "playlist has no segments", gone=True)
            try:
                fetch(segments[-1], headers, timeout, limit=SEGMENT_PROBE, byte_range=SEGMENT_PROBE)
            except Fail as f:  # segments roll over and are often blocked separately: not "gone"
                raise Fail(f.status, "segment: " + f.detail)
            detail = "HLS"
        elif "<MPD" in text[:4096]:                        # DASH
            detail = "DASH" + (" (DRM)" if entry["drm"] or "ContentProtection" in text else "")
        elif not body:
            raise Fail("DEAD", "empty answer", gone=True)
        elif text.lstrip()[:15].lower().startswith(("<!doctype html", "<html")):
            raise Fail("DEAD", "web page, not a stream", gone=True)
        else:
            detail = "answers (%s)" % ("audio/video data" if b"\x00" in body[:512] else "unknown format")
        return "OK", detail, int((time.time() - start) * 1000), False
    except Fail as f:
        return f.status, f.detail, int((time.time() - start) * 1000), f.gone
    except Exception as e:  # never let one odd link stop the run
        return "ERROR", (type(e).__name__ + ": " + str(e))[:80], int((time.time() - start) * 1000), False


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def load_text(source, timeout):
    if re.match(r"https?://", source, re.IGNORECASE):
        _, _, body = fetch(source, {}, timeout * 3, limit=64 * 1024 * 1024)
        return body.decode("utf-8", "replace")
    with open(source, encoding="utf-8", errors="replace") as f:
        return f.read()


def main():
    ap = argparse.ArgumentParser(description="Check which links in an M3U playlist stream.")
    ap.add_argument("--playlist", default=DEFAULT_PLAYLIST,
                    help="file or URL (default: X001's TV.m3u on GitHub)")
    ap.add_argument("--group", default="", help="only folders matching this (regex, any case)")
    ap.add_argument("--name", default="", help="only channels matching this (regex, any case)")
    ap.add_argument("--workers", type=int, default=16, help="links checked at once (default 16)")
    ap.add_argument("--timeout", type=float, default=10, help="seconds per request (default 10)")
    ap.add_argument("--out", default="stream_report.csv", help="CSV report (default %(default)s)")
    a = ap.parse_args()

    try:
        entries = parse_playlist(load_text(a.playlist, a.timeout))
    except Fail as f:
        sys.exit("Could not load the playlist: %s" % f.detail)
    except OSError as e:
        sys.exit("Could not read the playlist: %s" % e)
    group_re = re.compile(a.group, re.IGNORECASE) if a.group else None
    name_re = re.compile(a.name, re.IGNORECASE) if a.name else None
    entries = [e for e in entries
               if (not group_re or group_re.search(e["group"]))
               and (not name_re or name_re.search(e["name"]))]
    if not entries:
        sys.exit("No links match.")

    print("Checking %d links with %d at a time..." % (len(entries), a.workers), flush=True)
    results = [None] * len(entries)
    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        futures = {pool.submit(check_link, e, a.timeout): i for i, e in enumerate(entries)}
        for fut in concurrent.futures.as_completed(futures):
            results[futures[fut]] = fut.result()
            done += 1
            if done % 50 == 0 or done == len(entries):
                print("  %d/%d" % (done, len(entries)), flush=True)

    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["folder", "channel", "status", "detail", "ms", "drm", "gone", "url"])
        for e, (status, detail, ms, gone) in zip(entries, results):
            w.writerow([e["group"], e["name"], status, detail, ms, "yes" if e["drm"] else "",
                        "yes" if gone else "", e["url"]])

    # per channel: folder + name, in playlist order
    channels = {}
    for e, (status, _, _, _) in zip(entries, results):
        key = (e["group"], e["name"])
        ok, total = channels.get(key, (0, 0))
        channels[key] = (ok + (status == "OK"), total + 1)

    totals = {}
    for status, _, _, _ in results:
        totals[status] = totals.get(status, 0) + 1
    width = min(45, max(len(n) for _, n in channels))
    print()
    current = None
    for (group, name), (ok, total) in channels.items():
        if group != current:
            print("\n[%s]" % (group or "no folder"))
            current = group
        mark = "OK  " if ok == total else ("PART" if ok else "DEAD")
        print("  %s %-*s %d/%d links work" % (mark, width, name[:width], ok, total))

    dead = [(g, n) for (g, n), (ok, _) in channels.items() if ok == 0]
    print("\nLinks: %d checked, %s" % (len(results), ", ".join(
        "%d %s" % (totals[s], s) for s in ("OK", "DEAD", "TIMEOUT", "ERROR") if s in totals)))
    print("Channels: %d, %d with at least one working link, %d with none"
          % (len(channels), len(channels) - len(dead), len(dead)))
    print("DRM (DASH) links were only checked as far as the manifest loading.")
    print("Full report: %s" % a.out)


if __name__ == "__main__":
    main()

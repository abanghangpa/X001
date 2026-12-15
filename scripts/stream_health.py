#!/usr/bin/env python3
"""Check every link the library is built from and keep a running record of which are down.

    stream_health.py --status scripts/stream_status.csv ip10.m3u ip11.m3u MYTV.m3u ...

Runs on GitHub's servers (outside Malaysia), so only failures that mean a stream is gone
for everyone count against a link: the server or domain is gone, the stream is not found
(404/410), or what comes back is not a stream. A 403, a timeout or a server error may be
a geo-block or a busy server and changes nothing (see check_streams.Fail).

stream_status.csv, one row per link (link as arrange_library.link_key gives it):
  fails        failures in a row that mean "gone"; a working check sets it back to 0
  last_status  OK / DEAD / TIMEOUT / ERROR from the latest check, and last_detail why
  last_checked, last_ok  times (UTC)
arrange_library.py hides a link from TV.m3u once fails reaches HIDE_AFTER (3) and shows it
again after its first working check. Links no longer in any list are dropped from the file.

If more than --max-gone of the links fail as "gone" in one run, the runner's network is
more likely at fault than the streams: the run changes nothing and says so.
"""

import argparse
import concurrent.futures
import csv
import datetime
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_streams  # noqa: E402
from arrange_library import link_key  # noqa: E402

FIELDS = ["link", "fails", "last_status", "last_detail", "last_checked", "last_ok"]


def load_status(path):
    rows = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(l for l in f if not l.startswith("#")):
                if r.get("link"):
                    r["fails"] = int(r.get("fails") or 0)
                    rows[r["link"]] = r
    return rows


def write_status(path, rows):
    d = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
        f.write("# Written by scripts/stream_health.py; see its notes. Links with fails >= 3 are\n"
                "# hidden from TV.m3u (listed in offline/offline.m3u) until they work again.\n")
        w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        for key in sorted(rows):
            w.writerow({k: rows[key].get(k, "") for k in FIELDS})
    os.replace(tmp, path)


def update(status, links, results, now):
    """Apply one run's results. links: {key: entry}; results: {key: (status, detail, ms, gone)}."""
    out = {}
    for key in links:
        row = dict(status.get(key) or {"link": key, "fails": 0, "last_ok": ""})
        st, detail, _, gone = results[key]
        row.update(last_status=st, last_detail=detail, last_checked=now)
        if st == "OK":
            row["fails"], row["last_ok"] = 0, now
        elif gone:
            row["fails"] = int(row.get("fails") or 0) + 1
        out[key] = row
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", required=True)
    ap.add_argument("--workers", type=int, default=32)
    ap.add_argument("--timeout", type=float, default=8)
    ap.add_argument("--max-gone", type=float, default=0.4,
                    help="share of links failing as gone above which the run is ignored")
    ap.add_argument("files", nargs="+")
    a = ap.parse_args()

    links = {}
    for path in a.files:
        with open(path, encoding="utf-8", errors="replace") as f:
            for e in check_streams.parse_playlist(f.read()):
                key = link_key(e["url"])
                if key and key not in links:
                    links[key] = e
    if not links:
        sys.exit("no links found")

    print("Checking %d links..." % len(links), flush=True)
    results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as pool:
        futures = {pool.submit(check_streams.check_link, e, a.timeout): k for k, e in links.items()}
        for i, fut in enumerate(concurrent.futures.as_completed(futures), 1):
            results[futures[fut]] = fut.result()
            if i % 250 == 0:
                print("  %d/%d" % (i, len(links)), flush=True)

    counts = {}
    for st, _, _, gone in results.values():
        k = st + (" (gone)" if gone else "")
        counts[k] = counts.get(k, 0) + 1
    print("Results: " + ", ".join("%s %d" % kv for kv in sorted(counts.items())))
    gone_share = sum(1 for r in results.values() if r[3]) / len(results)
    if gone_share > a.max_gone:
        print("%.0f%% of links failed as gone: probably the runner's network, not the streams. "
              "Nothing changed." % (gone_share * 100))
        return

    old = load_status(a.status)
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    new = update(old, links, results, now)
    hidden = [k for k, r in new.items() if r["fails"] >= 3]
    back = [k for k, r in new.items() if r["fails"] == 0 and (old.get(k) or {}).get("fails", 0) >= 3]
    write_status(a.status, new)
    print("Links hidden (3+ gone checks in a row): %d; back online this run: %d" % (len(hidden), len(back)))


if __name__ == "__main__":
    main()

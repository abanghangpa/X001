#!/usr/bin/env python3
"""Experimental public-page to M3U extractor; no login, DRM bypass or downloads."""
from __future__ import annotations
import argparse, csv, json, re, sys, time
from pathlib import Path
from urllib.parse import urljoin, urlparse

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

MEDIA_SUFFIXES = (".m3u8", ".mp4", ".webm")
SKIP = ("/category/", "/tag/", "/author/", "/privacy", "/terms", "/contact",
        "/about", "/dmca", "/login", "/register", "/search")
URL_KEYS = {"url", "href", "link", "permalink", "watch_url", "embed_url",
            "iframe", "video_url", "stream_url", "player_url"}
TITLE_KEYS = {"title", "name", "match", "fixture", "label", "description"}

def is_http_url(value):
    try:
        p = urlparse(value)
        return p.scheme in ("http", "https") and bool(p.netloc)
    except (TypeError, ValueError):
        return False

def is_direct_media_url(value):
    return urlparse(value).path.lower().endswith(MEDIA_SUFFIXES)

def same_allowed_domain(url, domains):
    host = (urlparse(url).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in domains)

def safe_title(value):
    return re.sub(r"\s+", " ", (value or "").replace(",", " - ")).strip()

def extract_json_links(value, base_url):
    """Return (url,title) pairs from ordinary public JSON response structures."""
    found = []
    def walk(node):
        if isinstance(node, dict):
            title = ""
            for k, v in node.items():
                if str(k).lower() in TITLE_KEYS and isinstance(v, str) and v.strip():
                    title = safe_title(v)
                    break
            for k, v in node.items():
                if str(k).lower() in URL_KEYS and isinstance(v, str) and v.strip():
                    candidate = urljoin(base_url, v.strip())
                    if is_http_url(candidate):
                        found.append((candidate, title))
                elif isinstance(v, (dict, list)):
                    walk(v)
        elif isinstance(node, list):
            for item in node:
                walk(item)
    walk(value)
    return found

def collect_source(cfg, max_pages=None):
    if sync_playwright is None:
        raise RuntimeError("Install Playwright: pip install playwright")
    domains = [d.lower() for d in cfg["allowed_domains"]]
    limit = max_pages or int(cfg.get("max_pages", 80))
    matches, seen = [], set()
    discovered_external, seen_external = [], set()
    diagnostics = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        for start in cfg["start_urls"]:
            json_pairs = []
            def on_listing_response(resp):
                try:
                    ctype = resp.headers.get("content-type", "").lower()
                    if "json" in ctype:
                        payload = resp.json()
                        json_pairs.extend(extract_json_links(payload, resp.url))
                except Exception:
                    pass
            page.on("response", on_listing_response)
            try:
                page.goto(start, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(int(cfg.get("render_wait_ms", 7000)))
                anchors = page.locator("a[href]").evaluate_all(
                    "(els) => els.map(a => ({url:a.href,title:(a.innerText||a.title||'').trim()}))")
                iframe_urls = page.locator("iframe[src]").evaluate_all(
                    "(els) => els.map(e => e.src || e.getAttribute('src'))")
                for raw, title in [(a["url"], a.get("title", "")) for a in anchors]:
                    json_pairs.append((raw, title))
                for raw in iframe_urls:
                    json_pairs.append((urljoin(start, raw), "Embedded player"))
                for url, title in json_pairs:
                    url = url.split("#")[0]
                    if not is_http_url(url):
                        continue
                    if is_direct_media_url(url):
                        if url not in seen_external:
                            seen_external.add(url)
                            discovered_external.append({"title": title or "Discovered media",
                                "source_page": start, "url": url, "kind": "direct-media"})
                    elif same_allowed_domain(url, domains):
                        path = urlparse(url).path.lower()
                        if path in ("", "/") or any(x in path for x in SKIP) or url in seen:
                            continue
                        seen.add(url)
                        matches.append({"url": url, "title": safe_title(title)})
                    elif url not in seen_external:
                        seen_external.add(url)
                        discovered_external.append({"title": safe_title(title) or "Embedded player [WEB PLAYER - experimental]",
                            "source_page": start, "url": url, "kind": "embedded-player-page"})
                    if len(matches) >= limit:
                        break
                diagnostics.append(f"{start}: {len(anchors)} anchors, {len(iframe_urls)} iframes, {len(json_pairs)} URL candidates, {len(matches)} same-site pages")
            except Exception as exc:
                diagnostics.append(f"{start}: listing error: {exc}")
                print(f"Listing warning {start}: {exc}", file=sys.stderr)
            finally:
                page.remove_listener("response", on_listing_response)
            if len(matches) >= limit:
                break

        records = list(discovered_external)
        for i, match in enumerate(matches, 1):
            media, players, response_media = set(), set(), []
            def on_response(resp):
                try:
                    ctype = resp.headers.get("content-type", "").lower()
                    if any(x in ctype for x in ("mpegurl", "x-mpegurl", "video/mp4", "video/webm")):
                        response_media.append(resp.url)
                    elif "json" in ctype:
                        for u, _ in extract_json_links(resp.json(), resp.url):
                            if is_direct_media_url(u):
                                response_media.append(u)
                            elif not same_allowed_domain(u, domains):
                                players.add(u)
                except Exception:
                    pass
            page.on("response", on_response)
            try:
                page.goto(match["url"], wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(int(cfg.get("detail_wait_ms", 3000)))
                title = safe_title(page.title()) or match["title"] or match["url"]
                candidates = page.locator("video[src], video source[src]").evaluate_all(
                    "(els) => els.map(e => e.src || e.getAttribute('src'))")
                candidates += response_media
                candidates += page.locator("a[href]").evaluate_all("(els) => els.map(a => a.href)")
                for raw in candidates:
                    url = urljoin(match["url"], raw)
                    if is_http_url(url) and is_direct_media_url(url):
                        media.add(url)
                for raw in page.locator("iframe[src]").evaluate_all(
                    "(els) => els.map(e => e.src || e.getAttribute('src'))"):
                    url = urljoin(match["url"], raw)
                    if is_http_url(url):
                        players.add(url)
                for url in sorted(media):
                    records.append({"title": title, "source_page": match["url"],
                                    "url": url, "kind": "direct-media"})
                for url in sorted(players):
                    records.append({"title": title + " [WEB PLAYER - experimental]",
                                    "source_page": match["url"], "url": url,
                                    "kind": "embedded-player-page"})
                print(f"[{i}/{len(matches)}] {title}: {len(media)} media, {len(players)} player page(s)")
            except Exception as exc:
                records.append({"title": match["title"] or match["url"],
                    "source_page": match["url"], "url": "",
                    "kind": "page-error: " + str(exc)[:180]})
                print(f"Detail warning {match['url']}: {exc}", file=sys.stderr)
            finally:
                page.remove_listener("response", on_response)
            time.sleep(float(cfg.get("delay_seconds", 1.0)))

        # Optional second-stage inspection of publicly reachable third-party player pages.
        # Only inspect explicitly allowlisted hosts; never log in or bypass access controls.
        if cfg.get("inspect_external_players", False):
            external_domains = [d.lower() for d in cfg.get("external_player_domains", [])]
            external_pages = [r for r in discovered_external
                              if r.get("kind") == "embedded-player-page"
                              and same_allowed_domain(r["url"], external_domains)]
            external_limit = int(cfg.get("max_external_players", 40))
            for i, item in enumerate(external_pages[:external_limit], 1):
                media, response_media = set(), []
                def on_player_response(resp):
                    try:
                        ctype = resp.headers.get("content-type", "").lower()
                        if any(x in ctype for x in ("mpegurl", "x-mpegurl", "video/mp4", "video/webm")):
                            response_media.append(resp.url)
                        elif is_direct_media_url(resp.url):
                            response_media.append(resp.url)
                    except Exception:
                        pass
                page.on("response", on_player_response)
                try:
                    page.goto(item["url"], wait_until="domcontentloaded", timeout=30000)
                    page.wait_for_timeout(int(cfg.get("external_player_wait_ms", 5000)))
                    title = safe_title(page.title()) or item["title"] or item["url"]
                    candidates = response_media
                    candidates += page.locator("video[src], video source[src]").evaluate_all(
                        "(els) => els.map(e => e.src || e.getAttribute('src'))")
                    for raw in candidates:
                        url = urljoin(item["url"], raw)
                        if not is_http_url(url) or not is_direct_media_url(url):
                            continue
                        # Do not persist URLs carrying common authentication/signature parameters.
                        query_keys = {k.lower() for k in re.findall(r"[?&]([^=&#]+)=", url)}
                        if query_keys.intersection({"token", "auth", "authorization", "signature",
                                                    "sig", "key", "hdnea", "expires", "policy"}):
                            continue
                        media.add(url)
                    for url in sorted(media):
                        records.append({"title": title, "source_page": item["url"],
                                        "url": url, "kind": "direct-media"})
                    print(f"[player {i}/{min(len(external_pages), external_limit)}] "
                          f"{title}: {len(media)} public media URL(s)")
                except Exception as exc:
                    print(f"Player inspection warning {item['url']}: {exc}", file=sys.stderr)
                finally:
                    page.remove_listener("response", on_player_response)
                time.sleep(float(cfg.get("delay_seconds", 1.0)))
        browser.close()
    for line in diagnostics:
        print("DISCOVERY: " + line)
    print(f"DISCOVERY TOTAL: {len(matches)} same-site pages; {len(records)} candidate playback URLs")
    return matches, records

def write_outputs(records, playlist_path, report_path, source_name):
    playlist_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#EXTM3U"]
    for row in records:
        if not row["url"]:
            continue
        group = "FOOTBALL REPLAYS" if row["kind"] == "direct-media" else "PLAYER PAGES (EXPERIMENTAL)"
        lines.extend([f'#EXTINF:-1 group-title="{group}",{safe_title(row["title"])}', row["url"]])
    playlist_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with report_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["title", "kind", "url", "source_page"])
        writer.writeheader()
        writer.writerows(records)
    direct = sum(r["kind"] == "direct-media" for r in records)
    players = sum(r["kind"] == "embedded-player-page" for r in records)
    print(f"{source_name}: wrote {direct} direct-media and {players} experimental player-page entries")
    print(f"Playlist: {playlist_path}; report: {report_path}")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--max-pages", type=int)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    _, records = collect_source(config, args.max_pages)
    write_outputs(records, args.out, args.report, config.get("name", "website"))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

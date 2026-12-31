#!/usr/bin/env python3
"""Inspect one public Rubyvod player page for openly exposed media URLs.

No login, CAPTCHA/paywall bypass, DRM handling, token extraction, or downloading.
Only ordinary browser-visible media URLs without authentication/signature query
parameters are eligible for the generated M3U.
"""
import csv, json, re, sys, time
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

TARGET = "https://rubyvod.com/5jig9ywh7t0o.html"
OUT = Path("rubyvod-5jig9ywh7t0o.m3u")
REPORT = Path("reports/rubyvod-5jig9ywh7t0o.csv")
SENSITIVE_KEYS = {"token", "auth", "authorization", "signature", "sig", "key",
                  "hdnea", "expires", "policy", "jwt", "session", "sess"}
MEDIA_EXTS = (".m3u8", ".mp4", ".webm", ".mpd", ".m4v", ".ts")

def safe_media_url(url):
    try:
        p = urlparse(url)
        if p.scheme not in ("http", "https") or not p.netloc:
            return False
        # Reject all query strings and fragments: CDN signatures often use opaque parameter names.
        # Only query-free URLs are suitable candidates for a reusable playlist.
        if p.query or p.fragment:
            return False
        return p.path.lower().endswith(MEDIA_EXTS)
    except Exception:
        return False

def main():
    found = {}
    observations = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"
        )
        page = context.new_page()

        def on_response(response):
            try:
                url = response.url
                ctype = response.headers.get("content-type", "").lower()
                if safe_media_url(url):
                    found[url] = {"url": url, "content_type": ctype,
                                  "status": response.status, "discovery": "network"}
                elif any(t in ctype for t in ("mpegurl", "dash+xml", "video/mp4", "video/webm")):
                    observations.append({"type": "media-response", "content_type": ctype,
                                         "status": response.status,
                                         "url_host_path": urlparse(url).netloc + urlparse(url).path})
            except Exception:
                pass

        page.on("response", on_response)
        try:
            response = page.goto(TARGET, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(18000)
            page_title = page.title()
            observations.append({"type": "page", "status": response.status if response else None,
                                 "title": page_title, "final_url": page.url})

            # Inspect only browser-rendered video/source/iframe elements in the page and frames.
            for frame in page.frames:
                try:
                    items = frame.evaluate("""() => ({
                      videos: [...document.querySelectorAll('video')].map(v => ({
                        src: v.currentSrc || v.src || '',
                        sources: [...v.querySelectorAll('source')].map(s => s.src || s.getAttribute('src') || '')
                      })),
                      iframes: [...document.querySelectorAll('iframe')].map(f => f.src || ''),
                      title: document.title
                    })""")
                    for video in items.get("videos", []):
                        for url in [video.get("src", ""), *video.get("sources", [])]:
                            if safe_media_url(url):
                                found[url] = {"url": url, "content_type": "",
                                              "status": "", "discovery": "video-element"}
                    observations.append({"type": "frame", "title": items.get("title", ""),
                                         "video_elements": len(items.get("videos", [])),
                                         "iframe_count": len(items.get("iframes", []))})
                except Exception:
                    continue
        except Exception as exc:
            observations.append({"type": "navigation-error", "error": str(exc)[:300]})
        finally:
            browser.close()

    OUT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as f:
        f.write("#EXTM3U\n")
        for n, item in enumerate(found.values(), 1):
            f.write(f'#EXTINF:-1 group-title="RUBYVOD REPLAY",Rubyvod replay {n}\n{item["url"]}\n')
    with REPORT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["url", "content_type", "status", "discovery"])
        w.writeheader()
        w.writerows(found.values())
    Path("reports/rubyvod-5jig9ywh7t0o-diagnostics.json").write_text(
        json.dumps({"target": TARGET, "direct_media_count": len(found),
                    "observations": observations}, indent=2), encoding="utf-8")
    print(f"TARGET: {TARGET}")
    print(f"PUBLIC DIRECT MEDIA URLS: {len(found)}")
    for item in found.values():
        print(f'MEDIA: {item["discovery"]} status={item["status"]} type={item["content_type"]} host_path={urlparse(item["url"]).netloc}{urlparse(item["url"]).path}')
    print("M3U generated with direct media entries only; no player-page fallback is labelled playable.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

# Workflow trigger refresh: focused inspection remains limited to the specified public page.

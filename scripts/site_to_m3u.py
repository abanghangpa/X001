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
MEDIA_SUFFIXES=(".m3u8",".mp4",".webm")
SKIP=("/category/","/tag/","/author/","/privacy","/terms","/contact","/about","/dmca","/login","/register","/search")
def is_http_url(v):
    try:
        p=urlparse(v); return p.scheme in ("http","https") and bool(p.netloc)
    except (TypeError,ValueError): return False
def is_direct_media_url(v): return urlparse(v).path.lower().endswith(MEDIA_SUFFIXES)
def same_allowed_domain(url,domains):
    host=(urlparse(url).hostname or "").lower()
    return any(host==d or host.endswith("."+d) for d in domains)
def safe_title(v): return re.sub(r"\s+"," ",(v or "").replace(","," - ")).strip()
def collect_source(cfg,max_pages=None):
    if sync_playwright is None: raise RuntimeError("Install Playwright: pip install playwright")
    domains=[d.lower() for d in cfg["allowed_domains"]]; limit=max_pages or int(cfg.get("max_pages",80))
    matches=[]; seen=set()
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True); page=browser.new_page()
        for start in cfg["start_urls"]:
            try:
                page.goto(start,wait_until="domcontentloaded",timeout=45000); page.wait_for_timeout(int(cfg.get("render_wait_ms",5000)))
                anchors=page.locator("a[href]").evaluate_all("(els)=>els.map(a=>({url:a.href,title:(a.innerText||a.title||'').trim()}))")
                for a in anchors:
                    url=a["url"].split("#")[0]; path=urlparse(url).path.lower()
                    if not is_http_url(url) or not same_allowed_domain(url,domains) or url in seen or path in ("","/") or any(x in path for x in SKIP): continue
                    seen.add(url); matches.append({"url":url,"title":safe_title(a.get("title",""))})
                    if len(matches)>=limit: break
            except Exception as e: print(f"Listing warning {start}: {e}",file=sys.stderr)
            if len(matches)>=limit: break
        records=[]
        for i,m in enumerate(matches,1):
            media=set(); players=set(); response_media=[]
            def on_response(resp):
                try:
                    ct=resp.headers.get("content-type","").lower()
                    if any(x in ct for x in ("mpegurl","x-mpegurl","video/mp4","video/webm")): response_media.append(resp.url)
                except Exception: pass
            page.on("response",on_response)
            try:
                page.goto(m["url"],wait_until="domcontentloaded",timeout=45000); page.wait_for_timeout(int(cfg.get("detail_wait_ms",2500)))
                title=safe_title(page.title()) or m["title"] or m["url"]
                candidates=page.locator("video[src], video source[src]").evaluate_all("(els)=>els.map(e=>e.src||e.getAttribute('src'))")
                candidates+=response_media
                candidates+=page.locator("a[href]").evaluate_all("(els)=>els.map(a=>a.href)")
                for raw in candidates:
                    u=urljoin(m["url"],raw)
                    if is_http_url(u) and is_direct_media_url(u): media.add(u)
                for raw in page.locator("iframe[src]").evaluate_all("(els)=>els.map(e=>e.src||e.getAttribute('src'))"):
                    u=urljoin(m["url"],raw)
                    if is_http_url(u): players.add(u)
                for u in sorted(media): records.append({"title":title,"source_page":m["url"],"url":u,"kind":"direct-media"})
                for u in sorted(players): records.append({"title":title+" [WEB PLAYER - experimental]","source_page":m["url"],"url":u,"kind":"embedded-player-page"})
                print(f"[{i}/{len(matches)}] {title}: {len(media)} media, {len(players)} player page(s)")
            except Exception as e:
                records.append({"title":m["title"] or m["url"],"source_page":m["url"],"url":"","kind":"page-error: "+str(e)[:180]})
            finally: page.remove_listener("response",on_response)
            time.sleep(float(cfg.get("delay_seconds",1.0)))
        browser.close()
    return matches,records
def write_outputs(records,playlist_path,report_path,source_name):
    playlist_path.parent.mkdir(parents=True,exist_ok=True); report_path.parent.mkdir(parents=True,exist_ok=True)
    lines=["#EXTM3U"]
    for r in records:
        if not r["url"]: continue
        group="FOOTBALL REPLAYS" if r["kind"]=="direct-media" else "PLAYER PAGES (EXPERIMENTAL)"
        lines.extend([f'#EXTINF:-1 group-title="{group}",{safe_title(r["title"])}',r["url"]])
    playlist_path.write_text("\n".join(lines)+"\n",encoding="utf-8")
    with report_path.open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=["title","kind","url","source_page"]); w.writeheader(); w.writerows(records)
    print(f"{source_name}: {sum(r['kind']=='direct-media' for r in records)} direct-media; {sum(r['kind']=='embedded-player-page' for r in records)} experimental player-page entries")
def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument("--config",required=True,type=Path); ap.add_argument("--out",required=True,type=Path); ap.add_argument("--report",required=True,type=Path); ap.add_argument("--max-pages",type=int)
    a=ap.parse_args(); cfg=json.loads(a.config.read_text(encoding="utf-8")); _,records=collect_source(cfg,a.max_pages); write_outputs(records,a.out,a.report,cfg.get("name","website")); return 0
if __name__=="__main__": raise SystemExit(main())

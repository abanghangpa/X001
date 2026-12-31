# Website-to-M3U experiment

This experiment starts with FullMatchReplays and supports additional websites
through JSON source configurations under sources/.

## Run locally

    python -m pip install playwright
    python -m playwright install chromium
    python scripts/site_to_m3u.py --config sources/fullmatchreplays.json --out fullmatchreplays.m3u --report reports/fullmatchreplays.csv

Or use Actions -> Build replay playlist -> Run workflow. The workflow commits
the generated playlist and extraction report to main.

## What it collects

- Public match-page links discovered from the configured listing page.
- Direct HLS (.m3u8), MP4 and WebM URLs visible in markup or normal browser
  network responses.
- Embedded iframe URLs, placed in a separate PLAYER PAGES (EXPERIMENTAL) group.

Iframe entries are webpage/player URLs, not guaranteed media streams. IPTV apps
often cannot play these. The CSV report records the source page, detected URL
and type so the result can be evaluated.

## Add another website

Create another JSON file in sources/ with name, start_urls, allowed_domains,
max_pages, render_wait_ms, detail_wait_ms and delay_seconds, then run the script
with that configuration.

## Boundaries

This is a compatibility experiment. It does not sign in, bypass CAPTCHAs,
defeat paywalls or access controls, extract private session tokens, decrypt DRM,
or download video. It records URLs exposed through ordinary public page rendering.
Respect each website's terms and the rights attached to its material.

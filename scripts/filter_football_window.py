#!/usr/bin/env python3
"""Conservatively hide out-of-window Events · Football streams using external fixtures.

Provider order: no-key feeds (ESPN, OpenLigaDB), then API-Football, then
football-data.org. A fixture is filtered only when both teams and its date
match confidently. Unmatched rows are deliberately retained.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from difflib import SequenceMatcher
import unicodedata

PLAYLIST = sys.argv[1] if len(sys.argv) > 1 else "TV.m3u"
NOW = datetime.now(timezone.utc)
FROM = (NOW - timedelta(days=1)).date()
TO = (NOW + timedelta(days=10)).date()
UA = "X001-Fixture-Window/1.0"
# A match is listed from 1 hour before kickoff until 1 hour after a normal finish.
SHOW_BEFORE = timedelta(hours=1)
SHOW_AFTER = timedelta(hours=3)
FOOTBALL_GROUP = 'group-title="Events · Football'   # the folder and its competition folders
# FootOnSat (ip7) labels give the kickoff as "(13/12 18:30)" in Vietnam time.
FOOTONSAT_TZ = timezone(timedelta(hours=7))
CACHE_DIR = os.environ.get("FIXTURE_CACHE", "")
APIFOOTBALL_TTL = 2 * 3600   # free plan: 100 requests a day, and this runs every few minutes

def get_json(url, headers=None, timeout=18):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8", "replace"))

def norm(s):
    s = unicodedata.normalize("NFKD", (s or "").lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.replace("&", " and ")
    s = re.sub(r"women's|womens'", " women ", s)
    # Preserve gender identity so a women's side cannot match the men's team.
    s = re.sub(r"\b(women|woman|womens|femenina|femenino|femenil|femeni|feminin|feminine|femminile|femminili|femmes|ladies|wfc)\b", " w ", s)
    s = re.sub(r"\b(fc|cf|sc|afc|ud)\b", " ", s)
    value = re.sub(r"[^a-z0-9]+", "", s)
    # Common feed-language and abbreviation variants; keep meaningful words
    # such as City and United intact.
    aliases = {
        "hamburgo": "hamburg",
        "koln": "koln", "colonia": "koln",
        "mgladbach": "borussiamonchengladbach",
        "parisstgermain": "parissaintgermain",
        "psg": "parissaintgermain",
        "brightonha": "brightonandhovealbion",
        "brightonhovealbion": "brightonandhovealbion",
        # Official feeds use shorter or regional names for the same clubs.
        "agfaarhus": "aarhus",
        "sportingbraga": "braga",
        "sinttruiden": "sinttruidense",
        "boracbanjaluka": "borac",
        "dinamozagreb": "gnkdinamo",
        "gnkdinamozagreb": "gnkdinamo",
        "spartaprague": "spartapraha",
        "jagielloniabialystok": "jagiellonia",
        "ajauxerre": "auxerre",
        "hamburgersv": "hamburg",
        "vfbstuttgart": "stuttgart",
        "paderborn07": "paderborn",
        "svelversberg": "elversberg",
        "1unionberlin": "unionberlin",
        # Short, Spanish and full forms used by the lists vs the fixture feeds
        "intermilan": "internazionale", "interdemilan": "internazionale",
        "inter": "internazionale", "intermilano": "internazionale",
        "asroma": "roma", "sslazio": "lazio",
        "wolfsburgo": "wolfsburg", "vflwolfsburg": "wolfsburg",
        "olympiquemarsella": "marseille", "marsella": "marseille",
        "olympiquedemarseille": "marseille", "olympiquemarseille": "marseille",
        "olympiquelyon": "lyon", "olympiquelyonnais": "lyon",
        "athleticbilbao": "athleticclub",
        "deportivolacoruna": "deportivo", "deportivoacoruna": "deportivo",
        "bayernmunchen": "bayernmunich", "fcbayernmunchen": "bayernmunich",
        "tsghoffenheim": "hoffenheim", "1899hoffenheim": "hoffenheim",
        "staderennais": "rennes", "asmonaco": "monaco",
        "como1907": "como", "lehavreac": "lehavre",
        "mainz05": "mainz", "1fsvmainz05": "mainz", "fsvmainz05": "mainz",
        "borussiamgladbach": "borussiamonchengladbach",
        "brighton": "brightonandhovealbion",
    }
    return aliases.get(value, value)

def dt(value):
    if not value:
        return None
    try:
        v = str(value).replace("Z", "+00:00")
        out = datetime.fromisoformat(v)
        if out.tzinfo is None:
            out = out.replace(tzinfo=timezone.utc)
        return out.astimezone(timezone.utc)
    except (ValueError, TypeError):
        return None

def fixture(home, away, kickoff, provider, state=None):
    when = dt(kickoff)
    a, b = norm(home), norm(away)
    if not a or not b or not when:
        return None
    return {"home": a, "away": b, "kickoff": when, "provider": provider,
            "state": state}

def espn_fixtures(date_hints=None):
    leagues = [
        "eng.1", "eng.2", "esp.1", "ita.1", "ger.1", "fra.1", "ned.1",
        "por.1", "sco.1", "tur.1", "usa.1", "mex.1", "bra.1", "arg.1",
        "uefa.champions", "uefa.europa", "uefa.europa.conf",
        "eng.w.1", "usa.nwsl", "uefa.w.champions"
    ]
    # ESPN's scoreboard defaults to the current day. Query the actual event
    # dates from the playlist as well; event labels may use UTC+7 calendar dates
    # while ESPN stores kickoffs in UTC (often the previous date).
    dates = set()
    for hint in (date_hints or []):
        dates.add(hint)
        dates.add(hint - timedelta(days=1))
    if not dates:
        dates.add(NOW.date())

    found = []
    for league in leagues:
        for day in sorted(dates):
            url = ("https://site.api.espn.com/apis/site/v2/sports/soccer/"
                   + league + "/scoreboard?dates=" + day.strftime("%Y%m%d"))
            try:
                data = get_json(url)
                for event in data.get("events", []):
                    comps = event.get("competitions") or []
                    if not comps:
                        continue
                    competitors = comps[0].get("competitors") or []
                    home = next((x.get("team", {}).get("displayName") for x in competitors
                                 if x.get("homeAway") == "home"), None)
                    away = next((x.get("team", {}).get("displayName") for x in competitors
                                 if x.get("homeAway") == "away"), None)
                    status = (event.get("status") or {}).get("type") or {}
                    f = fixture(home, away, event.get("date"), "ESPN",
                                (status.get("state") or "").lower() or None)
                    if f:
                        found.append(f)
            except Exception as exc:
                print("source ESPN/" + league + "/" + day.isoformat()
                      + " unavailable: " + str(exc)[:180], file=sys.stderr)
    return found

def openligadb_fixtures():
    found = []
    # Public no-key endpoints. League shortcuts are best-effort; missing leagues are skipped.
    for league in ("bl1", "bl2", "bl3", "dfb", "pl", "la1", "it1", "fl1", "ded", "cl"):
        try:
            data = get_json("https://api.openligadb.de/getmatchdata/" +
                            league + "/" + str(NOW.year))
            for item in data if isinstance(data, list) else []:
                home = (item.get("team1") or {}).get("teamName")
                away = (item.get("team2") or {}).get("teamName")
                f = fixture(home, away, item.get("matchDateTimeUTC"), "OpenLigaDB")
                if f:
                    found.append(f)
        except Exception as exc:
            print("source OpenLigaDB/" + league + " unavailable: " + str(exc)[:180], file=sys.stderr)
    return found

def openfootball_fixtures():
    # OpenFootball publishes public-domain fixtures daily. Times are local to
    # each competition; convert them using the league's IANA timezone.
    leagues = {
        "en.1": "Europe/London", "en.2": "Europe/London",
        "en.3": "Europe/London", "en.4": "Europe/London",
        "de.1": "Europe/Berlin", "de.2": "Europe/Berlin", "de.3": "Europe/Berlin",
        "es.1": "Europe/Madrid", "es.2": "Europe/Madrid",
        "it.1": "Europe/Rome", "it.2": "Europe/Rome",
        "fr.1": "Europe/Paris", "fr.2": "Europe/Paris",
        "nl.1": "Europe/Amsterdam", "pt.1": "Europe/Lisbon",
    }
    found = []
    season_start = NOW.year if NOW.month >= 7 else NOW.year - 1
    season = f"{season_start}-{str(season_start + 1)[-2:]}"
    for league, zone in leagues.items():
        try:
            data = get_json("https://raw.githubusercontent.com/openfootball/football.json/master/"
                            + season + "/" + league + ".json")
            for item in data.get("matches", []):
                date_text, time_text = item.get("date"), item.get("time")
                if not date_text or not time_text:
                    continue
                try:
                    local = datetime.fromisoformat(date_text + "T" + time_text).replace(
                        tzinfo=ZoneInfo(zone))
                except (ValueError, KeyError):
                    continue
                f = fixture(item.get("team1"), item.get("team2"), local.isoformat(), "OpenFootball")
                if f:
                    found.append(f)
        except Exception as exc:
            print("source OpenFootball/" + league + " unavailable: " + str(exc)[:180], file=sys.stderr)
    return found

def _cached(name, ttl, fetch):
    """fetch() at most once per ttl seconds; the workflow keeps CACHE_DIR between runs."""
    path = os.path.join(CACHE_DIR, name) if CACHE_DIR else ""
    if path and os.path.exists(path) and time.time() - os.path.getmtime(path) < ttl:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    data = fetch()
    if path:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
    return data


def apifootball_fixtures():
    key = os.environ.get("APIFOOTBALL_KEY", "").strip()
    if not key:
        return []
    items = []
    # One day per request: a from/to range needs a league and season. Yesterday to
    # tomorrow (UTC) covers every match that can be inside the window now.
    for day in (NOW.date() - timedelta(days=1), NOW.date(), NOW.date() + timedelta(days=1)):
        url = "https://v3.football.api-sports.io/fixtures?" + urllib.parse.urlencode(
            {"date": day.isoformat(), "timezone": "UTC"})
        data = _cached(f"apifootball-{day.isoformat()}.json", APIFOOTBALL_TTL,
                       lambda: get_json(url, {"x-apisports-key": key}))
        if data.get("errors"):
            print(f"API-Football {day}: {data['errors']}", file=sys.stderr)
        items.extend(data.get("response", []))
    found = []
    for item in items:
        teams = item.get("teams") or {}
        fx = item.get("fixture") or {}
        f = fixture((teams.get("home") or {}).get("name"),
                    (teams.get("away") or {}).get("name"), fx.get("date"), "API-Football")
        if f:
            found.append(f)
    return found

def football_data_fixtures():
    key = os.environ.get("FOOTBALLDATA_KEY", "").strip()
    if not key:
        return []
    # The API takes at most 10 days, and dateTo is exclusive.
    url = "https://api.football-data.org/v4/matches?" + urllib.parse.urlencode({
        "dateFrom": (NOW.date() - timedelta(days=1)).isoformat(),
        "dateTo": (NOW.date() + timedelta(days=3)).isoformat(),
    })
    try:
        data = get_json(url, {"X-Auth-Token": key})
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"HTTP {exc.code}: {detail}") from None
    found = []
    for item in data.get("matches", []):
        f = fixture((item.get("homeTeam") or {}).get("name"),
                    (item.get("awayTeam") or {}).get("name"),
                    item.get("utcDate"), "football-data.org")
        if f:
            found.append(f)
    return found

def event_date(name):
    # Dates in feeds appear as DD/MM, "Dec 12", or "December 12".
    # This is only a date hint; external kickoff timestamps remain authoritative.
    patterns = [
        r"\((\d{1,2})/(\d{1,2})\s+\d{1,2}:\d{2}\)",
        # a whole month name only: "Augsburg 1" is a team, not August 1
        r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\b\.?\s+(\d{1,2})\b",
    ]
    day = month = None
    m = re.search(patterns[0], name, re.I)
    if m:
        day, month = map(int, m.groups())
    else:
        m = re.search(patterns[1], name, re.I)
        if m:
            months = {v.lower(): i for i, v in enumerate(
                ("Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"), 1)}
            month = months[m.group(1)[:3].lower()]
            day = int(m.group(2))
    if not day or not month:
        return None
    candidates = []
    for year in (NOW.year - 1, NOW.year, NOW.year + 1):
        try:
            candidates.append(datetime(year, month, day, tzinfo=timezone.utc).date())
        except ValueError:
            pass
    return min(candidates, key=lambda d: abs((d - NOW.date()).days)) if candidates else None

def event_time_hint(name):
    # IPTV labels commonly use [7:30 AM ET], [7:30 AM EST], or [19:30 UTC]; ip4 writes
    # "Dec 13 (6:30 AM EST)", and FootOnSat (ip7) "(13/12 18:30)" in Vietnam time.
    f = re.search(r"\((\d{1,2})/(\d{1,2})\s+(\d{1,2}):(\d{2})\)", name)
    if f and int(f.group(3)) < 24 and int(f.group(4)) < 60:
        return (int(f.group(3)), int(f.group(4)), FOOTONSAT_TZ)
    m = re.search(r"[\[(]\s*(\d{1,2}):(\d{2})\s*(AM|PM)?\s*(ET|EST|EDT|UTC|GMT)\s*[\])]", name, re.I)
    if not m:
        return None
    hour, minute = int(m.group(1)), int(m.group(2))
    meridiem, zone = (m.group(3) or "").upper(), m.group(4).upper()
    if meridiem:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if meridiem == "PM" else 0)
    elif hour > 23:
        return None
    if minute > 59:
        return None
    tz = {
        "ET": ZoneInfo("America/New_York"),
        "EST": timezone(timedelta(hours=-5)),
        "EDT": timezone(timedelta(hours=-4)),
        "UTC": timezone.utc, "GMT": timezone.utc,
    }[zone]
    return (hour, minute, tz)

def label_kickoff(date_hint, time_hint):
    """The kickoff the label itself gives (UTC), or None if it gives no date and time."""
    if not date_hint or not time_hint:
        return None
    hour, minute, tz = time_hint
    return datetime(date_hint.year, date_hint.month, date_hint.day, hour, minute,
                    tzinfo=tz).astimezone(timezone.utc)


def event_teams(name):
    # Remove source/channel labels, competition prefixes and common feed time suffixes.
    head = name.split("|", 1)[0].strip()
    head = re.sub(r"^\[[^]]+\]\s*", "", head)
    head = re.sub(r"\s*\[[0-9]{1,2}:[0-9]{2}\s*(?:AM|PM)?\s*(?:ET|EST|EDT|UTC|GMT)\]\s*$", "", head, flags=re.I)
    head = re.sub(r"\s*[-–—]\s*(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\b\.?\s+\d{1,2}.*$", "", head, flags=re.I)
    head = re.sub(r"\s*\([^)]*\)\s*(?:E[SD]?T)?\s*$", "", head).strip()
    head = re.sub(r"\s+\d+\s*$", "", head).strip()
    m = re.split(r"\s+(?:vs?\.?|v)\s+", head, maxsplit=1, flags=re.I)
    if len(m) != 2:
        return None
    a, b = norm(m[0]), norm(m[1])
    return (a, b) if a and b else None

def extinf_name(line):
    return line.split(",", 1)[1].strip() if "," in line else ""

def similarity(a, b):
    if a == b:
        return 1.0
    # The short form of the same club: the other name adds only a short prefix or
    # suffix ("as"+"roma", "lehavre"+"ac", "tsg"+"hoffenheim", "mainz"+"05", "como"+"1907"),
    # not a different word ("roma" vs "romaniau21"). Both teams and the date still count.
    short, long_ = sorted((a, b), key=len)
    if len(short) >= 4 and len(long_) - len(short) <= 4 and (
            long_.startswith(short) or long_.endswith(short)):
        return 0.95
    return SequenceMatcher(None, a, b).ratio()

def match_fixture(teams, candidates, date_hint=None, time_hint=None):
    if not teams:
        return None
    a, b = teams
    ranked = []
    for f in candidates:
        # Same orientation, or swapped orientation; avoid fuzzy cross-team matches.
        direct = min(similarity(a, f["home"]), similarity(b, f["away"]))
        reverse = min(similarity(a, f["away"]), similarity(b, f["home"]))
        score = max(direct, reverse)
        if score < 0.91:
            continue
        if date_hint and abs((f["kickoff"].date() - date_hint).days) > 1:
            continue
        if not date_hint and abs((f["kickoff"].date() - NOW.date()).days) > 2:
            continue
        if time_hint:
            hour, minute, tz = time_hint
            # If the title has no date, use the candidate fixture's local calendar
            # date to interpret its clock label. External kickoff remains authoritative.
            local_day = date_hint or f["kickoff"].astimezone(tz).date()
            expected = datetime(local_day.year, local_day.month, local_day.day,
                                hour, minute, tzinfo=tz).astimezone(timezone.utc)
            if abs((f["kickoff"] - expected).total_seconds()) > 3 * 3600:
                continue
        ranked.append((score, f))
    ranked.sort(key=lambda x: x[0], reverse=True)
    if not ranked:
        return None
    if len(ranked) > 1 and ranked[0][0] - ranked[1][0] < 0.025:
        # Multiple plausible matches: do not filter.
        return None
    return ranked[0][1]

def sort_football_entries(lines, fixture_map):
    """Sort only Events · Football entries: live, upcoming, recently started/finished, unknown."""
    chunks, prefix, current = [], [], []
    for line in lines:
        if line.startswith("#EXTINF:"):
            if current:
                chunks.append(current)
            current = [line]
        elif current:
            current.append(line)
        else:
            prefix.append(line)
    if current:
        chunks.append(current)

    football_positions = []
    football_chunks = []
    for index, chunk in enumerate(chunks):
        extinf = chunk[0]
        if 'group-title="Events · Football"' in extinf:
            football_positions.append(index)
            football_chunks.append(chunk)

    def sort_key(chunk):
        name = extinf_name(chunk[0])
        teams = event_teams(name)
        key = (teams, event_date(name), event_time_hint(name))
        hit = fixture_map.get(key) if teams else None
        if not hit:
            return (3, datetime.max.replace(tzinfo=timezone.utc), "", "")
        kickoff = hit["kickoff"]
        state = (hit.get("state") or "").lower()
        if state in {"in", "live"}:
            bucket = 0
            time_key = kickoff
        elif kickoff > NOW and state not in {"post", "finished"}:
            bucket = 1
            time_key = kickoff
        else:
            bucket = 2
            # Most recently started/finished first, after live and upcoming.
            time_key = -kickoff.timestamp()
        return (bucket, time_key, hit["home"], hit["away"])

    football_chunks.sort(key=sort_key)
    for position, chunk in zip(football_positions, football_chunks):
        chunks[position] = chunk
    return prefix + [line for chunk in chunks for line in chunk]


def main():
    with open(PLAYLIST, encoding="utf-8", errors="replace") as fh:
        lines = fh.readlines()

    # Build unique matchup list first; one fixture match controls every stream variant.
    rows, keys = [], set()
    for i, line in enumerate(lines):
        if not line.startswith("#EXTINF:") or FOOTBALL_GROUP not in line:
            continue
        teams = event_teams(extinf_name(line))
        if teams:
            hint = event_date(extinf_name(line))
            clock = event_time_hint(extinf_name(line))
            rows.append((i, teams, hint, clock))
            keys.add((teams, hint, clock))

    providers = [
        ("ESPN", lambda: espn_fixtures({hint for _, _, hint, _ in rows if hint})),
        ("OpenLigaDB", openligadb_fixtures),
        ("OpenFootball", openfootball_fixtures),
    ]
    fixture_map = {}
    all_fixtures = []
    for label, fetch in providers:
        try:
            fixtures = fetch()
            all_fixtures.extend(fixtures)
            for teams, hint, clock in keys:
                if (teams, hint, clock) not in fixture_map:
                    hit = match_fixture(teams, fixtures, hint, clock)
                    if hit:
                        fixture_map[(teams, hint, clock)] = hit
            print(f"{label}: {len(fixtures)} fixtures; {len(fixture_map)} playlist matchups verified")

        except Exception as exc:
            print(f"{label} provider error: {exc}", file=sys.stderr)

    # Paid-key services are used only for still-unmatched matchups.
    if len(fixture_map) < len(keys) and os.environ.get("APIFOOTBALL_KEY"):
        try:
            fixtures = apifootball_fixtures()
            all_fixtures.extend(fixtures)
            for teams, hint, clock in keys:
                if (teams, hint, clock) not in fixture_map:
                    hit = match_fixture(teams, fixtures, hint, clock)
                    if hit:
                        fixture_map[(teams, hint, clock)] = hit
            print(f"API-Football fallback: {len(fixtures)} fixtures; {len(fixture_map)} verified")
        except Exception as exc:
            print(f"API-Football unavailable: {exc}", file=sys.stderr)

    if len(fixture_map) < len(keys) and os.environ.get("FOOTBALLDATA_KEY"):
        try:
            fixtures = football_data_fixtures()
            all_fixtures.extend(fixtures)
            for teams, hint, clock in keys:
                if (teams, hint, clock) not in fixture_map:
                    hit = match_fixture(teams, fixtures, hint, clock)
                    if hit:
                        fixture_map[(teams, hint, clock)] = hit
            print(f"football-data.org fallback: {len(fixtures)} fixtures; {len(fixture_map)} verified")
        except Exception as exc:
            print(f"football-data.org unavailable: {exc}", file=sys.stderr)

    # Keep a row while now is inside [kickoff - 1h, kickoff + 3h). The kickoff comes from
    # the external fixture when one matches, otherwise from the label's own date and time.
    remove_lines, matched, by_label, retained_unknown = set(), 0, 0, 0
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("#EXTINF:") and FOOTBALL_GROUP in line:
            name = extinf_name(line)
            teams = event_teams(name)
            hint = event_date(name)
            clock = event_time_hint(name)
            hit = fixture_map.get((teams, hint, clock)) if teams else None
            kickoff = hit["kickoff"] if hit else label_kickoff(hint, clock)
            if kickoff:
                if hit:
                    matched += 1
                else:
                    by_label += 1
                if not (kickoff - SHOW_BEFORE <= NOW < kickoff + SHOW_AFTER):
                    # Remove EXTINF, VLC options and stream URL as one playlist entry.
                    remove_lines.add(i)
                    j = i + 1
                    while j < len(lines) and not lines[j].startswith("#EXTINF:"):
                        if lines[j].strip() and not lines[j].startswith("#EXTVLCOPT:"):
                            remove_lines.add(j)
                            break
                        remove_lines.add(j)
                        j += 1
            else:
                retained_unknown += 1
        i += 1

    # Avoid corrupting M3U structure; keep all non-football categories untouched.
    filtered = [line for idx, line in enumerate(lines) if idx not in remove_lines]
    # Sort verified football events live-first. ESPN supplies an explicit live state;
    # kickoff timestamps order upcoming fixtures. Unmatched rows remain at the bottom.
    filtered = sort_football_entries(filtered, fixture_map)
    removed_entries = sum(1 for idx in remove_lines if lines[idx].startswith("#EXTINF:"))
    if removed_entries or filtered != lines:
        with open(PLAYLIST, "w", encoding="utf-8", newline="") as fh:
            fh.writelines(filtered)
    print(f"Football window: {NOW.isoformat()} | verified stream rows: {matched} | "
          f"timed by their label: {by_label} | removed rows: {removed_entries} | "
          f"no fixture or time, retained: {retained_unknown}")
    # Report unmatched football rows and distinct fixture groups by source.
    # This is diagnostics-only: it does not alter playlist filtering or retention.
    unmatched_by_source = {}
    for line in lines:
        if not line.startswith("#EXTINF:") or FOOTBALL_GROUP not in line:
            continue
        name = extinf_name(line)
        key = (event_teams(name), event_date(name), event_time_hint(name))
        if key in fixture_map:
            continue
        source_match = re.search(r'\bx-src="([^"]+)"', line)
        source = source_match.group(1) if source_match else "(no x-src)"
        bucket = unmatched_by_source.setdefault(source, {})
        group = bucket.setdefault(key, {"rows": 0, "titles": []})
        group["rows"] += 1
        if name not in group["titles"]:
            group["titles"].append(name)

    print("Unmatched football by source (stream rows / distinct matchup groups):")
    for source in sorted(unmatched_by_source):
        groups = unmatched_by_source[source]
        row_count = sum(item["rows"] for item in groups.values())
        print(f"  SOURCE {source}: {row_count} rows / {len(groups)} matchup groups")

    # ip7 has the largest number of broadcaster variants; emit every distinct
    # unmatched matchup there, with row and title-variant counts for diagnosis.
    ip7 = unmatched_by_source.get("ip7.m3u", {})
    print(f"ip7 unmatched matchup detail ({len(ip7)} groups):")
    # Explain why candidates failed without changing the conservative match decision.
    # Rank by team-name similarity first, then show date/time context for manual review.
    for key, item in sorted(ip7.items(), key=lambda pair: (pair[0][1] or datetime.max.date(), pair[1]["titles"][0].lower())):
        teams, hint, clock = key
        if not teams:
            continue
        a, b = teams
        ranked = []
        for candidate in all_fixtures:
            direct = min(similarity(a, candidate["home"]), similarity(b, candidate["away"]))
            reverse = min(similarity(a, candidate["away"]), similarity(b, candidate["home"]))
            score = max(direct, reverse)
            if score >= 0.45:
                day_gap = abs((candidate["kickoff"].date() - hint).days) if hint else None
                ranked.append((score, day_gap, candidate))
        ranked.sort(key=lambda row: (row[0], -(row[1] if row[1] is not None else 0)), reverse=True)
        best = ranked[:3]
        if best:
            for score, day_gap, candidate in best:
                print("  IP7_CANDIDATE | " + item["titles"][0][:100]
                      + f" | score={score:.3f} | date_gap_days={day_gap}"
                      + f" | {candidate['home']} vs {candidate['away']}"
                      + f" | kickoff={candidate['kickoff'].isoformat()}"
                      + f" | provider={candidate['provider']}")
        else:
            print("  IP7_CANDIDATE | " + item["titles"][0][:100]
                  + " | no candidate with team similarity >= 0.45")
    for key, item in sorted(ip7.items(), key=lambda pair: (pair[0][1] or datetime.max.date(), pair[1]["titles"][0].lower())):
        title = item["titles"][0]
        print(f"  UNMATCHED_SOURCE ip7.m3u | rows={item['rows']} | title_variants={len(item['titles'])} | {title[:220]}")

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Arranges every playlist in this repo into one curated library, TV.m3u.

The lists are loaded into abah2jer as a single playlist, so everything shares one
sidebar. This script gives every channel one home:

  * one folder grammar everywhere: "Top" or "Top · Sub" (the app's Library.SEP),
    tops in a fixed order (TOP_ORDER): countries first, then one folder per genre
    (News, Sports, Events, Movies & Series … Spanish-language) shared by every list,
    then language folders (Chinese, Indian, Korean) and International. Pluto TV US's
    categories join the genre folders; a channel in a country/language folder whose
    name plainly names a genre ("Fox Sports 1", "Cinemax", "News24") moves to it
  * one name grammar: tidy spaces/pipes, quality suffixes kept for the app's badges,
    watermark rows ("Brought to you by …") dropped
  * Events land in Events · Football / Basketball / Hockey / Fighting / College
    Sport / Motorsport / Other, from the sport words in the group or the name
  * exact repeats go: the same link under the same name is listed once (the copy
    with the most metadata — tvg-id, logo, quality — wins). The same link under
    other names stays: the app folds those copies into one row itself, and keeps
    favourites made under either name
  * the FootOnSat match guide (target "=MATCH") goes to Events · Football, one row per
    channel per match, named like the other match rows: "A vs B | CHANNEL (10/12 22:30)"
  * a group no rule matches is placed by keywords (GUESS_GROUP: its own label, then
    GUESS_NAME: the channel's name; "A vs B" names go to Events), and only if none
    fits, under "Other · <file>" (e.g. Other · ip9). So a new list is arranged from its
    first sync; a rule in arrange_map.csv overrides the guess
  * rows sorted A–Z inside each folder (stable muscle memory)
  * every row says which list it came from (x-src="ip2.m3u8"): the Worker hands that
    on to the app, which folds one link found in two lists into one row

Safety: nothing is written unless the result looks sane (enough channels, not a
sudden drop vs the previous TV.m3u). On failure it exits with an error and the
existing TV.m3u is left untouched.

Usage:
  arrange_library.py --map scripts/arrange_map.csv --out TV.m3u FILE [FILE ...]
Python 3 standard library only (reuses the playlist helpers from the other scripts).
"""
import argparse
import csv
import importlib.util
import os
import re
import sys
import tempfile
from collections import Counter


def _load(name):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_pluto = _load("normalise_pluto")
_foot = _load("normalise_footonsat")

parse_m3u = _pluto.parse_m3u
split_extinf = _pluto.split_extinf
build_extinf = _pluto.build_extinf
name_key = _pluto.name_key
count_channels = _pluto.count_channels
fail = _pluto.fail
clean_name = _foot.clean_name

KEEP = "=KEEP"
MATCH = "=MATCH"  # a match guide: "<Folder> · <when> | <match>" groups, channels as names
DROP = "-"
MIN_KEEP_RATIO = 0.5
MIN_CHANNELS = 20

# sidebar order: the folders people open most come first
TOP_ORDER = ["Malaysia TV", "Indonesia TV", "Singapore & Brunei", "Thailand",
             "News", "Sports", "Events", "Movies & Series", "Entertainment", "Kids", "Anime",
             "Music & Radio", "Documentary & Science", "True Crime", "Religion & Lifestyle",
             "Chinese", "Indian", "Korean", "International", "Spanish-language",
             "Other"]

# Country and language folders hold a place's general channels. A channel whose name says
# plainly what it is ("… News", "… Sports", Cinemax, Cartoon Network, "… Music") goes to that
# genre folder instead, so each genre is in one place whichever list it came from. Words that
# also fit general channels (drama, filem, hijrah) don't move anything. First hit wins.
PLACE_TOPS = {"Malaysia TV", "Indonesia TV", "Singapore & Brunei", "Thailand",
              "Chinese", "Indian", "Korean", "International"}
GENRE_PULL = [
    ("News", ["news", "bloomberg", "france 24", "nhk world", "cnbc", "cnn", "al jazeera", "euronews",
              "dw", "sky news"]),
    ("Movies & Series", ["movie", "movies", "cinema", "cinemax"]),
    ("Kids", ["cartoon network", "pbs kids", "nickelodeon", "nick jr", "disney junior", "kids"]),
    ("Music & Radio", ["music", "mtv"]),
]

# Events-only classification. Match the source's event/competition metadata first,
# then the event title. Do not classify from broadcaster names (ESPN, Sky, DAZN, etc.).
# More specific sports precede football because some competitions use generic words
# such as "league", "championship" or "world cup".
EVENT_KEYWORDS = [
    ("Fighting", (
        "ufc", "mma", "boxing", "boxeo", "wwe", "aew", "wrestling", "pfl",
        "bkfc", "glory collision", "kickboxing", "fight night", "bare knuckle", "fighting rs",
        "one championship", "one friday fights",
    )),
    ("Ice Hockey", (
        "ice hockey", "nhl", "shl", "khl", "liiga", "hockey", "hockeyallsvenskan",
        "stanley cup", "nhl rs",
    )),
    ("Field Hockey", ("fih", "field hockey", "fih pro league")),
    ("Basketball", (
        "basketball", "nba", "nba cup", "nbl", "wnba", "euroleague", "fiba",
        "ncaa men", "ncaa women", "college basketball", "nba rs",
    )),
    ("American Football", (
        "american football", "nfl", "cfb", "ncaa football", "college football",
        "super bowl", "monday night football", "sunday night football",
        "thursday night football", "nfl rs",
    )),
    ("Cricket", ("cricket", "icc", "ashes", "t20", "odi", "test match", "bbl", "ipl")),
    ("Tennis", ("tennis", "atp", "wta", "grand slam", "next gen atp", "davis cup", "billie jean king cup")),
    ("Golf", ("golf", "pga", "lpga", "dp world tour", "ryder cup", "mauritius open")),
    ("Rugby", ("rugby", "six nations", "super rugby", "rugby league", "rugby union")),
    ("Motorsport", (
        "motorsport", "formula", "f1", "f2", "f3", "nascar", "motogp", "indycar",
        "rally", "grand prix", "wrc",
    )),
    ("Darts", ("darts", "pdc")),
    ("Skiing", ("skiing", "alpine skiing", "ski cross", "ski world cup")),
    # These are distinct event types but share the app's broad Other Sports folder.
    ("Other Sports", ("padel", "premier padel", "handball", "ehf", "snooker")),
    ("Football", (
        "soccer", "football", "futbol", "fútbol", "uefa", "champions league",
        "europa league", "conference league", "a league", "efbet league",
        "eng 2", "eng 3", "eng 4", "eng w 1", "eng w fa", "ita 2", "esp 2",
        "esp w 1", "fra 2", "ger 2", "tur 1", "ned w knvb cup", "knvb cup",
        "czech chance liga", "club friendly", "india isl league",
        "spanish segunda liga", "german 3 liga", "cyprus league",
        "hungary nb 1 liga", "poland ekstraklasa", "scottish premiership",
        "sco 1", "bel 1", "gre 1", "saudi pro league", "spanish liga f women",
        "bundesliga", "2 bundesliga", "laliga", "la liga", "ligue 1", "ligue 2",
        "serie a", "serie b", "premier league", "english championship",
        "league one", "league two", "eredivisie", "super lig", "superliga",
        "super league", "pro league", "liga pro", "primeira liga", "liga portugal", "liga 2", "lig 1", "uae league", "liga argentina",
        # Current live-event feeds use a mix of full competition names and short labels.
        "caf confederation cup", "ned 1", "sco 2", "fra w 1", "aut 1", "por 1",
        "liga nacional", "france premiere ligue women", "premiere ligue",
        "fifa intercontinental cup", "slovakia nike liga", "nike liga",
        "israel ligat ha al", "switzerland challenge league", "challenge league",
        "denmark cup", "primera división",
        "liga mx", "liga profesional", "liga ecuador", "liga saudita",
        "saudi premier league", "malaysia super league", "thai league",
        "v league", "1 hnl", "copa", "betplay", "primera division",
        "division profesional", "apertura", "clausura", "mls",
        "australia a league", "english women super league", "soccer rs", "championship", "mundial femenino", "liga arabia saudita",
    )),
]
EVENT_SUB_ORDER = [
    s for s, *_ in EVENT_KEYWORDS
]
# Keep the general football event folder immediately before its first competition folder.
EVENT_SUB_ORDER += ["Football - English Championship", "Unclassified"]

# Groups no rule in arrange_map.csv covers (a new list, or a new group in one) are placed by
# these words, matched as whole words: first the group's own words (its label is the best hint),
# then the channel's name. Checked top to bottom; first hit wins. Nothing matches: Other · <file>.
GUESS_GROUP = [
    ("Events", ["live events", "events", "event", "ppv", "matches", "fixtures", "match day", "matchday",
                # a group named after a sport or league lists its matches
                "soccer", "football", "futbol", "nba", "nfl", "nhl", "mlb", "ncaa", "ufc", "aew", "wwe",
                "wrestling", "fighting", "boxing", "mma", "f1", "motogp", "nascar", "cricket", "rugby"]),
    ("Music & Radio", ["radio", "audio", "music", "fm", "music videos"]),
    ("Anime", ["anime", "animax", "aniplus", "crunchyroll", "hidive"]),
    ("Kids", ["kids", "kid", "children", "cartoons", "cartoon", "animation", "family"]),
    ("News", ["news", "berita", "weather", "business"]),
    ("Sports", ["sports", "sport", "sukan", "olahraga"]),
    ("Religion & Lifestyle", ["religion", "religious", "religi", "islam", "islamic", "agama", "quran",
                              "christian", "gospel", "lifestyle", "travel", "food", "cooking", "home"]),
    ("Documentary & Science", ["documentary", "documentaries", "science", "dokumentari", "nature"]),
    ("True Crime", ["true crime", "crime"]),
    ("Spanish-language", ["en español", "español", "espanol", "spanish", "latino", "latin"]),
    ("Movies & Series", ["movies", "movie", "films", "film", "cinema", "series", "drama", "dramas",
                         "filem"]),
    ("Entertainment", ["entertainment", "hiburan", "variety", "reality", "comedy"]),
    ("Malaysia TV", ["malaysia", "my", "astro", "rtm", "unifi", "sooka"]),
    ("Indonesia TV", ["indonesia", "id", "indo"]),
    ("Singapore & Brunei", ["singapore", "singapura", "sg", "brunei", "bn", "mediacorp"]),
    ("Thailand", ["thailand", "thai", "th"]),
    ("Chinese", ["chinese", "china", "cina", "mandarin", "cantonese", "hk", "hong kong", "taiwan"]),
    ("Indian", ["indian", "india", "tamil", "hindi", "telugu", "malayalam", "bollywood"]),
    ("Korean", ["korean", "korea", "kdrama", "k drama"]),
    ("International", ["international", "world", "usa", "us", "uk", "english", "global", "arabic",
                       "philippines", "vietnam"]),
]
GUESS_NAME = [
    ("Music & Radio", ["radio", "fm", "mtv", "music", "hits", "karaoke", "concert"]),
    ("Anime", ["anime", "animax", "aniplus", "crunchyroll", "hidive"]),
    ("Kids", ["kids", "cartoon", "cartoonito", "nick", "nickelodeon", "nick jr", "disney junior",
              "disney channel", "cbeebies", "boomerang", "baby tv", "babytv", "cocomelon", "duck tv",
              "da vinci", "junior"]),
    ("News", ["news", "berita", "awani", "bernama", "cnn", "cnbc", "bbc world", "al jazeera",
              "bloomberg", "reuters", "france 24", "dw", "sky news", "cna", "euronews", "kompas tv",
              "metro tv", "tvone", "tv one", "inews", "weather", "abc news", "nbc news", "cbs news"]),
    ("Sports", ["sport", "sports", "sukan", "espn", "bein", "eurosport", "dazn", "arena sport",
                "supersport", "tnt sports", "sky sports", "fox sports", "golf", "tennis", "cricket",
                "nba tv", "nfl network", "wwe", "ufc", "motorsport", "racing"]),
    ("Religion & Lifestyle", ["hijrah", "quran", "islam", "islamic", "makkah", "madinah", "god tv",
                              "gospel", "food network", "cooking", "travel", "hgtv", "tlc", "lifestyle"]),
    ("Documentary & Science", ["documentary", "discovery", "nat geo", "national geographic",
                               "history", "animal planet", "bbc earth", "science", "smithsonian"]),
    ("True Crime", ["crime", "true crime", "investigation", "forensic"]),
    ("Movies & Series", ["movie", "movies", "cinema", "cinemax", "hbo", "film", "filem", "series",
                         "drama", "novela", "sitcom", "axn", "warner"]),
]
_VS = re.compile(r"\s(?:vs\.?|v\.?|x|@)\s", re.IGNORECASE)


def _words(text):
    """'MALAYSIA🇲🇾 | Sukan' -> ' malaysia sukan ' (letters and digits, single spaces, padded)."""
    return " " + " ".join(re.findall(r"[^\W_]+", text.lower())) + " "


def _hit(words, keys):
    return any(" " + k + " " in words for k in keys)


# words that mean the genre even when joined to another (News24, Newsmax, INEWS, SportsNet)
GENRE_PULL_INSIDE = [("Sports", ["sportsnet", "sports"]), ("News", ["news"])]


def genre_pull(name):
    """The genre folder a channel's name plainly names, or None."""
    n = _words(name)
    for folder, keys in GENRE_PULL:
        if _hit(n, keys):
            return folder
    for folder, parts in GENRE_PULL_INSIDE:
        if any(part in n for part in parts):
            return folder
    return None


def guess_folder(group, name):
    """Where a row with no rule belongs, from its group's words, then its name; None: no idea."""
    g = _words(group)
    for folder, keys in GUESS_GROUP:
        if _hit(g, keys):
            return folder
    if _VS.search(" " + name + " "):
        return "Events"  # "Team A vs Team B": a match listing
    n = _words(name)
    for folder, keys in GUESS_NAME:
        if _hit(n, keys):
            return folder
    return None


WATERMARK = re.compile(r"^\s*brought to you by", re.IGNORECASE)


def load_rules(path):
    """arrange_map.csv -> (source, group regex, target, optional channel-name regex)."""
    rules = []
    with open(path, encoding="utf-8", newline="") as f:
        rows = [l for l in f if l.strip() and not l.lstrip().startswith("#")]
    for n, row in enumerate(csv.DictReader(rows), 1):
        src = (row.get("source") or "*").strip()
        pat = (row.get("group_pattern") or "").strip()
        tgt = (row.get("target") or "").strip()
        name_pat = (row.get("name_pattern") or "").strip()
        if not pat or not tgt:
            continue
        if tgt not in (KEEP, DROP, MATCH) and tgt not in TOP_ORDER and tgt.split(" · ")[0] not in TOP_ORDER:
            fail(f"map line {n}: unknown target '{tgt}'")
        try:
            group_re = re.compile(pat, re.IGNORECASE)
            name_re = re.compile(name_pat, re.IGNORECASE) if name_pat else None
            rules.append((src, group_re, tgt, name_re))
        except re.error as e:
            fail(f"map line {n}: bad pattern: {e}")
    return rules


def map_group(rules, source, group, name=""):
    """-> target folder, KEEP, or DROP; optional name regex disambiguates mixed groups."""
    for src, group_re, tgt, name_re in rules:
        if src != "*" and src != source:
            continue
        if not group_re.search(group):
            continue
        if name_re is not None and not name_re.search(name):
            continue
        return tgt
    return None


def event_sub(group, name):
    """Classify an Events row from source group/competition metadata, then event title."""
    # FootOnSat is a football fixture feed; its group is stronger evidence than
    # the broadcaster label in the row name.
    if group.casefold().startswith("footonsat · "):
        return "Events · Football"

    # Source group names often identify the sport more reliably than team names.
    # Use whole-word/phrase matching to avoid accidental hits (e.g. "f1" in a word).
    words = _words(group + " " + name)
    for sub, keys in EVENT_KEYWORDS:
        if _hit(words, keys):
            return "Events · " + sub
    return "Events · Unclassified"


def match_row_name(group, channel):
    """'FootOnSat · 10/12 22:30 | A vs B' + 'NL | HBO 1' -> 'A vs B | NL | HBO 1 (10/12 22:30)'."""
    rest = group.split(" · ", 1)[1] if " · " in group else group
    when, sep, match = rest.partition(" | ")
    if not sep:
        return f"{rest} | {channel}" if rest else channel
    return f"{match.strip()} | {channel} ({when.strip()})"


def metadata_score(name, attrs):
    """Rows with an id, a logo and a quality tag describe a channel best."""
    s = 0
    if attrs.get("tvg-id"):
        s += 2
    if attrs.get("tvg-logo"):
        s += 2
    if re.search(r"\((\d{3,4}p|HD|SD|4K|8K)\)", name, re.IGNORECASE):
        s += 1
    return s


def link_key(url):
    """'http://H:80/a.m3u8|User-Agent=…' -> 'h/a.m3u8' (the same stream, its headers aside)."""
    u = url.split("|", 1)[0].strip()
    m = re.match(r"^(https?)://([^/]+)(/.*)$", u)
    if not m:
        return u
    scheme, host, rest = m.groups()
    host = host.lower()
    if (scheme == "http" and host.endswith(":80")) or (scheme == "https" and host.endswith(":443")):
        host = host.rsplit(":", 1)[0]
    # Some providers rotate authentication tokens in the query string on every sync.
    # Keep those streams' hand-arrangement keys stable across token refreshes.
    if host == "cdnlivetv.tv":
        rest = rest.split("?", 1)[0]
    return host + rest.rstrip("/")


# Canonical Malaysia names for the 17 Astro services that have alternate upstreams.
# Source-specific feed/backup labels are folded into one channel identity; URLs and
# per-stream playback options remain separate so the app can expose them as alternatives.
ASTRO_ALTERNATE_NAMES = {
    "astro arena": "Astro Arena",
    "astro ceria": "Astro Ceria",
    "astro arena bola": "Astro Arena Bola",
    "astro arena bola 2": "Astro Arena Bola 2",
    "astro aura": "Astro Aura",
    "astro awani": "Astro Awani",
    "astro citra": "Astro Citra",
    "astro football": "Astro Football",
    "astro premier league": "Astro Premier League",
    "astro premier league 2": "Astro Premier League 2",
    "astro prima": "Astro Prima",
    "astro rania": "Astro Rania",
    "astro ria": "Astro Ria",
    "astro showcase": "Astro Showcase",
    "astro sports plus": "Astro Sports Plus",
    "astro stadium": "Astro Stadium",
    "stadium astro": "Astro Stadium",
    "astro tutor tv": "Astro Tutor TV",
}
ASTRO_ALTERNATE_ORDER = [
    "Astro Arena", "Astro Ceria", "Astro Arena Bola", "Astro Arena Bola 2",
    "Astro Aura", "Astro Awani", "Astro Citra", "Astro Football",
    "Astro Premier League", "Astro Premier League 2", "Astro Prima",
    "Astro Rania", "Astro Ria", "Astro Showcase", "Astro Sports Plus",
    "Astro Stadium", "Astro Tutor TV",
]
# Canonical stream identity for the 17 Malaysia Astro channels. Use the
# corresponding ip10 Astro service metadata for every upstream, including MYTV/ip9.
ASTRO_CHANNEL_METADATA = {
    "Astro Arena": ("astro235", "http://linear-poster.astro.com.my/prod/logo/AstroArena_2024.png"),
    "Astro Ceria": ("astro386", "http://linear-poster.astro.com.my/prod/logo/AstroCeria_2024.png"),
    "Astro Arena Bola": ("astro486", "http://linear-poster.astro.com.my/prod/logo/AstroArenaBola_2024.png"),
    "Astro Arena Bola 2": ("astro487", "https://linear-poster.astro.com.my/prod/logo/AstroArenaBola2_2024.png"),
    "Astro Aura": ("astro400", "http://linear-poster.astro.com.my/prod/logo/AstroAura_2024.png"),
    "Astro Awani": ("astro436", "http://linear-poster.astro.com.my/prod/logo/AstroAwani_2025.png"),
    "Astro Badminton 2": ("astro541", "https://linear-poster.astro.com.my/prod/logo/AstroBadminton2_2024.png"),
    "Astro Citra": ("astro301", "http://linear-poster.astro.com.my/prod/logo/AstroCitra_2024.png"),
    "Astro Football": ("astro539", "http://linear-poster.astro.com.my/prod/logo/AstroFootball_2024.png"),
    "Astro Premier League": ("astro536", "http://linear-poster.astro.com.my/prod/logo/AstroPremierLeague_2024.png"),
    "Astro Premier League 2": ("astro537", "http://linear-poster.astro.com.my/prod/logo/AstroPremierLeague2_2024.png"),
    "Astro Prima": ("astro316", "http://linear-poster.astro.com.my/prod/logo/AstroPrima_2024.png"),
    "Astro Rania": ("astro401", "http://linear-poster.astro.com.my/prod/logo/AstroRania_2024.png"),
    "Astro Ria": ("astro193", "https://raw.githubusercontent.com/PuteraPerlis74/MALAYSIA-LOGO-NEW/refs/heads/main/Astro%20Ria.png"),
    "Astro Showcase": ("astro454", "http://linear-poster.astro.com.my/prod/logo/AstroShowcase_2024.png"),
    "Astro Sports Plus": ("astro542", "http://linear-poster.astro.com.my/prod/logo/AstroSportsPlus_2024.png"),
    "Astro Stadium": ("astro457", "https://linear-poster.astro.com.my/prod/logo/AstroStadium.png"),
    "Astro Tutor TV": ("astro411", "http://linear-poster.astro.com.my/prod/logo/AstroTutorTV_2024.png"),
}
# One canonical identity for the two existing 8TV upstreams (MYTV and ip9).
# Keep both stream URLs; the library app combines them as alternatives.
EIGHT_TV_METADATA = ("108.Unifi", "https://raw.githubusercontent.com/PuteraPerlis74/MALAYSIA-LOGO-NEW/refs/heads/main/8TV.png")
MALAYSIA_GUIDE_NUMBERS = {
    "Astro30": 100, "TV1": 101, "TV2": 102, "TV3": 103, "Astro Ria": 104,
    "Astro Prima": 105, "Astro Oasis": 106, "Astro Citra": 108,
    "Astro Rania": 112, "Astro Aura": 113, "AL HIJRAH": 114,
    "TV Sarawak": 122, "TV OKEY": 146, "8TV": 148, "TV9": 149,
    "Astro Showcase": 413, "Astro Showtime": 411, "Astro FAM Time": 412,
    "Astro Boo": 404, "HITS MOVIES HD": 401, "Astro Awani": 501,
    "BERNAMA": 502, "BERITA RTM": 505, "Astro Tutor TV": 603,
    "Astro Ceria": 611, "Astro Arena": 801, "Astro Stadium": 802,
    "Astro Arena Bola": 803, "Astro Arena Bola 2": 804,
    "Astro Premier League": 811, "Astro Premier League 2": 812,
    "Astro Football": 814, "Astro Sports Plus": 817,
    "Astro Badminton": 815, "Astro Badminton 2": 816, "Astro Golf": 831,
    "Astro Grandstand": 810, "Astro Sports UHD": 805,
    "ASTRO PREMIER LEAGUE 3": 813, "ASTRO PREMIER LEAGUE 4": 814,
}

# ip9's "Malaysian Satellite Channels" uses the original Astro channel number
# as its tvg-id (for example 106.Astro), while its display labels are abbreviated.
# Reverse only unambiguous numbers from the original Malaysia channel guide.
_astro_number_names = {}
_astro_ambiguous_numbers = set()
for _astro_name, _astro_number in MALAYSIA_GUIDE_NUMBERS.items():
    if _astro_number in _astro_number_names and _astro_number_names[_astro_number] != _astro_name:
        _astro_ambiguous_numbers.add(_astro_number)
    else:
        _astro_number_names[_astro_number] = _astro_name
ASTRO_GUIDE_NUMBER_NAMES = {
    number: name for number, name in _astro_number_names.items()
    if number not in _astro_ambiguous_numbers
}
# Align these additional services with the canonical ip10 metadata.
ASTRO_CHANNEL_METADATA.update({
    "Astro Oasis": ("astro315", "http://linear-poster.astro.com.my/prod/logo/AstroOasis_2024.png"),
    "Astro Boo": ("astro251", "http://linear-poster.astro.com.my/prod/logo/AstroBoo_2024.png"),
})

MALAYSIA_CHANNEL_ALIASES = {
    # Public / terrestrial channels
    "101 tv1 hd": "TV1",
    "tv1 (astro)": "TV1",
    "tv1 (malaysia) (1080p)": "TV1",
    "tv1 (rtmklik)": "TV1",
    "tv1 hd": "TV1",
    "102 tv2 a": "TV2",
    "102 tv2 b": "TV2",
    "tv2 (astro)": "TV2",
    "tv2 (malaysia) (1080p)": "TV2",
    "tv2 (rtmklik)": "TV2",
    "tv2 hd": "TV2",
    "103 tv3 sd": "TV3",
    "114 tv alhijrah": "TV AlHijrah",
    "al hijrah": "TV AlHijrah",
    "tv alhijrah (ah+)": "TV AlHijrah",
    "122 tvs sarawak": "TVS",
    "tv sarawak": "TVS",
    "tv sarawak (tvs)": "TVS",
    "tv sarawak+ (tvs+)": "TVS+",
    "146 okey hd": "TV OKEY",
    "tv okey": "TV OKEY",
    "okey (1080p)": "TV OKEY",
    "tv okey (rtmklik)": "TV OKEY",
    "147 didik tv": "Didik TV",
    "didiktv kpm": "Didik TV",
    "148 8tv sd": "8TV",
    "149 tv9": "TV9",
    "501 astro awani": "Astro Awani",
    "astro awani hd": "Astro Awani",
    "603 tutor tv smk": "Astro Tutor TV",
    "astro oasis hd": "Astro Oasis",
    "106 astro oasis": "Astro Oasis",
    "113 tv6": "TV6",
    # Astro sports and entertainment variants
    "astro grandstand (a)": "Astro Grandstand",
    "astro grandstand (c)": "Astro Grandstand",
    "astro badminton 2 (l/e)": "Astro Badminton 2",
    "astro golf (main)": "Astro Golf",
    "astro golf+": "Astro Golf+",
    "astro golf plus": "Astro Golf+",
    "astro sports plus 2": "Astro Sports Plus 2",
    "astro sports plus/tennis 2 (l/e) (a)": "Astro Tennis 2",
    "astro sports plus/tennis 2 (l/e) (b)": "Astro Tennis 2",
    "astro premier league": "Astro Premier League",
    "astro premier league 1": "Astro Premier League",
    "astro premier league 2": "Astro Premier League 2",
    "astro premier league 3": "Astro Premier League 3",
    "astro premier league 4": "Astro Premier League 4",
    "astro 30": "Astro 30",
    "astro 30 feed 2": "Astro 30",
    "bein sports": "beIN SPORTS 1",
    "bein sports 1 (malaysia feed 1)": "beIN SPORTS 1",
    "bein sports 1 (malaysia feed 3)": "beIN SPORTS 1",
    "bein sports 2": "beIN SPORTS 2",
    "bein sports 2 (malaysia feed 1)": "beIN SPORTS 2",
    "bein sports 2 (malaysia feed 3)": "beIN SPORTS 2",
    "bein sports 4 (malaysia feed) (l/e)": "beIN SPORTS 4",
    "bein sports 5 (malaysia feed) (l/e)": "beIN SPORTS 5",
    "berita rtm/rtm world (astro)": "Berita RTM",
    "astro arena bola": "Astro Arena Bola",
    "astro arena bola 1": "Astro Arena Bola",
    "astro arena bola 2": "Astro Arena Bola 2",
    "astro arena bola 3 (l/e)": "Astro Arena Bola 3",
    "astro arena bola 4 (l/e)": "Astro Arena Bola 4",
    "astro golf": "Astro Golf",
    "astro golf+ (l/e)": "Astro Golf+",
    "astro badminton": "Astro Badminton",
    "astro fam time": "Astro Fam Time",
    "astro showtime": "Astro Showtime",
    "astro sports uhd": "Astro Sports UHD",
    "berita rtm": "Berita RTM",
    "berita rtm/rtm world (rtmklik)": "Berita RTM",
    "rtm world": "Berita RTM",
    # Other confirmed label variants
    "bernama": "Bernama TV",
    "filem mantap": "Filem Mantap",
    "lawak sentral": "Lawak Sentral",
    "oh my ceria": "Oh My Ceria!",
    "oh my ceria!": "Oh My Ceria!",
    "unifi sports": "Unifi Sports",
}

# MYTV's "RTM SPECIAL" group uses bare names (APETITO, FITRAH, ...) for the RTM
# streams other lists call "RTM Fitrah" and so on. Too generic to fold globally,
# so they are only renamed inside that group.
MYTV_RTM_SPECIAL_NAMES = {
    "apetito": "RTM Apetito",
    "aura": "RTM Aura",
    "fitrah": "RTM Fitrah",
    "jr.": "RTM Junior",
    "lead": "RTM Lead",
    "roll": "RTM Roll",
    "snap": "RTM Snap",
}

# ip11 numbers its Astro lineup and mostly leaves "Astro" out of the label
# ("801 Arena HD", "104 Ria HD (Not 24H)"). Key: the label without number,
# "HD" or "(Not 24H)".
IP11_LINEUP_NAMES = {
    "anniversary 30": "Astro 30",
    "ria": "Astro Ria",
    "prima": "Astro Prima",
    "citra": "Astro Citra",
    "rania": "Astro Rania",
    "aura": "Astro Aura",
    "boo": "Astro Boo",
    "ceria": "Astro Ceria",
    "arena": "Astro Arena",
    "stadium": "Astro Stadium",
    "arena bola": "Astro Arena Bola",
    "arena bola 2": "Astro Arena Bola 2",
    "grandstand": "Astro Grandstand",
    "premier league": "Astro Premier League",
    "premier league 2": "Astro Premier League 2",
    "premier league 3": "Astro Premier League 3",
    "premier league 4": "Astro Premier League 4",
    "premier league 5": "Astro Premier League 5",
    "football": "Astro Football",
    "badminton": "Astro Badminton",
    "badminton 2": "Astro Badminton 2",
    "sports plus": "Astro Sports Plus",
    "golf": "Astro Golf",
    "cricket": "Astro Cricket",
}
_IP11_LABEL = re.compile(r"\s*\d{3}\s+(.*?)(?:\s+HD)?(?:\s+\(Not 24H\))?\s*", re.IGNORECASE)


def ip11_lineup_name(name):
    """'811 Premier League HD (Not 24H)' -> 'Astro Premier League'; None if not a known Astro label."""
    m = _IP11_LABEL.fullmatch(name)
    return IP11_LINEUP_NAMES.get(m.group(1).casefold()) if m else None


# Lists that carry Malaysian feeds. A row from one of these whose canonical name
# is a known Malaysian channel joins the Malaysia folder, whatever its source group
# ("SPORTS", "NEWS", "HOT CHANNEL", ...), so all its feeds sit together.
MALAYSIA_SOURCES = {"MYTV.m3u", "ip9.m3u", "ip10.m3u", "ip11.m3u"}


def is_malaysian_channel(name):
    return (name in ASTRO_CHANNEL_METADATA or name in MALAYSIA_HOME_NAMES)


def canonical_malaysia_name(name):
    """Fold verified Malaysian channel aliases without merging their stream URLs."""
    direct = MALAYSIA_CHANNEL_ALIASES.get(name.casefold())
    if direct:
        return direct
    base = re.sub(r"\s+(?:Feed\s+\d+|Backup)$", "", name, flags=re.IGNORECASE).strip()
    base = re.sub(r"\s+\([A-Z]\)$", "", base, flags=re.IGNORECASE).strip()
    return ASTRO_ALTERNATE_NAMES.get(base.casefold(), name)

MALAYSIA_HOME_NAMES = (
    set(MALAYSIA_CHANNEL_ALIASES.values()) | set(IP11_LINEUP_NAMES.values())
    | set(MYTV_RTM_SPECIAL_NAMES.values()) | {"8TV", "Sukan RTM"}
)

# Sidebar order actually used: arrange_layout.csv's order first, then TOP_ORDER for the rest.
FOLDER_ORDER = list(TOP_ORDER)


SPORTS_SUB_ORDER = [
    "General", "Combat Sport", "Other Sports", "Ice Hockey", "Cricket",
    "Motorsport", "Sport News", "Basketball", "Golf", "Football", "Tennis",
    "Baseball", "American Football", "Rugby", "Darts", "Skiing",
]


def sort_key(top, sub, name):
    def pos(order, v):
        return order.index(v) if v in order else len(order)
    if top == "Malaysia":
        guide_no = MALAYSIA_GUIDE_NUMBERS.get(name, 10000)
        return (pos(FOLDER_ORDER, top), guide_no, name_key(name), name)
    if top == "Events":
        # Competition-classified football folders must precede the large generic
        # Football catch-all folder. Keep Unclassified last within Events.
        if sub.startswith("Football - "):
            event_sub_key = (pos(EVENT_SUB_ORDER, "Football"), 0, sub)
        elif sub == "Football":
            event_sub_key = (pos(EVENT_SUB_ORDER, "Football"), 1, sub)
        elif sub == "Unclassified":
            event_sub_key = (len(EVENT_SUB_ORDER) + 1, 0, sub)
        else:
            event_sub_key = (pos(EVENT_SUB_ORDER, sub), 0, sub)
        return (pos(FOLDER_ORDER, top), event_sub_key,
                name_key(name), name)
    sub_order = SPORTS_SUB_ORDER if top == "Sports" else []
    return (pos(FOLDER_ORDER, top), pos(sub_order, sub) if sub_order else 0,
            sub, name_key(name), name)


def _csv_rows(path):
    """Rows of a settings CSV, '#' comment lines and blank lines skipped."""
    if not path or not os.path.exists(path):
        return []
    with open(path, encoding="utf-8", newline="") as f:
        lines = [l for l in f if l.strip() and not l.lstrip().startswith("#")]
    return list(csv.DictReader(lines))


def load_layout(path):
    """arrange_layout.csv -> ({folder: shown folder}, [shown folders in sidebar order]).

    'folder' is what the rules give: a whole folder ("Malaysia TV · Sooka") or a top folder
    ("Events", which then covers all its sub-folders, flattened into 'shown'). The sidebar
    order is the order in which the 'shown' folders first appear in the file."""
    mapping, order = {}, []
    for row in _csv_rows(path):
        src = (row.get("folder") or "").strip()
        dst = (row.get("shown") or "").strip()
        if not dst:
            continue
        if src:  # an empty 'folder' only gives 'shown' its place in the order
            mapping[src] = dst
        top = dst.split(" · ")[0]
        if top not in order:
            order.append(top)
    return mapping, order


def load_overrides(path):
    """arrange_overrides.csv -> {(link key, name): folder}; folder '-' drops the channel."""
    out = {}
    for row in _csv_rows(path):
        link = (row.get("link") or "").strip()
        name = (row.get("name") or "").strip()
        folder = (row.get("folder") or "").strip()
        if link and name and folder:
            out[(link, name)] = folder
    return out


def shown_folder(layout, top, sub):
    """The folder a row shows in after arrange_layout.csv: (top, sub)."""
    full = top + (" · " + sub if sub else "")
    dst = layout.get(full) or layout.get(top)
    if not dst:
        return top, sub
    return tuple(dst.split(" · ", 1)) if " · " in dst else (dst, "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--min-channels", type=int, default=MIN_CHANNELS,
                    help="refuse to write fewer than this many channels (default %(default)s)")
    ap.add_argument("--layout", help="folder merges and sidebar order "
                    "(default: arrange_layout.csv next to --map, if there)")
    ap.add_argument("--overrides", help="channels placed by hand "
                    "(default: arrange_overrides.csv next to --map, if there)")
    ap.add_argument("files", nargs="+")
    a = ap.parse_args()

    rules = load_rules(a.map)
    here = os.path.dirname(os.path.abspath(a.map))
    layout, layout_order = load_layout(a.layout or os.path.join(here, "arrange_layout.csv"))
    overrides = load_overrides(a.overrides or os.path.join(here, "arrange_overrides.csv"))
    FOLDER_ORDER[:] = layout_order + [t for t in TOP_ORDER if t not in layout_order]
    out_real = os.path.realpath(a.out)
    out_name = os.path.basename(out_real)
    # never eat our own output (nor another copy of it under the same name)
    files = [f for f in a.files
             if os.path.realpath(f) != out_real and os.path.basename(f) != out_name]
    if not files:
        fail("no input files (only the output?)")
    report = Counter()
    dropped = Counter()
    guessed = Counter()  # (source, group, folder) -> rows placed without a rule
    events_unclassified = Counter()  # (source, group, event name) -> rows needing a new rule
    # global one-link-one-row bookkeeping (pass-through lists keep their own copies)
    best = {}   # link key -> (score, index placeholder) for rows we may replace
    out = []    # (top, sub, name, attrs, opts, url)

    for path in files:
        source = os.path.basename(path)
        with open(path, encoding="utf-8", errors="replace") as f:
            _, entries = parse_m3u(f.read())
        for e in entries:
            attrs, raw_name = split_extinf(e["extinf"])
            group = attrs.get("group-title", "").strip()
            name = clean_name(raw_name)
            # Apply exact, verified Malaysian aliases before folder matching so
            # numbered and differently capitalised source labels resolve identically.
            name = canonical_malaysia_name(name)
            # ip11's numbered RTM entries are alternate feeds of the canonical
            # Malaysian public channels. Keep A/B as separate URLs, but give
            # both TV2 feeds the same display identity so the player can fold them.
            if source == "ip11.m3u":
                if re.fullmatch(r"101\s+TV1\s+HD", name, re.IGNORECASE):
                    name = "TV1"
                elif re.fullmatch(r"102\s+TV2\s+[AB]", name, re.IGNORECASE):
                    name = "TV2"
                else:
                    name = ip11_lineup_name(name) or name
            if source == "MYTV.m3u" and group.casefold() == "rtm special":
                name = MYTV_RTM_SPECIAL_NAMES.get(name.casefold(), name)
            # ip9's abbreviated Astro labels identify the service by the original
            # Astro channel number in tvg-id (e.g. MOIS-106 / 106.Astro).
            astro_id = re.fullmatch(r"(\d+)\.Astro", attrs.get("tvg-id", ""), re.IGNORECASE)
            if (source == "ip9.m3u" and
                    group.casefold() == "malaysian satellite channels" and astro_id):
                astro_number = int(astro_id.group(1))
                astro_name = ASTRO_GUIDE_NUMBER_NAMES.get(astro_number)
                if astro_name and astro_name.startswith("Astro "):
                    name = astro_name
            # Collapse source-specific 8TV labels (e.g. Chinese name / backup suffix)
            # to one canonical display name so all source entries sit together.
            if re.match(r"^8TV(?:\s|$)", name, re.IGNORECASE):
                name = "8TV"
            if not name or WATERMARK.match(name):
                dropped["watermark or empty name"] += 1
                continue
            if name.casefold() in {
                "awesome tv (redirect to youtube/not reachable for tivimate users)",
                "remember! this category is under long maintenance! please be patient!",
            }:
                dropped["non-channel notice or redirect"] += 1
                continue
            target = map_group(rules, source, group, name)
            if source == "ip9.m3u" and group.casefold() == "malaysian satellite channels" and astro_id and name.startswith("Astro "):
                target = "Malaysia"
            if target is None:
                # a new list (or a new group in one): place it by its words, else show it under
                # Other rather than lose it. A rule in arrange_map.csv overrides either.
                target = guess_folder(group, raw_name)
                if target is None:
                    target = "Other"
                guessed[(source, group, target.split(" · ")[0])] += 1
            if target == MATCH:
                name = match_row_name(group, name)
                target = "Events · Football"
            if target == DROP:
                dropped["by map rule"] += 1
                continue
            keep_copies = target == KEEP
            if keep_copies:
                top, sub = group.split(" · ", 1) if " · " in group else (group, "")
            else:
                top, sub = target.split(" · ", 1) if " · " in target else (target, "")
                if top in PLACE_TOPS and top != "Malaysia TV":
                    genre = genre_pull(raw_name)
                    if genre:  # "Fox Sports 1" in International -> Sports
                        top, sub = genre, ""
                if top == "Events" and sub in ("", "Unclassified"):
                    # An explicit Unclassified map target is a fallback, not a
                    # command to skip sport detection. Classify from the source
                    # group and event title before retaining genuinely unknown rows.
                    top, sub = event_sub(group, raw_name).split(" · ", 1)

            url = e["url"]
            # Five Astro First aliases are exact copies of the five numbered Astro Event
            # streams. Give them the event identity so same-URL/same-name deduplication
            # removes only the redundant alias row.
            astro_first_name = re.sub(r"^\s*\d{1,4}\s+", "", name).strip()
            if (top in ("Malaysia", "Malaysia TV") and
                    astro_first_name.casefold() == "astro first (ppv)"):
                name = astro_first_name
                event_match = re.search(r"/linear/(560[1-5])/", url, re.IGNORECASE)
                if event_match:
                    name = "Astro Event CH" + str(int(event_match.group(1)) - 5600)
                else:
                    # The remaining feeds have no confirmed Astro First identity.
                    # Keep them visible, but isolate them from the verified Malaysia list.
                    name = "Unverified - Astro First (PPV)"
                    top, sub = "Other", ""
            # your own arrangement on top of the rules: folders merged or renamed, then
            # channels you placed (or removed) by hand
            top, sub = shown_folder(layout, top, sub)
            # Final Events-only safeguard: KEEP rows preserve their source group, so
            # a source group named exactly "Events" must still receive a sport subfolder.
            # Run after layout mapping so no root-level Events row can leak into TV.m3u.
            if top == "Events" and sub in ("", "Unclassified"):
                top, sub = event_sub(group, raw_name).split(" · ", 1)
            # Keep eligible abbreviated ip9 Astro entries in the same canonical
            # Malaysia folder as the existing Astro channels. The later host
            # quarantine still moves suspect hosts to Other and strips identity.
            if (source == "ip9.m3u" and
                    group.casefold() == "malaysian satellite channels" and
                    astro_id and name in ASTRO_CHANNEL_METADATA):
                top, sub = "Malaysia", ""
            placed = overrides.get((link_key(url), name))
            if placed == DROP:
                dropped["removed by hand (arrange_overrides.csv)"] += 1
                continue
            if placed:
                top, sub = tuple(placed.split(" · ", 1)) if " · " in placed else (placed, "")
                # A flat manual override is still a source folder name. Apply its
                # curated layout mapping too, so old hand placements (e.g. Tennis)
                # cannot bypass a later folder merge into Sports subcategories.
                if not sub and top in layout:
                    top, sub = tuple(layout[top].split(" · ", 1)) if " · " in layout[top] else (layout[top], "")
            # This feed is explicitly identified as Australian, not Malaysian.
            regional_channel_name = re.sub(r"^\s*\d{1,4}\s+", "", name).strip()
            if regional_channel_name.casefold() == "bein sports 3 au":
                top, sub = shown_folder(layout, "Sports", "")
            # RTB is Brunei's broadcaster; keep these services in a distinct
            # Singapore & Brunei folder instead of the Malaysia collection.
            if name.casefold() in {"337 rtb sukmaindera", "338 rtb aneka", "rtb sukmaindera", "rtb aneka"}:
                top, sub = "Singapore & Brunei", ""
            # ip10 labels this third feed as Astro Premier League, but its stream
            # endpoint is a Now Sports Hong Kong feed. Classify by both source label
            # and host so it cannot inherit Astro's Malaysia channel identity.
            if (source == "ip10.m3u" and "Feed 3" in raw_name and
                    "caonima.898757.xyz" in url.lower()):
                name = "Now Sports Hong Kong"
                top, sub = "Sports", ""
                attrs.pop("tvg-id", None)
                attrs.pop("tvg-logo", None)
            # This MYTV/ip10 stream is labelled Astro Ria upstream, but is
            # actually Astro Prima. Correct its identity before channel metadata
            # normalization so it joins the Prima alternatives, not Ria.
            if "_RDQVlllAbO5Fr7dbnErXnBW8huomKGHCi3a9e4opr-bujUFzABbGvgExeDMcuqf" in url:
                name = "Astro Prima"
                top, sub = "Malaysia", ""
            # ip10 is Astro's numbered channel lineup: remove the source channel
            # number before canonicalising alternate feed labels (e.g. "109 Astro Ria Feed 3").
            if source == "ip10.m3u":
                name = re.sub(r"^\s*\d{1,4}\s+", "", name).strip()
            # A known Malaysian channel from a Malaysian list belongs in the Malaysia
            # folder even when its source group is SPORTS, NEWS, HOT CHANNEL, ...
            # Hand placements win; the Premier League 5 and host quarantine rules
            # below still move rows to Other.
            if not placed and source in MALAYSIA_SOURCES:
                home = canonical_malaysia_name(name)
                malaysia_top, _ = shown_folder(layout, "Malaysia TV", "")
                if is_malaysian_channel(home) and top != malaysia_top:
                    name = home
                    top, sub = malaysia_top, ""
            # This backup-labelled Astro Premier League endpoint carries Astro Badminton 2.
            # Keep the URL as an alternate feed under the verified channel identity.
            if "/linear/5118/" in url:
                name = "Astro Badminton 2"
                top, sub = "Malaysia", ""
            # Astro Premier League 5 entries from ip9/ip10 are intentionally
            # kept in the single miscellaneous folder, regardless of endpoint.
            if (re.search(r"Astro Premier League\s+5", raw_name, re.IGNORECASE) or
                    name == "Astro Premier League 5"):
                top, sub = "Other", ""
            # ip10's bare Astro service numbers ("Astro 5101") name no channel yet.
            # Keep them visible under Other until each is identified.
            if source == "ip10.m3u" and re.fullmatch(r"Astro 5\d{3}", name, re.IGNORECASE):
                top, sub = "Other", ""
            # Quarantine every stream from hosts whose channel identity has
            # proved unstable. Apply by hostname across all input playlists,
            # not by source file or individual URL, so future syncs stay covered.
            stream_url = url.split("|", 1)[0].strip()
            host_match = re.match(r"^https?://([^/:?#]+)", stream_url, re.IGNORECASE)
            stream_host = host_match.group(1).lower() if host_match else ""
            if stream_host in {"tv.cloudcdn.me", "caonima.898757.xyz", "31.43.191.125"}:
                if not name.lower().startswith("unverified - "):
                    name = "Unverified - " + name
                top, sub = "Other", ""
                attrs.pop("tvg-id", None)
                attrs.pop("tvg-logo", None)
            # Keep every miscellaneous channel in one sidebar folder. This also
            # flattens legacy/source-specific "Other · <source>" subfolders.
            if top.casefold() in {"other", "others"}:
                top, sub = "Other", ""
            if top == "Malaysia":
                name = canonical_malaysia_name(name)
                # Normalize channel identity metadata across every upstream.
                # The app folds alternative URLs by the shared tvg-id and list identity.
                if name in ASTRO_CHANNEL_METADATA:
                    attrs["tvg-id"], attrs["tvg-logo"] = ASTRO_CHANNEL_METADATA[name]
                elif name == "8TV":
                    attrs["tvg-id"], attrs["tvg-logo"] = EIGHT_TV_METADATA
            # Manual link overrides are applied after the initial map classifier.
            # Re-run the Events fallback here so an override to the root "Events"
            # folder cannot bypass sport classification. Explicit sport subfolders
            # remain authoritative; only root/Unclassified targets are inferred.
            if top == "Events" and sub in ("", "Unclassified"):
                top, sub = event_sub(group, raw_name).split(" · ", 1)
            # Keep the audit trail after every mapping/override has been applied.
            if top == "Events" and sub == "Unclassified":
                events_unclassified[(source, group, raw_name)] += 1
            attrs["group-title"] = top + (" · " + sub if sub else "")
            if top not in FOLDER_ORDER:
                FOLDER_ORDER.insert(len(FOLDER_ORDER) - 1 if FOLDER_ORDER[-1] == "Other" else
                                    len(FOLDER_ORDER), top)
            if keep_copies:
                # a match guide repeats a channel under every match it airs: keep those
                key = ("keep", attrs["group-title"], link_key(url))
                if key in best:
                    dropped["repeated link inside a folder"] += 1
                    continue
                best[key] = True
            else:
                # same link AND same name: a repeat. Other names stay for the app to fold
                # (its favourites, recents and status are kept per name).
                key = ("row", link_key(url), name)
                score = metadata_score(name, attrs)
                if key in best:
                    prev_score, prev_i = best[key]
                    if score > prev_score:
                        out[prev_i] = None  # replaced below
                        report["row replaced: better metadata"] += 1
                    else:
                        dropped["same link and name already listed"] += 1
                        continue
                best[key] = (score, len(out))
            # which list the row came from: the Worker passes it on as x-list, so the app
            # still treats one link in two lists as one stream (and folds it), as before
            attrs.pop("x-src", None)
            # Canonical Astro channels and 8TV are emitted in consolidated TV.m3u;
            # give all their upstream alternatives one shared list identity.
            attrs["x-src"] = ("TV.m3u" if top == "Malaysia" and
                              (name in ASTRO_CHANNEL_METADATA or name == "8TV") else source)
            out.append((top, sub, name, attrs, e["opts"], url))

    out = [r for r in out if r is not None]
    out.sort(key=lambda r: sort_key(r[0], r[1], r[2]))

    prev = count_channels(a.out)
    if len(out) < a.min_channels:
        fail(f"only {len(out)} channels came out; keeping the existing file")
    if prev and len(out) < prev * MIN_KEEP_RATIO:
        fail(f"{len(out)} channels vs {prev} last time; keeping the existing file")

    lines = ["#EXTM3U"]
    for top, sub, name, attrs, opts, url in out:
        lines.append(build_extinf(attrs, name))
        lines.extend(opts)
        lines.append(url)
    d = os.path.dirname(os.path.abspath(a.out))
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, a.out)

    # the sidebar as the app will show it
    folders = Counter((r[0], r[1]) for r in out)
    print(f"{sum(folders.values())} channels in {len(folders)} folders (previous file: {prev})")
    last_top = None
    for (top, sub), n in sorted(folders.items(), key=lambda kv: sort_key(kv[0][0], kv[0][1], "")):
        if top != last_top:
            print(f"  {top}/")
            last_top = top
        print(f"    {sub + '/':<24} {n}")
    for k in sorted(report):
        print(f"  {k}: {report[k]}")
    if guessed:
        print("  no rule in arrange_map.csv, placed by keywords (add a rule to change it):")
        for (src, grp, folder), n in sorted(guessed.items()):
            print(f"    {src}: '{grp}' -> {folder} ({n})")
    for k in sorted(dropped):
        print(f"  dropped — {k}: {dropped[k]}")
    if events_unclassified:
        print("  Events needing classification (review and add a sport rule):")
        for (src, grp, event_name), n in sorted(events_unclassified.items()):
            print(f"    {src}: group='{grp}' | event='{event_name}' ({n} stream(s))")
    else:
        print("  Events needing classification: none")


if __name__ == "__main__":
    main()

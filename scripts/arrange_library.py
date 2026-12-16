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
# Links that failed this many stream checks in a row as "gone" (stream_status.csv, written by
# stream_health.py) are left out of TV.m3u until they work again. If that would remove more
# than MAX_HIDDEN_SHARE of the library, the status file is distrusted and nothing is hidden.
HIDE_AFTER = 3
MAX_HIDDEN_SHARE = 0.3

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


_PLAY_OPT = re.compile(r"^#(KODIPROP:inputstream[^=]*|EXTVLCOPT:http-(?:user-agent|referr?er|origin)|EXTHTTP)\b",
                       re.IGNORECASE)


def merge_play_opts(keep, other):
    """The kept row's option lines, plus what only the repeat has: its DRM keys (KODIPROP
    inputstream/licence lines) and request headers. A repeat of the same link must not take
    the keys with it when it is dropped (8TV and TV9 lost theirs to a keyless copy)."""
    def names(opts):
        found = set()
        for line in opts:
            m = _PLAY_OPT.match(line.strip())
            if m:
                found.add(m.group(1).lower())
        return found
    have = names(keep)
    has_keys = any(n.endswith(("license_key", "drm_legacy", "drm")) for n in have)
    extra = []
    for line in other:
        m = _PLAY_OPT.match(line.strip())
        if not m:
            continue
        n = m.group(1).lower()
        if n in have:
            continue
        if n.startswith("kodiprop:inputstream") and has_keys:
            continue  # the kept row brings its own DRM set: don't mix two
        extra.append(line)
        have.add(n)
    return list(keep) + extra


def stream_key(url):
    """link_key, with one stream's playlist variants counted once: some hosts serve the same
    channel as '.../TOKEN/index.m3u8' (all qualities) and '.../TOKEN/video/index.m3u8'."""
    return re.sub(r"/video/index\.m3u8$", "/index.m3u8", link_key(url))


# ---------------------------------------------------------------------------
# Malaysian channels: one lineup table (scripts/malaysia_lineup.csv) in Astro's
# channel-number order. A row from a Malaysian list whose label matches a channel
# takes that channel's name and folder, so all of a channel's links sit together.
# ---------------------------------------------------------------------------
LINEUP_SOURCES = {"MYTV.m3u", "ip9.m3u", "ip10.m3u", "ip11.m3u",
                  "playlist.m3u", "Malaysia_Alt.m3u"}
_LINEUP_NOISE = re.compile(
    r"\((?:not 24h|l/e|[a-e]|unstable|main|rtmklik|astro|my|alternate\s*\d*|recommended[^)]*|\d+p|"
    r"malaysia feed[^)]*|my feed|sg feed|asia/my feed|us feed|50fps feed)\)"
    r"|\b(?:fhd|uhd|hd|sd|feed\s*\d+|backup)\b", re.IGNORECASE)
_FLAGS = re.compile("[\U0001F1E6-\U0001F1FF]")


def lineup_keys(label):
    """Keys a label is looked up by: with its channel number first, then without.
    '811 Premier League HD (Not 24H)' -> ['811 premier league', 'premier league']."""
    text = _FLAGS.sub("", label)
    text = re.sub(r"\(\s*\)", "", _LINEUP_NOISE.sub("", text))  # '(Backup)' leaves '()'
    text = re.sub(r"\s+", " ", text).strip(" -").casefold()
    bare = re.sub(r"^\d{2,4}\s+", "", text)
    return [text, bare] if bare != text else [text]


class Lineup:
    """The channels of malaysia_lineup.csv, looked up by name and alias."""

    def __init__(self, rows=()):
        self.by_key, self.order, self.folder, self.number = {}, {}, {}, {}
        for i, (number, channel, folder, aliases) in enumerate(rows):
            self.order[channel] = (0, number, i) if number is not None else (1, 0, i)
            self.folder[channel], self.number[channel] = folder, number
            # A label is registered as written: a numbered alias ('113 Aura') only with
            # its number, so it cannot claim the bare name ('aura') from another channel.
            for label in [channel, *aliases]:
                self.by_key.setdefault(lineup_keys(label)[0], channel)

    def channel(self, label):
        for key in lineup_keys(label):
            if key in self.by_key:
                return self.by_key[key]
        return None

    def match(self, source, group, label):
        """The lineup channel this row is, or None. Only Malaysian lists are matched."""
        if source not in LINEUP_SOURCES:
            return None
        if source == "MYTV.m3u" and group.casefold() == "rtm special":
            label = "RTM " + label  # MYTV names RTM's channels bare: APETITO, FITRAH, ...
        channel = self.channel(label)
        # Astro carries beIN's Malaysian feed; other countries' feeds are other channels.
        if (channel and channel.startswith("beIN SPORTS") and
                re.search(r"indonesia|\bau\b|australia", label, re.IGNORECASE)):
            return None
        return channel


def load_lineup(path):
    rows = []
    for r in _csv_rows(path):
        number = (r.get("number") or "").strip()
        aliases = [x.strip() for x in (r.get("aliases") or "").split("|") if x.strip()]
        rows.append((int(number) if number else None, r["channel"].strip(),
                     r["folder"].strip(), aliases))
    return Lineup(rows)


LINEUP = Lineup()  # loaded from malaysia_lineup.csv below, and again in main()


def canonical_malaysia_name(name):
    """The lineup's name for this label, or the label unchanged."""
    return LINEUP.channel(name) or name


# Logos and guide ids shared by every link of these channels (the app folds alternative
# links by the shared tvg-id). Other lineup channels take the first logo a list gives.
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
    "Stadium Astro": ("astro457", "https://linear-poster.astro.com.my/prod/logo/AstroStadium.png"),
    "Astro Tutor TV": ("astro411", "http://linear-poster.astro.com.my/prod/logo/AstroTutorTV_2024.png"),
    "Astro Oasis": ("astro315", "http://linear-poster.astro.com.my/prod/logo/AstroOasis_2024.png"),
    "Astro Boo": ("astro251", "http://linear-poster.astro.com.my/prod/logo/AstroBoo_2024.png"),
    "8TV": ("108.Unifi", "https://raw.githubusercontent.com/PuteraPerlis74/MALAYSIA-LOGO-NEW/refs/heads/main/8TV.png"),
}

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
    if top in ("Malaysia", "Malaysia TV"):
        # Astro's channel order; channels Astro does not carry follow, then the rest A-Z
        return (pos(FOLDER_ORDER, top), LINEUP.order.get(name, (2, 0, 0)), name_key(name), name)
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


_DEFAULT_LINEUP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "malaysia_lineup.csv")
LINEUP = load_lineup(_DEFAULT_LINEUP)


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


_HIDDEN_TAGS = re.compile(r"\s*\(720p\)", re.IGNORECASE)


def shown_name(name):
    """A channel name as TV.m3u shows it: without a '(720p)' tag ('CBS Sports HQ (720p)' ->
    'CBS Sports HQ'). Hand placements are matched by this name too, so old ones keep working."""
    return re.sub(r"\s+", " ", _HIDDEN_TAGS.sub("", name)).strip() or name


def unify_same_name(rows):
    """Rows of one folder with the same name (any case) are one channel with several links:
    give them one spelling and one guide id, so the app lists the channel once with its links
    instead of once per source list ('BUZZR' from Pluto + 'Buzzr' from Plex)."""
    groups = {}
    for i, (top, sub, name, attrs, opts, url) in enumerate(rows):
        groups.setdefault((top, sub, name.casefold()), []).append(i)
    rows = list(rows)
    for idx in groups.values():
        if len(idx) < 2:
            continue
        names = Counter(rows[i][2] for i in idx)
        ids = Counter(rows[i][3].get("tvg-id", "").strip() for i in idx)
        ids.pop("", None)
        # most rows win; on a tie the first listed (rows keep source order here)
        name = max(names, key=lambda n: (names[n], -min(i for i in idx if rows[i][2] == n)))
        tvg = max(ids, key=lambda t: (ids[t], -min(i for i in idx if rows[i][3].get("tvg-id", "").strip() == t))) if ids else ""
        for i in idx:
            top, sub, _, attrs, opts, url = rows[i]
            if tvg:
                attrs["tvg-id"] = tvg
            rows[i] = (top, sub, name, attrs, opts, url)
    return rows


def load_overrides(path):
    """arrange_overrides.csv -> {(link key, name): folder}; folder '-' drops the channel."""
    out = {}
    for row in _csv_rows(path):
        link = (row.get("link") or "").strip()
        name = (row.get("name") or "").strip()
        folder = (row.get("folder") or "").strip()
        if link and name and folder:
            out[(link, shown_name(name))] = folder
    return out


def load_names(path):
    """arrange_names.csv -> {name as listed (casefolded): name to show}."""
    out = {}
    for row in _csv_rows(path):
        name = (row.get("name") or "").strip()
        new = (row.get("new name") or "").strip()
        if name and new:
            out[name.casefold()] = new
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
    ap.add_argument("--verified", help="links on quarantined hosts that you checked "
                    "(default: verified_links.csv next to --map, if there)")
    ap.add_argument("--verified-ppv", help="Astro First (PPV) links you tested that play "
                    "(default: verified_ppv.csv next to --map, if there)")
    ap.add_argument("--status", help="stream check record "
                    "(default: stream_status.csv next to --map, if there)")
    ap.add_argument("--offline", help="write the links hidden as offline here (an M3U)")
    ap.add_argument("--dropped-hosts", help="servers to leave out "
                    "(default: dropped_hosts.csv next to --map, if there)")
    ap.add_argument("--names", help="channels renamed by hand "
                    "(default: arrange_names.csv next to --map, if there)")
    ap.add_argument("--lineup", help="Malaysian channel lineup "
                    "(default: malaysia_lineup.csv next to --map, if there)")
    ap.add_argument("files", nargs="+")
    a = ap.parse_args()

    rules = load_rules(a.map)
    here = os.path.dirname(os.path.abspath(a.map))
    layout, layout_order = load_layout(a.layout or os.path.join(here, "arrange_layout.csv"))
    overrides = load_overrides(a.overrides or os.path.join(here, "arrange_overrides.csv"))
    names = load_names(a.names or os.path.join(here, "arrange_names.csv"))
    global LINEUP
    LINEUP = load_lineup(a.lineup or os.path.join(here, "malaysia_lineup.csv"))
    dropped_hosts = {r["host"].strip().lower() for r in
                     _csv_rows(a.dropped_hosts or os.path.join(here, "dropped_hosts.csv"))
                     if (r.get("host") or "").strip()}
    verified = {r["link"].strip() for r in _csv_rows(a.verified or os.path.join(here, "verified_links.csv"))
                if (r.get("link") or "").strip()}
    verified_ppv = {r["link"].strip() for r in
                    _csv_rows(a.verified_ppv or os.path.join(here, "verified_ppv.csv"))
                    if (r.get("link") or "").strip()}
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
            name = shown_name(clean_name(raw_name))
            # A Malaysian list's row that is a lineup channel takes its name and folder.
            lineup_channel = LINEUP.match(source, group, name)
            if lineup_channel:
                name = lineup_channel
            else:
                name = names.get(name.casefold(), name)  # arrange_names.csv
            if not name or WATERMARK.match(name):
                dropped["watermark or empty name"] += 1
                continue
            if name.casefold() in {
                "awesome tv (redirect to youtube/not reachable for tivimate users)",
                "remember! this category is under long maintenance! please be patient!",
            }:
                dropped["non-channel notice or redirect"] += 1
                continue
            target = (LINEUP.folder[lineup_channel] if lineup_channel
                      else map_group(rules, source, group, name))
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
                if top in PLACE_TOPS and top != "Malaysia TV" and not lineup_channel:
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
                elif link_key(url) in verified_ppv:
                    # tested and playing (verified_ppv.csv): keep it in Malaysia as one
                    # Astro First (PPV) channel with all its working links
                    name = "Astro First (PPV)"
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
            if link_key(url).split("/", 1)[0].split(":", 1)[0].lower() in dropped_hosts:
                dropped["server left out (dropped_hosts.csv)"] += 1
                continue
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
            # ip10 is Astro's numbered channel lineup: remove the source channel
            # number before canonicalising alternate feed labels (e.g. "109 Astro Ria Feed 3").
            if source == "ip10.m3u" and not lineup_channel:
                name = re.sub(r"^\s*\d{1,4}\s+", "", name).strip()
            # Astro Premier League 5 entries from ip9/ip10 are intentionally
            # kept in the single miscellaneous folder, regardless of endpoint.
            if (re.search(r"Astro Premier League\s+5", raw_name, re.IGNORECASE) or
                    name == "Astro Premier League 5"):
                top, sub = "Other", ""
            # ip10's "Astro 5601".."Astro 5605" are the five Astro Event streams (same links).
            event_no = re.fullmatch(r"Astro 560([1-5])", name.strip(), re.IGNORECASE)
            if source == "ip10.m3u" and event_no:
                name = "Astro Event CH" + event_no.group(1)
                top, sub = "Malaysia", ""
            # ip10's bare Astro service numbers ("Astro 5150") name no channel, and none of
            # them played when tested in the app (2026-12-16): leave them out. Astro 5601-5605
            # were renamed to Astro Event CH1-5 just above and are not affected.
            if source == "ip10.m3u" and re.fullmatch(r"Astro 5\d{3}", name, re.IGNORECASE):
                dropped["Astro 5xxx service number with no channel (none played)"] += 1
                continue
            # Quarantine every stream from hosts whose channel identity has
            # proved unstable. Apply by hostname across all input playlists,
            # not by source file or individual URL, so future syncs stay covered.
            stream_url = url.split("|", 1)[0].strip()
            host_match = re.match(r"^https?://([^/:?#]+)", stream_url, re.IGNORECASE)
            stream_host = host_match.group(1).lower() if host_match else ""
            # A link on such a host still joins its channel when the channel is known: Astro
            # and other Malaysian channels, beIN, HBO, SPOTV, Sky Sports and Sky News. Astro
            # First (PPV), test centres and other channels stay quarantined under Other.
            quarantined_host = stream_host in {"tv.cloudcdn.me", "caonima.898757.xyz", "31.43.191.125"}
            rescued = rescued_folder = None
            if quarantined_host and top != "Other" and not name.lower().startswith("unverified - "):
                known = LINEUP.channel(name)
                if known and (known.startswith(("Astro ", "beIN SPORTS", "HBO", "SPOTV")) or
                              known == "Sky News" or LINEUP.folder[known] == "Malaysia TV"):
                    rescued, rescued_folder = known, LINEUP.folder[known]
                elif re.match(r"(beIN SPORTS|Sky Sports)\b", name, re.IGNORECASE):
                    rescued = name
                    rescued_folder = "Sports News" if re.search(r"\bnews\b", name, re.I) else "Sports"
            if rescued:
                name = rescued
                top, sub = shown_folder(layout, rescued_folder, "")
            elif (stream_host in {"tv.cloudcdn.me", "caonima.898757.xyz", "31.43.191.125"} and
                    link_key(url) not in verified and link_key(url) not in verified_ppv):
                if not name.lower().startswith("unverified - "):
                    name = "Unverified - " + name
                top, sub = "Other", ""
                attrs.pop("tvg-id", None)
                attrs.pop("tvg-logo", None)
            # Keep every miscellaneous channel in one sidebar folder. This also
            # flattens legacy/source-specific "Other · <source>" subfolders.
            if top.casefold() in {"other", "others"}:
                top, sub = "Other", ""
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
                key = ("row", stream_key(url), name)
                score = metadata_score(name, attrs)
                if key in best:
                    prev_score, prev_i = best[key]
                    prev_url = out[prev_i][5] if out[prev_i] else ""
                    # better metadata wins; on a tie the main playlist beats its /video/ variant
                    prev = out[prev_i]
                    if score > prev_score or (score == prev_score and "/video/index.m3u8" in prev_url
                                              and "/video/index.m3u8" not in url):
                        out[prev_i] = None  # replaced below
                        report["row replaced: better metadata"] += 1
                        if prev:
                            e["opts"] = merge_play_opts(e["opts"], prev[4])
                    else:
                        if prev:
                            merged = merge_play_opts(prev[4], e["opts"])
                            if len(merged) != len(prev[4]):
                                report["keys or headers kept from a dropped repeat"] += 1
                            out[prev_i] = prev[:4] + (merged,) + prev[5:]
                        dropped["same link and name already listed"] += 1
                        continue
                best[key] = (score, len(out))
            # which list the row came from: the Worker passes it on as x-list, so the app
            # still treats one link in two lists as one stream (and folds it), as before
            attrs.pop("x-src", None)
            # A lineup channel's links share one list identity (and, below, one logo and
            # guide id), so the app shows them as one channel with alternative links.
            attrs["x-src"] = "TV.m3u" if source in LINEUP_SOURCES and name in LINEUP.order else source
            if lineup_channel and name != lineup_channel and name in LINEUP.order:
                # a rule moved a link away from the channel its own list names: say so in the log
                report[f"moved from {lineup_channel} to {name} ({source})"] += 1
            out.append((top, sub, name, attrs, e["opts"], url))

    out = [r for r in out if r is not None]
    # one logo and guide id per lineup channel, wherever its links came from
    shared = {}
    for top, sub, name, attrs, opts, url in out:
        if attrs.get("x-src") == "TV.m3u" and name not in shared and attrs.get("tvg-logo"):
            shared[name] = (attrs.get("tvg-id", ""), attrs["tvg-logo"])
    shared.update(ASTRO_CHANNEL_METADATA)
    for top, sub, name, attrs, opts, url in out:
        if attrs.get("x-src") == "TV.m3u" and name in shared:
            attrs["tvg-id"], attrs["tvg-logo"] = shared[name]
    out = unify_same_name(out)
    out.sort(key=lambda r: sort_key(r[0], r[1], r[2]))

    # links down for HIDE_AFTER checks in a row wait in the offline list until they work again
    down = set()
    for r in _csv_rows(a.status or os.path.join(here, "stream_status.csv")):
        try:
            if int(r.get("fails") or 0) >= HIDE_AFTER:
                down.add((r.get("link") or "").strip())
        except ValueError:
            pass
    offline = [r for r in out if link_key(r[5]) in down]
    if offline and len(offline) > len(out) * MAX_HIDDEN_SHARE:
        print(f"  stream status would hide {len(offline)} of {len(out)} rows: not trusted, nothing hidden")
        offline = []
    if offline:
        hidden = {id(r) for r in offline}
        out = [r for r in out if id(r) not in hidden]
        report[f"hidden as offline (failed {HIDE_AFTER}+ checks in a row)"] += len(offline)
    if a.offline:
        lines = ["#EXTM3U"]
        for top, sub, name, attrs, opts, url in offline:
            lines.append(build_extinf(attrs, name))
            lines.extend(opts)
            lines.append(url)
        os.makedirs(os.path.dirname(os.path.abspath(a.offline)), exist_ok=True)
        with open(a.offline, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")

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

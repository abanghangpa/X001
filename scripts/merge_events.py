#!/usr/bin/env python3
"""Merge alternate event feeds and assign competition-specific Abah2jer folders."""
import argparse
import hashlib
import importlib.util
import os
import re

_spec = importlib.util.spec_from_file_location(
    "normalise_pluto", os.path.join(os.path.dirname(os.path.abspath(__file__)), "normalise_pluto.py")
)
_pluto = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_pluto)
build_extinf, parse_m3u, split_extinf = _pluto.build_extinf, _pluto.parse_m3u, _pluto.split_extinf

QUALITY_PREFIX = re.compile(r"^\s*\[(?:HD|FHD|UHD|4K|LIVE)\]\s*", re.I)
COMPETITION_PREFIX = re.compile(
    r"^\\s*\\[(?:English\\s+Championship|Championship|Premier\\s+League|"
    r"UEFA\\s+Champions?\\s+League|Champions?\\s+League|Europa\\s+League|"
    r"Conference\\s+League|Spanish\\s+La\\s*Liga|La\\s*Liga|Football|"
    r"Bundesliga|Serie\\s+[AB]|Ligue\\s+[12]|MLS)\\]\\s*",
    re.I,
)
FEED_PREFIX = re.compile(r"^\\s*\\[ENG\\s*\\d+\\]\\s*", re.I)
SOURCE_SUFFIX = re.compile(
    r"\\s*\\((?:source\\s*\\d+|strmx[^)]*|fawa|webcast|istrm[^)]*|espn|paramount[^)]*|sprtsbite|strmgate|futbolx)\\)\\s*$", re.I
)
TIME_SUFFIX = re.compile(
    r"\\s*(?:[—–-]\\s*)?(?:\\d{1,2}:\\d{2}\\s*(?:AM|PM)\\s*(?:ET|EST|EDT|UTC)?"
    r"(?:\\s+[A-Z]{2,4})?|(?:In Progress|Upcoming|Live Now)|"
    r"Dec\\s+\\d{1,2}\\s*\\([^)]*\\)\\s*(?:EST|ET)?(?:\\s+EST|\\s+ET)?)\\s*$", re.I
)
COMPETITIONS = [
    ("English Championship", (r"\benglish championship\b", r"\bchampionship\b")),
    ("Premier League", (r"\bpremier league\b",)),
    ("UEFA Champions League", (r"\buefa champions league\b", r"\bchampions league\b")),
    ("UEFA Europa League", (r"\buefa europa league\b", r"\beuropa league\b")),
    ("UEFA Conference League", (r"\bconference league\b",)),
    ("LaLiga", (r"\bla ?liga\b", r"\bprimera division\b")),
    ("Bundesliga", (r"\bbundesliga\b",)),
    ("Serie A", (r"\bserie a\b",)),
    ("Serie B", (r"\bserie b\b",)),
    ("Ligue 1", (r"\bligue 1\b",)),
    ("Ligue 2", (r"\bligue 2\b",)),
    ("MLS", (r"\bmls\b", r"\bmajor league soccer\b")),
    ("FA Cup", (r"\bfa cup\b",)),
    ("EFL Cup", (r"\befl cup\b", r"\bcarabao cup\b")),
    ("Copa del Rey", (r"\bcopa del rey\b",)),
    ("Copa Libertadores", (r"\bcopa libertadores\b",)),
    ("A-League", (r"\ba[- ]league\b",)),
]
TEAM_ALIASES = {
    "stoke": "stoke city",
    "west brom": "west bromwich albion",
    "west bromwich": "west bromwich albion",
}
SPORT_ALIASES = {
    "fighting": "Fighting", "football": "Football", "soccer": "Football",
    "basketball": "Basketball", "ice hockey": "Ice Hockey", "hockey": "Ice Hockey",
    "american football": "American Football", "cricket": "Cricket", "tennis": "Tennis",
    "motorsport": "Motorsport", "rugby": "Rugby", "golf": "Golf",
}

def event_label(name):
    value = (name or "").strip()
    value = QUALITY_PREFIX.sub("", value)
    value = re.sub(r"^\\s*\\[(?:UFC(?:\\s+\\d+)?|WWE(?:\\s+WRESTLING)?|NHL|BOXEO|NBA|NFL|PFL|MMA)\\]\\s*", "", value, flags=re.I)
    value = COMPETITION_PREFIX.sub("", value)
    value = FEED_PREFIX.sub("", value)
    # Pipe-delimited provider and broadcaster labels are decorations, not event names.
    value = re.sub(r"\\s*\\|.*$", "", value)
    value = SOURCE_SUFFIX.sub("", value)
    value = re.sub(r"\\s*[—–-]\\s*(?:CH|BA|RS|PK)\\s*$", "", value, flags=re.I)
    value = re.sub(r"\\s*[—–-]\\s*Dec\\s+\\d{1,2}.*$", "", value, flags=re.I)
    value = re.sub(r"\\s*\\(\\d{1,2}:\\d{2}\\s*(?:AM|PM)(?:\\s+[A-Z]{2,4})?\\)\\s*(?:EST|EDT|ET)?\\s*$", "", value, flags=re.I)
    value = re.sub(r"\\s*\\[[^]]*(?:ET|EST|EDT|UTC)[^]]*\\]\\s*$", "", value, flags=re.I)
    value = TIME_SUFFIX.sub("", value)
    value = re.sub(r"\\s*[—–-]\\s*(?:In Progress|Upcoming|Live Now)\\s*$", "", value, flags=re.I)
    value = re.sub(r"^WWE\\s+", "", value, flags=re.I)
    value = re.sub(r"(?<=\\b)(?:\\s+)(?:feed\\s*)?\\d{1,2}\\s*$", "", value, flags=re.I)
    return re.sub(r"\\s+", " ", value).strip(" -–—|")


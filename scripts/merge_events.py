#!/usr/bin/env python3
"""Merge alternate event feeds and assign competition-specific Abah2jer folders."""
import argparse
import hashlib
import importlib.util
import os
import re
import unicodedata

_spec = importlib.util.spec_from_file_location(
    "normalise_pluto", os.path.join(os.path.dirname(os.path.abspath(__file__)), "normalise_pluto.py")
)
_pluto = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_pluto)
build_extinf, parse_m3u, split_extinf = _pluto.build_extinf, _pluto.parse_m3u, _pluto.split_extinf

QUALITY_PREFIX = re.compile(r"^\s*\[(?:HD|FHD|UHD|4K|LIVE)\]\s*", re.I)
COMPETITION_PREFIX = re.compile(
    r"^\s*\[(?:English\s+Championship|Championship|Premier\s+League|"
    r"UEFA\s+Champions?\s+League|Champions?\s+League|Europa\s+League|"
    r"Conference\s+League|Spanish\s+La\s*Liga|La\s*Liga|Football|"
    r"Bundesliga|Serie\s+[AB]|Ligue\s+[12]|MLS)\]\s*",
    re.I,
)
FEED_PREFIX = re.compile(r"^\s*\[ENG\s*\d+\]\s*", re.I)
SOURCE_SUFFIX = re.compile(
    r"\s*\((?:source\s*\d+|strmx[^)]*|fawa|webcast|istrm[^)]*|espn|paramount[^)]*|sprtsbite|strmgate|futbolx)\)\s*$", re.I
)
TIME_SUFFIX = re.compile(
    r"\s*(?:[—–-]\s*)?(?:\d{1,2}:\d{2}\s*(?:AM|PM)\s*(?:ET|EST|EDT|UTC)?"
    r"(?:\s+[A-Z]{2,4})?|(?:In Progress|Upcoming|Live Now)|"
    r"Dec\s+\d{1,2}\s*\([^)]*\)\s*(?:EST|ET)?(?:\s+EST|\s+ET)?)\s*$", re.I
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
    "levante ud": "levante",
    "deportivo alaves": "alaves",
    "borussia dortmund": "dortmund",
    "fc augsburg": "augsburg",
    "vfb stuttgart": "stuttgart",
    "1 fc union berlin": "union berlin",
    "fc union berlin": "union berlin",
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
    value = re.sub(r"^\s*\[(?:UFC(?:\s+\d+)?|WWE(?:\s+WRESTLING)?|NHL|BOXEO|NBA|NFL|PFL|MMA)\]\s*", "", value, flags=re.I)
    value = COMPETITION_PREFIX.sub("", value)
    value = FEED_PREFIX.sub("", value)
    # Pipe-delimited provider and broadcaster labels are decorations, not event names.
    value = re.sub(r"\s*\|.*$", "", value)
    value = SOURCE_SUFFIX.sub("", value)
    value = re.sub(r"\s*[—–-]\s*(?:CH|BA|RS|PK)\s*$", "", value, flags=re.I)
    value = re.sub(r"\s*[—–-]\s*Dec\s+\d{1,2}.*$", "", value, flags=re.I)
    # Some feeds append a kickoff time followed by a truncated month label.
    value = re.sub(r"\s*[—–-]\s*\d{1,2}:\d{2}\s*(?:AM|PM)\s*(?:ET|EST|EDT|UTC)?\s+Dec(?:\s+\d{1,2})?\s*$", "", value, flags=re.I)
    value = re.sub(r"\s*\(\d{1,2}:\d{2}\s*(?:AM|PM)(?:\s+[A-Z]{2,4})?\)\s*(?:EST|EDT|ET)?\s*$", "", value, flags=re.I)
    value = re.sub(r"\s*\[[^]]*(?:ET|EST|EDT|UTC)[^]]*\]\s*$", "", value, flags=re.I)
    value = TIME_SUFFIX.sub("", value)
    # Feed channel labels such as "- CH 1" / "- CH 2" follow the kickoff time.
    value = re.sub(r"\s*[—–-]\s*(?:CH|BA|RS|PK)(?:\s*\d+)?\s*$", "", value, flags=re.I)
    value = re.sub(r"\s*[—–-]\s*(?:In Progress|Upcoming|Live Now)\s*$", "", value, flags=re.I)
    value = re.sub(r"^WWE\s+", "", value, flags=re.I)
    value = re.sub(r"(?<=\b)(?:\s+)(?:feed\s*)?\d{1,2}\s*$", "", value, flags=re.I)
    return re.sub(r"\s+", " ", value).strip(" -–—|")

def _sport(group, name):
    text = (group + " " + name).casefold()
    for needle, label in SPORT_ALIASES.items():
        if re.search(r"\b" + re.escape(needle) + r"\b", text):
            return label
    if re.search(r"\b(?:ufc|wwe|mma|boxing|wrestling|pfl|aew)\b", text):
        return "Fighting"
    return "Unclassified"

def _competition(group, name, sport):
    text = (group + " " + name).casefold()
    for label, patterns in COMPETITIONS:
        if any(re.search(pattern, text, re.I) for pattern in patterns):
            return label
    if sport == "Fighting":
        if re.search(r"\bufc\b", text): return "UFC"
        if re.search(r"\bwwe\b", text): return "WWE"
        if re.search(r"\baew\b", text): return "AEW"
        if re.search(r"\bpfl\b", text): return "PFL"
        if re.search(r"\bbox(?:ing|eo)\b", text): return "Boxing"
    return None

def _fixture(name):
    m = re.search(r"(.+?)\s+(?:vs\.?|v\.?|versus)\s+(.+)", name, re.I)
    if not m:
        return None
    def team_key(team):
        team = unicodedata.normalize("NFKD", team).encode("ascii", "ignore").decode("ascii").casefold()
        team = re.sub(r"[^a-z0-9 ]+", " ", team)
        team = re.sub(r"\s+", " ", team).strip()
        team = re.sub(r"\s+\d{1,2}$", "", team)
        # Normalize common German club prefixes before applying team aliases.
        team = re.sub(r"^(?:1\s+)?fc\s+", "", team)
        team = re.sub(r"^vfb\s+", "", team)
        return TEAM_ALIASES.get(team, team)
    a, b = team_key(m.group(1)), team_key(m.group(2))
    if not a or not b or a == b:
        return None
    return tuple(sorted((a, b)))

def event_key(group, name):
    label = event_label(name)
    fixture = _fixture(label)
    if fixture:
        return ("fixture",) + fixture
    normal = re.sub(r"[^a-z0-9]+", " ", label.casefold())
    normal = " ".join(normal.split())
    sport = _sport(group, name)
    return ("named", sport, normal) if normal else None

def event_id(key):
    digest = hashlib.sha1(("x001-event|" + "|".join(key)).encode("utf-8")).hexdigest()[:16]
    return "x001.event." + digest

def _existing_event_folder(group):
    """Return a sport/competition already assigned by arrange_library, if present."""
    prefix = "Events · "
    if not group.casefold().startswith(prefix.casefold()):
        return None, None
    sub = group[len(prefix):].strip()
    if not sub or sub.casefold() == "unclassified":
        return None, None
    sport, sep, competition = sub.partition(" - ")
    return sport.strip(), competition.strip() if sep and competition.strip() else None


def _target_group(members):
    # arrange_library.py has the richer Events-only classifier. Do not let this
    # event-merging pass downgrade a known folder (e.g. Other Sports / Padel) just
    # because this script's smaller alias list cannot independently infer it.
    existing = [_existing_event_folder(group) for _, _, group, _ in members]
    sport = next((s for s, _ in existing if s), None)
    if not sport:
        sports = [_sport(group, name) for _, _, group, name in members]
        sport = next((s for s in sports if s != "Unclassified"), "Unclassified")

    competitions = [_competition(group, name, _sport(group, name))
                    for _, _, group, name in members]
    competition = next((c for c in competitions if c), None)
    if not competition:
        competition = next((c for _, c in existing if c), None)
    if sport == "Unclassified" and competition:
        sport = "Fighting" if competition in ("UFC", "WWE", "AEW", "PFL", "Boxing") else "Football"
    return "Events · " + sport + (" - " + competition if competition else "")

def merge_event_entries(entries):
    clusters = {}
    for index, entry in enumerate(entries):
        attrs, name = split_extinf(entry["extinf"])
        group = attrs.get("group-title", "").strip()
        if not group.casefold().startswith("events"):
            continue
        key = event_key(group, name)
        if key:
            clusters.setdefault(key, []).append((index, attrs, group, name))

    merged_clusters = normalized = 0
    for key, members in clusters.items():
        urls = {(entries[index].get("url") or "").strip() for index, _, _, _ in members
                if (entries[index].get("url") or "").strip().lower().startswith(("http://", "https://"))}
        if len(urls) < 2:
            continue
        merged_clusters += 1
        labels = [event_label(name) for _, _, _, name in members]
        label = sorted(set(labels), key=lambda value: (-len(value), value.casefold()))[0]
        identity = event_id(key)
        target = _target_group(members)
        for index, attrs, _, _ in members:
            attrs["tvg-id"] = identity
            attrs["tvg-name"] = label
            attrs["group-title"] = target
            entries[index]["extinf"] = build_extinf(attrs, label)
            normalized += 1
    return entries, merged_clusters, normalized

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("playlist", nargs="?", default="TV.m3u")
    args = ap.parse_args()
    with open(args.playlist, encoding="utf-8", errors="replace") as f:
        header, entries = parse_m3u(f.read())
    entries, clusters, normalized = merge_event_entries(entries)

    # Event competition folders are assigned by the merge pass, after the
    # arranger's initial sort. Reorder only the event rows here so newly
    # classified Football competitions appear before the generic Football
    # catch-all, while preserving row order within every folder.
    event_groups = []
    for entry in entries:
        attrs, _ = split_extinf(entry["extinf"])
        group = attrs.get("group-title", "").strip()
        if group.casefold().startswith("events") and group not in event_groups:
            event_groups.append(group)
    generic_football = "Events · Football"
    order_changed = False
    if generic_football in event_groups:
        comp_groups = [g for g in event_groups
                       if g.startswith("Events · Football - ")]
        if comp_groups:
            other_groups = [g for g in event_groups
                            if g not in comp_groups and g != generic_football]
            # Keep the existing non-football category order. Place the generic
            # Football catch-all immediately after Other Sports, then list the
            # competition-specific Football folders, with Unclassified last.
            before = [g for g in other_groups
                      if g not in ("Events · Other Sports", "Events · Unclassified")]
            other_sports = (["Events · Other Sports"]
                            if "Events · Other Sports" in event_groups else [])
            after = (["Events · Unclassified"]
                     if "Events · Unclassified" in event_groups else [])
            ordered = before + other_sports + [generic_football] + comp_groups + after
            rank = {g: i for i, g in enumerate(ordered)}
            event_positions = []
            event_entries = []
            for i, entry in enumerate(entries):
                group = split_extinf(entry["extinf"])[0].get("group-title", "").strip()
                if group.casefold().startswith("events"):
                    event_positions.append(i)
                    event_entries.append(entry)
            sorted_event_entries = sorted(
                enumerate(event_entries),
                key=lambda pair: (
                    rank.get(split_extinf(pair[1]["extinf"])[0].get("group-title", "").strip(), 10**6),
                    pair[0]
                )
            )
            sorted_event_entries = [entry for _, entry in sorted_event_entries]
            order_changed = sorted_event_entries != event_entries
            for position, entry in zip(event_positions, sorted_event_entries):
                entries[position] = entry

    if not clusters and not order_changed:
        print("No duplicate event clusters or folder-order changes; playlist unchanged.")
        return
    lines = [header]
    for entry in entries:
        lines.append(entry["extinf"])
        lines.extend(entry["opts"])
        if entry.get("url"):
            lines.append(entry["url"])
    with open(args.playlist, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print(f"Duplicate event clusters merged: {clusters}")
    print(f"Event stream entries assigned a shared identity: {normalized}")

if __name__ == "__main__":
    main()

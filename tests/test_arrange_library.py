#!/usr/bin/env python3
"""Unit tests for scripts/arrange_library.py (stdlib only, no pytest needed).

Run from the repo root:
    python -m unittest discover -s tests -v
"""
import contextlib
import importlib.util
import io
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_spec = importlib.util.spec_from_file_location(
    "arrange_library", os.path.join(REPO, "scripts", "arrange_library.py"))
al = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(al)

NO_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "no-such-settings.csv")  # plain rules only
MAP = os.path.join(REPO, "scripts", "arrange_map.csv")
LAYOUT = os.path.join(REPO, "scripts", "arrange_layout.csv")


class RulesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = al.load_rules(MAP)

    def map(self, source, group, name=""):
        return al.map_group(self.rules, source, group, name)

    def test_radio_beats_country(self):
        # 'MALAYSIA AUDIO🇲🇾' must not fall into the Malaysia folder
        self.assertEqual(self.map("MYTV.m3u", "MALAYSIA AUDIO🇲🇾"), "Music & Radio")
        self.assertEqual(self.map("MYTV.m3u", "SINGAPURA AUDIO🇸🇬"), "Music & Radio")
        self.assertEqual(self.map("MYTV.m3u", "ASTRO AUDIO"), "Music & Radio")

    def test_countries_and_blocks(self):
        self.assertEqual(self.map("MYTV.m3u", "MALAYSIA🇲🇾"), "Malaysia TV")
        self.assertEqual(self.map("MYTV.m3u", "SOOKA"), "Malaysia TV · Sooka")
        self.assertEqual(self.map("MYTV.m3u", "INDONESIA🇮🇩"), "Indonesia TV")
        self.assertEqual(self.map("MYTV.m3u", "CHINESE"), "Chinese")
        self.assertEqual(self.map("MYTV.m3u", "INDIAN"), "Indian")
        self.assertEqual(self.map("MYTV.m3u", "DOCUMENTARY"), "Documentary & Science")

    def test_pass_through_and_drop(self):
        # Pluto TV US categories join the shared genre folders
        self.assertEqual(self.map("ip8.m3u", "Pluto TV US · Movies"), "Movies & Series")
        self.assertEqual(self.map("ip8.m3u", "Pluto TV US · News & Weather"), "News")
        self.assertEqual(self.map("ip8.m3u", "Pluto TV US · En Español"), "Spanish-language")
        self.assertEqual(self.map("ip8.m3u", "Pluto TV US · Something New"), "Entertainment")
        self.assertEqual(self.map("ip7.m3u", "FootOnSat · 10/12 22:30 | A vs B"), al.MATCH)
        self.assertEqual(self.map("ip4.m3u", "1 Pix Media"), al.DROP)
        self.assertEqual(self.map("MYTV.m3u", ""), al.DROP)
        # Astro's Self Service channel is blocked from every list, under any group
        self.assertEqual(self.map("ip10.m3u", "Astro", "200 SELF SERVICE"), al.DROP)
        self.assertEqual(self.map("MYTV.m3u", "MALAYSIA🇲🇾", "Astro Self Service"), al.DROP)
        self.assertNotEqual(self.map("ip10.m3u", "Astro", "Astro Ria"), al.DROP)
        self.assertEqual(self.map("ip10.m3u", "Live Events", "Astro 5128"), al.DROP)
        self.assertEqual(self.map("ip9.m3u", "Test Centre", "TEST CENTRE 14 (5128-sat)"), al.DROP)
        self.assertNotEqual(self.map("ip10.m3u", "Live Events", "Astro 5129"), al.DROP)

    def test_events_sources(self):
        self.assertEqual(self.map("ip3.m3u", "UEFA Champions League"), "Events")
        self.assertEqual(self.map("ip4.m3u", "SOCCER RS"), "Events")
        self.assertEqual(self.map("ip6.m3u", "NCAA Men"), "Events")

    def test_malaysian_sports_channels_stay_in_malaysia(self):
        self.assertEqual(self.map("MYTV.m3u", "SPORTS", "Astro Arena"), "Malaysia TV")
        self.assertEqual(self.map("MYTV.m3u", "SPORTS", "BEIN SPORTS 3"), "Sports")
        self.assertEqual(self.map("MYTV.m3u", "SPORTS", "Unifi Sports"), "Malaysia TV")
        self.assertEqual(self.map("ip11.m3u", "SPORTS", "Astro Premier League 3"), "Malaysia TV")

    def test_curated_malaysia_alternates_use_the_shared_lineup(self):
        self.assertEqual(al.LINEUP.match("Malaysia_Alt.m3u", "Malaysia", "TV3"), "TV3")
        self.assertEqual(al.LINEUP.match("Malaysia_Alt.m3u", "Malaysia", "Didik TV"), "Didik TV")
        self.assertEqual(al.LINEUP.match("Malaysia_Alt.m3u", "Malaysia", "Dewan Rakyat"), "Dewan Rakyat")
        self.assertEqual(al.LINEUP.match("Malaysia_Alt.m3u", "Malaysia", "TV IKIM"), "TV IKIM")

    def test_unknown_group_falls_through(self):
        self.assertIsNone(self.map("MYTV.m3u", "Something Else"))


class MatchRowNameTest(unittest.TestCase):
    def test_match_first_then_channel_then_time(self):
        self.assertEqual(al.match_row_name("FootOnSat · 11/12 03:00 | AC Milan vs Sunderland", "NL | HBO MAX SPORT 1"),
                         "AC Milan vs Sunderland | NL | HBO MAX SPORT 1 (11/12 03:00)")

    def test_group_without_time(self):
        self.assertEqual(al.match_row_name("FootOnSat · A vs B", "Chan"), "A vs B | Chan")


class GuessFolderTest(unittest.TestCase):
    """Groups with no rule: placed by the group's words, then the channel's name."""

    def test_group_words_first(self):
        self.assertEqual(al.guess_folder("MALAYSIA RADIO", "Era FM"), "Music & Radio")
        self.assertEqual(al.guess_folder("Berita", "TV9"), "News")
        self.assertEqual(al.guess_folder("MALAYSIA🇲🇾", "TV3"), "Malaysia TV")
        self.assertEqual(al.guess_folder("INDONESIA", "RCTI"), "Indonesia TV")
        self.assertEqual(al.guess_folder("Kids Zone", "Some Toon"), "Kids")
        self.assertEqual(al.guess_folder("Live Events", "Anything"), "Events")
        self.assertEqual(al.guess_folder("USA", "WABC"), "International")
        self.assertEqual(al.guess_folder("TAMIL", "Kalaignar"), "Indian")
        self.assertEqual(al.guess_folder("Hong Kong", "TVB Jade"), "Chinese")
        self.assertEqual(al.guess_folder("Documentaries", "Planet X"), "Documentary & Science")
        self.assertEqual(al.guess_folder("Canales en Español", "Telemundo"), "Spanish-language")
        self.assertEqual(al.guess_folder("AEW Wrestling", "AEW Dynamite"), "Events")
        self.assertEqual(al.guess_folder("SOCCER RS", "A - B"), "Events")
        self.assertEqual(al.guess_folder("SPORTS", "Astro Arena"), "Sports")  # channels, not matches

    def test_then_the_name(self):
        self.assertEqual(al.guess_folder("VIP", "Minnesota Vikings vs New England Patriots"), "Events")
        self.assertEqual(al.guess_folder("VIP", "CNN International"), "News")
        self.assertEqual(al.guess_folder("VIP", "beIN Sports 1"), "Sports")
        self.assertEqual(al.guess_folder("VIP", "HBO Signature"), "Movies & Series")
        self.assertEqual(al.guess_folder("VIP", "Nick Jr"), "Kids")
        self.assertEqual(al.guess_folder("VIP", "Hot FM"), "Music & Radio")
        self.assertEqual(al.guess_folder("VIP", "TV Al Hijrah"), "Religion & Lifestyle")

    def test_whole_words_only(self):
        # "hits" inside "White", "fm" inside "Fmovies", "dw" inside "Dwayne": no hits
        self.assertIsNone(al.guess_folder("VIP", "White Channel"))
        self.assertIsNone(al.guess_folder("VIP", "Fmovies Plus"))
        self.assertIsNone(al.guess_folder("VIP", "Dwayne TV"))

    def test_no_idea(self):
        self.assertIsNone(al.guess_folder("Group 7", "Channel 42"))


class GenrePullTest(unittest.TestCase):
    """Channels in country/language folders whose names plainly name a genre."""

    def test_plain_genre_names_move(self):
        self.assertEqual(al.genre_pull("Fox Sports 1"), "Sports")
        self.assertEqual(al.genre_pull("Sky Sports Premier League"), "Sports")
        self.assertEqual(al.genre_pull("Bloomberg"), "News")
        self.assertEqual(al.genre_pull("PHOENIX INFO NEWS"), "News")
        self.assertEqual(al.genre_pull("Cinemax Hits"), "Movies & Series")
        self.assertEqual(al.genre_pull("CELESTIAL MOVIES"), "Movies & Series")
        self.assertEqual(al.genre_pull("Cartoon Network"), "Kids")
        self.assertEqual(al.genre_pull("SUN MUSIC"), "Music & Radio")

    def test_joined_words(self):
        self.assertEqual(al.genre_pull("News24 World"), "News")
        self.assertEqual(al.genre_pull("INEWS"), "News")
        self.assertEqual(al.genre_pull("SportsNet New York"), "Sports")

    def test_general_channels_stay(self):
        for name in ("TV3", "Drama Hebat", "Filem Mantap", "AL HIJRAH", "8TV", "ASTRO RIA", "ABC"):
            self.assertIsNone(al.genre_pull(name), name)


class EventSubTest(unittest.TestCase):
    def test_source_and_competition_metadata_classify_events(self):
        self.assertEqual(al.event_sub("UEFA Champions League", "A vs B"), "Events · Football")
        self.assertEqual(al.event_sub("NBA RS", "A vs B"), "Events · Basketball")
        self.assertEqual(al.event_sub("NFL RS", "Vikings vs Patriots"), "Events · American Football")
        self.assertEqual(al.event_sub("NHL RS", "A vs B"), "Events · Ice Hockey")
        self.assertEqual(al.event_sub("", "AEW Dynamite"), "Events · Fighting")
        self.assertEqual(al.event_sub("NCAA Men", "BYU vs Utah"), "Events · Basketball")
        self.assertEqual(al.event_sub("Cricket BBL", "Team A vs Team B"), "Events · Cricket")
        self.assertEqual(al.event_sub("Next Gen ATP Finals", "Round Robin"), "Events · Tennis")
        self.assertEqual(al.event_sub("FIH Pro League", "Team A vs Team B"), "Events · Field Hockey")
        self.assertEqual(al.event_sub("Darts", "PDC World Championship"), "Events · Darts")
        self.assertEqual(al.event_sub("Golf", "Mauritius Open"), "Events · Golf")
        self.assertEqual(al.event_sub("", "Monaco Grand Prix"), "Events · Motorsport")
        # Real-world unmatched samples: distinguish hockey, handball, padel,
        # snooker and ONE Friday Fights from football fixtures.
        self.assertEqual(al.event_sub("", "[Sweden HockeyAllsvenskan] AIK vs Sodertalje"),
                         "Events · Ice Hockey")
        self.assertEqual(al.event_sub("", "[Handball EHF Euro Women] Montenegro W vs Spain W"),
                         "Events · Other Sports")
        self.assertEqual(al.event_sub("", "[Premier Padel] Barcelona Finals"),
                         "Events · Other Sports")
        self.assertEqual(al.event_sub("", "[SCO 1] Aberdeen vs Falkirk"),
                         "Events · Football")
        self.assertEqual(al.event_sub("", "[BEL 1] Antwerp vs RAAL La Louvière"),
                         "Events · Football")
        self.assertEqual(al.event_sub("", "[GRE 1] Aris vs Iraklis"),
                         "Events · Football")
        self.assertEqual(al.event_sub("", "[Saudi Pro League] Al-Nassr vs Al-Shabab"),
                         "Events · Football")
        self.assertEqual(al.event_sub("", "[Spanish Liga F Women] Alaves W vs Real Madrid W"),
                         "Events · Football")
        self.assertEqual(al.event_sub("", "[Snooker] Snooker Shoot-Out"),
                         "Events · Other Sports")
        self.assertEqual(al.event_sub("", "ONE Friday Fights 182 Dedduanglek vs Dotsenko"),
                         "Events · Fighting")
        # Explicit competition labels from the current Unclassified audit.
        for label in ("[NED W KNVB CUP]", "[ITA 2]", "[ESP 2]", "[FRA 2]",
                      "[ENG 4]", "[GER 2]", "[TUR 1]", "[ENG W FA]",
                      "[Czech Chance Liga]", "[German 3 liga]",
                      "[Poland Ekstraklasa]", "[India ISL League]",
                      "[Belgium Pro League]", "[Belgium Challenger Pro League]",
                      "[CAF Confederation Cup]", "[NED 1]", "[SCO 2]",
                      "[FRA W 1]", "[AUT 1]", "[POR 1]", "[Liga Nacional]",
                      "[France Premiere Ligue Women]", "[FIFA Intercontinental Cup]",
                      "[Slovakia Nike liga]", "[Israel Ligat ha'Al]",
                      "[Switzerland Challenge League]", "[Denmark Cup]",
                      "[Primera División]"):
            with self.subTest(label=label):
                self.assertEqual(al.event_sub("", label + " Team A vs Team B"),
                                 "Events · Football")

    def test_footsat_group_is_authoritative(self):
        self.assertEqual(al.event_sub("FootOnSat · 12/12 20:00 | Team A vs Team B", "Sky Sports 1"),
                         "Events · Football")

    def test_unknown_event_is_unclassified(self):
        self.assertEqual(al.event_sub("Live Events", "Lakers vs Celtics"), "Events · Unclassified")


class PlaylistParserTest(unittest.TestCase):
    def test_wrapped_user_agent_does_not_become_stream_url(self):
        raw = (
            "#EXTM3U\n"
            '#EXTINF:-1 group-title="KIDS",ASTRO CERIA\n'
            "#EXTVLCOPT:http-user-agent=Mozilla/5.0 Chrome/\n"
            "134.0 Mobile Safari/537.36\n"
            "https://example.test/live.m3u8\n"
        )
        _, entries = al.parse_m3u(raw)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["url"], "https://example.test/live.m3u8")
        self.assertEqual(
            entries[0]["opts"],
            ["#EXTVLCOPT:http-user-agent=Mozilla/5.0 Chrome/134.0 Mobile Safari/537.36"],
        )

    def test_non_url_data_is_not_accepted_as_stream_url(self):
        raw = (
            "#EXTM3U\n"
            '#EXTINF:-1 group-title="KIDS",Broken Channel\n'
            "not-a-stream-url\n"
            "https://example.test/valid.m3u8\n"
        )
        _, entries = al.parse_m3u(raw)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["url"], "https://example.test/valid.m3u8")
        self.assertIn("# SOURCE-ANOMALY-DATA: not-a-stream-url", entries[0]["opts"])


class HelpersTest(unittest.TestCase):
    def test_stream_key_folds_video_variant(self):
        self.assertEqual(al.stream_key("https://h/l/T/video/index.m3u8|User-Agent=x"),
                         al.stream_key("https://h/l/T/index.m3u8"))
        self.assertNotEqual(al.stream_key("https://h/l/A/index.m3u8"),
                            al.stream_key("https://h/l/B/index.m3u8"))

    def test_shown_name_drops_720p(self):
        self.assertEqual(al.shown_name("CBS Sports HQ (720p)"), "CBS Sports HQ")
        self.assertEqual(al.shown_name("Channel 8 (Singapore) (720P) "), "Channel 8 (Singapore)")
        self.assertEqual(al.shown_name("Fox Weather (1080p)"), "Fox Weather (1080p)")

    def test_same_name_rows_get_one_spelling_and_guide_id(self):
        rows = [("Entertainment", "", "BUZZR", {"tvg-id": "Buzzr.us@SD"}, [], "https://a/1"),
                ("Entertainment", "", "Buzzr", {"tvg-id": "BUZZR.Stream.us2"}, [], "https://b/2"),
                ("Entertainment", "", "Buzzr", {}, [], "https://c/3"),
                ("Kids", "", "Buzzr", {"tvg-id": "other"}, [], "https://d/4")]
        out = al.unify_same_name(rows)
        self.assertEqual([r[2] for r in out[:3]], ["Buzzr"] * 3)
        # ids tie 1-1: the first listed wins
        self.assertEqual({r[3]["tvg-id"] for r in out[:3]}, {"Buzzr.us@SD"})
        self.assertEqual(out[3][3]["tvg-id"], "other")  # another folder is left alone

    def test_link_key_strips_headers_and_ports(self):
        self.assertEqual(al.link_key("http://h.com:80/a.m3u8|User-Agent=X"),
                         "h.com/a.m3u8")
        self.assertEqual(al.link_key("https://H.com/a.m3u8?tok=1"),
                         "h.com/a.m3u8?tok=1")
        self.assertEqual(al.link_key("http://localhost/ch/559148_"),
                         "localhost/ch/559148_")

    def test_metadata_score_prefers_full_rows(self):
        self.assertGreater(
            al.metadata_score("TV1 (Malaysia) (1080p)", {"tvg-id": "a", "tvg-logo": "b"}),
            al.metadata_score("TV1", {}))


class CanonicalMalaysiaNameTest(unittest.TestCase):
    def test_malaysia_channel_aliases_are_canonical(self):
        cases = {
            "AL HIJRAH": "TV AlHijrah",
            "114 TV Alhijrah": "TV AlHijrah",
            "TV Sarawak": "TVS",
            "122 TVS Sarawak": "TVS",
            "TV Sarawak (TVS)": "TVS",
            "TV Sarawak+ (TVS+)": "TVS+",
            "146 Okey HD": "TV Okey",
            "TV Okey (RTMKLIK)": "TV Okey",
            "603 TUTOR TV SMK": "Astro Tutor TV",
            "Astro Golf Plus": "Astro Golf+",
            "Astro Sports Plus/Tennis 2 (L/E) (A)": "Astro Tennis 2",
            "Astro Premier League": "Astro Premier League",
            "Astro Premier League 1": "Astro Premier League",
            "Astro Arena Bola": "Astro Arena Bola",
            "Astro Arena Bola 1": "Astro Arena Bola",
            "106 Astro Oasis": "Astro Oasis",
            "113 TV6": "TV6",
            "ASTRO GOLF": "Astro Golf",
            "Astro Golf+ (L/E)": "Astro Golf+",
            "Astro Arena Bola 3 (L/E)": "Astro Arena Bola 3",
            "Astro Arena Bola 4 (L/E)": "Astro Arena Bola 4",
            "ASTRO FAM TIME": "Astro FAM Time",
            "ASTRO SHOWTIME": "Astro Showtime",
            "ASTRO SPORTS UHD": "Astro Sports UHD",
            "Oh My Ceria!": "Oh My Ceria!",
            "Astro 30 Feed 2": "Astro 30",
            "beIN SPORTS": "beIN SPORTS 1",
            "beIN SPORTS 1 (Malaysia Feed 3)": "beIN SPORTS 1",
            "beIN SPORTS 2 (Malaysia Feed 1)": "beIN SPORTS 2",
            "Berita RTM/RTM World (ASTRO)": "Berita RTM",
        }
        for original, expected in cases.items():
            with self.subTest(original=original):
                self.assertEqual(al.canonical_malaysia_name(original), expected)


class MainIntegrationTest(unittest.TestCase):
    """Run main() over fixture files using the real arrange_map.csv."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def _write(self, name, content):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path

    def _entry(self, group, name, url, extra=""):
        return f'#EXTINF:-1 {extra}group-title="{group}",{name}\n{url}\n'

    @staticmethod
    def _read(path):
        with open(path, encoding="utf-8") as f:
            return f.read()

    def _run(self, *args):
        """Run main() with these command-line arguments, output silenced."""
        old = sys.argv
        sys.argv = ["arrange_library.py", *args]
        try:
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                al.main()
        finally:
            sys.argv = old

    def _assert_refused(self, *args):
        """main() must stop with a failing exit status."""
        with self.assertRaises(SystemExit) as cm:
            self._run(*args)
        self.assertNotIn(cm.exception.code, (0, None))

    def test_manual_events_override_still_runs_sport_classifier(self):
        playlist = self._write("ip2.m3u8", "#EXTM3U\n"
            + self._entry("Live Events", "[Premier Padel] Barcelona Finals",
                          "http://x/padel.m3u8"))
        overrides = self._write("overrides.csv",
            "link,name,folder\n"
            "x/padel.m3u8,[Premier Padel] Barcelona Finals,Events\n")
        out = os.path.join(self.dir, "TV.m3u")
        self._run("--map", MAP, "--layout", NO_FILE, "--overrides", overrides, "--out", out, "--min-channels", "1", playlist)
        text = self._read(out)
        self.assertIn('group-title="Events · Other Sports"', text)
        self.assertNotIn('group-title="Events · Unclassified"', text)

    def test_arrangement(self):
        my = self._write("MYTV.m3u", "#EXTM3U\n"
            + self._entry("MALAYSIA🇲🇾", "TV1", "http://x/tv1.m3u8")
            + self._entry("MALAYSIA AUDIO🇲🇾", "HITZ FM", "http://x/fm.m3u8")
            + self._entry("MOVIES", "Zebra Film", "http://x/z.m3u8")
            + self._entry("MOVIES", "Alpha Film", "http://x/a.m3u8"))
        pl = self._write("playlist.m3u", "#EXTM3U\n"
            + self._entry("General", "TV1 (Malaysia) (1080p)", "http://x/tv1.m3u8",
                          extra='tvg-id="TV1.my" tvg-logo="http://logo" ')
            + self._entry("General", "TV1", "http://x/tv1.m3u8",
                          extra='tvg-id="TV1.my" tvg-logo="http://logo" '))
        ip2 = self._write("ip2.m3u8", "#EXTM3U\n"
            + self._entry("TV", "ABC News Live", "http://x/abc.m3u8")
            + self._entry("TV", "HBO", "http://x/hbo.m3u8")
            + self._entry("Live Events", "Team A vs Team B", "http://x/ev.m3u8"))
        ip4 = self._write("ip4.m3u", "#EXTM3U\n"
            + self._entry("1 Pix Media", "Brought to you by 1 Pix Media", "http://x/ad.m3u8")
            + self._entry("NBA RS", "Lakers vs Celtics", "http://x/nba.m3u8"))
        ip8 = self._write("ip8.m3u", "#EXTM3U\n"
            + self._entry("Pluto TV US · Movies", "00s Replay", "http://x/pluto.m3u8"))
        ip7 = self._write("ip7.m3u", "#EXTM3U\n"
            + self._entry("FootOnSat · 10/12 22:30 | A vs B", "Chan", "http://x/ch.m3u8")
            + self._entry("FootOnSat · 11/12 00:45 | C vs D", "Chan", "http://x/ch.m3u8"))
        out = os.path.join(self.dir, "TV.m3u")

        self._run("--map", MAP, "--layout", NO_FILE, "--overrides", NO_FILE, "--out", out, "--min-channels", "5", my, pl, ip2, ip4, ip8, ip7, out)  # the output among inputs: must be skipped

        text = self._read(out)
        groups = [l.split('group-title="', 1)[1].split('"', 1)[0]
                  for l in text.splitlines() if l.startswith("#EXTINF")]

        # one home per row, in sidebar order
        self.assertEqual(groups, [
            "Malaysia TV",                 # TV1 (one row: the repeat with the best metadata)
            "News",                        # ABC News Live: a news name leaves International
            "Events · Basketball",         # NBA RS
            "Events · Football",           # FootOnSat: A vs B | Chan (10/12 22:30)
            "Events · Football",           # FootOnSat: C vs D | Chan (11/12 00:45)
            "Events · Unclassified",       # Live Events with no sport words
            "Movies & Series",             # 00s Replay (Pluto TV US · Movies), then A–Z
            "Movies & Series",             # Alpha Film
            "Movies & Series",             # Zebra Film
            "Music & Radio",               # HITZ FM
            "International",               # HBO
        ])

        # A–Z inside the folder
        self.assertLess(text.index(",Alpha Film"), text.index(",Zebra Film"))
        # same link + same name: one row, and the metadata-rich repeat won
        self.assertEqual(text.count(",TV1\n"), 1)
        self.assertIn('tvg-id="TV1.my" tvg-logo="http://logo" group-title="Malaysia TV" x-src="TV.m3u",TV1\n', text)
        # every row names the list it came from
        self.assertIn('group-title="News" x-src="ip2.m3u8",ABC News Live', text)
        self.assertEqual(text.count(' x-src="'), text.count("#EXTINF"))
        # confirmed TV1 aliases share one identity; identical URL + canonical name is deduplicated
        self.assertNotIn(",TV1 (Malaysia) (1080p)\n", text)
        self.assertEqual(text.count("http://x/tv1.m3u8"), 1)
        # watermark row dropped, its URL gone
        self.assertNotIn("Brought to you by", text)
        self.assertNotIn("http://x/ad.m3u8", text)
        # the match guide: one row per channel per match, the match in the name
        self.assertEqual(text.count("http://x/ch.m3u8"), 2)
        self.assertIn(",A vs B | Chan (10/12 22:30)\n", text)
        self.assertIn(",C vs D | Chan (11/12 00:45)\n", text)
        self.assertNotIn("FootOnSat", text)

    def test_links_keep_the_channel_their_list_names_and_variants_fold(self):
        rdq = "https://caonima.898757.xyz/l/_RDQVlllAbO5Fr7dbnErXnBW8huomKGHCi3a9e4opr-bujUFzABbGvgExeDMcuqf"
        my = self._write("MYTV.m3u", "#EXTM3U\n"
            + self._entry("MALAYSIA🇲🇾", "ASTRO RIA", rdq + "/index.m3u8")
            + self._entry("MALAYSIA🇲🇾", "ASTRO PRIMA", "http://x/prima/index.m3u8"))
        ip11 = self._write("ip11.m3u", "#EXTM3U\n"
            + self._entry("HOT CHANNEL", "104 Ria HD (Not 24H)", rdq + "/video/index.m3u8")
            + self._entry("HOT CHANNEL", "105 Prima HD (Not 24H)", "http://x/prima/video/index.m3u8"))
        out = os.path.join(self.dir, "TV.m3u")
        self._run("--map", MAP, "--layout", NO_FILE, "--overrides", NO_FILE, "--out", out,
                  "--min-channels", "1", my, ip11)
        rows = [l for l in self._read(out).splitlines() if l.startswith("#EXTINF")]
        names = [r.rsplit(",", 1)[1] for r in rows]
        # the stream its lists call Ria stays Ria: no link is renamed to another channel
        self.assertEqual(sorted(names), ["Astro Prima", "Astro Ria"])
        # index.m3u8 and video/index.m3u8 of one stream are one link
        self.assertEqual(len(rows), 2)

    def test_dropped_repeat_keeps_its_drm_keys(self):
        url = "https://linearjitp-playback.astro.com.my/dash-wv/linear/911/default_primary.mpd"
        my = self._write("MYTV.m3u", "#EXTM3U\n"
            '#EXTINF:-1 group-title="MALAYSIA🇲🇾",8TV\n'
            "#KODIPROP:inputstream.adaptive.license_type=org.w3.clearkey\n"
            '#KODIPROP:inputstream.adaptive.license_key={"0cb7":"11da"}\n' + url + "\n")
        # the same link again with richer metadata (wins the dedupe) but no keys
        ip11 = self._write("ip11.m3u", "#EXTM3U\n"
            '#EXTINF:-1 tvg-id="8TV" tvg-name="8TV" ch-number="148" group-title="MALAYSIA",148 8TV SD\n'
            "#EXTVLCOPT:http-user-agent=UA\n" + url + "\n")
        out = os.path.join(self.dir, "TV.m3u")
        self._run("--map", MAP, "--layout", NO_FILE, "--overrides", NO_FILE, "--out", out,
                  "--min-channels", "1", my, ip11)
        text = self._read(out)
        self.assertEqual(text.count(url), 1)
        self.assertIn('license_key={"0cb7":"11da"}', text)
        self.assertIn("license_type=org.w3.clearkey", text)

    def test_arrange_names_renames_a_channel(self):
        src = self._write("ip2.m3u8", "#EXTM3U\n"
            '#EXTINF:-1 group-title="TV",AccuWeather NOW\nhttps://a/acc.m3u8\n'
            '#EXTINF:-1 group-title="TV",Other\nhttps://a/other.m3u8\n')
        names = self._write("names.csv", "name,new name\naccuweather now,AccuWeather\n")
        out = os.path.join(self.dir, "TV.m3u")
        self._run("--map", MAP, "--layout", NO_FILE, "--overrides", NO_FILE, "--names", names,
                  "--out", out, "--min-channels", "1", src)
        text = self._read(out)
        self.assertIn(",AccuWeather\n", text)
        self.assertNotIn("AccuWeather NOW", text)
        self.assertIn(",Other\n", text)

    def test_malaysia_review_rows_are_quarantined_or_reclassified(self):
        playlist = self._write("ip10.m3u", "#EXTM3U\n"
            + self._entry("PPV", "795 Astro First (PPV)",
                          "https://linearjitp-playback.astro.com.my/dash-wv/linear/5601/default_primary.mpd")
            + self._entry("PPV", "808 Astro First (PPV)", "https://unknown.test/first.mpd")
            + self._entry("Sports", "807 beIN SPORTS 3 AU", "https://au.test/bein3.m3u8")
            + self._entry("Malaysia", "Awesome TV (Redirect to YouTube/Not reachable for Tivimate users)",
                          "https://www.youtube.com/watch?v=example")
            + self._entry("Malaysia", "Remember! This category is under long maintenance! Please be patient!",
                          "https://example.test/notice.m3u8"))
        out = os.path.join(self.dir, "TV.m3u")
        self._run("--map", MAP, "--layout", LAYOUT, "--overrides", NO_FILE, "--out", out, "--min-channels", "1", playlist)

        text = self._read(out)
        self.assertIn(",Astro Event CH1\n", text)
        self.assertIn('group-title="Other" x-src="ip10.m3u",Unverified - Astro First (PPV)', text)
        self.assertIn('group-title="Sports · General" x-src="ip10.m3u",beIN SPORTS 3 AU', text)
        self.assertNotIn("youtube.com/watch", text)
        self.assertNotIn("notice.m3u8", text)

    def test_verified_link_on_quarantined_host_keeps_its_channel(self):
        playlist = self._write("ip9.m3u", "#EXTM3U\n"
            + self._entry("Malaysia", "8TV (八度空间) (B)", "http://31.43.191.125:8080/VIP0/abc/1")
            + self._entry("Indonesia", "Indosiar (D)", "http://31.43.191.125:8080/VIP0/abc/2"))
        verified = self._write("verified.csv", "link,channel\n31.43.191.125:8080/VIP0/abc/1,8TV\n")
        out = os.path.join(self.dir, "TV.m3u")
        old = sys.argv
        sys.argv = ["arrange_library.py", "--map", MAP, "--layout", LAYOUT, "--overrides", NO_FILE,
                    "--verified", verified, "--out", out, "--min-channels", "1", playlist]
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                al.main()
        finally:
            sys.argv = old
        with open(out, encoding="utf-8") as f:
            text = f.read()
        self.assertRegex(text, r'group-title="Malaysia"[^\n]*,8TV\nhttp://31\.43\.191\.125:8080/VIP0/abc/1')  # checked
        self.assertIn(',Unverified - Indosiar (D)\n', text)                       # same host, unchecked

    def test_quarantined_astro_links_join_their_channel(self):
        playlist = self._write("ip9.m3u", "#EXTM3U\n"
            + self._entry("Malaysia", "Astro Ria (B)", "https://tv.cloudcdn.me/live.ts?channelId=1")
            + self._entry("Malaysia", "Astro Ria", "https://astro.test/ria.mpd")
            + self._entry("Indonesia", "Indosiar (D)", "https://tv.cloudcdn.me/live.ts?channelId=2")
            + self._entry("Sports", "SPOTV2 (B)", "https://tv.cloudcdn.me/live.ts?channelId=4")
            + self._entry("Sports", "TEST CENTRE 10 (skysp-4k1)", "https://tv.cloudcdn.me/live.ts?channelId=5"))
        ppv = self._write("ip10.m3u", "#EXTM3U\n"
            + self._entry("PPV", "808 Astro First (PPV)", "https://tv.cloudcdn.me/live.ts?channelId=3"))
        out = os.path.join(self.dir, "TV.m3u")
        old = sys.argv
        sys.argv = ["arrange_library.py", "--map", MAP, "--layout", LAYOUT, "--overrides", NO_FILE,
                    "--out", out, "--min-channels", "1", playlist, ppv]
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                al.main()
        finally:
            sys.argv = old
        with open(out, encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(text.count('group-title="Malaysia" x-src="TV.m3u"'), 2)  # both Ria links, one channel
        self.assertEqual(text.count(",Astro Ria\n"), 2)
        self.assertIn(',Unverified - Indosiar (D)\n', text)                  # not a known channel
        self.assertIn(',Unverified - TEST CENTRE 10 (skysp-4k1)\n', text)
        self.assertRegex(text, r'group-title="Sports · General"[^\n]*,SPOTV2\n')  # known: rescued
        self.assertIn('group-title="Other" x-src="ip10.m3u",Unverified - Astro First (PPV)', text)

    def test_brunei_rtb_channels_leave_malaysia(self):
        playlist = self._write("ip11.m3u", "#EXTM3U\n"
            + self._entry(" MALAYSIA", "337 RTB Sukmaindera", "https://brunei.test/sukma.m3u8")
            + self._entry(" MALAYSIA", "338 RTB Aneka", "https://brunei.test/aneka.m3u8"))
        out = os.path.join(self.dir, "TV.m3u")
        self._run("--map", MAP, "--layout", LAYOUT, "--overrides", NO_FILE, "--out", out, "--min-channels", "1", playlist)
        text = self._read(out)
        self.assertIn('group-title="Singapore & Brunei"', text)
        self.assertIn(",337 RTB Sukmaindera\n", text)
        self.assertIn(",338 RTB Aneka\n", text)

    def test_ip11_rtm_numbered_feeds_use_canonical_names(self):
        ip11 = self._write("ip11.m3u", "#EXTM3U\n"
            + self._entry(" MALAYSIA", "101 TV1 HD", "http://x/tv1.mpd")
            + self._entry(" MALAYSIA", "102 TV2 A", "http://x/tv2-a.mpd")
            + self._entry(" MALAYSIA", "102 TV2 B", "http://x/tv2-b.mpd"))
        out = os.path.join(self.dir, "TV.m3u")
        self._run("--map", MAP, "--layout", NO_FILE, "--overrides", NO_FILE, "--out", out, "--min-channels", "1", ip11)

        text = self._read(out)
        self.assertEqual(text.count(",TV1\n"), 1)
        self.assertEqual(text.count(",TV2\n"), 2)
        self.assertIn("http://x/tv1.mpd", text)
        self.assertIn("http://x/tv2-a.mpd", text)
        self.assertIn("http://x/tv2-b.mpd", text)
        self.assertNotRegex(text, r",102 TV2 [AB]\n|,101 TV1 HD\n")

    def test_unmapped_list_shown_under_other(self):
        my = self._write("MYTV.m3u", "#EXTM3U\n"
            + "".join(self._entry("MALAYSIA🇲🇾", f"Ch {i}", f"http://x/{i}.m3u8") for i in range(5)))
        new = self._write("ip9.m3u", "#EXTM3U\n"
            + self._entry("BRAND NEW GROUP", "Fresh TV", "http://y/fresh.m3u8"))
        out = os.path.join(self.dir, "TV.m3u")
        self._run("--map", MAP, "--layout", NO_FILE, "--overrides", NO_FILE, "--out", out, "--min-channels", "5", my, new)
        text = self._read(out)
        self.assertIn('group-title="Other" x-src="ip9.m3u",Fresh TV\nhttp://y/fresh.m3u8', text)
        # Other remains the single miscellaneous folder and comes last in the sidebar
        self.assertGreater(text.index('group-title="Other"'), text.rindex("Malaysia TV"))

    def test_only_the_output_as_input_refused(self):
        out = os.path.join(self.dir, "TV.m3u")
        self._write("TV.m3u", "#EXTM3U\n#EXTINF:-1,Old\nhttp://old\n")
        self._assert_refused("--map", MAP, "--layout", NO_FILE, "--overrides", NO_FILE, "--out", out, out)

    def test_too_few_channels_refused(self):
        tiny = self._write("MYTV.m3u", "#EXTM3U\n"
            + self._entry("MALAYSIA🇲🇾", "A", "http://x/a"))
        out = os.path.join(self.dir, "TV.m3u")
        self._write("TV.m3u", "#EXTM3U\n#EXTINF:-1,Old\nhttp://old\n")
        self._assert_refused("--map", MAP, "--layout", NO_FILE, "--overrides", NO_FILE, "--out", out, tiny)
        self.assertIn("http://old", self._read(out))


class LineupTest(unittest.TestCase):
    """malaysia_lineup.csv: real source labels -> one channel each, in Astro's order."""

    def test_labels_match_their_channel(self):
        cases = {
            ("ip11.m3u", "SPORTS", "801 Arena HD"): "Astro Arena",
            ("ip11.m3u", "SPORTS", "802 Stadium HD"): "Stadium Astro",
            ("ip11.m3u", "SPORTS", "811 Premier League HD (Not 24H)"): "Astro Premier League",
            ("ip11.m3u", "SPORTS", "832 Cricket HD"): "Cricbuzz",
            ("ip11.m3u", "HOT CHANNEL", "104 Ria HD (Not 24H)"): "Astro Ria",
            ("ip11.m3u", "HOT CHANNEL", "113 Aura HD (Not 24H)"): "Astro Aura",
            ("ip11.m3u", " MALAYSIA", "113 TV6"): "TV6",
            ("ip11.m3u", " MALAYSIA", "102 TV2 B"): "TV2",
            ("ip9.m3u", "Malaysian Satellite Channels", "MRIA-104 (A)"): "Astro Ria",
            ("ip9.m3u", "Sports", "beIN SPORTS 1 (Malaysia Feed 1)"): "beIN SPORTS 1",
            ("ip9.m3u", "Malaysia", "Berita RTM/RTM World (RTMKLIK)"): "Berita RTM",
            ("ip10.m3u", "Astro", "109 Astro Ria Feed 3"): "Astro Ria",
            # slot 807 is a pop-up channel (Astro service 5118), not the main Premier League (601)
            ("ip10.m3u", "Sports", "807 Astro Premier League (Backup)"): "Astro Premier League 807",
            ("ip9.m3u", "Sports", "Astro Premier League 807 (L/E)"): "Astro Premier League 807",
            ("ip9.m3u", "Sports", "Astro Premier League (A)"): "Astro Premier League",
            ("ip10.m3u", "Sports", "811 Astro Premier League Feed 3"): "Astro Premier League",
            ("MYTV.m3u", "RTM SPECIAL", "FITRAH"): "RTM Fitrah",
            ("MYTV.m3u", "RTM SPECIAL", "AURA"): "RTM Aura",
            ("MYTV.m3u", "MALAYSIA🇲🇾", "RTM WORLD"): "RTM World",  # its own RTMKlik stream, not Berita RTM
            ("ip9.m3u", "Malaysia", "Berita RTM/RTM World (ASTRO)"): "Berita RTM",
            ("playlist.m3u", "General", "TV1 (Malaysia) (1080p)"): "TV1",
            # ip10's bare Astro service numbers that share a link with a named channel
            ("ip10.m3u", "Live Events", "Astro 5185"): "Astro 30",
            ("ip10.m3u", "Live Events", "Astro 5101"): "Astro Arena Bola 3",
            ("ip10.m3u", "Live Events", "Astro 5676"): "Astro Tennis 2",
        }
        for (src, group, label), expected in cases.items():
            with self.subTest(label=label):
                self.assertEqual(al.LINEUP.match(src, group, label), expected)

    def test_labels_that_are_not_lineup_channels(self):
        for src, group, label in (
                ("ip11.m3u", " MALAYSIA", "337 RTB Sukmaindera"),   # Brunei, though ip11 numbers it 337
                ("ip9.m3u", "Sports", "beIN SPORTS 1 (Indonesia Feed)"),
                ("ip10.m3u", "Sports", "807 beIN SPORTS 3 AU"),
                ("ip2.m3u8", "TV", "beIN SPORTS"),                  # not a Malaysian list
                ("ip10.m3u", "Live Events", "Astro 5150")):
            with self.subTest(label=label):
                self.assertIsNone(al.LINEUP.match(src, group, label))

    def test_every_channel_has_a_known_folder_and_unique_name(self):
        folders = {"Malaysia TV", "Indian", "Chinese", "Korean", "Movies & Series", "News",
                   "Documentary & Science", "Kids", "Entertainment", "Religion & Lifestyle",
                   "True Crime", "Anime", "Sports"}
        self.assertEqual(set(al.LINEUP.folder.values()) - folders, set())
        self.assertGreater(len(al.LINEUP.order), 150)

    def test_rebuild_groups_links_in_astro_order(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)

        def write(name, *rows):
            path = os.path.join(tmp, name)
            with open(path, "w", encoding="utf-8") as f:
                f.write("#EXTM3U\n" + "".join(
                    f'#EXTINF:-1 group-title="{g}",{n}\n{u}\n' for g, n, u in rows))
            return path

        ip11 = write("ip11.m3u",
                     ("SPORTS", "811 Premier League HD (Not 24H)", "http://x/pl-a.mpd"),
                     ("HOT CHANNEL", "104 Ria HD (Not 24H)", "http://x/ria-a.mpd"),
                     (" NEWS", "Astro Awani", "http://x/awani.mpd"),
                     ("SPORTS", "809 Premier League 5 HD", "http://x/pl5.mpd"),
                     (" INDIAN", "201 ASTRO VAANAVIL", "http://x/vaan.mpd"))
        mytv = write("MYTV.m3u",
                     ("RTM SPECIAL", "FITRAH", "http://x/fitrah.m3u8"),
                     ("SPORTS", "ASTRO PREMIER LEAGUE", "http://x/pl-b.m3u8"),
                     ("MALAYSIA🇲🇾", "ASTRO RIA", "http://x/ria-b.m3u8"),
                     ("MALAYSIA🇲🇾", "TV1", "http://x/tv1.m3u8"),
                     ("SPORTS", "BEIN SPORTS 3", "http://x/bein3.m3u8"))
        ip10 = write("ip10.m3u", ("Live Events", "Astro 5150", "http://x/5150.mpd"))
        out = os.path.join(tmp, "TV.m3u")
        old = sys.argv
        sys.argv = ["arrange_library.py", "--map", MAP, "--layout", LAYOUT,
                    "--overrides", NO_FILE, "--out", out, "--min-channels", "1", ip11, mytv, ip10]
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                al.main()
        finally:
            sys.argv = old
        with open(out, encoding="utf-8") as f:
            rows = [(l.split('group-title="', 1)[1].split('"', 1)[0], l.rsplit(",", 1)[1])
                    for l in f.read().splitlines() if l.startswith("#EXTINF")]
        malaysia = [n for g, n in rows if g == "Malaysia"]
        # Astro order (101, 104, 501, 811), both links of a channel together, local channels after
        self.assertEqual(malaysia, ["TV1", "Astro Ria", "Astro Ria", "Astro Awani",
                                    "Astro Premier League", "Astro Premier League", "RTM Fitrah"])
        self.assertIn(("Indian", "Astro Vaanavil"), rows)
        self.assertIn(("Other", "Astro Premier League 5"), rows)
        self.assertNotIn("Astro 5150", [n for _, n in rows])  # a bare service number: left out
        self.assertIn(("Sports · General", "beIN SPORTS 3"), rows)


if __name__ == "__main__":
    unittest.main()

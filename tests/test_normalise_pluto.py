#!/usr/bin/env python3
"""Unit tests for scripts/normalise_pluto.py (stdlib only, no pytest needed).

Run from the repo root:
    python -m unittest discover -s tests -v
"""
import importlib.util
import contextlib
import io
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

_spec = importlib.util.spec_from_file_location(
    "normalise_pluto", os.path.join(REPO, "scripts", "normalise_pluto.py"))
np = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(np)


class NameKeyTest(unittest.TestCase):
    def test_strips_quality_and_brackets(self):
        self.assertEqual(np.name_key("48 Hours (720p) [Geo-blocked]"), "48 hours")

    def test_strips_accents_and_case(self):
        self.assertEqual(np.name_key("Écran"), "ecran")
        self.assertEqual(np.name_key("Café TV"), "cafe tv")

    def test_punctuation_becomes_spaces(self):
        self.assertEqual(np.name_key("A-B_C  D"), "a b c d")

    def test_null_safe_output_for_symbol_only(self):
        self.assertEqual(np.name_key("!!!"), "")


class ParseM3uTest(unittest.TestCase):
    def test_header_and_entries(self):
        text = ("#EXTM3U x-tvg-url=\"e\"\n"
                "#EXTINF:-1 tvg-id=\"a.us\",Name A\n"
                "#EXTVLCOPT:http-user-agent=UA\n"
                "http://a/1.m3u8\n"
                "#EXTINF:-1,Name B\n"
                "http://b/2.m3u8\n")
        header, entries = np.parse_m3u(text)
        self.assertEqual(header, '#EXTM3U x-tvg-url="e"')
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["extinf"], '#EXTINF:-1 tvg-id="a.us",Name A')
        self.assertEqual(entries[0]["opts"], ["#EXTVLCOPT:http-user-agent=UA"])
        self.assertEqual(entries[0]["url"], "http://a/1.m3u8")
        self.assertEqual(entries[1]["opts"], [])

    def test_orphan_lines_without_extinf_are_skipped(self):
        text = "#EXTM3U\nhttp://stray/1.m3u8\n#EXTINF:-1,Ok\nhttp://a/x.m3u8\n"
        header, entries = np.parse_m3u(text)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["url"], "http://a/x.m3u8")

    def test_blank_lines_ignored(self):
        text = "#EXTM3U\n\n#EXTINF:-1,Name\n\nhttp://a/1.m3u8\n\n"
        _, entries = np.parse_m3u(text)
        self.assertEqual(len(entries), 1)

    def test_tags_missing_the_hash_are_kept(self):
        # real sources write 'EXTINF:' / 'EXTVLCOPT:' bare; the entry must survive
        text = ("#EXTM3U\n"
                "EXTINF:-1 tvg-logo=\"x.png\" group-title=\"SPORTS\",BEIN 4\n"
                "EXTVLCOPT:http-referrer=https://a/\n"
                "http://a/1.mpd\n")
        _, entries = np.parse_m3u(text)
        self.assertEqual(len(entries), 1)
        attrs, name = np.split_extinf(entries[0]["extinf"])
        self.assertEqual(name, "BEIN 4")
        self.assertEqual(attrs["group-title"], "SPORTS")
        self.assertEqual(entries[0]["opts"], ["#EXTVLCOPT:http-referrer=https://a/"])
        self.assertEqual(entries[0]["url"], "http://a/1.mpd")


class SplitExtinfTest(unittest.TestCase):
    def test_attrs_and_name(self):
        attrs, name = np.split_extinf('#EXTINF:-1 tvg-id="a.us" group-title="News",My TV')
        self.assertEqual(attrs, {"tvg-id": "a.us", "group-title": "News"})
        self.assertEqual(name, "My TV")

    def test_comma_inside_quotes_does_not_split(self):
        attrs, name = np.split_extinf('#EXTINF:-1 tvg-name="Hello, World",Name')
        self.assertEqual(attrs["tvg-name"], "Hello, World")
        self.assertEqual(name, "Name")

    def test_no_comma_gives_empty_name(self):
        attrs, name = np.split_extinf('#EXTINF:-1 tvg-id="a"')
        self.assertEqual(name, "")
        self.assertEqual(attrs, {"tvg-id": "a"})


class BuildExtinfTest(unittest.TestCase):
    def test_roundtrip(self):
        attrs, name = {"tvg-id": "a.us", "group-title": "G"}, "My TV"
        line = np.build_extinf(attrs, name)
        self.assertTrue(line.startswith("#EXTINF:-1"))
        self.assertTrue(line.endswith(",My TV"))
        back_attrs, back_name = np.split_extinf(line)
        self.assertEqual(back_attrs, attrs)
        self.assertEqual(back_name, name)

    def test_double_quotes_in_value_replaced(self):
        line = np.build_extinf({"a": 'x"y'}, "N")
        self.assertNotIn('"y"', line)
        attrs, name = np.split_extinf(line)
        self.assertEqual(attrs["a"], "x'y")


class RulesAndDbTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def _write(self, name, content):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path

    def test_load_rules_ok(self):
        p = self._write("rules.csv", "pattern,group\n^Pluto News,News & Weather\n# comment\n,\n")
        rules = np.load_rules(p)
        self.assertEqual(len(rules), 1)  # blank pattern row skipped
        self.assertTrue(rules[0][0].search("pluto news 24"))
        self.assertEqual(rules[0][1], "News & Weather")

    def test_load_rules_unknown_group_fails(self):
        p = self._write("rules.csv", "pattern,group\n^x,No Such Group\n")
        with self.assertRaises(SystemExit):
            np.load_rules(p)

    def test_load_rules_bad_regex_fails(self):
        p = self._write("rules.csv", "pattern,group\n(unclosed,News & Weather\n")
        with self.assertRaises(SystemExit):
            np.load_rules(p)

    def test_load_languages_only_main_feeds(self):
        p = self._write("feeds.csv",
                        "channel,languages,is_main\n"
                        "a.us,eng,TRUE\n"
                        "b.us,spa,FALSE\n"
                        "c.us,eng;spa,TRUE\n")
        langs = np.load_languages(p)
        self.assertEqual(langs, {"a.us": "eng", "c.us": "eng;spa"})

    def test_load_db_matching_and_ambiguity(self):
        p = self._write("channels.csv",
                        "id,name,alt_names,categories,is_nsfw\n"
                        "a.us,Channel A,Alt A,movies,FALSE\n"
                        "b.us,Channel B,,news,FALSE\n"
                        "dupe1.us,Same Name,,movies,FALSE\n"
                        "dupe2.us,Same Name,,series,FALSE\n"
                        "mx.mx,Mex One,,movies,FALSE\n")
        logos = self._write("logos.csv",
                            "channel,url,in_use,feed\n"
                            "a.us,http://logo/a.png,TRUE,\n"
                            "b.us,http://logo/b.png,FALSE,\n")
        by_id, by_name, logo_map = np.load_db(p, logos)
        self.assertIn("a.us", by_id)
        self.assertEqual(by_name[np.name_key("Alt A")]["id"], "a.us")  # alt name matched
        self.assertIsNone(by_name[np.name_key("Same Name")])  # ambiguous -> unusable
        self.assertNotIn(np.name_key("Mex One"), by_name)  # non-US: name matching off
        self.assertEqual(logo_map, {"a.us": "http://logo/a.png"})  # in_use only, no feed


class GroupingTest(unittest.TestCase):
    def test_pick_group_categories(self):
        self.assertEqual(np.pick_group("movies"), "Movies")
        self.assertEqual(np.pick_group("kids;movies"), "Kids")  # priority: kids first
        self.assertEqual(np.pick_group("science;documentary"), "Documentary & Science")
        self.assertEqual(np.pick_group("unknown-cat"), np.OTHER)
        self.assertEqual(np.pick_group(""), np.OTHER)

    def test_pluto_logo(self):
        url = "https://service-stitcher.clusters.pluto.tv/stitch/hls/channel/plu-0123456789abcdef01234567/master.m3u8"
        self.assertEqual(np.pluto_logo(url),
                         "https://images.pluto.tv/channels/0123456789abcdef01234567/colorLogoPNG.png")
        self.assertIsNone(np.pluto_logo("http://elsewhere/x.m3u8"))

    def test_count_channels(self):
        with tempfile.NamedTemporaryFile("w", suffix=".m3u", delete=False) as f:
            f.write("#EXTM3U\n#EXTINF:-1,A\nhttp://a\n#EXTINF:-1,B\nhttp://b\n")
            path = f.name
        try:
            self.assertEqual(np.count_channels(path), 2)
            self.assertEqual(np.count_channels(path + ".missing"), 0)
        finally:
            os.unlink(path)


class MainIntegrationTest(unittest.TestCase):
    """End-to-end run of main() with small fixture files."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def _write(self, name, content):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path

    def _fixtures(self, n_channels=25):
        rows = ["id,name,alt_names,categories,is_nsfw"]
        m3u = ["#EXTM3U"]
        for i in range(n_channels):
            rows.append(f"ch{i}.us,Channel {i},,movies,FALSE")
            m3u.append(f'#EXTINF:-1 tvg-id="ch{i}.us",Channel {i}')
            m3u.append(f"http://pluto.example/plu-{i:024x}/master.m3u8")
        channels = self._write("channels.csv", "\n".join(rows) + "\n")
        feeds = self._write("feeds.csv", "channel,languages,is_main\nch0.us,spa,TRUE\n")
        logos = self._write("logos.csv", "channel,url,in_use,feed\n")
        rules = self._write("rules.csv", "pattern,group\n^Channel 1,News & Weather\n")
        src = self._write("raw.m3u", "\n".join(m3u) + "\n")
        out = os.path.join(self.dir, "out.m3u")
        return src, channels, feeds, logos, rules, out

    def _run(self, src, channels, feeds, logos, rules, out):
        argv = ["normalise_pluto.py", "--in", src, "--channels", channels,
                "--feeds", feeds, "--logos", logos, "--rules", rules, "--out", out]
        old = sys.argv
        sys.argv = argv
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                np.main()
        finally:
            sys.argv = old

    def test_writes_sorted_grouped_output(self):
        src, channels, feeds, logos, rules, out = self._fixtures()
        self._run(src, channels, feeds, logos, rules, out)
        with open(out, encoding="utf-8") as f:
            text = f.read()
        self.assertIn('group-title="Pluto TV US · Movies"', text)
        self.assertIn('group-title="Pluto TV US · News & Weather"', text)  # from rules
        self.assertIn("Pluto TV US · En Español", text)  # ch0 has spa feed
        # group order follows ORDER: Movies < News & Weather < En Español
        self.assertLess(text.index("Pluto TV US · Movies"),
                        text.index("Pluto TV US · News & Weather"))
        self.assertLess(text.index("Pluto TV US · News & Weather"),
                        text.index("Pluto TV US · En Español"))
        # within the Movies group, names sort by key: "channel 2" < "channel 24"
        self.assertLess(text.index(",Channel 2\n"), text.index(",Channel 24\n"))

    def test_duplicate_links_dropped(self):
        src, channels, feeds, logos, rules, out = self._fixtures()
        with open(src, "a", encoding="utf-8") as f:
            f.write('#EXTINF:-1 tvg-id="ch0.us",Channel 0 again\n'
                    "http://pluto.example/plu-000000000000000000000000/master.m3u8\n")
        self._run(src, channels, feeds, logos, rules, out)
        with open(out, encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(text.count("http://pluto.example/plu-000000000000000000000000/master.m3u8"), 1)

    def test_too_few_channels_refused_and_old_file_kept(self):
        src, channels, feeds, logos, rules, out = self._fixtures(n_channels=5)
        with open(out, "w", encoding="utf-8") as f:
            f.write("#EXTM3U\n#EXTINF:-1,Old\nhttp://old\n")
        with self.assertRaises(SystemExit):
            self._run(src, channels, feeds, logos, rules, out)
        with open(out, encoding="utf-8") as f:
            self.assertIn("http://old", f.read())  # untouched

    def test_shrink_beyond_ratio_refused(self):
        src, channels, feeds, logos, rules, out = self._fixtures(n_channels=25)
        # existing file claims 100 channels -> 25 < 50% of 100 -> refuse
        with open(out, "w", encoding="utf-8") as f:
            for i in range(100):
                f.write(f"#EXTINF:-1,Old {i}\nhttp://old/{i}\n")
        with self.assertRaises(SystemExit):
            self._run(src, channels, feeds, logos, rules, out)


if __name__ == "__main__":
    unittest.main()

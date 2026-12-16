#!/usr/bin/env python3
import importlib.util
import io
import contextlib
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "scripts", "filter_football_window.py")
spec = importlib.util.spec_from_file_location("filter_football_window", PATH)
fw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fw)

class FootballWindowHelpersTest(unittest.TestCase):
    def test_extracts_teams_and_date_hint(self):
        name = "AC Milan vs Sunderland | AT | SKY SPORT AUSTRIA 4 FHD (12/12 03:00)"
        self.assertEqual(fw.event_teams(name), ("acmilan", "sunderland"))
        self.assertEqual(fw.event_date(name).month, 12)
        self.assertEqual(fw.event_date(name).day, 12)

    def test_parses_competition_prefix_and_stream_suffix(self):
        name = "[Bundesliga] Borussia Dortmund vs Augsburg | Disney + (STRMXHD)"
        self.assertEqual(fw.event_teams(name), ("borussiadortmund", "augsburg"))

    def test_parses_square_bracket_time_and_month_date(self):
        name = "AC Milan W vs Fiorentina W [7:30 AM ET]"
        self.assertEqual(fw.event_teams(name), ("acmilanw", "fiorentinaw"))
        dated = "Liverpool vs Leeds United - Dec 12 (10:00 AM EST) EST"
        self.assertEqual(fw.event_teams(dated), ("liverpool", "leedsunited"))
        self.assertEqual(fw.event_date(dated).month, 12)
        self.assertEqual(fw.event_date(dated).day, 12)

    def test_womens_team_identity_and_timezones(self):
        self.assertEqual(fw.norm("AC Milan W"), fw.norm("AC Milan Women"))
        self.assertEqual(fw.norm("Fiorentina W"), fw.norm("Fiorentina Femminile"))
        self.assertNotEqual(fw.norm("Arsenal W"), fw.norm("Arsenal"))
        clock = fw.event_time_hint("AC Milan W vs Fiorentina W [7:30 AM ET]")
        self.assertEqual(clock[0:2], (7, 30))
        self.assertEqual(clock[2].key, "America/New_York")
        est = fw.event_time_hint("Team A vs Team B [7:30 AM EST]")
        self.assertEqual(est[2].utcoffset(None).total_seconds(), -18000)
        edt = fw.event_time_hint("Team A vs Team B [7:30 AM EDT]")
        self.assertEqual(edt[2].utcoffset(None).total_seconds(), -14400)

    def test_normalizes_accents_and_known_aliases(self):
        self.assertEqual(fw.norm("Málaga"), "malaga")
        self.assertEqual(fw.norm("Hamburgo"), "hamburg")

    def test_normalizes_ip7_european_fixture_aliases(self):
        aliases = [
            ("AGF Aarhus", "Aarhus"),
            ("Sporting Braga", "Braga"),
            ("Sint-Truiden", "Sint-Truidense"),
            ("Borac Banja Luka", "Borac"),
            ("Dinamo Zagreb", "GNK Dinamo"),
            ("Sparta Prague", "Sparta Praha"),
            ("Jagiellonia Bialystok", "Jagiellonia"),
            ("AJ Auxerre", "Auxerre"),
            ("Hamburger SV", "Hamburg"),
            ("VfB Stuttgart", "Stuttgart"),
            ("SC Paderborn 07", "Paderborn"),
            ("SV Elversberg", "Elversberg"),
            ("1. FC Union Berlin", "Union Berlin"),
        ]
        for source_name, provider_name in aliases:
            with self.subTest(source_name=source_name):
                self.assertEqual(fw.norm(source_name), fw.norm(provider_name))

    def test_keeps_distinguishing_team_words(self):
        self.assertEqual(fw.norm("Manchester City FC"), "manchestercity")
        self.assertEqual(fw.norm("Manchester United"), "manchesterunited")

    def test_fixture_match_requires_both_teams_and_date(self):
        kickoff = datetime(2026, 12, 12, 15, 0, tzinfo=timezone.utc)
        candidate = fw.fixture("Manchester City FC", "Chelsea FC", kickoff.isoformat(), "test")
        hint = kickoff.date()
        self.assertIsNotNone(fw.match_fixture(("manchestercity", "chelsea"), [candidate], hint))
        self.assertIsNone(fw.match_fixture(("manchestercity", "arsenal"), [candidate], hint))


def _fx(home, away, kickoff):
    return fw.fixture(home, away, kickoff, "test")


class LabelTimesAndNamesTest(unittest.TestCase):
    """Cases from the 13 Dec 2026 run that were kept because nothing matched them."""

    def setUp(self):
        # Undated labels only match fixtures within 2 days of NOW, so pin NOW to
        # the day these cases came from; with the real clock they fail after 15 Dec.
        self._old_now = fw.NOW
        fw.NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)

    def tearDown(self):
        fw.NOW = self._old_now

    def test_footonsat_time_is_vietnam_time(self):
        name = "Lazio vs Roma | AL | TRING SPORT 1 FHD (13/12 18:30)"
        kickoff = fw.label_kickoff(fw.event_date(name), fw.event_time_hint(name))
        self.assertEqual(kickoff, datetime(2026, 12, 13, 11, 30, tzinfo=timezone.utc))  # ESPN's kickoff

    def test_ip4_round_bracket_est_time(self):
        name = "Lazio vs Roma - Dec 13 (6:30 AM EST) EST"
        self.assertEqual(fw.event_teams(name), ("lazio", "roma"))
        kickoff = fw.label_kickoff(fw.event_date(name), fw.event_time_hint(name))
        self.assertEqual(kickoff, datetime(2026, 12, 13, 11, 30, tzinfo=timezone.utc))

    def test_short_and_spanish_names_match_the_fixture_feeds(self):
        cases = [
            ("Lazio vs Roma (13/12 18:30)", "Lazio", "AS Roma", "2026-12-13T11:30:00Z"),
            ("Inter Milan vs Torino (13/12 21:00)", "Internazionale", "Torino", "2026-12-13T14:00:00Z"),
            ("Hoffenheim vs Bayern Munich (13/12 23:30)", "TSG Hoffenheim", "Bayern Munich", "2026-12-13T16:30:00Z"),
            ("Rennes vs Monaco (13/12 23:15)", "Stade Rennais", "AS Monaco", "2026-12-13T16:15:00Z"),
            ("Deportivo A Coruña vs Athletic Bilbao (13/12 22:15)", "Deportivo", "Athletic Club", "2026-12-13T15:15:00Z"),
            ("Le Havre vs Le Mans (13/12 02:45)", "Le Havre AC", "Le Mans", "2026-12-12T19:45:00Z"),
            ("Inter de Milán vs Torino", "Internazionale", "Torino", "2026-12-13T14:00:00Z"),
            ("[2. Bundesliga] Greuther Fürth vs Wolfsburgo", "Greuther Furth", "VfL Wolfsburg", "2026-12-13T12:00:00Z"),
        ]
        for label, home, away, when in cases:
            with self.subTest(label=label):
                hit = fw.match_fixture(fw.event_teams(label), [_fx(home, away, when)],
                                       fw.event_date(label), fw.event_time_hint(label))
                self.assertIsNotNone(hit)

    def test_team_names_are_not_read_as_dates(self):
        # "Augsburg 1" was read as 1 August, which hid last night's fixture
        name = "[Bundesliga] Borussia Dortmund vs Augsburg 1 (STRM85X)"
        self.assertIsNone(fw.event_date(name))
        self.assertIsNotNone(fw.match_fixture(fw.event_teams(name),
                             [_fx("Borussia Dortmund", "FC Augsburg", "2026-12-12T14:30:00Z")]))
        self.assertEqual(fw.event_date("Liverpool vs Leeds United - December 12").day, 12)
        self.assertEqual(fw.event_teams("Team A vs Team B - Sept 3"), ("teama", "teamb"))

    def test_containment_does_not_match_a_different_club(self):
        hit = fw.match_fixture(fw.event_teams("Lazio vs Roma"), [_fx("Lazio", "Romania U21", "2026-12-13T11:30:00Z")])
        self.assertIsNone(hit)


class WindowTest(unittest.TestCase):
    def _run(self, playlist, now):
        old_now, old_argv = fw.NOW, sys.argv
        fw.NOW = now
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "TV.m3u")
            with open(path, "w", encoding="utf-8") as f:
                f.write(playlist)
            sys.argv = ["filter", path]
            fw.PLAYLIST = path
            empty = lambda *a, **k: []
            saved = (fw.espn_fixtures, fw.openligadb_fixtures, fw.openfootball_fixtures)
            fw.espn_fixtures = fw.openligadb_fixtures = fw.openfootball_fixtures = empty
            try:
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    fw.main()
            finally:
                fw.espn_fixtures, fw.openligadb_fixtures, fw.openfootball_fixtures = saved
                fw.NOW, sys.argv = old_now, old_argv
            with open(path, encoding="utf-8") as f:
                return f.read()

    def test_label_time_sets_the_window_in_every_football_folder(self):
        rows = (
            '#EXTINF:-1 group-title="Events · Football",Lazio vs Roma | X (13/12 18:30)\nhttp://x/1\n'
            '#EXTINF:-1 group-title="Events · Football - Bundesliga",Mainz vs Freiburg - Dec 13 (9:30 AM EST) EST\nhttp://x/2\n'
            '#EXTINF:-1 group-title="Events · Football",Mystery FC vs Nobody\nhttp://x/3\n'
            '#EXTINF:-1 group-title="Sports · General",Some Channel (13/12 01:00)\nhttp://x/4\n')
        kickoff = datetime(2026, 12, 13, 11, 30, tzinfo=timezone.utc)   # Lazio vs Roma
        # 1 hour before kickoff: shown
        self.assertIn("http://x/1", self._run("#EXTM3U\n" + rows, kickoff - timedelta(minutes=59)))
        # up to 3 hours after kickoff: shown; then gone
        self.assertIn("http://x/1", self._run("#EXTM3U\n" + rows, kickoff + timedelta(hours=2, minutes=59)))
        late = self._run("#EXTM3U\n" + rows, kickoff + timedelta(hours=3, minutes=1))
        self.assertNotIn("http://x/1", late)
        # the competition folder is filtered too (Mainz 14:30 UTC: shown at 13:41)
        self.assertIn("http://x/2", late)
        self.assertNotIn("http://x/2", self._run("#EXTM3U\n" + rows, kickoff + timedelta(hours=7)))
        # no fixture and no time: kept; other folders untouched
        self.assertIn("http://x/3", late)
        self.assertIn("http://x/4", late)
        # 2 hours before kickoff: not yet
        self.assertNotIn("http://x/1", self._run("#EXTM3U\n" + rows, kickoff - timedelta(hours=2)))


if __name__ == "__main__":
    unittest.main()

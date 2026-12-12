#!/usr/bin/env python3
import importlib.util
import os
import unittest
from datetime import datetime, timezone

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

if __name__ == "__main__":
    unittest.main()

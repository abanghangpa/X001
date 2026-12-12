import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = importlib.util.spec_from_file_location("merge_events", os.path.join(ROOT, "scripts", "merge_events.py"))
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


def entry(name, group="Events · Fighting", url="https://stream.example/live.m3u8"):
    return {
        "extinf": f'#EXTINF:-1 group-title="{group}",{name}',
        "opts": [],
        "url": url,
    }


class MergeEventsTests(unittest.TestCase):
    def test_source_variants_merge_and_keep_distinct_links(self):
        rows = [
            entry("[HD] Dmitry Bivol vs Callum Smith — 9:00 AM ET Dec 12 (Source 1)",
                  url="https://one.example/live.m3u8"),
            entry("[HD] Dmitry Bivol vs Callum Smith — 9:00 AM ET Dec 12 (Source 2)",
                  url="https://two.example/live.m3u8"),
        ]
        rows, clusters, normalized = module.merge_event_entries(rows)
        self.assertEqual((clusters, normalized), (1, 2))
        a, b = [module.split_extinf(row["extinf"]) for row in rows]
        self.assertEqual(a[1], b[1])
        self.assertEqual(a[0]["tvg-id"], b[0]["tvg-id"])
        self.assertEqual(rows[0]["url"], "https://one.example/live.m3u8")
        self.assertEqual(rows[1]["url"], "https://two.example/live.m3u8")

    def test_preclassified_other_sports_folder_survives_merge(self):
        rows = [
            entry("[Premier Padel] Barcelona Finals (Semifinales)",
                  "Events · Other Sports", "https://one.example/padel1"),
            entry("[Premier Padel] Barcelona Finals (Semifinales)",
                  "Events · Other Sports", "https://two.example/padel2"),
        ]
        rows, clusters, normalized = module.merge_event_entries(rows)
        self.assertEqual((clusters, normalized), (1, 2))
        parsed = [module.split_extinf(row["extinf"])[0] for row in rows]
        self.assertEqual({p["group-title"] for p in parsed}, {"Events · Other Sports"})
        self.assertEqual(len({p["tvg-id"] for p in parsed}), 1)

    def test_preclassified_competition_folder_survives_unclassified_variant(self):
        rows = [
            entry("Delfin vs Tecnico U", "Events · Football - Ecuador Liga Pro",
                  "https://one.example/delfin"),
            entry("Delfin vs Tecnico U", "Events · Unclassified",
                  "https://two.example/delfin"),
        ]
        rows, clusters, normalized = module.merge_event_entries(rows)
        self.assertEqual((clusters, normalized), (1, 2))
        parsed = [module.split_extinf(row["extinf"])[0] for row in rows]
        self.assertEqual({p["group-title"] for p in parsed},
                         {"Events · Football - Ecuador Liga Pro"})

    def test_stoke_west_brom_variants_merge_reversed_and_reclassify(self):
        rows = [
            entry("Stoke City vs West Bromwich Albion 1", "Events · Football", "https://one.example/1"),
            entry("Stoke City vs West Bromwich Albion 2", "Events · Football", "https://two.example/2"),
            entry("Stoke City vs West Bromwich Albion 3", "Events · Football", "https://three.example/3"),
            entry("Stoke City vs West Bromwich Albion | Disney+", "Events · Football", "https://four.example/4"),
            entry("Stoke City vs West Bromwich Albion | ESPN 5", "Events · Football", "https://five.example/5"),
            entry("Stoke vs West Bromwich", "Events · Football", "https://six.example/6"),
            entry("[English Championship] Stoke City vs West Bromwich", "Events · Football", "https://seven.example/7"),
            entry("West Bromwich Albion vs Stoke City", "Events · Unclassified", "https://eight.example/8"),
            entry("Stoke City vs West Bromwich [8:30 AM ET]", "Events · Football", "https://nine.example/9"),
            entry("Stoke vs West Bromwich - Dec 12 (7:30 AM EST) EST", "Events · Football", "https://ten.example/10"),
            entry("[ENG 2] West Bromwich Albion vs Stoke City | English (STRMGATE)",
                  "Events · Unclassified", "https://eleven.example/11"),
        ]
        rows, clusters, normalized = module.merge_event_entries(rows)
        self.assertEqual((clusters, normalized), (1, 11))
        parsed = [module.split_extinf(row["extinf"])[0] for row in rows]
        self.assertEqual(len({p["tvg-id"] for p in parsed}), 1)
        self.assertEqual({p["group-title"] for p in parsed},
                         {"Events · Football - English Championship"})
        self.assertEqual(len({row["url"] for row in rows}), 11)

    def test_alaves_levante_variants_merge_across_sources_and_aliases(self):
        rows = [
            entry("[La Liga] Alavés vs Levante | English (STRMGATE)", "Events · Football", "https://one.example/1"),
            entry("[Spanish La Liga] Levante vs Alaves", "Events · Football - LaLiga", "https://two.example/2"),
            entry("[Football] Levante vs. Alavés 1 (SPRTSBITE)", "Events · Football", "https://three.example/3"),
            entry("[Football] Levante vs. Alavés 2 (SPRTSBITE)", "Events · Football", "https://four.example/4"),
            entry("[Football] Levante vs. Alavés 3 (SPRTSBITE)", "Events · Football", "https://five.example/5"),
            entry("Levante vs Alavés | BA | ARENA SPORT PREMIUM 2 HD (12/12 20:00)", "Events · Football", "https://six.example/6"),
            entry("Levante vs Alavés | PK | FAST SPORTS (12/12 20:00)", "Events · Football", "https://seven.example/7"),
            entry("[La Liga] Levante vs Alaves | Main Feed (FUTBOLX)", "Events · Football", "https://eight.example/8"),
            entry("Levante UD vs Deportivo Alavés", "Events · Football - LaLiga", "https://nine.example/9"),
            entry("Levante UD vs Deportivo Alavés", "Events · Football - LaLiga", "https://ten.example/10"),
            entry("Levante vs Deportivo Alavés | ESPN AR", "Events · Football - LaLiga", "https://eleven.example/11"),
            entry("Levante vs Deportivo Alavés - CH", "Events · Football", "https://twelve.example/12"),
            entry("Levante vs Deportivo Alavés - Dec 12 (8:00 AM EST) EST", "Events · Football", "https://thirteen.example/13"),
        ]
        rows, clusters, normalized = module.merge_event_entries(rows)
        self.assertEqual((clusters, normalized), (1, 13))
        parsed = [module.split_extinf(row["extinf"])[0] for row in rows]
        self.assertEqual(len({p["tvg-id"] for p in parsed}), 1)
        self.assertEqual({p["group-title"] for p in parsed},
                         {"Events · Football - LaLiga"})
        self.assertEqual(len({row["url"] for row in rows}), 13)

    def test_dortmund_augsburg_variants_merge_all_team_aliases_and_time_suffixes(self):
        rows = [
            entry("Borussia Dortmund vs Augsburg", "Events · Football - Bundesliga", "https://one.example/1"),
            entry("Borussia Dortmund vs. FC Augsburg", "Events · Football - Bundesliga", "https://two.example/2"),
            entry("Dortmund vs Augsburg - Dec 12 (9:30 AM EST) EST", "Events · Football", "https://three.example/3"),
            entry("Borussia Dortmund vs FC Augsburg — 9:30 AM ET Dec", "Events · Football", "https://four.example/4"),
        ]
        rows, clusters, normalized = module.merge_event_entries(rows)
        self.assertEqual((clusters, normalized), (1, 4))
        parsed = [module.split_extinf(row["extinf"])[0] for row in rows]
        self.assertEqual(len({p["tvg-id"] for p in parsed}), 1)
        self.assertEqual({p["group-title"] for p in parsed},
                         {"Events · Football - Bundesliga"})
        self.assertEqual(len({row["url"] for row in rows}), 4)
    def test_stuttgart_union_berlin_variants_merge_across_feeds(self):
        rows = [
            entry("VfB Stuttgart vs. 1. FC Union Berlin", "Events · Football - Bundesliga", "https://one.example/1"),
            entry("Stuttgart vs Union Berlin", "Events · Football - Bundesliga", "https://two.example/2"),
            entry("Stuttgart vs Union Berlin", "Events · Football", "https://three.example/3"),
            entry("1. FC Union Berlin vs VfB Stuttgart", "Events · Football", "https://four.example/4"),
        ]
        rows, clusters, normalized = module.merge_event_entries(rows)
        self.assertEqual((clusters, normalized), (1, 4))
        parsed = [module.split_extinf(row["extinf"])[0] for row in rows]
        self.assertEqual(len({p["tvg-id"] for p in parsed}), 1)
        self.assertEqual({p["group-title"] for p in parsed},
                         {"Events · Football - Bundesliga"})
        self.assertEqual(len({row["url"] for row in rows}), 4)

    def test_numbered_channel_suffixes_after_kickoff_merge_with_fixture(self):
        rows = [
            entry("VfB Stuttgart vs. 1. FC Union Berlin", "Events · Football - Bundesliga", "https://one.example/1"),
            entry("Stuttgart vs Union Berlin - CH 1 [10:30 AM ET]", "Events · Football", "https://two.example/2"),
            entry("Stuttgart vs Union Berlin - CH 2 [10:30 AM ET]", "Events · Football", "https://three.example/3"),
        ]
        rows, clusters, normalized = module.merge_event_entries(rows)
        self.assertEqual((clusters, normalized), (1, 3))
        parsed = [module.split_extinf(row["extinf"])[0] for row in rows]
        self.assertEqual(len({p["tvg-id"] for p in parsed}), 1)
        self.assertEqual({p["group-title"] for p in parsed},
                         {"Events · Football - Bundesliga"})
        self.assertEqual(len({row["url"] for row in rows}), 3)

    def test_different_opponents_do_not_merge(self):
        rows = [
            entry("Stoke City vs West Bromwich Albion", "Events · Football", "https://one.example/1"),
            entry("Stoke City vs Norwich City", "Events · Football", "https://two.example/2"),
        ]
        rows, clusters, _ = module.merge_event_entries(rows)
        self.assertEqual(clusters, 0)

    def test_wwe_brand_and_time_variants_merge(self):
        rows = [
            entry("WWE Wrestlepalooza [8:00 AM ET]", url="https://one.example/wwe.m3u8"),
            entry("[WWE Wrestling] WWE Wrestlepalooza (FAWA)", url="https://two.example/wwe.m3u8"),
        ]
        rows, clusters, _ = module.merge_event_entries(rows)
        self.assertEqual(clusters, 1)
        self.assertEqual(module.split_extinf(rows[0]["extinf"])[0]["tvg-id"],
                         module.split_extinf(rows[1]["extinf"])[0]["tvg-id"])
        self.assertEqual(module.split_extinf(rows[0]["extinf"])[0]["group-title"],
                         "Events · Fighting - WWE")

    def test_different_fights_do_not_merge(self):
        rows = [
            entry("Charles Oliveira vs Diego Lopes", url="https://one.example/main.m3u8"),
            entry("UFC Preliminares", url="https://two.example/prelims.m3u8"),
        ]
        rows, clusters, _ = module.merge_event_entries(rows)
        self.assertEqual(clusters, 0)
        self.assertNotIn("tvg-id", module.split_extinf(rows[0]["extinf"])[0])

    def test_non_event_rows_are_untouched(self):
        rows = [
            entry("Same Channel", group="Sports · General", url="https://one.example/a.m3u8"),
            entry("Same Channel", group="Sports · General", url="https://two.example/b.m3u8"),
        ]
        rows, clusters, _ = module.merge_event_entries(rows)
        self.assertEqual(clusters, 0)
        self.assertNotIn("tvg-id", module.split_extinf(rows[0]["extinf"])[0])

    def test_same_url_does_not_count_as_multiple_links(self):
        rows = [
            entry("Wrestlepalooza", url="https://same.example/event.m3u8"),
            entry("[WWE] Wrestlepalooza", url="https://same.example/event.m3u8"),
        ]
        rows, clusters, _ = module.merge_event_entries(rows)
        self.assertEqual(clusters, 0)


if __name__ == "__main__":
    unittest.main()

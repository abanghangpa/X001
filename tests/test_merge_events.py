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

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

    def test_wwe_brand_and_time_variants_merge(self):
        rows = [
            entry("WWE Wrestlepalooza [8:00 AM ET]", url="https://one.example/wwe.m3u8"),
            entry("[WWE Wrestling] WWE Wrestlepalooza (FAWA)", url="https://two.example/wwe.m3u8"),
        ]
        rows, clusters, _ = module.merge_event_entries(rows)
        self.assertEqual(clusters, 1)
        self.assertEqual(module.split_extinf(rows[0]["extinf"])[0]["tvg-id"],
                         module.split_extinf(rows[1]["extinf"])[0]["tvg-id"])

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

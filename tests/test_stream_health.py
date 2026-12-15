import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, SCRIPTS)
import stream_health as sh  # noqa: E402


class UpdateTest(unittest.TestCase):
    def test_counts_only_gone_failures_and_resets_on_ok(self):
        old = {"a": {"link": "a", "fails": 2, "last_ok": "t0"},
               "b": {"link": "b", "fails": 2, "last_ok": "t0"},
               "c": {"link": "c", "fails": 5, "last_ok": ""},
               "gone-from-lists": {"link": "gone-from-lists", "fails": 9}}
        links = {"a": {}, "b": {}, "c": {}, "new": {}}
        results = {"a": ("DEAD", "HTTP 404", 1, True),
                   "b": ("TIMEOUT", "no answer", 1, False),
                   "c": ("OK", "HLS", 1, False),
                   "new": ("DEAD", "HTTP 403", 1, False)}
        new = sh.update(old, links, results, "t1")
        self.assertEqual(new["a"]["fails"], 3)          # gone again: now hidden
        self.assertEqual(new["b"]["fails"], 2)          # timeout: unchanged
        self.assertEqual((new["c"]["fails"], new["c"]["last_ok"]), (0, "t1"))  # back
        self.assertEqual(new["new"]["fails"], 0)        # 403 never counts
        self.assertNotIn("gone-from-lists", new)        # no longer in any list

    def test_token_servers_count_403(self):
        res = {"tok.example/vsg/abc/x.mpd": ("DEAD", "HTTP 403", 1, False),
               "geo.example/x.mpd": ("DEAD", "HTTP 403", 1, False),
               "tok.example/vsg/def/x.mpd": ("TIMEOUT", "no answer", 1, False)}
        out = sh.strict_results(res, {"tok.example"})
        self.assertTrue(out["tok.example/vsg/abc/x.mpd"][3])   # stale token: a strike
        self.assertFalse(out["geo.example/x.mpd"][3])          # other servers: maybe geo
        self.assertFalse(out["tok.example/vsg/def/x.mpd"][3])  # timeouts still never count

    def test_status_file_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "s.csv")
            sh.write_status(path, {"h/x.m3u8": {"link": "h/x.m3u8", "fails": 3, "last_status": "DEAD"}})
            self.assertEqual(sh.load_status(path)["h/x.m3u8"]["fails"], 3)


class ArrangeHidesOfflineTest(unittest.TestCase):
    def run_arrange(self, d, fails):
        lines = ["#EXTM3U"]
        for i in range(30):
            lines += ['#EXTINF:-1 group-title="News",Channel %d' % i, "http://h.example/%d.m3u8" % i]
        with open(os.path.join(d, "src.m3u"), "w") as f:
            f.write("\n".join(lines) + "\n")
        with open(os.path.join(d, "map.csv"), "w") as f:
            f.write("source,group_pattern,target,name_pattern\n*,^News$,News\n")
        with open(os.path.join(d, "status.csv"), "w") as f:
            f.write("link,fails\n" + "".join("h.example/%d.m3u8,%d\n" % (i, n) for i, n in fails.items()))
        subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "arrange_library.py"),
                        "--map", os.path.join(d, "map.csv"), "--status", os.path.join(d, "status.csv"),
                        "--lineup", os.path.join(d, "none.csv"),
                        "--out", os.path.join(d, "TV.m3u"), "--offline", os.path.join(d, "off", "offline.m3u"),
                        os.path.join(d, "src.m3u")], check=True, capture_output=True)
        out = []
        for p in ("TV.m3u", os.path.join("off", "offline.m3u")):
            with open(os.path.join(d, p)) as f:
                out.append(f.read())
        return tuple(out)

    def test_links_down_three_times_move_to_offline(self):
        with tempfile.TemporaryDirectory() as d:
            tv, off = self.run_arrange(d, {1: 3, 2: 2, 3: 0})
            self.assertNotIn("/1.m3u8", tv)
            self.assertIn("/1.m3u8", off)
            self.assertIn("/2.m3u8", tv)     # only 2 strikes
            self.assertEqual(off.count("#EXTINF"), 1)

    def test_too_many_down_is_not_trusted(self):
        with tempfile.TemporaryDirectory() as d:
            tv, off = self.run_arrange(d, {i: 3 for i in range(20)})
            self.assertEqual(tv.count("#EXTINF"), 30)
            self.assertEqual(off.count("#EXTINF"), 0)


if __name__ == "__main__":
    unittest.main()

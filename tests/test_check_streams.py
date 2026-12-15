import http.server
import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import check_streams as cs  # noqa: E402

FILES = {
    "/master.m3u8": "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nlow/index.m3u8\n",
    "/low/index.m3u8": "#EXTM3U\n#EXTINF:6,\nseg1.ts\n#EXTINF:6,\nseg2.ts\n",
    "/low/seg2.ts": b"\x47\x00\x11" * 100,
    "/empty.m3u8": "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nmissing.m3u8\n",
    "/live.mpd": '<?xml version="1.0"?><MPD><ContentProtection/></MPD>',
    "/page": "<!DOCTYPE html><html>blocked</html>",
}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/needs-ua":
            if self.headers.get("User-Agent") != "Box/1":
                self.send_error(403)
                return
            path = "/low/index.m3u8"
        if path == "/slow":
            time.sleep(2)
        body = FILES.get(path)
        if body is None:
            self.send_error(404)
            return
        body = body.encode() if isinstance(body, str) else body
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class CheckStreamsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.base = "http://127.0.0.1:%d" % cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def check(self, path, headers=None, drm=False, timeout=5):
        entry = {"url": self.base + path, "headers": headers or {}, "drm": drm}
        return cs.check_link(entry, timeout)[:2]

    def gone(self, path, headers=None, timeout=5):
        entry = {"url": self.base + path, "headers": headers or {}, "drm": False}
        return cs.check_link(entry, timeout)[3]

    def test_gone_only_for_failures_that_hold_everywhere(self):
        self.assertTrue(self.gone("/nothing-here.m3u8"))           # 404
        self.assertTrue(self.gone("/page"))                        # web page
        self.assertFalse(self.gone("/needs-ua"))                   # 403: maybe a geo-block
        self.assertFalse(self.gone("/slow", timeout=0.5))          # timeout
        self.assertFalse(self.gone("/master.m3u8"))                # working
        self.assertFalse(self.gone("/needs-ua", {"User-Agent": "Box/1"}))  # segment 404 only
        refused = {"url": "http://127.0.0.1:1/x.m3u8", "headers": {}, "drm": False}
        self.assertTrue(cs.check_link(refused, 2)[3])

    def test_hls_master_variant_and_segment(self):
        self.assertEqual(self.check("/master.m3u8"), ("OK", "HLS"))

    def test_missing_variant_is_dead(self):
        self.assertEqual(self.check("/empty.m3u8"), ("DEAD", "HTTP 404"))

    def test_dash_with_drm(self):
        self.assertEqual(self.check("/live.mpd"), ("OK", "DASH (DRM)"))

    def test_web_page_is_dead(self):
        self.assertEqual(self.check("/page")[0], "DEAD")

    def test_headers_are_sent(self):
        self.assertEqual(self.check("/needs-ua")[0], "DEAD")
        self.assertEqual(self.check("/needs-ua", {"User-Agent": "Box/1"})[0], "DEAD")  # its segment is missing
        FILES["/seg1.ts"] = FILES["/low/seg2.ts"]
        try:
            # /needs-ua serves the variant at the root, so its segments resolve to /seg*.ts
            FILES["/seg2.ts"] = FILES["/low/seg2.ts"]
            self.assertEqual(self.check("/needs-ua", {"User-Agent": "Box/1"}), ("OK", "HLS"))
        finally:
            FILES.pop("/seg1.ts", None)
            FILES.pop("/seg2.ts", None)

    def test_timeout(self):
        self.assertEqual(self.check("/slow", timeout=0.5)[0], "TIMEOUT")

    def test_connection_refused_is_error(self):
        entry = {"url": "http://127.0.0.1:1/x.m3u8", "headers": {}, "drm": False}
        self.assertEqual(cs.check_link(entry, 2)[0], "ERROR")

    def test_parse_playlist_headers_and_drm(self):
        text = "\n".join([
            "#EXTM3U",
            '#EXTINF:-1 group-title="Malaysia",Astro Ria',
            "#EXTVLCOPT:http-user-agent=Box/1",
            '#EXTHTTP:{"Referer":"https://r.example/"}',
            "#KODIPROP:inputstream.adaptive.license_type=clearkey",
            "#KODIPROP:inputstream.adaptive.stream_headers=Origin=https%3A%2F%2Fo.example",
            "https://a.example/live.mpd|X-Token=abc",
            '#EXTINF:-1 group-title="Sports",Arena',
            "http://b.example/index.m3u8",
        ])
        a, b = cs.parse_playlist(text)
        self.assertEqual((a["group"], a["name"], a["url"], a["drm"]),
                         ("Malaysia", "Astro Ria", "https://a.example/live.mpd", True))
        self.assertEqual(a["headers"], {"User-Agent": "Box/1", "Referer": "https://r.example/",
                                        "Origin": "https://o.example", "X-Token": "abc"})
        self.assertEqual((b["name"], b["headers"], b["drm"]), ("Arena", {}, False))


if __name__ == "__main__":
    unittest.main()

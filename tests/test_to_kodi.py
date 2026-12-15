import importlib.util
import os
import unittest

_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "to_kodi.py")
_spec = importlib.util.spec_from_file_location("to_kodi", _path)
tk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tk)

EXTINF = '#EXTINF:-1 group-title="Sports",Test'


def run(*lines):
    text, totals = tk.convert("#EXTM3U\n" + EXTINF + "\n" + "\n".join(lines) + "\n")
    return text.splitlines()[1:], totals


class ToKodiTest(unittest.TestCase):
    def test_base64_json_clearkey_becomes_hex_drm_legacy(self):
        out, totals = run(
            "#KODIPROP:inputstreamaddon=inputstream.adaptive",
            "#KODIPROP:inputstream.adaptive.manifest_type=dash",
            "#KODIPROP:inputstream.adaptive.license_type=clearkey",
            '#KODIPROP:inputstream.adaptive.license_key={"keys":[{"kty":"oct",'
            '"k":"6XdhQfnpSSc6BysOA1Bwqw","kid":"1ItgiCU8RD65TSfLeCj3Bw"}],"type":"temporary"}',
            "https://a/live/master.mpd")
        self.assertEqual(out, [
            EXTINF,
            "#KODIPROP:inputstreamaddon=inputstream.adaptive",
            "#KODIPROP:inputstream=inputstream.adaptive",
            "#KODIPROP:inputstream.adaptive.manifest_type=mpd",
            "#KODIPROP:inputstream.adaptive.drm_legacy=org.w3.clearkey|"
            "d48b6088253c443eb94d27cb7828f707:e9776141f9e949273a072b0e035070ab",
            "https://a/live/master.mpd"])
        self.assertEqual(totals["clearkey"], 1)

    def test_hex_pairs_and_python_dict(self):
        a, b = "0" * 31 + "1", "f" * 32
        out, _ = run("#KODIPROP:inputstream.adaptive.license_type=org.w3.clearkey",
                     f"#KODIPROP:inputstream.adaptive.license_key={a}:{b}", "https://a/x.mpd")
        self.assertIn(f"#KODIPROP:inputstream.adaptive.drm_legacy=org.w3.clearkey|{a}:{b}", out)
        out, _ = run(f"#KODIPROP:inputstream.adaptive.license_key={{'{a}':'{b}'}}", "https://a/x.mpd")
        self.assertIn(f"#KODIPROP:inputstream.adaptive.drm_legacy=org.w3.clearkey|{a}:{b}", out)

    def test_headers_fold_onto_url_first_value_wins(self):
        out, _ = run("#EXTVLCOPT:http-user-agent=(Mozilla/5.0 (X11; Linux)",
                     "#EXTVLCOPT:http-referrer=https://r/",
                     "#EXTVLCOPT:http-origin=https://o",
                     '#EXTHTTP:{"Referer":"https://first/"}',
                     "#EXTVLCOPT:network-caching=1000",
                     "http://a/1.m3u8")
        self.assertEqual(out, [
            EXTINF,
            "http://a/1.m3u8|Referer=https://first/&User-Agent=Mozilla/5.0%20(X11;%20Linux)"
            "&Origin=https://o"])

    def test_existing_pipe_kept_and_isa_gets_stream_headers(self):
        out, _ = run("#KODIPROP:inputstream.adaptive.license_type=com.widevine.alpha",
                     "#KODIPROP:inputstream.adaptive.license_key=https://lic/x",
                     "https://a/x.mpd|referrer=https://v/")
        self.assertIn("#KODIPROP:inputstream.adaptive.stream_headers=Referer=https://v/", out)
        self.assertIn("#KODIPROP:inputstream.adaptive.license_type=com.widevine.alpha", out)
        self.assertIn("#KODIPROP:inputstream.adaptive.license_key=https://lic/x", out)
        self.assertEqual(out[-1], "https://a/x.mpd|Referer=https://v/")

    def test_clearkey_type_without_key_on_plain_stream_is_dropped(self):
        out, _ = run("#KODIPROP:inputstream.adaptive.license_type=clearkey", "http://a/1234")
        self.assertEqual(out, [EXTINF, "http://a/1234"])

    def test_unreadable_key_left_as_found(self):
        out, totals = run("#KODIPROP:inputstream.adaptive.license_type=clearkey",
                          "#KODIPROP:inputstream.adaptive.license_key=abc:def", "https://a/x.mpd")
        self.assertIn("#KODIPROP:inputstream.adaptive.license_key=abc:def", out)
        self.assertEqual(totals["unconverted"], 1)

    def test_comments_and_plain_channels_untouched(self):
        text = "#EXTM3U\n" + EXTINF + "\n###KODIPROP:old\nhttp://a/1.ts\n"
        self.assertEqual(tk.convert(text)[0], text)


if __name__ == "__main__":
    unittest.main()

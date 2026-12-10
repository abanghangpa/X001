import importlib.util
import os
import unittest

_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "drop_watermark.py")
_spec = importlib.util.spec_from_file_location("drop_watermark", _path)
dw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dw)

WATERMARK = ('#EXTINF:-1 tvg-id="" tvg-name="1 Pix Media" tvg-logo="https://is.gd/trrPai" '
             'group-title="1 Pix Media",Brought to you by 1 Pix Media\n'
             "http://1pixmedia.better-than.tv/video.mp4\n")
REAL = ('#EXTINF:-1 tvg-id="AEW" group-title="AEW Wrestling",AEW Dynamite [9:00 PM ET]\n'
        "#EXTVLCOPT:http-referrer=http://a/\n"
        "http://a/1.m3u8|referer=http://a/\n")


class DropWatermarkTest(unittest.TestCase):
    def test_watermark_dropped_rest_kept_exactly(self):
        text = "#EXTM3U\n" + WATERMARK + "\n" + REAL
        new, n = dw.drop(text)
        self.assertEqual(n, 1)
        self.assertEqual(new, "#EXTM3U\n\n" + REAL)

    def test_name_alone_is_enough(self):
        text = '#EXTM3U\n#EXTINF:-1 group-title="Other", Brought to you by Someone\nhttp://x/v.mp4\n' + REAL
        new, n = dw.drop(text)
        self.assertEqual(n, 1)
        self.assertEqual(new, "#EXTM3U\n" + REAL)

    def test_tag_lines_of_the_watermark_go_too(self):
        text = ('#EXTM3U\n#EXTINF:-1 group-title="1 Pix Media",X\n#EXTVLCOPT:http-user-agent=U\n'
                "http://x/v.mp4\n" + REAL)
        new, n = dw.drop(text)
        self.assertEqual(n, 1)
        self.assertEqual(new, "#EXTM3U\n" + REAL)

    def test_comma_inside_quotes_is_not_the_name(self):
        line = '#EXTINF:-1 tvg-name="Brought to you by, nobody" group-title="News",CNN\n'
        self.assertFalse(dw.is_watermark(line.strip()))

    def test_nothing_to_drop_leaves_text_alone(self):
        text = "#EXTM3U\r\n" + REAL.replace("\n", "\r\n")
        new, n = dw.drop(text)
        self.assertEqual(n, 0)
        self.assertEqual(new, text)


if __name__ == "__main__":
    unittest.main()

import importlib.util
import os
import unittest

_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fixes", "apply.py")
_spec = importlib.util.spec_from_file_location("fixes_apply", _path)
fa = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fa)

SPLIT = [
    "#EXTM3U",
    "#EXTINF:-1",
    'tvg-logo="https://x/CBEEBBIES%20ASIA.png" group-title="KIDS",CBEEBBIES ASIA',
    "#KODIPROP:inputstream.adaptive.license_type=clearkey",
    "https://linearjitp-playback.astro.com.my/dash-wv/linear/5093/default_ott.mpd",
    "",
]


class SplitGluedTagsTest(unittest.TestCase):
    def test_glued_tag_moved_to_its_own_line(self):
        lines = ['#KODIPROP:inputstream.adaptive.license_key={"keys":[]}#EXTVLCOPT:http-user-agent=Mozilla/5.0 (X)',
                 "http://a/1.mpd"]
        self.assertEqual(fa.split_glued_tags(lines), 1)
        self.assertEqual(lines, ['#KODIPROP:inputstream.adaptive.license_key={"keys":[]}',
                                 "#EXTVLCOPT:http-user-agent=Mozilla/5.0 (X)", "http://a/1.mpd"])

    def test_commented_out_tag_left_alone(self):
        lines = ["###KODIPROP:inputstream.adaptive.license_key=aa:bb", "#EXTVLCOPT:http-user-agent=U"]
        before = list(lines)
        self.assertEqual(fa.split_glued_tags(lines), 0)
        self.assertEqual(lines, before)

    def test_ordinary_lines_untouched(self):
        lines = ['#EXTINF:-1 group-title="A#B",Ch #1', "http://a/x.m3u8#frag", ""]
        before = list(lines)
        self.assertEqual(fa.split_glued_tags(lines), 0)
        self.assertEqual(lines, before)


class JoinSplitExtinfTest(unittest.TestCase):
    def test_split_entry_joined(self):
        lines = list(SPLIT)
        self.assertEqual(fa.join_split_extinf(lines), 1)
        self.assertEqual(lines[1],
                         '#EXTINF:-1 tvg-logo="https://x/CBEEBBIES%20ASIA.png" group-title="KIDS",CBEEBBIES ASIA')
        self.assertEqual(lines[2:], SPLIT[3:])

    def test_whole_entries_untouched(self):
        lines = ["#EXTM3U", '#EXTINF:-1 group-title="News",CNN', "#EXTVLCOPT:http-user-agent=U",
                 "http://a/1.m3u8", ""]
        before = list(lines)
        self.assertEqual(fa.join_split_extinf(lines), 0)
        self.assertEqual(lines, before)

    def test_nameless_entry_before_a_link_left_alone(self):
        # nothing to join: the next line is the link itself
        lines = ["#EXTINF:-1", "http://a/1.m3u8"]
        self.assertEqual(fa.join_split_extinf(lines), 0)
        self.assertEqual(lines, ["#EXTINF:-1", "http://a/1.m3u8"])

    def test_comma_inside_quotes_is_not_a_name(self):
        self.assertFalse(fa.has_name('#EXTINF:-1 tvg-name="A, B"'))
        self.assertTrue(fa.has_name('#EXTINF:-1 tvg-name="A, B",A B'))

    def test_attributes_over_several_lines(self):
        lines = ["#EXTINF:-1", 'tvg-id="x"', 'group-title="KIDS",Kid TV', "http://a/k.m3u8"]
        self.assertEqual(fa.join_split_extinf(lines), 1)
        self.assertEqual(lines, ['#EXTINF:-1 tvg-id="x" group-title="KIDS",Kid TV', "http://a/k.m3u8"])

    def test_rules_still_apply_after_joining(self):
        lines = list(SPLIT)
        fa.join_split_extinf(lines)
        n = fa.apply_rules(lines, [{"link_contains": "/linear/5093/", "name": "CBeebies Asia"}])
        self.assertEqual(n, 1)
        self.assertTrue(lines[1].endswith(",CBeebies Asia"))


if __name__ == "__main__":
    unittest.main()

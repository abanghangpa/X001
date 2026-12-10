import importlib.util
import os
import unittest

_here = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "learn_arrangement", os.path.join(_here, "..", "scripts", "learn_arrangement.py"))
la = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(la)
al = la._al


def m3u(*rows):
    """rows: (folder, name, url) -> M3U text"""
    return "#EXTM3U\n" + "".join(f'#EXTINF:-1 group-title="{g}",{n}\n{u}\n' for g, n, u in rows)


BEFORE = m3u(
    ("Malaysia TV", "TV1", "http://x/tv1"),
    ("Malaysia TV · Sooka", "Drama Hebat", "http://x/dh"),
    ("Malaysia TV · Sooka", "Gusto", "http://x/gusto"),
    ("Malaysia TV · Sooka", "Asian", "http://x/asian"),
    ("News", "CNN", "http://x/cnn"),
    ("News", "Bloomberg", "http://x/bb"),
    ("Events · Football", "A vs B | Ch (10/12 22:30)", "http://x/ch"),
    ("Events · Hockey", "C vs D", "http://x/hk"),
    ("Sports", "Astro Arena", "http://x/arena"),
    ("Kids", "Cartoon Network", "http://x/cn"),
)


class LearnTest(unittest.TestCase):
    def learned(self, after_text, layout=None, order=None, overrides=None):
        before = la.rows(BEFORE)
        after = la.rows(after_text)
        return la.learn(before, after, dict(layout or {}), list(order or []), dict(overrides or {}))

    def test_emptied_folders_merge_into_where_their_channels_went(self):
        after = m3u(
            ("Sports", "A vs B | Ch (10/12 22:30)", "http://x/ch"),
            ("Sports", "C vs D", "http://x/hk"),
            ("Sports", "Astro Arena", "http://x/arena"),
            ("Malaysia", "TV1", "http://x/tv1"),
            ("Movies & Series", "Drama Hebat", "http://x/dh"),
            ("Malaysia", "Gusto", "http://x/gusto"),
            ("Malaysia", "Asian", "http://x/asian"),
            ("News", "CNN", "http://x/cnn"),
            ("News", "Bloomberg", "http://x/bb"),
            ("Kids", "Cartoon Network", "http://x/cn"),
        )
        layout, order, overrides, _ = self.learned(after)
        self.assertEqual(layout["Events · Football"], "Sports")
        self.assertEqual(layout["Events"], "Sports")          # a new Events sub-folder follows
        self.assertEqual(layout["Malaysia TV"], "Malaysia")
        self.assertEqual(layout["Malaysia TV · Sooka"], "Malaysia")
        self.assertEqual(order, ["Sports", "Malaysia", "Movies & Series", "News", "Kids"])
        # only the channel that went somewhere its folder doesn't go is remembered
        self.assertEqual(overrides, {("x/dh", "Drama Hebat"): "Movies & Series"})

    def test_moved_and_deleted_channels(self):
        after = m3u(
            ("Malaysia TV", "TV1", "http://x/tv1"),
            ("Malaysia TV · Sooka", "Drama Hebat", "http://x/dh"),
            ("Malaysia TV · Sooka", "Gusto", "http://x/gusto"),
            ("Malaysia TV · Sooka", "Asian", "http://x/asian"),
            ("News", "CNN", "http://x/cnn"),
            ("Entertainment", "Bloomberg", "http://x/bb"),           # moved
            ("Events · Football", "A vs B | Ch (10/12 22:30)", "http://x/ch"),
            ("Events · Hockey", "C vs D", "http://x/hk"),
            ("Sports", "Astro Arena", "http://x/arena"),
            # Cartoon Network deleted
        )
        layout, order, overrides, _ = self.learned(after)
        self.assertEqual(overrides[("x/bb", "Bloomberg")], "Entertainment")
        self.assertEqual(overrides[("x/cn", "Cartoon Network")], al.DROP)
        self.assertNotIn("Kids", order)  # emptied by the deletion alone: nowhere to merge it
        self.assertNotIn("Kids", layout)

    def test_moving_back_forgets_the_override(self):
        after = la.rows(BEFORE)
        layout, order, overrides, _ = la.learn(
            la.rows(BEFORE), after, {}, [], {("x/bb", "Bloomberg"): "Entertainment"})
        self.assertNotIn(("x/bb", "Bloomberg"), overrides)

    def test_round_trip_files(self):
        import tempfile
        d = tempfile.mkdtemp()
        lp, op = os.path.join(d, "layout.csv"), os.path.join(d, "overrides.csv")
        la.write_layout(lp, {"Events": "Sports", "Malaysia TV · Sooka": "Malaysia"},
                        ["Sports", "Malaysia", "News"])
        la.write_overrides(op, {("x/bb", "Bloomberg, the channel"): "Entertainment"})
        layout, order = al.load_layout(lp)
        self.assertEqual(layout, {"Events": "Sports", "Malaysia TV · Sooka": "Malaysia"})
        self.assertEqual(order, ["Sports", "Malaysia", "News"])
        self.assertEqual(al.load_overrides(op), {("x/bb", "Bloomberg, the channel"): "Entertainment"})


class ShownFolderTest(unittest.TestCase):
    def test_whole_folder_then_top_folder(self):
        layout = {"Events": "Sports", "Malaysia TV · Sooka": "Malaysia"}
        self.assertEqual(al.shown_folder(layout, "Events", "Tennis"), ("Sports", ""))
        self.assertEqual(al.shown_folder(layout, "Malaysia TV", "Sooka"), ("Malaysia", ""))
        self.assertEqual(al.shown_folder(layout, "Malaysia TV", "RTM Special"), ("Malaysia TV", "RTM Special"))
        self.assertEqual(al.shown_folder(layout, "News", ""), ("News", ""))


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Unit tests for scripts/normalise_footonsat.py (stdlib only, no pytest needed).

Run from the repo root:
    python -m unittest discover -s tests -v
"""
import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

_spec = importlib.util.spec_from_file_location(
    "normalise_footonsat", os.path.join(REPO, "scripts", "normalise_footonsat.py"))
nf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(nf)


class CleanNameTest(unittest.TestCase):
    def test_box_separator_becomes_pipe(self):
        self.assertEqual(nf.clean_name("BA┃ ARENA SPORT 3 HD"), "BA | ARENA SPORT 3 HD")

    def test_trailing_pipe_removed(self):
        self.assertEqual(nf.clean_name("NL┃ HBO MAX SPORT 1 |"), "NL | HBO MAX SPORT 1")

    def test_whitespace_collapsed(self):
        self.assertEqual(nf.clean_name("  a   b  "), "a b")

    def test_plain_name_untouched(self):
        self.assertEqual(nf.clean_name("ZIGGO SPORT 5 4K"), "ZIGGO SPORT 5 4K")

    def test_only_pipes_gives_empty(self):
        self.assertEqual(nf.clean_name("┃ |"), "")


class GroupLabelTest(unittest.TestCase):
    def test_date_moves_before_time(self):
        self.assertEqual(nf.group_label("22:30 10/12 | Kairat Almaty vs Universitatea Craiova"),
                         "10/12 22:30 | Kairat Almaty vs Universitatea Craiova")

    def test_unparseable_group_kept(self):
        self.assertEqual(nf.group_label("Some Other Group"), "Some Other Group")

    def test_label_sorts_alphabetically_as_chronologically(self):
        labels = ["11/12 03:00 | C", "10/12 22:30 | A", "11/12 00:45 | B"]
        self.assertEqual(sorted(labels, key=nf.group_sort_key),
                         ["10/12 22:30 | A", "11/12 00:45 | B", "11/12 03:00 | C"])

    def test_unknown_groups_sort_last(self):
        labels = ["Zzz", "10/12 22:30 | A"]
        self.assertEqual(sorted(labels, key=nf.group_sort_key),
                         ["10/12 22:30 | A", "Zzz"])


class MainIntegrationTest(unittest.TestCase):
    """End-to-end run of main() with a small fixture list."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def _write(self, name, content):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path

    def _raw_entry(self, name, group, url, extra_opts=0):
        lines = [f'#EXTINF:-1 tvg-id="x" group-title="{group}",{name}']
        for i in range(extra_opts):
            lines.append(f"#EXTVLCOPT:http-header=X-Test-{i}=v")
        lines.append(url)
        return "\n".join(lines) + "\n"

    def _fixture(self):
        """22 channels in 3 matches (raw order scrambled); one link repeats inside
        a match (dropped), one link airs two matches (kept in both)."""
        parts = ["#EXTM3U\n"]
        # Match C first in the file on purpose: output must reorder it last
        for i in range(4):
            parts.append(self._raw_entry(f"Channel {i:02d}┃ HD |", "03:00 11/12 | Match C",
                                         f"http://x/{i:02d}.m3u8", extra_opts=1))
        parts.append(self._raw_entry("Dup In Match", "03:00 11/12 | Match C",
                                     "http://x/00.m3u8"))  # same url+group -> dropped
        for i in range(10):
            parts.append(self._raw_entry(f"Channel {i:02d}┃ HD", "22:30 10/12 | Match A",
                                         f"http://x/{i:02d}.m3u8"))
        for i in range(8):
            parts.append(self._raw_entry(f"Other {i:02d}", "00:45 11/12 | Match B",
                                         f"http://y/{i:02d}.m3u8"))
        src = self._write("raw.m3u", "".join(parts))
        out = os.path.join(self.dir, "ip7.m3u")
        return src, out

    def _run(self, src, out):
        old = sys.argv
        sys.argv = ["normalise_footonsat.py", "--in", src, "--out", out]
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                nf.main()
        finally:
            sys.argv = old

    def _read(self, path):
        with open(path, encoding="utf-8") as f:
            return f.read()

    def _read_groups(self, text):
        return [line.split('group-title="', 1)[1].split('"', 1)[0]
                for line in text.splitlines() if line.startswith("#EXTINF")]

    def test_output_shape(self):
        src, out = self._fixture()
        self._run(src, out)
        text = self._read(out)

        # one sidebar folder, date-first match labels
        groups = self._read_groups(text)
        self.assertTrue(all(g.startswith("FootOnSat · ") for g in groups))
        self.assertIn("FootOnSat · 10/12 22:30 | Match A", groups)
        # match order: A (10/12) -> B -> C even though the file had C first
        order = list(dict.fromkeys(groups))
        self.assertEqual(order, ["FootOnSat · 10/12 22:30 | Match A",
                                 "FootOnSat · 11/12 00:45 | Match B",
                                 "FootOnSat · 11/12 03:00 | Match C"])
        # channels sorted by name inside Match C: 00,01,02,03 (the dup went out)
        self.assertEqual(text.count("http://x/00.m3u8"), 2)  # kept in match A and C
        self.assertEqual(text.count("Dup In Match"), 0)

    def test_names_tidied(self):
        src, out = self._fixture()
        self._run(src, out)
        text = self._read(out)
        self.assertIn(",Channel 00 | HD", text)  # "Channel 00┃ HD" cleaned
        self.assertNotIn("┃", text)
        self.assertNotIn(",Channel 01 | HD |", text)  # trailing pipe gone

    def test_auth_opts_preserved(self):
        src, out = self._fixture()
        self._run(src, out)
        text = self._read(out)
        self.assertIn("#EXTVLCOPT:http-header=X-Test-0=v", text)

    OLD = "#EXTM3U\n#EXTINF:-1,Old\nhttp://old\n"

    def _refused(self, raw):
        """The run fails, and the existing file stays as it was."""
        out = self._write("ip7.m3u", self.OLD)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as e:
            self._run(self._write("raw.m3u", raw), out)
        self.assertEqual(e.exception.code, 1)
        self.assertEqual(self._read(out), self.OLD)

    def test_source_that_ran_dry_keeps_the_file_without_failing(self):
        one = self._raw_entry("A", "03:00 11/12 | M", "http://x/a")
        for raw in ("#EXTM3U\n" + one, "#EXTM3U\n# Total links : 0\n"):
            out = self._write("ip7.m3u", self.OLD)
            said = io.StringIO()
            old = sys.argv
            sys.argv = ["x", "--in", self._write("raw.m3u", raw), "--out", out]
            try:
                with contextlib.redirect_stdout(said):
                    nf.main()
            finally:
                sys.argv = old
            self.assertEqual(self._read(out), self.OLD)
            self.assertIn("::warning", said.getvalue())

    def test_many_listed_but_few_readable_refused(self):
        # e.g. the links moved to another form: that is a broken list, not a short one
        self._refused("#EXTM3U\n" + self._raw_entry("A", "03:00 11/12 | M", "http://x/a")
                      + "".join(self._raw_entry(f"C{i}", "03:00 11/12 | M", f"rtmp://x/{i}")
                                for i in range(40)))

    def test_short_list_with_nothing_usable_refused(self):
        self._refused("#EXTM3U\n" + self._raw_entry("A", "03:00 11/12 | M", "http://127.0.0.1/a"))

    def test_page_that_is_no_playlist_refused(self):
        self._refused("<html>Sorry</html>")
        self._refused("")

    def test_too_few_channels_with_no_file_to_keep_refused(self):
        src = self._write("raw.m3u", "#EXTM3U\n" + self._raw_entry("A", "03:00 11/12 | M", "http://x/a"))
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self._run(src, os.path.join(self.dir, "none.m3u"))

    def test_shrink_beyond_ratio_refused(self):
        src, out = self._fixture()
        # the same Match A had 40 links last time and now has 10 -> source broke -> refuse
        with open(out, "w", encoding="utf-8") as f:
            f.write("#EXTM3U\n")
            for i in range(40):
                f.write(f'#EXTINF:-1 group-title="FootOnSat · 10/12 22:30 | Match A",Old {i}\n'
                        f"http://old/{i}\n")
        with self.assertRaises(SystemExit):
            self._run(src, out)
        self.assertIn("http://old/39", self._read(out))

    def test_finished_matches_dropping_off_is_accepted(self):
        src, out = self._fixture()
        # last weekend's 100 links were for other matches; they finished, so the
        # smaller list of new matches replaces them
        with open(out, "w", encoding="utf-8") as f:
            f.write("#EXTM3U\n")
            for i in range(100):
                f.write(f'#EXTINF:-1 group-title="FootOnSat · 07/12 21:00 | Old Match",Old {i}\n'
                        f"http://old/{i}\n")
        self._run(src, out)
        text = self._read(out)
        self.assertNotIn("http://old/", text)
        self.assertIn("Match A", text)


if __name__ == "__main__":
    unittest.main()

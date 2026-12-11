"""beat-edit: the rough-cut auto cutter and the word -> time map everything hangs off."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skills" / "beat-edit" / "scripts"))
from beats import floor_snap  # noqa: E402
from lib import cut_duration, kept_words, src_to_cut  # noqa: E402
from roughcut import auto_segments, parse_ids  # noqa: E402


def W(i, text, s, e):
    return {"id": i, "text": text, "start": s, "end": e, "prob": 0.9}


WORDS = [W(0, "Hello", 0.5, 0.8), W(1, "there.", 0.85, 1.2),      # close: one segment
         W(2, "Um,", 2.0, 2.3),                                   # filler after a long pause
         W(3, "this", 2.5, 2.7), W(4, "is", 2.72, 2.8),
         W(5, "this", 3.0, 3.2), W(6, "is", 3.22, 3.3), W(7, "it.", 3.32, 3.6)]


class AutoCut(unittest.TestCase):
    def test_fillers_and_long_pauses_split(self):
        segs = auto_segments(WORDS, 5.0)
        self.assertEqual(len(segs), 2)
        self.assertEqual(segs[0], {"in": 0.42, "out": 1.32})
        # the second segment starts after the filler, never inside it
        self.assertGreaterEqual(segs[1]["in"], 2.3)

    def test_dropped_retake_is_cut_without_pad_bleed(self):
        segs = auto_segments(WORDS, 5.0, drop={3, 4})
        last = segs[-1]
        self.assertGreaterEqual(last["in"], 2.8)      # pad stops at the dropped word's end
        self.assertAlmostEqual(last["out"], 3.72)

    def test_parse_ids(self):
        self.assertEqual(parse_ids("3-5,9"), {3, 4, 5, 9})
        self.assertEqual(parse_ids(""), set())


class TimeMap(unittest.TestCase):
    CUTS = {"segments": [{"in": 0.4, "out": 1.3}, {"in": 2.9, "out": 3.7}]}

    def test_src_to_cut(self):
        self.assertAlmostEqual(src_to_cut(0.4, self.CUTS), 0.0)
        self.assertAlmostEqual(src_to_cut(3.0, self.CUTS), 1.0)
        self.assertIsNone(src_to_cut(2.0, self.CUTS))
        self.assertAlmostEqual(cut_duration(self.CUTS), 1.7)

    def test_kept_words_follow_a_trim(self):
        kept = {w["id"]: w for w in kept_words(WORDS, self.CUTS)}
        self.assertEqual(sorted(kept), [0, 1, 5, 6, 7])
        self.assertAlmostEqual(kept[5]["cut_start"], 1.0)
        # trimming the first segment shifts later words; the ids stay the same
        trimmed = {"segments": [{"in": 0.4, "out": 0.9}, {"in": 2.9, "out": 3.7}]}
        k2 = {w["id"]: w for w in kept_words(WORDS, trimmed)}
        self.assertAlmostEqual(k2[5]["cut_start"], 0.6)

    def test_floor_snap_never_starts_late(self):
        self.assertAlmostEqual(floor_snap(2.4867, 30), 2.466667)
        self.assertAlmostEqual(floor_snap(2.5, 30), 2.5)


if __name__ == "__main__":
    unittest.main()

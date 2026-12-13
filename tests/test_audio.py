import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class Audio(unittest.TestCase):
    def test_timing_and_loudness_limits(self):
        from sound import thresholds

        with self.assertRaises(ValueError):
            thresholds(1, 1.25, -16, -2)
        with self.assertRaises(ValueError):
            thresholds(1, 1, -25, -2)
        with self.assertRaises(ValueError):
            thresholds(1, 1, -16, 0.2)
        thresholds(2, 2.01, -16, -1.6)

    def test_distinct_background(self):
        from sound import bed

        with TemporaryDirectory() as temp:
            a, b = [Path(temp) / f"{i}.wav" for i in range(2)]
            bed(a, 1.2, 1)
            bed(b, 1.2, 2)
            self.assertNotEqual(a.read_bytes()[:20000], b.read_bytes()[:20000])

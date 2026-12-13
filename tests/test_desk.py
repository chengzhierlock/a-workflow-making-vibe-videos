import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class Editorial(unittest.TestCase):
    def test_feed_and_history(self):
        from desk import headlines, rank

        data = b"<rss><channel><item><title>New film</title><link>https://test.org/a</link></item></channel></rss>"
        rows = headlines(data)
        self.assertEqual(rows[0]["url"], "https://test.org/a")
        self.assertEqual(rank(rows, ["New Film!"], {}), [])

    def test_csv_roundtrip(self):
        from desk import ingest

        with TemporaryDirectory() as tmp:
            raw = Path(tmp) / "rows.csv"
            history = Path(tmp) / "history.json"
            raw.write_text(
                "作品ID,窗口,栏目,时长,播放量,点赞量,完播率\n1,24,测试,60,200,10,35%\n",
                encoding="utf8",
            )
            ingest(raw, history)
            self.assertEqual(len(ingest(raw, history)), 1)

    def test_feedback_min_sample(self):
        from desk import learn

        rows = [
            dict(
                id=str(i),
                window=72,
                series="科普",
                seconds=60,
                finish=0.6,
                follow_rate=0.02,
            )
            for i in range(3)
        ]
        self.assertEqual(learn(rows[:2]), {})
        self.assertIn("科普", learn(rows))

    def test_clip_cache_never_touches_old_outputs(self):
        from desk import inventory

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "original.mp4").write_bytes(b"original")
            (root / ("a" * 64 + ".mp4")).write_bytes(b"cached")
            self.assertEqual(inventory(root)["bytes"], 6)

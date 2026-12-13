import os
import tempfile
import unittest
from pathlib import Path


class Cache(unittest.TestCase):
    def test_only_old_hashed_entries_can_be_pruned(self):
        from desk import expired

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old = root / ("a" * 64 + ".mp4")
            new = root / ("b" * 64 + ".mp4")
            other = root / "my-edit.mp4"
            for p in [old, new, other]:
                p.write_bytes(b"x")
            for p in [old, other]:
                os.utime(p, (0, 0))
            self.assertEqual(list(expired(root, 30)), [old])
            self.assertTrue(old.exists())

    def test_topic_has_source_and_hook(self):
        from desk import brief

        item = {
            "title": "示例",
            "series": "AI新鲜事",
            "hook": "演示",
            "url": "https://example.org",
            "question": "要省几步？",
            "visual": "前后对比",
        }
        doc = brief(item)
        self.assertEqual(doc["hook"], "演示")
        self.assertEqual(doc["sources"][0]["url"], item["url"])
        self.assertEqual(doc["shots"][0]["narration"][0], item["question"])

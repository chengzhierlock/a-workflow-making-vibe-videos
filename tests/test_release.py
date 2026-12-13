import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import story


class Release(unittest.TestCase):
    def test_changing_media_invalidates_review(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(story, "ROOT", Path(tmp)),
        ):
            f = Path(tmp) / "assets" / "example.png"
            f.parent.mkdir()
            f.write_bytes(b"first image")
            doc = {"shots": [{"image": "example.png"}]}
            key = story.review_key(doc)
            f.write_bytes(b"new image")
            self.assertNotEqual(key, story.review_key(doc))

    def test_nothing_missing_in_reviewed_sample(self):
        from pipeline import read

        doc = read(story.ROOT / "examples/quick.json")
        doc["review"] = {
            "digest": story.review_key(doc),
            "notes": "已逐条比对",
            "reviewer": "复核员",
        }
        self.assertEqual(story.inspect_script(doc, True)["errors"], [])
        doc["shots"][0]["title"] = "新题目"
        self.assertIn("复核", str(story.inspect_script(doc, True)["errors"]))

    def test_bad_values_are_refused_before_tts(self):
        for kind, values in [
            ("count", ["nope"]),
            ("layers", list("abcde")),
            ("type", list("12345")),
        ]:
            doc = {
                "title": "测试",
                "shots": [
                    dict(title="测试", kind=kind, values=values, narration="口播")
                ],
            }
            self.assertTrue(story.inspect_script(doc)["errors"])

    def test_short_manual_phrases_remain_whole(self):
        cues = story.captions("Qwen-SVG|是一种思路。", 0, 3000)
        self.assertEqual([c["text"] for c in cues], ["Qwen-SVG", "是一种思路。"])

    def test_cache_identity_with_media_take(self):
        from types import SimpleNamespace

        from pipeline import plan_for

        opts = SimpleNamespace(preview=False, workers=1, check=False, rebuild=False)
        seq = [dict(title=x, duration=1500) for x in "ABC"]
        doc = {"title": "样片"}
        a = plan_for(seq, doc, opts, Path("."))
        seq[1]["title"] = "New"
        b = plan_for(seq, doc, opts, Path("."))
        self.assertEqual(
            [x["path"] == y["path"] for x, y in zip(a["jobs"], b["jobs"])],
            [True, False, True],
        )

    def test_release_review_does_not_transfer_to_updated_script(self):
        from desk import reviewed
        from pipeline import read, write

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "draft.json"
            d = read(story.ROOT / "examples/quick.json")
            write(p, d)
            with self.assertRaises(ValueError):
                reviewed(p, "stale", "复核员", "edit", Path(tmp))

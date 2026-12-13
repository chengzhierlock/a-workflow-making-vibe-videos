import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import lib_html
import lib_tts


class Production(unittest.TestCase):
    def test_cache_changes_with_copy_voice_and_rate(self):
        with tempfile.TemporaryDirectory() as tmp:

            async def synth(text, voice, rate, volume, path):
                Path(path).write_bytes(b"test")
                return path

            with (
                patch.object(lib_tts, "synth_one", side_effect=synth) as call,
                patch.object(lib_tts, "probe_duration", return_value=1.0),
            ):

                def take(text="画面声音", title="标题", **kw):
                    return lib_tts.build_audio(
                        dict(slides=[dict(narration=text, title=title)], **kw), tmp
                    )

                a = take()
                b = take(title="新标题")
                self.assertEqual(a[1], b[1])
                self.assertEqual(b[0][0]["title"], "新标题")
                self.assertNotEqual(a[1], take("新口播稿")[1])
                take(rate="+18%")
                take(voice="V2")
                self.assertEqual(call.call_count, 4)

    def test_no_player_hint_in_export(self):
        self.assertNotIn(
            "F11",
            lib_html.render_html({}, [], 0).split("<body>")[-1].split("<script>")[0],
        )

    def test_caption_safe_split(self):
        from story import captions

        text = "今天，GPT-6.3 和 Qwen-SVG，花了49.98美元。你觉得贵吗？"
        cues = captions(text, 0, 5000)
        joined = "".join(x["text"] for x in cues)
        for word in ["GPT-6.3", "Qwen-SVG", "49.98美元"]:
            self.assertTrue(any(word in c["text"] for c in cues))
        self.assertEqual(cues[-1]["end"], 5000)
        self.assertIn("你觉得贵吗", joined)
        self.assertTrue(all(x["end"] > x["start"] for x in cues))

    def test_preflight_catches_known_defects(self):
        from story import inspect_script

        doc = {
            "title": "测试",
            "slides": [
                {
                    "title": "注意<>价格",
                    "image": "absent.png",
                    "items": [{"p": "同档位约为对手的四成"}],
                    "narration": ["同档位，对手大约要四倍。"],
                }
            ],
        }
        errors = str(inspect_script(doc)["errors"])
        for key in ["标记", "倍数", "素材"]:
            self.assertIn(key, errors)

    def test_release_requires_review_sources_and_rights(self):
        from story import inspect_script, review_key

        doc = {
            "title": "测试",
            "shots": [{"title": "测试", "narration": "看到了吗？", "sources": ["bad"]}],
        }
        errors = str(inspect_script(doc, True)["errors"])
        for key in ["复核", "来源", "授权"]:
            self.assertIn(key, errors)
        key = review_key(doc)
        doc["review"] = {"digest": key}
        self.assertEqual(review_key(doc), key)
        doc["title"] = "改动"
        self.assertNotEqual(review_key(doc), key)

    def test_shots_and_srt(self):
        from story import shots, srt

        pages = [
            dict(
                title="分镜",
                duration=5000,
                sentences=[
                    dict(start=0.1, dur=2, text="一朵花。"),
                    dict(start=2.5, dur=2, text="变蓝了。"),
                ],
            )
        ]
        seq = shots(pages)
        self.assertEqual(len(seq), 2)
        self.assertEqual(sum(s["duration"] for s in seq), 5000)
        self.assertIn("00:00:02,500", srt(seq))

    def test_shot_cache_is_local(self):
        from pipeline import shot_key

        s = dict(title="A", duration=3000)
        a = shot_key(s, "频道", 30, 1080)
        self.assertNotEqual(a, shot_key(s, "频道", 12, 540))
        self.assertNotEqual(a, shot_key(dict(s, title="B"), "频道", 30, 1080))
        self.assertEqual(a, shot_key(dict(s), "频道", 30, 1080))

    def test_names_cannot_escape(self):
        from pipeline import safe_name

        for name in ["..", "a/b", "D:\\test", "NUL", "a:stream"]:
            with self.assertRaises(ValueError):
                safe_name(name)

    def test_dedup_rank_and_metrics(self):
        from desk import metric, rank, summarize

        rows = [
            dict(title="花朵", series="原理", scores=[4, 5, 5, 4, 5]),
            dict(title="花朵！", series="原理", scores=[4, 5, 5, 4, 5]),
            dict(title="旧题", series="原理", scores=[5] * 5),
        ]
        self.assertEqual(len(rank(rows, ["旧题"], {})), 1)
        raw = dict(
            id="X",
            window="24",
            series="原理",
            seconds="60",
            plays="200",
            likes="10",
            collects="3",
            follows="2",
            finish="35%",
            avg="21",
            skip2="20%",
            stay5="60%",
        )
        one = metric(raw)
        self.assertEqual(one["like_rate"], 0.05)
        self.assertAlmostEqual(one["finish"], 0.35)
        self.assertIn("原理", str(summarize([one])))
        with self.assertRaises(ValueError):
            metric(dict(raw, finish="105%"))
        with self.assertRaises(ValueError):
            metric(dict(raw, plays="0"))


if __name__ == "__main__":
    unittest.main()

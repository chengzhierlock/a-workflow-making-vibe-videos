"""Optional local smoke test. Uses FFmpeg test tones instead of an external TTS account."""

import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(
    os.getenv("STUDIO_E2E") == "1", "set STUDIO_E2E=1 with Chrome, Node and FFmpeg"
)
class RealExport(unittest.TestCase):
    def test_release_media_cache_and_legacy(self):
        (ROOT / "_work").mkdir(exist_ok=True)
        with TemporaryDirectory(dir=ROOT / "_work") as tmp:
            base = Path(tmp)
            for f in [*ROOT.glob("*.py"), *ROOT.glob("*.js")]:
                shutil.copyfile(f, base / f.name)
            shutil.copytree(ROOT / "studio", base / "studio")
            assets = base / "assets"
            assets.mkdir()
            env = os.environ.copy()
            env["PYTHONUTF8"] = "1"
            env["NODE_MODULES"] = os.pathsep.join(
                [
                    str(ROOT / "node_modules"),
                    os.getenv(
                        "NODE_MODULES", str(ROOT.parent / "_tools" / "node_modules")
                    ),
                ]
            )
            env.pop("WORKFLOW_BIN", None)

            def run(*args):
                subprocess.run(
                    [sys.executable, *args], env=env, cwd=base, check=True, timeout=200
                )

            def save(doc):
                (base / "test.json").write_text(
                    json.dumps(doc, ensure_ascii=False), encoding="utf8"
                )

            def load(path):
                return json.loads((base / path).read_text(encoding="utf8"))

            for filename, src in [
                ("demo.mp4", "testsrc2=size=216x384:rate=12:duration=4"),
                ("still.png", "color=c=orange:size=216x384:duration=0.04"),
            ]:
                subprocess.run(
                    [
                        os.getenv("FFMPEG_BIN", "ffmpeg"),
                        "-v",
                        "error",
                        "-f",
                        "lavfi",
                        "-i",
                        src,
                        str(assets / filename),
                    ],
                    check=True,
                )
            (base / "local.py").write_text(
                """
import pipeline, subprocess, lib_tts
async def voice(text, voice, rate, volume, path):
    subprocess.run([pipeline.FFMPEG,'-v','error','-f','lavfi','-i',
                    'sine=frequency=250:duration=1.4',path],check=True)
    return path
lib_tts.synth_one=voice
raise SystemExit(pipeline.main())
""",
                encoding="utf8",
            )
            doc = {
                "title": "分镜检查",
                "rights": "自制测试图和授权示例",
                "sources": [dict(id="a", title="自制", type="示意", claim="示例")],
                "publish": dict(
                    title="检查",
                    covers=["第一张", "第二张"],
                    description="演示",
                    tags=["测试"],
                    comment="效果如何？",
                ),
                "shots": [
                    dict(title="画面", narration=["测试语音"], sources=["a"], **shot)
                    for shot in [
                        dict(kind="video", video="demo.mp4"),
                        dict(kind="photo", image="still.png"),
                        dict(
                            kind="bars",
                            values=[
                                dict(label="甲", value=80),
                                dict(label="乙", value=40),
                            ],
                        ),
                    ]
                ],
            }
            save(doc)
            run("local.py", "test.json", "--check")
            key = load("_work/v2-test/report.json")["digest"]
            run("desk.py", "reviewed", "test.json", key, "test", "自动测试夹具")
            run("local.py", "test.json", "--release")
            out = base / "output/test_发布"
            self.assertTrue((out / "成片.mp4").exists())
            self.assertTrue((out / "字幕.srt").exists())
            self.assertTrue(load("output/test_发布/质检报告.json")["full_decode"])
            doc["shots"][1]["title"] = "修改一镜"
            save(doc)
            run("local.py", "test.json", "--resume")
            self.assertEqual(load("output/test_样片/质检报告.json")["reused"], 2)
            save(
                dict(
                    title="旧版",
                    slides=[dict(type="cover", title="一镜", narration="测试语音")],
                )
            )
            run("local.py", "test.json", "--legacy", "--workers", "1")
            self.assertGreater((base / "output/test.mp4").stat().st_size, 1000)

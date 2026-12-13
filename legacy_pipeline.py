"""Compatibility exporter for the original HTML pages and style collection."""

import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import lib_html
import lib_tts
from lib_ffmpeg import FFMPEG
from story import ROOT


def export(doc, name, workers, capture, music):
    from pipeline import CACHE, write
    from sound import mix

    work = ROOT / "_work" / ("legacy-" + name)
    work.mkdir(exist_ok=True, parents=True)
    output = ROOT / "output"
    output.mkdir(exist_ok=True)
    slides, tracks, seconds = lib_tts.build_audio(doc, str(CACHE))
    write(
        work / "timeline.json", dict(slides=slides, audio_files=tracks, total=seconds)
    )
    ms = round(seconds * 1000)
    html = work / "play.html"
    write(html, lib_html.render_html(doc, slides, ms))
    env = os.environ.copy()
    base = Path(os.getenv("WORK_ROOT", ROOT.parent))
    env["NODE_PATH"] = os.getenv("NODE_MODULES", str(base / "_tools" / "node_modules"))
    env["CAPTURE_LOG"] = str(work / "capture.log")
    env["WORKFLOW_BIN"] = "0"
    script = ROOT / ("capture_seek.js" if capture == "seek" else "capture.js")
    audio = mix(tracks, seconds, work, music, doc)
    with TemporaryDirectory(dir=work) as tmp:
        frames = Path(tmp) / "frames"
        subprocess.run(
            [
                "node",
                str(script),
                str(html),
                str(frames),
                str(ms),
                "--workers",
                str(workers),
            ],
            check=True,
            env=env,
        )
        count = int(ms * 30 / 1000 + 0.5)
        if not all((frames / f"f{i:05}.jpg").is_file() for i in range(count)):
            raise ValueError("旧版抓帧不完整")
        target = output / (name + ".mp4")
        temporary = Path(tmp) / "legacy.mp4"
        subprocess.run(
            [
                FFMPEG,
                "-v",
                "error",
                "-y",
                "-framerate",
                "30",
                "-i",
                str(frames / "f%05d.jpg"),
                "-i",
                str(audio),
                "-vf",
                "unsharp=5:5:0.5:5:5:0.2",
                "-c:v",
                "libx264",
                "-crf",
                "17",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "copy",
                "-movflags",
                "+faststart",
                str(temporary),
            ],
            check=True,
        )
        temporary.replace(target)
        print(target)

"""Douyin studio. Preflight -> voice -> shot review -> cached H.264 -> local publish kit."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import lib_tts
from lib_ffmpeg import FFMPEG, FFPROBE
from story import ROOT, SERIES, asset, digest, inspect_script, review_key, shots, srt

CACHE = ROOT / "_work" / "v2-cache"
STAGE = ROOT / "studio"


def safe_name(name):
    name = name.strip()
    if (
        not name
        or name.endswith(".")
        or re.search(r'[\\/:*?"<>|\x00-\x1f]', name)
        or re.match(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", name)
    ):
        raise ValueError("无效输出名 " + name)
    return name


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, data):
    if not isinstance(data, str):
        data = json.dumps(data, ensure_ascii=False, indent=2)
    path.write_text(data, encoding="utf8")


def file_hash(path):
    h = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 512), b""):
            h.update(chunk)
    return h.hexdigest()


def shot_key(shot, account, fps, width):
    renderer = [file_hash(STAGE / x) for x in ("stage.html", "render.js")]
    return digest(
        [renderer, shot, account, fps, width, os.environ.get("RENDER_REV", "")]
    )


def probe(path):
    return json.loads(
        subprocess.check_output(
            [
                FFPROBE,
                "-v",
                "error",
                "-of",
                "json",
                "-show_entries",
                "stream=codec_type,codec_name,width,height,duration,nb_frames,avg_frame_rate",
                str(path),
            ]
        )
    )["streams"]


def valid(path, frames, width, fps):
    if not path.is_file():
        return False
    try:
        video = probe(path)[0]
        return (
            video["width"] == width
            and video["height"] == width * 16 // 9
            and video["avg_frame_rate"] == f"{fps}/1"
            and int(video["nb_frames"]) == frames
        )
    except (KeyError, IndexError, subprocess.CalledProcessError, ValueError):
        return False


def plan_for(seq, doc, args, work):
    width, fps = (540, 12) if args.preview else (1080, 30)
    publish = doc.get("publish", {})
    covers = (publish.get("covers") or []) + [
        doc["title"],
        doc.get("takeaway") or doc["title"],
    ]
    plan = dict(
        dir=str(work),
        account=doc.get("account", "我的频道"),
        covers=covers[:2],
        width=width,
        fps=fps,
        workers=args.workers,
        ffmpeg=FFMPEG,
        jobs=[],
        check=args.check,
    )
    frames, clock = 0, 0
    for index, shot in enumerate(seq, 1):
        clock += shot["duration"]
        count = round(clock * fps / 1000) - frames
        frames += count
        if count < 1:
            raise ValueError("镜头时长不足一帧")
        item = dict(shot)
        src = shot.get("video") or shot.get("image")
        if src:
            path = asset(src)
            item.update(src=path.as_uri(), mediaHash=file_hash(path))
        key = shot_key(dict(item, frames=count), plan["account"], fps, width)
        path = CACHE / (key + ".mp4")
        plan["jobs"].append(
            dict(
                index=index,
                frames=count,
                shot=item,
                path=str(path),
                cached=valid(path, count, width, fps) and not args.rebuild,
            )
        )
    return plan


def render(plan, work):
    path = work / "plan.json"
    write(path, plan)
    env = os.environ.copy()
    env["NODE_PATH"] = os.environ.get(
        "NODE_MODULES", str(ROOT.parent / "_tools" / "node_modules")
    )
    subprocess.run(["node", str(STAGE / "render.js"), str(path)], check=True, env=env)


def mux(work, plan, audio):
    paths = [Path(j["path"]) for j in plan["jobs"]]
    for j, path in zip(plan["jobs"], paths):
        if not valid(path, j["frames"], plan["width"], plan["fps"]):
            raise ValueError(f"镜头 {j['index']} 编码不完整")
    listing = work / "shots.txt"
    write(listing, "".join("file '../v2-cache/" + p.name + "'\n" for p in paths))
    movie = work / "master.mp4"
    subprocess.run(
        [
            FFMPEG,
            "-v",
            "error",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(listing),
            "-i",
            str(audio),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(movie),
        ],
        check=True,
    )
    return movie


def deliver(doc, seq, work, movie, report, target):
    pub = doc.get("publish", {})
    copy = "\n".join(x["text"] for s in seq for x in s["cues"])
    sources = "\n\n".join(
        " · ".join(str(x.get(k, "")) for k in ("type", "title", "date", "url", "claim"))
        for x in doc.get("sources", [])
    )
    target.mkdir(exist_ok=True, parents=True)
    for i, label in enumerate(["抖音封面", "备选封面"], 1):
        shutil.copyfile(work / f"cover-{i}.jpg", target / (label + ".jpg"))
    for name, data in {
        "字幕.srt": srt(seq),
        "口播稿.txt": copy,
        "发布标题.txt": pub.get("title", doc["title"]),
        "作品简介.txt": pub.get("description") or doc.get("takeaway") or copy[:100],
        "话题标签.txt": " ".join(
            "#" + t.lstrip("#") for t in pub.get("tags", [doc.get("tag", "知识分享")])
        ),
        "置顶评论.txt": pub.get("comment", "你希望下一期具体演示哪一步？"),
        "事实来源.md": sources + "\n\n" + doc.get("rights", "授权待确认"),
        "质检报告.json": report,
        "发布检查.txt": report["status"]
        + "\n核对原始来源、素材授权、读音与完整画面。发布含 AI 生成图片、文案、配音或视频的作品时，使用抖音的内容由AI生成声明。示意和实测请分开标注。发布后记录作品 ID 及 24、72 小时数据。",
    }.items():
        write(target / name, data)
    dest = target / "成片.mp4"
    shutil.copyfile(movie, dest.with_suffix(".tmp"))
    dest.with_suffix(".tmp").replace(dest)


def manuscript(script):
    profile = ROOT / "private" / "profile.json"
    doc = {**(read(profile) if profile.exists() else {}), **read(script)}
    approval = ROOT / "private" / (review_key(doc) + ".review.json")
    if approval.exists():
        doc["review"] = read(approval)
    return doc


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("script", type=Path)
    ap.add_argument("name", nargs="?")
    ap.add_argument("--music", type=Path)
    ap.add_argument("--workers", type=int, choices=range(1, 9), default=3)
    ap.add_argument("--resume", action="store_true", help="兼容旧参数，默认增量复用")
    ap.add_argument("--rebuild", action="store_true", help="强制重绘视频")
    mode = ap.add_mutually_exclusive_group()
    for opt in ["lint", "check", "preview", "release", "legacy"]:
        mode.add_argument("--" + opt, action="store_true")
    ap.add_argument("--capture", choices=["seek", "realtime"], default="seek")
    args = ap.parse_args()
    script = args.script if args.script.exists() else ROOT / args.script
    doc = manuscript(script)
    name = safe_name(args.name or script.stem)
    report = inspect_script(doc, args.release)
    report["digest"] = review_key(doc)
    music = args.music or (Path(doc["music"]) if doc.get("music") else None)
    if music and not music.is_absolute():
        music = ROOT / music
    if args.music and not music.is_file():
        report["errors"].append(f"找不到配乐 {music}")
    if args.release and args.music:
        report["errors"].append("发布版请把配乐写入稿件并重新复核")
    if args.lint or report["errors"]:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return int(bool(report["errors"]))
    if args.legacy or args.capture == "realtime":
        if "slides" not in doc or args.check or args.preview or args.release:
            ap.error("旧版仅支持 slides，不能组合预览或发布选项")
        import legacy_pipeline

        legacy_pipeline.export(doc, name, args.workers, args.capture, music)
        return 0
    root = ROOT / "_work"
    CACHE.mkdir(exist_ok=True, parents=True)
    work = root / ("v2-" + name + ("-preview" if args.preview else ""))
    work.mkdir(exist_ok=True)
    pages, tracks, seconds = lib_tts.build_audio(doc, str(CACHE))
    seq = shots(pages)
    write(work / "timeline.json", dict(shots=seq, audio_files=tracks, total=seconds))
    plan = plan_for(seq, doc, args, work)
    report.update(
        seconds=seconds,
        shots=len(seq),
        reused=sum(j["cached"] for j in plan["jobs"]),
        status="已完成技术检查，发布前人工终审" if args.release else "内部样片，待复核",
    )
    lo, hi = SERIES.get(doc.get("series"), (0, 180))
    if not lo <= seconds <= hi:
        report["warnings"].append(f"建议片长 {lo} 至 {hi} 秒，当前 {seconds:.1f}")
    for i, s in enumerate(seq, 1):
        if s["duration"] > 6500:
            report["warnings"].append(f"第{i}镜超过6.5秒，检查视觉变化")
    render(plan, work)
    write(work / "report.json", report)
    if args.check:
        print("手机界面抽检", work)
        return 0
    from sound import mix, verify

    audio = mix(tracks, seconds, work, music, doc)
    movie = mux(work, plan, audio)
    report.update(verify(movie, plan, probe(movie)))
    if args.release and report["digest"] != review_key(manuscript(script)):
        raise ValueError("渲染期间稿件或素材发生变化，请重新复核")
    write(work / "report.json", report)
    suffix = "预览" if args.preview else "发布" if args.release else "样片"
    target = ROOT / "output" / (name + "_" + suffix)
    deliver(doc, seq, work, movie, report, target)
    print("完成", target, "复用", report["reused"], "/", len(seq))
    return 0


if __name__ == "__main__":
    sys.exit(main())

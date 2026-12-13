#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
lib_tts.py — 逐句配音 + 精确时长驱动

设计要点：
  * narration 支持字符串（按标点自动分句）或字符串数组（手动分句）
  * 每一句单独生成 mp3、用 ffprobe 测真实时长
  * 输出：每页 sentences[{text,dur}] + 全局 audio_files[{path,start,dur}]
  * HTML 用同一份时间轴驱动「逐句字幕」和「翻页」，人声/画面/字幕三者同步
"""

import asyncio
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import edge_tts

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib_ffmpeg import FFPROBE

_SENT_SPLIT = re.compile(r"(?<=[。！？!?；;])")


def split_sentences(narration):
    if isinstance(narration, list):
        parts = [str(x).strip() for x in narration if str(x).strip()]
    else:
        parts = [x.strip() for x in _SENT_SPLIT.split(str(narration)) if x.strip()]
    # 合并过短碎片（少于 4 字且不是最后一句）
    merged = []
    for p in parts:
        if merged and len(p) < 4:
            merged[-1] += p
        else:
            merged.append(p)
    return merged or [str(narration)]


def probe_duration(path: str) -> float:
    out = subprocess.run(
        [
            FFPROBE,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            path,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(out.stdout.strip())


async def synth_one(text, voice, rate, volume, out_path):
    """单句配音，带重试：edge-tts websocket 常间歇性 NoAudioReceived，重试可显著提高成功率。

    注意：首次失败可能留下 0 字节文件并顽固持锁，后续重试若继续写同一路径会 PermissionError。
    因此 attempt>0 时写到备用文件名；成功后若目标未被占用则替换，否则直接返回备用路径。
    """
    import time

    last_err = None
    for attempt in range(4):
        target = out_path if attempt == 0 else out_path[:-4] + f".r{attempt}.mp3"
        try:
            await edge_tts.Communicate(text, voice, rate=rate, volume=volume).save(
                target
            )
            if os.path.getsize(target) > 0:
                if target != out_path:
                    try:
                        os.replace(target, out_path)
                        return out_path
                    except OSError:
                        return target
                return out_path
            last_err = RuntimeError("空音频文件")
        except Exception as e:
            last_err = e
        if attempt < 3:
            time.sleep(0.8 * (attempt + 1))  # 退避：0.8/1.6/2.4s
    raise last_err


def build_audio(content: dict, work_dir: str):
    audio_dir = os.path.join(work_dir, "_audio")
    os.makedirs(audio_dir, exist_ok=True)

    voice = content.get("voice", "zh-CN-YunxiNeural")
    rate = content.get("rate", "+8%")
    volume = content.get("volume", "+0%")
    gap = float(content.get("gap", 0.32))  # 页间停顿
    lead = float(content.get("lead", 0.30))  # 翻页后到人声开始的缓冲
    inner_gap = float(content.get("inner_gap", 0.10))  # 句间停顿

    slides = content.get("shots") or content["slides"]
    page_results = []
    audio_files = []
    cursor = 0.0  # 全局时间轴

    for i, slide in enumerate(slides):
        sentences = split_sentences(slide.get("narration", ""))
        spoken = split_sentences(slide["speak"]) if "speak" in slide else sentences
        if not all(sentences) or len(spoken) != len(sentences):
            raise ValueError(f"slide[{i}] 缺少 narration")

        page_start = cursor
        sent_res = []
        for j, text in enumerate(sentences):
            line = spoken[j].replace("|", "")
            for word, pronunciation in content.get("pronounce", {}).items():
                line = line.replace(word, pronunciation)
            key = json.dumps([line, voice, rate, volume, "edge-v2"], ensure_ascii=False)
            name = hashlib.sha256(key.encode()).hexdigest()
            mp3 = os.path.join(audio_dir, name + ".mp3")
            try:
                dur = probe_duration(mp3) if Path(mp3).is_file() else 0
            except subprocess.CalledProcessError:
                dur = 0
            if dur <= 0:
                tmp = os.path.join(audio_dir, f"{name}.{os.getpid()}.tmp.mp3")
                ready = asyncio.run(synth_one(line, voice, rate, volume, tmp))
                dur = probe_duration(ready)
                if dur <= 0:
                    raise ValueError(f"空配音 {i + 1}.{j + 1}")
                os.replace(ready, mp3)
            start = round(cursor + lead, 3)
            audio_files.append({"path": mp3, "start": start, "duration": round(dur, 3)})
            sent_res.append(
                {
                    "text": text,
                    "start": round(start - page_start, 3),
                    "dur": round(dur, 3),
                }
            )
            cursor += dur + inner_gap
            if os.environ.get("TTS_VERBOSE"):
                print(f"  [{i + 1:02d}.{j + 1:02d}] {dur:5.2f}s  {text[:26]}")

        tail = gap + max(0, lead - inner_gap) + (0.45 if i == len(slides) - 1 else 0)
        page_duration = round(cursor - page_start + tail, 3)
        cursor += tail

        s = dict(slide)
        s["sentences"] = sent_res
        s["duration"] = round(page_duration * 1000)
        page_results.append(s)

    total = round(cursor, 3)
    return page_results, audio_files, total


if __name__ == "__main__":
    content_path, work_dir = sys.argv[1], sys.argv[2]
    with open(content_path, "r", encoding="utf-8") as f:
        content = json.load(f)
    slides, audios, total = build_audio(content, work_dir)
    print(f"TOTAL {total}s / {len(slides)} pages / {len(audios)} sentences")

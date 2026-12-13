"""Voice-led stereo mix, two-pass loudness normalization and final file checks."""

import json
import subprocess
import wave

import numpy as np

from compose_audio import build_voice
from lib_ffmpeg import FFMPEG
from story import digest


def bed(path, seconds, seed):
    rng = np.random.default_rng(seed)
    sr = 44100
    beat = 60 / int(rng.integers(83, 109))
    base = rng.choice([98, 110, 123.47, 130.81, 146.83])
    intervals = [0, 7, 12, 14, 16, 19, 23, 26]
    buf = np.zeros(int(sr * seconds), dtype=np.float32)
    for i, start in enumerate(np.arange(0, seconds, beat)):
        at = round(sr * start)
        dest = buf[at : at + round(sr * beat * 3)]
        t = np.arange(len(dest)) / sr
        key = [0, -3, 5, -5][i // 4 % 4]
        f = base * 2 ** ((key + rng.choice(intervals)) / 12)
        tone = np.sin(t * 2 * np.pi * f) + 0.26 * np.sin(t * 4 * np.pi * f)
        if i % 4 == 0:
            tone += 1.2 * np.sin(t * 2 * np.pi * base * 2 ** (key / 12))
        dest += tone * (1 - np.exp(-70 * t)) * np.exp(-t * 3 / beat)
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, sr, 0, "NONE", "NONE"))
        wav.writeframes((np.clip(buf * 0.32, -1, 1) * 32767).astype("<i2").tobytes())


def measure(path):
    cmd = [
        FFMPEG,
        "-hide_banner",
        "-nostdin",
        "-i",
        str(path),
        "-vn",
        "-af",
        "loudnorm=I=-16:TP=-2:LRA=8:print_format=json",
        "-f",
        "null",
        "-",
    ]
    result = subprocess.run(cmd, stderr=subprocess.PIPE, check=True).stderr.decode(
        errors="replace"
    )
    return json.loads(result[result.rfind("{") : result.rfind("}") + 1])


def mix(tracks, seconds, work, music, doc):
    voice = work / "voice.wav"
    build_voice(tracks, seconds, str(voice))
    if not music:
        music = work / "bed.wav"
        bed(
            music,
            seconds + 1,
            int(digest([doc["title"], doc.get("series"), len(tracks)])[:8], 16),
        )
    mixed = work / "mix.wav"
    vol = float(doc.get("music_volume", 0.105))
    filters = (
        f"[0:a]apad,atrim=duration={seconds},highpass=f=72,asplit=2[speech][key];"
        f"[1:a]volume={vol},atrim=duration={seconds},afade=t=out:st={max(0, seconds - 0.7)}:d=0.7[bed];"
        "[bed][key]sidechaincompress=threshold=0.014:ratio=5:attack=12:release=290[duck];"
        "[speech][duck]amix=inputs=2:duration=first:normalize=0[out]"
    )
    subprocess.run(
        [
            FFMPEG,
            "-v",
            "error",
            "-y",
            "-i",
            str(voice),
            "-stream_loop",
            "-1",
            "-i",
            str(music),
            "-filter_complex",
            filters,
            "-map",
            "[out]",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "pcm_f32le",
            str(mixed),
        ],
        check=True,
    )
    values = measure(mixed)
    normalization = (
        "loudnorm=I=-16:TP=-2:LRA=8:linear=true:measured_I={input_i}:"
        "measured_TP={input_tp}:measured_LRA={input_lra}:measured_thresh={input_thresh}:"
        "offset={target_offset}"
    ).format(**values)
    audio = work / "mix.m4a"
    subprocess.run(
        [
            FFMPEG,
            "-v",
            "error",
            "-y",
            "-i",
            str(mixed),
            "-af",
            normalization,
            "-t",
            str(seconds),
            "-ar",
            "48000",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(audio),
        ],
        check=True,
    )
    return audio


def thresholds(video, audio, lufs, peak):
    if abs(video - audio) > 0.095:
        raise ValueError("音画时长差超过 95 毫秒")
    if not -18.5 <= lufs <= -13.5 or not peak < -0.4:
        raise ValueError(f"响度或峰值异常 {lufs} LUFS / {peak} dBTP")


def verify(movie, plan, streams):
    video, audio = streams
    count = sum(j["frames"] for j in plan["jobs"])
    if (
        video["codec_name"] != "h264"
        or audio["codec_name"] != "aac"
        or int(video["nb_frames"]) != count
        or video["width"] != plan["width"]
        or video["height"] * 9 != video["width"] * 16
    ):
        raise ValueError("封装或帧数异常")
    metrics = measure(movie)
    lufs, peak = float(metrics["input_i"]), float(metrics["input_tp"])
    thresholds(float(video["duration"]), float(audio["duration"]), lufs, peak)
    subprocess.run(
        [FFMPEG, "-v", "error", "-xerror", "-i", str(movie), "-f", "null", "-"],
        check=True,
    )
    return dict(
        streams=streams, lufs=lufs, true_peak=peak, frames=count, full_decode=True
    )

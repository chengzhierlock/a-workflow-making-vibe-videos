"""Script preflight, caption segmentation and conversion of legacy pages to shots."""

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from lib_tts import split_sentences

ROOT = Path(__file__).resolve().parent
KINDS = {
    "type",
    "photo",
    "video",
    "bars",
    "count",
    "flower",
    "speed",
    "wave",
    "waves",
    "window",
    "layers",
    "code",
}
SERIES = {
    "AI新鲜事": (40, 70),
    "AI到底怎么做到的": (60, 120),
    "科技背后的生意": (90, 180),
}


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def review_key(doc):
    # A replaced file under the same name must invalidate a previous sign-off.
    files = set()
    for shot in doc.get("shots") or doc.get("slides", []):
        for k in ("image", "video"):
            if shot.get(k):
                files.add(asset(shot[k]))
    if doc.get("music"):
        files.add(ROOT / doc["music"])
    hashes = []
    for path in sorted(files):
        if path.is_file():
            h = hashlib.sha256()
            with path.open("rb") as stream:
                for part in iter(lambda: stream.read(524288), b""):
                    h.update(part)
            hashes.append(h.hexdigest())
    return digest([{k: v for k, v in doc.items() if k != "review"}, hashes])


def asset(name):
    path = (ROOT / "assets" / name).resolve()
    if not path.is_relative_to((ROOT / "assets").resolve()):
        raise ValueError(f"素材须放在 assets 内 {name}")
    return path


def plain(text):
    return re.sub(r"<br\s*/?>|</?>", "", str(text))


def inspect_script(doc, release=False):
    errors, warnings = [], []
    pages = doc.get("shots") or doc.get("slides") or []
    if doc.get("music") and not (ROOT / doc["music"]).is_file():
        errors.append("配乐文件不存在")
    if not pages or not doc.get("title"):
        errors.append("缺标题或分镜")
    src = {x["id"]: x for x in doc.get("sources", [])}
    require = errors if release else warnings
    if not doc.get("rights"):
        require.append("缺少素材授权说明")
    if not src:
        require.append("需要记录事实来源")
    for key, item in src.items():
        if not item.get("claim") or not item.get("title"):
            errors.append(f"{key} 缺少来源结论或标题")
        if item.get("type") not in ["示意", "观点", "自测"]:
            url = urlparse(item.get("url", ""))
            if url.scheme not in ("https", "http") or not url.netloc:
                errors.append(f"{key} 缺少来源链接")
            try:
                date.fromisoformat(item.get("date", ""))
            except ValueError:
                errors.append(f"{key} 缺少有效核对日期")
    review = doc.get("review", {})
    if (
        review.get("digest") != review_key(doc)
        or not review.get("notes")
        or not review.get("reviewer")
    ):
        require.append("需要独立复核当前版本的事实、授权、读音和画面")
    if len(src) != len(doc.get("sources", [])):
        errors.append("来源 ID 重复")
    if release:
        if len(doc.get("publish", {}).get("covers", [])) != 2:
            errors.append("请给出两个封面标题")
        for key in ("title", "description", "tags", "comment", "covers"):
            if not doc.get("publish", {}).get(key):
                errors.append(f"发布资料缺少 {key}")
    seen = set()
    for i, page in enumerate(pages, 1):
        prefix = f"第{i}镜 "
        title = page.get("title", "")
        if "<>" in re.sub(r"<>[^<>]+</>", "", title) or "</>" in re.sub(
            r"<>[^<>]+</>", "", title
        ):
            errors.append(prefix + "标题高亮标记未配对")
        kind = page.get("kind")
        if kind and kind not in KINDS:
            errors.append(prefix + "未知镜头类型")
        if kind in ("photo", "video") and not page.get(
            "image" if kind == "photo" else "video"
        ):
            errors.append(prefix + "缺素材")
        vals = page.get("values", [])
        if not isinstance(vals, list) or (
            kind in ("layers", "type", "code")
            and len(vals) > (4 if kind == "layers" else 3)
        ):
            errors.append(prefix + "画面元素过多或类型不符")
        elif kind == "count" and (
            len(vals) != 3 or not re.fullmatch(r"[0-9]+", str(vals[0]))
        ):
            errors.append(prefix + "需要整数、单位和补充说明")
        elif kind in ("flower", "speed", "waves") and len(vals) != 3:
            errors.append(prefix + "需要三个显示参数")
        elif kind in ("layers", "code") and not vals:
            errors.append(prefix + "缺少展示项")
        if not title:
            errors.append(prefix + "缺少镜头标题")
        if "focus" in page and (
            len(page["focus"]) != 2 or not all(0 <= x <= 100 for x in page["focus"])
        ):
            errors.append(prefix + "画面焦点范围 0 到 100")
        if kind == "bars":
            values = page.get("values", [])
            if not 1 <= len(values) <= 5 or not all(
                isinstance(x, dict)
                and x.get("label")
                and isinstance(x.get("value"), (int, float))
                and x["value"] >= 0
                for x in values
            ):
                errors.append(prefix + "柱图需要 1 到 5 组非负数值和标签")
        for key in ("image", "video"):
            name = page.get(key)
            if name and not asset(name).is_file():
                errors.append(prefix + "素材缺失 " + name)
        if not page.get("sources") or not set(page["sources"]).issubset(src):
            require.append(prefix + "缺少有效的来源编号")
        lines = split_sentences(page.get("narration", ""))
        if not all(lines) or not isinstance(page.get("narration"), (str, list)):
            errors.append(prefix + "缺口播")
        if "speak" in page and len(split_sentences(page["speak"])) != len(lines):
            errors.append(prefix + "读音稿与字幕句数不符")
        for line in lines:
            if line in seen:
                warnings.append(prefix + "重复句 " + line)
            seen.add(line)
            if re.search(r"�|TODO|待核实|待填写|占位符|的的|是是|了了", line + title):
                require.append(prefix + "检查错字或占位符")
            if re.search(r"全球首|第一[个次]|史上最|百分之百|唯一", line):
                warnings.append(prefix + "核对绝对化用语和限定条件")
        items = json.dumps(page.get("items", []), ensure_ascii=False)
        nums = "零一二三四五六七八九十"
        ratio = re.search(r"([一二三四五六七八九1-9])成(?!功)", items)
        factor = re.search(r"([一二三四五六七八九]|\d+(?:\.\d+)?)倍", "".join(lines))
        if ratio and factor:
            n, m = ratio[1], factor[1]
            a = nums.index(n) if n in nums else float(n)
            b = nums.index(m) if m in nums else float(m)
            if abs(a * b - 10) > 1:
                errors.append(prefix + "比例和倍数疑似矛盾，请核对比较基准")
        for check in page.get("calculations", []):
            if abs(check["unit"] * check["quantity"] - check["total"]) > 0.005:
                errors.append(prefix + "单价、数量与总数不符")
    if pages:
        first = split_sentences(pages[0].get("narration", ""))[0]
        if re.match(r".{0,8}月.{1,4}[号日]|.{1,10}(发布了|放了个)", first):
            warnings.append("开头先展示结果或提出具体问题，压缩日期和厂商介绍")
    for k in ("lead", "gap", "inner_gap"):
        if not 0 <= float(doc.get(k, 0)) <= 5:
            errors.append("时间参数超出范围 " + k)
    return dict(errors=errors, warnings=warnings)


# Preserve product names, decimals and units. "|" is an explicit cue boundary.
TOKEN = re.compile(
    r"[A-Za-z0-9]+(?:[.+-][A-Za-z0-9]+)*(?:%|美元|亿元|万元|元|秒|倍|毫秒|帧)?"
    r"|[一二三四五六七八九十百千万亿零两点]+(?:美元|元|秒|倍|毫秒|帧)|."
)
CONNECT = "，。？！、；的了着过在和与等于性们里上时"


def weight(s):
    return sum(0.55 if c.isascii() else 1 for c in s)


def chunks(text):
    for part in text.split("|"):
        used = ""
        for section in re.findall(r"[^。！？；，、,!?]+[。！？；，、,!?]*", part):
            if used and weight(used + section) > 16:
                yield used.strip()
                used = ""
            tokens = TOKEN.findall(section)
            while weight("".join(tokens)) > 17 and len(tokens) > 1:
                # Prefer a grammatical boundary near the middle. Never split a token.
                candidates = range(1, len(tokens))

                def penalty(k):
                    left = "".join(tokens[:k])
                    return (
                        abs(weight(left) - 11)
                        + 10 * (tokens[k][0] in CONNECT)
                        + 8 * (weight(left) > 16)
                        - 5
                        * (
                            tokens[k]
                            in [
                                "把",
                                "但",
                                "就",
                                "让",
                                "还能",
                                "也",
                                "再",
                                "才能",
                                "而",
                            ]
                        )
                    )

                cut = min(candidates, key=penalty)
                yield "".join(tokens[:cut]).strip()
                tokens = tokens[cut:]
            used += "".join(tokens)
        if used.strip():
            yield used.strip()


def captions(text, start, end):
    blocks = [s for s in chunks(text) if s]
    sizes = [max(weight(s), 3) for s in blocks]
    cues, at = [], start
    for i, block in enumerate(blocks):
        until = start + round((end - start) * sum(sizes[: i + 1]) / sum(sizes))
        cues.append(dict(text=block, start=at, end=until))
        at = until
    return cues


def shots(pages):
    seq = []
    for page in pages:
        lines = page["sentences"]
        for i, sent in enumerate(lines):
            base = round(sent["start"] * 1000) if i else 0
            end = (
                round(lines[i + 1]["start"] * 1000)
                if i + 1 < len(lines)
                else page["duration"]
            )
            at = round(sent["start"] * 1000) - base
            cues = captions(
                sent["text"], at, min(end - base, at + round(sent["dur"] * 1000))
            )
            title = plain(page.get("title", ""))
            label = page.get("label", "")
            items = page.get("items", [])
            values = page.get("values", [])
            kind = page.get("kind") or (
                "video"
                if page.get("video")
                else "photo"
                if page.get("image")
                else "type"
            )
            if not page.get("kind") and items and i < len(items):
                it = items[i]
                label = plain(it.get("h") or it.get("d") or it.get("n") or "")
                if kind == "type":
                    values = [
                        label,
                        plain(it.get("p") or it.get("t") or it.get("l") or ""),
                    ]
            seq.append(
                dict(
                    kind=kind,
                    title=title,
                    label=label,
                    values=values,
                    image=page.get("image"),
                    video=page.get("video"),
                    offset=page.get("offset", 0) + base / 1000,
                    note=page.get("note", ""),
                    before=page.get("before", ""),
                    coverLabel=page.get("coverLabel", ""),
                    duration=end - base,
                    cues=cues,
                    focus=page.get("focus", [50, 50]),
                    theme=page.get("theme", "ice"),
                )
            )
    return seq


def srt(seq):
    def stamp(t):
        return (
            f"{t // 3600000:02}:{t // 60000 % 60:02}:{t // 1000 % 60:02},{t % 1000:03}"
        )

    lines, t = [], 0
    for shot in seq:
        for cue in shot["cues"]:
            lines.append(
                f"{len(lines) + 1}\n{stamp(t + cue['start'])} --> {stamp(t + cue['end'])}\n{cue['text']}\n"
            )
        t += shot["duration"]
    return "\n".join(lines)

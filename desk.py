"""Local editorial desk. RSS/Atom -> shortlist, CSV statistics and private review records."""

import argparse
import csv
import json
import math
import re
import time
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path
from statistics import median
from urllib.request import urlopen
from xml.etree import ElementTree

from pipeline import CACHE, manuscript, read, write
from story import ROOT, SERIES, inspect_script, review_key

PRIVATE = ROOT / "private"
HISTORY = PRIVATE / "history.json"
LABELS = {
    "id": "作品ID",
    "title": "作品名称",
    "window": "窗口",
    "series": "栏目",
    "hook": "开头类型",
    "seconds": "时长",
    "plays": "播放量",
    "skip2": "2秒跳出率",
    "stay5": "5秒完播率",
    "avg": "平均播放时长",
    "finish": "完播率",
    "likes": "点赞量",
    "collects": "收藏量",
    "shares": "分享量",
    "comments": "评论量",
    "follows": "涨粉量",
    "notes": "评论反馈",
    "published": "发布时间",
}
FIELDS = {
    "likes": "like_rate",
    "shares": "share_rate",
    "collects": "collect_rate",
    "comments": "comment_rate",
    "follows": "follow_rate",
}
RATE_LABELS = {
    "skip2": "2秒跳出",
    "stay5": "5秒留存",
    "finish": "完播",
    "like_rate": "点赞",
    "collect_rate": "收藏",
    "share_rate": "分享",
    "comment_rate": "评论",
    "follow_rate": "涨粉",
}


def headlines(data):
    root = ElementTree.fromstring(data)
    for child in root.iter():
        child.tag = child.tag.split("}")[-1]
    rows = []
    for item in root.findall(".//item") + root.findall(".//entry"):
        title = (item.findtext("title") or "").strip()
        link = item.find("link")
        if title and link is not None:
            rows.append(
                dict(
                    title=title,
                    url=link.get("href") or link.text,
                    date=item.findtext("pubDate") or item.findtext("updated"),
                )
            )
    return rows


def rank(rows, history, feedback):
    def clean(s):
        return re.sub(r"[\W_]+", "", s).lower()

    scored = []
    for row in rows:
        scores = row.get("scores", [0] * 5)
        if len(scores) != 5 or not all(0 <= v <= 5 for v in scores):
            raise ValueError("需要五项 0 至 5 分的评分")
        score = sum(v * w for v, w in zip(scores, [4, 5, 4, 5, 2]))
        boost = feedback.get(row.get("series"), 0)
        scored.append(dict(row, score=round(score + boost, 2), feedback=boost))
    result = []
    seen = [clean(x) for x in history if x]
    for row in sorted(scored, key=lambda item: item["score"], reverse=True):
        title = clean(row["title"])
        if not title or any(
            SequenceMatcher(None, title, x).ratio() >= 0.82 for x in seen
        ):
            continue
        result.append(row)
        seen.append(title)
    return result


def metric(raw):
    row = {
        k: (raw.get(k) or raw.get(label) or "").strip() for k, label in LABELS.items()
    }
    if not row["id"] or not row["series"] or row["window"] not in ("24", "72"):
        raise ValueError("需要作品ID、栏目及24或72小时窗口")
    row["window"] = int(row["window"])
    for key in ["plays", "seconds", "avg", "skip2", "stay5", "finish", *FIELDS]:
        value = row.pop(key)
        if not value and key not in ("plays", "seconds"):
            continue
        n = float(value.removesuffix("%").replace(",", ""))
        if value.endswith("%") and key in RATE_LABELS:
            n /= 100
        if (
            not math.isfinite(n)
            or n < 0
            or (key in RATE_LABELS and n > 1)
            or (key in ("plays", "seconds") and n == 0)
        ):
            raise ValueError("非法数据 " + key + " " + value)
        row[key] = n
        if key in FIELDS:
            row[FIELDS[key]] = n / row["plays"]
    return row


def ingest(path, history=HISTORY):
    old = read(history) if history.is_file() else []
    rows = {(x["id"], x["window"]): x for x in old}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for i, raw in enumerate(csv.DictReader(f), 2):
            try:
                item = metric(raw)
                rows[item["id"], item["window"]] = item
            except ValueError as ex:
                raise ValueError(f"第{i}行 {ex}") from ex
    data = list(rows.values())
    tmp = history.with_suffix(".tmp")
    write(tmp, data)
    tmp.replace(history)
    return data


def learn(rows):
    # Never carry 24 h results into 72 h scores or count the same upload twice.
    groups = defaultdict(list)
    for r in rows:
        if r["window"] == 72 and all(k in r for k in ("follow_rate", "finish")):
            groups[r["series"]].append(r["follow_rate"] * 100 + r["finish"])
    values = {key: median(vals) for key, vals in groups.items() if len(vals) >= 3}
    if not values:
        return {}
    base = median(values.values())
    return {k: round(max(-4, min(4, (v - base) * 5)), 2) for k, v in values.items()}


def summarize(rows):
    groups = defaultdict(list)
    for r in rows:
        bucket = (
            "≤70秒"
            if r["seconds"] <= 70
            else "71至120秒"
            if r["seconds"] <= 120
            else "超过120秒"
        )
        groups[(r["window"], r["series"], bucket, r.get("hook", ""))].append(r)
    lines = [
        "# 抖音复盘",
        "",
        "按窗口、栏目、时长与开头分组取中位数。缺失值不按零计算。",
    ]
    if not rows:
        lines.append("暂无真实数据，暂不调整选题分数。")
    for key, items in sorted(groups.items()):
        lines.extend(
            ["", f"## {key[0]}h · " + " · ".join(key[1:]) + f"（{len(items)} 条）"]
        )
        for field, label in {
            **RATE_LABELS,
            "avg": "平均观看秒数",
            "plays": "播放量",
        }.items():
            nums = [r[field] for r in items if field in r]
            if nums:
                number = format(median(nums), ".1%" if field in RATE_LABELS else ".1f")
                lines.append(f"- {label} {number}（{len(nums)} 条）")
        for item in items:
            if item.get("notes"):
                lines.append("- 评论线索 " + item["notes"])
    lines.extend(
        [
            "",
            "## 下期选题加减分",
            str(learn(rows)),
            "",
            "只改一个变量做对照，开头看跳出与留存，篇幅看观看时长和完播，选题看收藏、转发与涨粉。",
        ]
    )
    return "\n".join(lines)


def inventory(folder):
    files = [p for p in folder.glob("*.mp4") if re.fullmatch("[0-9a-f]{64}", p.stem)]
    return {"clips": len(files), "bytes": sum(p.stat().st_size for p in files)}


def expired(folder, days):
    if days < 1:
        raise ValueError("至少保留最近一天的缓存")
    cutoff = time.time() - 86400 * days
    for group, pattern in [(folder, "*.mp4"), (folder / "_audio", "*.mp3")]:
        for path in group.glob(pattern):
            if (
                path.is_file()
                and not path.is_symlink()
                and path.resolve().is_relative_to(folder.resolve())
                and re.fullmatch("[0-9a-f]{64}", path.stem)
                and path.stat().st_mtime < cutoff
            ):
                yield path


def brief(item):
    series = item["series"]
    lo, hi = SERIES[series]
    return dict(
        title=item["title"],
        series=series,
        hook=item["hook"],
        audience=item.get("audience", ""),
        target_seconds=[lo, hi],
        visual=item["visual"],
        takeaway="",
        rights="",
        sources=[
            dict(
                id="source1",
                url=item["url"],
                title=item.get("source", ""),
                date="",
                claim="",
            )
        ],
        shots=[
            dict(
                kind="type",
                title=item["question"],
                narration=[item["question"]],
                sources=["source1"],
            )
        ],
        publish=dict(
            title=item["title"], description="", covers=[], tags=[], comment=""
        ),
    )


def audit(path):
    doc = manuscript(path)
    report = inspect_script(doc)
    lines = ["# 审稿单 · " + doc["title"], "", "稿件指纹 " + review_key(doc)]
    for key in ["errors", "warnings"]:
        lines.extend("- " + s for s in report[key])
    for item in doc.get("sources", []):
        lines.extend(
            [
                "",
                item["id"] + " · " + item.get("title", ""),
                item.get("url", ""),
                item.get("claim", ""),
            ]
        )
    for i, s in enumerate(doc.get("shots") or doc.get("slides", []), 1):
        lines.extend(
            [
                "",
                f"## {i} · " + s["title"],
                str(s.get("sources", "")),
                str(s.get("values", s.get("items", []))),
                str(s.get("narration", "")),
                str(s.get("speak", "")),
            ]
        )
    lines.extend(
        [
            "",
            "## 复核清单",
            "逐条打开原始出处，区分官方样例、个人观点和实测。逐项核对金额、比例与范围。",
            "对照手机预览和成片复听，确认读音、授权及 AI 声明。审批记录只对当前指纹有效。",
        ]
    )
    target = PRIVATE / (path.stem + "-审稿.md")
    write(target, "\n".join(lines))
    return target


def reviewed(path, key, reviewer, notes, directory=PRIVATE):
    doc = manuscript(path)
    if key != review_key(doc):
        raise ValueError("复核指纹与现有稿件不匹配")
    record = dict(digest=key, reviewer=reviewer.strip(), notes=notes.strip())
    doc["review"] = record
    errors = inspect_script(doc, True)["errors"]
    if errors:
        raise ValueError(errors)
    target = directory / (key + ".review.json")
    write(target, record)
    return target


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ["rank", "import", "audit"]:
        sub.add_parser(action).add_argument("file", type=Path)
    sign = sub.add_parser("reviewed")
    sign.add_argument("file", type=Path)
    sign.add_argument("digest")
    sign.add_argument("reviewer")
    sign.add_argument("notes")
    sub.add_parser("brief").add_argument("choice", type=int, choices=range(1, 6))
    clean = sub.add_parser("cache")
    clean.add_argument("--days", type=int, default=30)
    clean.add_argument("--prune", action="store_true")
    sub.add_parser("feeds").add_argument("urls", nargs="+")
    for action in ["stats", "init", "assets"]:
        sub.add_parser(action)
    args = parser.parse_args()
    PRIVATE.mkdir(exist_ok=True)
    rows = read(HISTORY) if HISTORY.is_file() else []
    if args.action == "init":
        target = PRIVATE / "抖音数据.csv"
        if not target.exists():
            with target.open("x", encoding="utf-8-sig", newline="") as f:
                csv.writer(f).writerow(LABELS.values())
        print(target)
    elif args.action == "reviewed":
        print(reviewed(args.file, args.digest, args.reviewer, args.notes))
    elif args.action == "audit":
        print(audit(args.file))
    elif args.action in ("import", "stats"):
        if args.action == "import":
            rows = ingest(args.file)
        report = summarize(rows)
        write(PRIVATE / "复盘.md", report)
        print(report)
    elif args.action == "cache":
        entries = list(expired(CACHE, args.days))
        print(len(entries), "个旧缓存，字节数", sum(x.stat().st_size for x in entries))
        if args.prune:
            for entry in entries:
                entry.unlink()
    elif args.action == "brief":
        choices = read(PRIVATE / "候选.json")
        if args.choice > len(choices):
            parser.error("候选编号超出范围")
        doc = brief(choices[args.choice - 1])
        output = PRIVATE / ("选题-" + review_key(doc)[:12] + ".json")
        if not output.exists():
            write(output, doc)
        print(output)
    elif args.action == "assets":
        files = [
            dict(file=p.relative_to(ROOT / "assets").as_posix(), bytes=p.stat().st_size)
            for p in (ROOT / "assets").rglob("*")
            if p.is_file()
        ]
        write(PRIVATE / "素材索引.json", files)
        print(len(files), "assets", inventory(CACHE))
    elif args.action == "feeds":
        news = []
        for url in args.urls:
            if not url.startswith("https://"):
                parser.error("仅支持公开 HTTPS 订阅源")
            with urlopen(url, timeout=15) as resp:
                news.extend(headlines(resp.read(4 * 1024 * 1024)))
        write(PRIVATE / "线索.json", news)
        print(len(news), "条原始线索，需核实、评估和选角度")
    else:
        history = [r["title"] for r in rows]
        history.extend(read(p).get("title", "") for p in PRIVATE.glob("选题-*.json"))
        history.extend(
            p.stem for p in (ROOT / "content").glob("*.json") if "样片" not in p.stem
        )
        result = rank(read(args.file), history, learn(rows))[:5]
        write(PRIVATE / "候选.json", result)
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

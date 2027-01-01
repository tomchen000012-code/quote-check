"""Offline, read-only daily quote comparison for one instrument at a time."""

import argparse
import csv
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from html import escape
import io
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
DEFAULT_SOURCES = ("A", "B", "C")
FIELDS = ("开盘价", "最高价", "最低价", "收盘价", "成交量")
LABELS = {"ok": "一致", "review": "需复核", "blocked": "无法确认", "halted": "停牌无报价"}


def _read(text, header, kind):
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff"), newline=""), strict=True)
    columns = header.split(",")
    try:
        if next(reader, None) != columns:
            raise ValueError(f"{kind}表头应为 {header}")
        for row in reader:
            if len(row) != len(columns):
                raise ValueError(f"{kind}第 {reader.line_num} 行列数错误")
            day = row[0].strip()
            try:
                if date.fromisoformat(day).isoformat() != day:
                    raise ValueError
            except ValueError:
                raise ValueError(f"{kind}第 {reader.line_num} 行日期无效，请用 YYYY-MM-DD") from None
            yield [cell.strip() for cell in row]
    except csv.Error:
        raise ValueError(f"{kind}第 {reader.line_num} 行 CSV 格式错误") from None


def _numbers(cells):
    """Parse an entire bar or return field-level problems. Never round inputs."""
    problems = []
    for i, (label, value) in enumerate(zip(FIELDS, cells)):
        if i == 4:
            if not re.fullmatch(r"[0-9]+", value):
                problems.append(label + "须为非负整数")
        elif not re.fullmatch(r"(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)", value) or Decimal(value) <= 0:
            problems.append(label + "须为正数")
    if problems:
        return None, problems
    values = tuple(Decimal(v) for v in cells)
    opening, high, low, closing, _ = values
    if high < low:
        problems.append("最高价低于最低价")
    else:
        for label, value in (("开盘价", opening), ("收盘价", closing)):
            if not low <= value <= high:
                problems.append(label + "超出当日高低范围")
    return (None if problems else values), problems


def _day(day, state, feeds, sources):
    rows = {s: feeds.get((day, s), []) for s in sources}
    issues, valid, notes = [], {}, {}
    halted = state == "halted"
    for source, records in rows.items():
        if not records:
            notes[source] = "无报价" if halted else "缺失"
            if not halted:
                issues.append(source + " 缺失")
            continue
        if halted:
            issues.append(source + " 在停牌日仍有报价")
        if len(records) > 1:
            notes[source] = f"重复 {len(records)} 条"
            issues.append(source + " " + notes[source])
            continue
        numbers, problems = _numbers(records[0])
        if problems:
            notes[source] = "、".join(problems)
            issues.extend(source + " " + problem for problem in problems)
        elif halted:
            notes[source] = "停牌冲突"
        else:
            valid[source] = numbers

    # Missing and invalid sources stay in the denominator. Count whole bars.
    counts = Counter(valid.values())
    majority = next((bar for bar, n in counts.items() if 2 * n > len(sources)), None)
    agree = [source for source in valid if valid[source] == majority]
    different = [i for i in range(len(FIELDS)) if len({v[i] for v in valid.values()}) > 1]
    for source, values in valid.items():
        if majority is None:
            notes[source] = "无多数" if len(valid) > 1 else "仅此来源有效"
        elif values == majority:
            notes[source] = "整行相符"
        else:
            diff = "、".join(k for k, a, b in zip(FIELDS, values, majority) if a != b)
            notes[source] = diff + "不同"
            issues.append(source + " " + notes[source])
    if halted:
        status = "blocked" if any(rows.values()) else "halted"
    elif len(agree) == len(sources):
        status = "ok"
    elif majority is not None:
        status = "review"
    else:
        status = "blocked"
        if different:
            issues.append("存在分歧的字段包括" + "、".join(FIELDS[i] for i in different))
        issues.append("没有严格多数来源的完整日线一致" if valid else "当日无有效日线")
    return dict(date=day, state=state, status=status, issues=issues, agree=agree,
                rows=rows, notes=notes, differences=[FIELDS[i] for i in different])


def audit(sessions_text, quotes_text, sources=DEFAULT_SOURCES):
    """Return one finding per calendar date. Reject inconsistent inputs as a whole."""
    if isinstance(sources, str):
        raise ValueError("请用列表或元组传入来源")
    sources = tuple(sources)
    if (len(sources) < 2 or not all(isinstance(s, str) and s and s.isprintable()
                                   and s.strip() == s for s in sources)
            or len(set(sources)) != len(sources)):
        raise ValueError("至少需要两个不重复且非空的来源名")
    calendar = {}
    for day, state in _read(sessions_text, "date,state", "日历"):
        if day in calendar:
            raise ValueError(f"{day} 在日历中重复")
        if state not in ("open", "halted"):
            raise ValueError(f"{day} 的日历状态无效")
        calendar[day] = state
    if not calendar:
        raise ValueError("日历不能为空")
    feeds = defaultdict(list)
    for day, source, *values in _read(quotes_text, "date,source,open,high,low,close,volume", "行情"):
        if day not in calendar:
            raise ValueError(f"{day} 未列入日历")
        if source not in sources:
            raise ValueError(f"{day} 出现未配置的来源")
        feeds[day, source].append(values)
    return [_day(day, calendar[day], feeds, sources) for day in sorted(calendar)]


def summary(result):
    counts = Counter(day["status"] for day in result)
    return " · ".join(f"{title} {counts[key]}" for key, title in LABELS.items())


def report(result, sample=False):
    """Render a portable local HTML report. All input strings are escaped."""
    cards = []
    opened = False
    for day in result:
        lines = []
        for source, rows in day["rows"].items():
            for data in rows or [("—",) * 5]:
                cells = []
                for label, value in zip(FIELDS, data):
                    flag = ' class="diff"' if label in day["differences"] and rows else ""
                    cells.append(f"<td{flag}>{escape(value) or '空'}</td>")
                lines.append('<tr><th scope="row">' + escape(source) + "</th>" +
                             "".join(cells) + "<td>" + escape(day["notes"][source]) + "</td></tr>")
        status = day["status"]
        detail = " · ".join(day["issues"]) or ("日历标明停牌，各来源均无报价" if status == "halted"
                                             else "各来源的五个字段数值一致")
        match = "、".join(day["agree"]) or "无"
        expanded = " open" if status == "review" and not opened else ""
        opened = opened or bool(expanded)
        cards.append(
            f'<details data-state="{status}"{expanded}><summary><time>{day["date"]}</time>'
            f'<span class="tag {status}">{LABELS[status]}</span><span>{escape(detail)}</span>'
            '<span class="arrow" aria-hidden="true">⌄</span></summary><div class="body">'
            f'<p>日历标记为{"停牌" if day["state"] == "halted" else "交易日"}　·　'
            f'整行一致且过半的来源组　<strong>{escape(match)}</strong></p>'
            '<div class="scroll" tabindex="0"><table><thead><tr><th>来源</th>' +
            "".join(f"<th>{k}</th>" for k in FIELDS) +
            '<th>行检查</th></tr></thead><tbody>' + "".join(lines) + '</tbody></table></div></div></details>')
    counts = Counter(day["status"] for day in result)
    buttons = "".join(
        f'<button type="button" data-filter="{key}" aria-pressed="{str(key == "all").lower()}">'
        f'<span>{label}</span><b>{len(result) if key == "all" else counts[key]}</b></button>'
        for key, label in [("all", "全部日期"), *LABELS.items()])
    template = (ROOT / "report.html").read_text(encoding="utf-8")
    return (template.replace("{{LABEL}}", "虚构样本 · 离线演示" if sample else "本地数据 · 离线报告")
            .replace("{{FILTERS}}", buttons).replace("{{ROWS}}", "\n".join(cards)))


def main():
    parser = argparse.ArgumentParser(description="离线核对单个标的的多来源日线")
    parser.add_argument("--sessions", type=Path, help="预期日期和停牌标记 CSV")
    parser.add_argument("--quotes", type=Path, help="多来源行情 CSV")
    parser.add_argument("--sources", nargs="+", default=DEFAULT_SOURCES, help="全部预期来源，默认 A B C")
    outputs = parser.add_mutually_exclusive_group()
    outputs.add_argument("--html", type=Path, help="新建独立网页报告")
    outputs.add_argument("--json", type=Path, help="新建 JSON 明细")
    args = parser.parse_args()
    if bool(args.sessions) != bool(args.quotes):
        parser.error("自定义日历和行情文件必须同时提供")
    try:
        sessions = (args.sessions or ROOT / "sessions.csv").read_text(encoding="utf-8-sig")
        quotes = (args.quotes or ROOT / "quotes.csv").read_text(encoding="utf-8-sig")
        result = audit(sessions, quotes, args.sources)
        dest = args.html or args.json
        if dest:
            data = (report(result, sample=args.sessions is None) if args.html
                    else json.dumps(result, ensure_ascii=False, indent=2))
            with dest.open("x", encoding="utf-8") as output:
                output.write(data)
    except FileExistsError:
        parser.error("目标文件已存在，请换一个新文件名")
    except (OSError, UnicodeError):
        parser.error("请检查输入输出路径、权限及 UTF-8 编码")
    except ValueError as problem:
        parser.error(str(problem))
    print(summary(result))
    for row in result:
        print(row["date"], LABELS[row["status"]], " · ".join(row["issues"]))


if __name__ == "__main__":
    main()

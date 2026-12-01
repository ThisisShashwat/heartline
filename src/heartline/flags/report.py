"""Reports of a flag run: JSON and Markdown (backlog T044).

Both carry the fixed sentence, what the run looked at (subject, scope, window, session threshold),
every flag with the thresholds it used, and the evidence rows it was asked to show. A flag with no
evidence is listed too, with its thresholds, because "checked and found nothing at these settings"
is part of what a reviewer needs to know. Nothing here depends on the clock or the version, so the
same run gives the same text.
"""

import json
import math
from datetime import datetime
from zoneinfo import ZoneInfo

from heartline.flags.evaluate import Evidence, FlagReport, FlagResult
from heartline.flags.registry import NOT_A_VERDICT


def render_json(report: FlagReport) -> str:
    return json.dumps(as_dict(report), indent=2)


def as_dict(report: FlagReport) -> dict:
    """The report as plain data. An open end of the window is None, since JSON has no infinity.
    `evidence_span` is None unless the evidence was narrowed to the time between its two ends."""
    window = None if report.window is None else [_bound(end) for end in report.window]
    return {
        "subject": report.subject,
        "note": NOT_A_VERDICT,
        "scope": report.scope,
        "window": window,
        "evidence_span": None if report.span is None else list(report.span),
        "session_threshold_s": report.threshold_s,
        "flags": [_result_dict(result) for result in report.results],
    }


def _bound(seconds: float) -> float | None:
    return None if math.isinf(seconds) else seconds


def _result_dict(result: FlagResult) -> dict:
    return {
        "id": result.flag.id,
        "role": result.flag.role,
        "unit": result.flag.unit,
        "description": result.flag.description,
        "caveat": result.flag.caveat,
        "look_next": result.flag.look_next,
        "settings": result.settings,
        "evidence_count": result.count,
        "evidence": [_evidence_dict(row) for row in result.evidence],
    }


def _evidence_dict(row: Evidence) -> dict:
    return {
        "seq": row.seq,
        "start_time": row.start_time,
        "end_time": row.end_time,
        "value": row.value,
        "detail": row.detail,
    }


def render_markdown(report: FlagReport) -> str:
    """The report as Markdown, with times in the report's zone."""
    lines = ["# Flag report", "", NOT_A_VERDICT, ""]
    lines += [
        f"- subject: `{report.subject}`",
        f"- scope: `{report.scope}`",
        f"- window: {_window(report)}",
    ]
    if report.span is not None:
        first, last = (_local(end, report.tz) for end in report.span)
        lines.append(f"- evidence: only what starts from {first} to {last} (both included)")
    lines += [
        f"- session threshold: {report.threshold_s:g} s",
        f"- time zone: {report.tz}",
        "",
        "## Summary",
        "",
        "| flag | evidence rows |",
        "|---|---|",
    ]
    lines += [f"| `{result.flag.id}` | {result.count} |" for result in report.results]
    for result in report.results:
        lines += _section(result, report.tz)
    return "\n".join(lines) + "\n"


def _window(report: FlagReport) -> str:
    if report.window is None:
        return "all heartbeats"
    start, end = report.window
    first = "the start" if math.isinf(start) else _local(start, report.tz)
    last = "the end" if math.isinf(end) else _local(end, report.tz)
    return f"from {first} (included) to {last} (not included)"


def _section(result: FlagResult, tz: str) -> list[str]:
    flag = result.flag
    rows = "row" if result.count == 1 else "rows"
    count = "no evidence" if result.count == 0 else f"{result.count} evidence {rows}"
    lines = [
        "",
        f"## `{flag.id}`: {count}",
        "",
        flag.description,
        "",
        f"Could also be: {flag.caveat}",
    ]
    lines += ["", "Thresholds used:", ""]
    lines += [_threshold(flag, name, value) for name, value in result.settings.items()]
    if result.evidence:
        lines += ["", "| time | value | detail |", "|---|---|---|"]
        lines += [_row(row, tz) for row in result.evidence]
    hidden = result.count - len(result.evidence)
    if hidden:
        lines += ["", f"and {hidden} more, not shown"]
    return lines


def _threshold(flag, name: str, value: float) -> str:
    default = next(param.default for param in flag.params if param.name == name)
    note = "default" if value == default else f"changed, the default is {default:g}"
    return f"- `{name}` = {value:g} ({note})"


def _row(row: Evidence, tz: str) -> str:
    detail = row.detail.replace("|", "\\|").replace("\n", " ")
    return f"| {_local(row.start_time, tz)} | {row.value:g} | {detail} |"


def _local(seconds: float, tz: str) -> str:
    return datetime.fromtimestamp(seconds, ZoneInfo(tz)).strftime("%Y-%m-%d %H:%M:%S")

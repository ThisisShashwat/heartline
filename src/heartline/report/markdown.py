"""The report as Markdown (backlog T070).

The text depends on the `Report` and nothing else: no clock, no version, no path, so the same data
and options give the same bytes. It opens with a summary of at most `SUMMARY_WORDS` words, then
the parts in the order of the model, each opened by one plain sentence that says what the part
shows. Every string that came from the data goes through `_cell`, which escapes what Markdown or
a table would read as markup, so a project called `<script>` or `a|b` stays a name.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from heartline.report.model import Breakdown, Report

SUMMARY_WORDS = 120
DAYS_SHOWN = 31  # the most recent days of the days table
ROWS_SHOWN = 15  # the first rows of a breakdown table
STREAK_MINUTES = 15
BANNER = (
    "> **Raw report.** It names the projects, files and machines of the person it is about. "
    "Do not forward it. `heartline report --redact` writes one that does not."
)
SYNTHETIC = "> **Generated data.** Nothing in this report is a person's time."
_ESCAPED = "\\`*_[]<>|&"


def render_markdown(report: Report, raw: bool = True) -> str:
    """The whole report. `raw` puts the banner in front: a report that is not redacted."""
    parts = [f"# Report for {_cell(report.subject)}"]
    if raw:
        parts.append(BANNER)
    if report.source.synthetic:
        parts.append(SYNTHETIC)
    parts += [summary(report), *_sections(report)]
    return "\n\n".join(parts) + "\n"


def summary(report: Report) -> str:
    """At most `SUMMARY_WORDS` words: what the data is, what each engine credits, and what stands
    out. A test holds every fixture to the limit."""
    hours = {e.engine: e.total.credited_s for e in report.hours.engines}
    credits = ", ".join(f"{name} {_duration(seconds)}" for name, seconds in hours.items())
    first, last = report.window.first, report.window.last
    span = "no heartbeats" if first is None else f"{_day(first, report)} to {_day(last, report)}"
    flagged = [flag for flag in report.flags.flags if flag.evidence_count]
    sentences = [
        f"{report.source.rows:,} heartbeats, {span} ({report.window.tz}).",
        f"The engines credit {credits}.",
        f"Days of {STREAK_MINUTES} minutes or more: {report.days.active_days} of "
        f"{len(report.days.days)}, streak {report.days.streak}.",
        f"{_count(report.sessions.count, 'session')}.",
        f"{len(flagged)} of {len(report.flags.flags)} flags have evidence, which is not a verdict.",
    ]
    if report.projects.unmatched:
        sentences.append(
            "No heartbeat has " + ", ".join(map(_cell, report.projects.unmatched)) + "."
        )
    return " ".join(sentences)


def _sections(report: Report) -> list[str]:
    builders = [_source, _window, _hours, _days, _projects, _sessions, _gaps, _flags]
    return [*(build(report) for build in builders), _rhythm(report), _limits(report)]


def _source(report: Report) -> str:
    s = report.source
    lines = [
        "## Source",
        f"{s.rows:,} heartbeats came from {_count(s.imports, 'import')} that read "
        f"{_count(s.rows_read, 'row')}: "
        f"{s.rows_inserted:,} kept, {s.rows_duplicate:,} already stored and {s.rows_rejected:,} "
        "rejected.",
        _table(["format", "heartbeats"], [[_cell(c.value), f"{c.rows:,}"] for c in s.formats]),
    ]
    if s.rejects:
        lines += [
            "Rejected rows by reason. A reason can quote the value that failed to parse.",
            _table(["reason", "rows"], [[_cell(r.reason), f"{r.rows:,}"] for r in s.rejects]),
        ]
    lines += [f"The file says: {_cell(note)}" for note in s.synthetic_notes]
    return "\n\n".join(lines)


def _window(report: Report) -> str:
    w = report.window
    if w.first is None:
        return "## Window\n\nThere are no heartbeats."
    asked = "the whole history"
    if w.since is not None or w.until is not None:
        start = "the start" if w.since is None else _time(w.since, report)
        end = "the end" if w.until is None else _time(w.until, report)
        asked = f"from {start} to {end}"
    return (
        f"## Window\n\nHeartbeats run from {_time(w.first, report)} to {_time(w.last, report)} "
        f"in {w.tz}. The report covers {asked}, scope `{_cell(w.scope)}`."
    )


def _hours(report: Report) -> str:
    rows = [
        [
            *[e.engine, e.fidelity, f"{e.timeout_s:g} s", _duration(e.total.credited_s)],
            *[f"{e.total.server_s:,}", _duration(e.total.lost_s)],
        ]
        for e in report.hours.engines
    ]
    lines = [
        "## Hours",
        "Each engine credits the same heartbeats by its own rule; `fidelity` says how the rule "
        "was checked, and `lost` is the time of gaps it did not credit.",
        _table(["engine", "fidelity", "timeout", "credited", "server s", "lost"], rows),
    ]
    for c in report.hours.comparisons:
        pairs = [
            [
                *[p.outcome_a, p.outcome_b, f"{p.heartbeats:,}", f"{p.credit_a_s:,.0f}"],
                *[f"{p.credit_b_s:,.0f}", f"{p.difference_s:+,.0f}", _cell(p.explanation)],
            ]
            for p in c.pairs
        ]
        header = ["outcome a", "outcome b", "heartbeats", f"{c.a.engine} s", f"{c.b.engine} s"]
        lines += [
            f"### {c.a.engine} against {c.b.engine}",
            f"{c.b.engine} credits {_duration(abs(c.b.credited_s - c.a.credited_s))} "
            f"{'more' if c.b.credited_s >= c.a.credited_s else 'less'} than {c.a.engine}.",
            _table([*header, "difference s", "what happened"], pairs),
        ]
    return "\n\n".join(lines)


def _days(report: Report) -> str:
    d = report.days
    shown = d.days[-DAYS_SHOWN:]
    rows = [
        [x.day, f"{x.heartbeats:,}", _duration(x.credited_s), "yes" if x.counts else "no"]
        for x in shown
    ]
    return "\n\n".join(
        [
            "## Days",
            f"{_count(len(d.days), 'day')} with heartbeats the streak looks at, of which "
            f"{d.active_days} reach {STREAK_MINUTES} minutes; the streak is {d.streak} as of "
            f"{d.as_of_day}. The last {_count(len(shown), 'day')}:",
            _table(["day", "heartbeats", "credited", f"reaches {STREAK_MINUTES} min"], rows),
        ]
    )


def _projects(report: Report) -> str:
    p = report.projects
    lines = ["## Projects", "Where the time went by Hackatime's rule."]
    if p.named:
        lines.append("Named first: " + ", ".join(map(_cell, p.named)) + ".")
    if p.unmatched:
        lines.append("No heartbeat has: " + ", ".join(map(_cell, p.unmatched)) + ".")
    tables = [(f"Projects, {a} attribution", p.project[a]) for a in p.project]
    tables += [("Languages", p.language), ("Categories", p.category)]
    for title, breakdown in tables:
        lines += [f"### {title}", _breakdown(breakdown)]
    return "\n\n".join(lines)


def _breakdown(b: Breakdown) -> str:
    rows = [
        [_cell(r.value or "(none)"), f"{r.heartbeats:,}", _duration(r.credited_s), _share(r.share)]
        for r in b.rows[:ROWS_SHOWN]
    ]
    more = len(b.rows) - ROWS_SHOWN
    note = [f"and {more} more rows"] if more > 0 else []
    rule = " ".join(b.rule)
    split = f"The split lost {_duration(b.lost_s)} of {_duration(b.total_s)}. {rule}"
    return "\n\n".join([_table([b.by, "heartbeats", "credited", "share"], rows), *note, split])


def _sessions(report: Report) -> str:
    s = report.sessions
    if not s.count:
        return "## Sessions\n\nThere are no sessions."
    q = s.length_s
    engines = [
        [e.engine, _duration(e.inside_s), _duration(e.between_s), _duration(e.total_s)]
        for e in s.engines
    ]
    longest = [
        [
            _time(x.start, report),
            _duration(x.wall_s),
            f"{x.heartbeats:,}",
            _duration(x.credit["hackatime"].credited_s if "hackatime" in x.credit else 0),
            _cell(x.projects[0].value or "(none)") if x.projects else "",
        ]
        for x in s.longest
    ]
    return "\n\n".join(
        [
            "## Sessions",
            f"{s.count:,} sessions, split where heartbeats are more than {s.threshold_s:g} s "
            f"apart, add up to {_duration(s.wall_s)}: half are under {_duration(q.p50)}, nine in "
            f"ten under {_duration(q.p90)}, and the longest is {_duration(q.max)}.",
            _table(["engine", "inside sessions", "between sessions", "total"], engines),
            "The longest sessions by Hackatime's credit:",
            _table(["start", "wall", "heartbeats", "credited", "main project"], longest),
        ]
    )


def _gaps(report: Report) -> str:
    g = report.gaps
    if not g.gaps:
        return "## Gaps\n\nThere are no gaps."
    bins = [
        [_edge(b.low_s, b.high_s), f"{b.gaps:,}", _duration(b.seconds), _share(b.share)]
        for b in g.bins
    ]
    engines = [
        [
            *[e.engine, f"{e.timeout_s:g} s", f"{e.at_or_above:,}", _share(e.at_or_above_share)],
            *[f"{e.short_of_full:,}", _duration(e.lost_s)],
        ]
        for e in g.engines
    ]
    longest = [
        [
            _time(x.start, report),
            _duration(x.gap_s),
            _cell(x.project_before),
            _cell(x.project_after),
        ]
        for x in g.longest
    ]
    return "\n\n".join(
        [
            "## Gaps",
            f"{g.gaps:,} gaps between heartbeats, by length:",
            _table(["gap", "gaps", "time", "share"], bins),
            "What each engine does with the long ones:",
            _table(
                ["engine", "timeout", "at or above", "share", "credited less", "short by"], engines
            ),
            "The longest gaps:",
            _table(["start", "length", "project before", "project after"], longest),
        ]
    )


def _flags(report: Report) -> str:
    f = report.flags
    lines = [
        "## Flags",
        f"{f.note} {sum(1 for x in f.flags if x.evidence_count)} of {len(f.flags)} flags have "
        f"evidence; sessions are split at {f.session_threshold_s:g} s.",
    ]
    for flag in f.flags:
        settings = ", ".join(f"`{k}` = {v:g}" for k, v in flag.settings.items()) or "none"
        lines += [
            f"### {flag.id}",
            _cell(flag.description),
            f"Innocent explanations: {_cell(flag.caveat)}",
            f"Settings: {settings}. Evidence: {flag.evidence_count:,}.",
        ]
        if flag.evidence:
            rows = [
                [_time(e.start_time, report), f"{e.value:,.1f}", _cell(e.detail)]
                for e in flag.evidence
            ]
            lines.append(_table(["start", "value", "detail"], rows))
    return "\n\n".join(lines)


def _rhythm(report: Report) -> str:
    r = report.rhythm
    by_hour: dict[int, float] = {}
    for cell in r.cells:
        by_hour[cell.hour] = by_hour.get(cell.hour, 0.0) + cell.credited_s
    if not by_hour:
        return "## Rhythm\n\nNo time was credited."
    busiest = min(by_hour, key=lambda hour: (-by_hour[hour], hour))
    rows = [[f"{hour:02d}:00", _duration(seconds)] for hour, seconds in sorted(by_hour.items())]
    return "\n\n".join(
        [
            "## Rhythm",
            f"{r.engine} credited {_duration(r.total_s)} over "
            f"{_count(len({c.day for c in r.cells}), 'day')} in {r.tz}; the busiest hour of the "
            f"day is {busiest:02d}:00. Credit by hour of day:",
            _table(["hour", "credited"], rows),
        ]
    )


def _limits(report: Report) -> str:
    return "\n\n".join(
        [
            "## What this report cannot tell you",
            "Read everything above with these limits in mind, which are the same in every report:",
            "\n".join(f"- {x}" for x in report.limits),
        ]
    )


def _table(header: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join("" if c is None else str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def _cell(value: object) -> str:
    """Text from the data, with what Markdown or a table would read as markup escaped."""
    text = "" if value is None else " ".join(str(value).split())
    return "".join("\\" + ch if ch in _ESCAPED else ch for ch in text)


def _duration(seconds: float) -> str:
    whole = round(seconds)
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}h {minutes:02d}m {secs:02d}s"
    return f"{minutes}m {secs:02d}s" if minutes else f"{secs}s"


def _share(value: float | None) -> str:
    return "" if value is None else f"{value * 100:.1f}%"


def _edge(low: float | None, high: float | None) -> str:
    if high is None:
        return f"over {low:g} s"
    return "0 s" if low is None else f"{low:g} to {high:g} s"


def _count(n: int, noun: str) -> str:
    return f"{n:,} {noun}" + ("" if n == 1 else "s")


def _time(seconds: float, report: Report) -> str:
    moment = datetime.fromtimestamp(seconds, ZoneInfo(report.window.tz))
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def _day(seconds: float, report: Report) -> str:
    return datetime.fromtimestamp(seconds, ZoneInfo(report.window.tz)).strftime("%Y-%m-%d")

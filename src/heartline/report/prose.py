"""What the report says, as a `Document` (backlog T070, T071).

A summary of at most `SUMMARY_WORDS` words comes first, then the parts in the order of the model,
each opened by one plain sentence that says what the part shows. The text depends on the `Report`
and nothing else: no clock, no version, no path, so the same data and options give the same bytes.
Every string that came from the data is a `Data` run or a table cell, which each rendering escapes.
"""

from collections.abc import Iterable

from heartline.report.document import (
    Banner,
    Block,
    Bullets,
    Code,
    Data,
    Document,
    Paragraph,
    Run,
    Runs,
    Section,
    Sub,
    Table,
)
from heartline.report.format import count, day_of, duration, edge, moment, share
from heartline.report.model import Breakdown, Comparison, FlagResult, Report

SUMMARY_WORDS = 120
# The flags in two groups, by `FlagResult.role`: what each group is, said once before its flags.
# `evidence` flags are patterns that unattended work can leave, `context` flags say which tool sent
# the heartbeats, which a person using the same tool shows too (docs/flags.md).
EVIDENCE_GROUP = "Signs that nobody was attending"
CONTEXT_GROUP = "What produced these heartbeats"
GROUPS = (
    (
        "evidence",
        EVIDENCE_GROUP,
        "Patterns that work with no one at the keyboard can leave in heartbeats. Each has its "
        "innocent explanations beside it, and none shows by itself that nobody was there.",
    ),
    (
        "context",
        CONTEXT_GROUP,
        "Which tool sent the heartbeats. A person using the same tool shows the same, so none of "
        "these is a sign of anything alone.",
    ),
)
DAYS_SHOWN = 31  # the most recent days of the days table
ROWS_SHOWN = 15  # the first rows of a breakdown table
STREAK_MINUTES = 15
RAW = Banner(
    "Raw report.",
    (
        "It names the projects, files and machines of the person it is about. Do not forward it. ",
        Code("heartline report --redact"),
        " writes one that does not.",
    ),
)
SYNTHETIC = Banner("Generated data.", ("Nothing in this report is a person's time.",))


def redacted_banner(
    salt_id: str,
    branches: Iterable[str],
    labelled: bool,
    shifted: bool,
    whole_seconds: bool,
) -> Banner:
    """The notice of a report built from a redacted export: the id of the salt (never the salt) and
    each option that changes what the reader sees. Whether the times were shifted is said, and by
    how many weeks never is, since the number would let a reader undo it."""
    runs: list[Run] = [
        "Project, file, branch and machine names are pseudonyms made with salt ",
        Code(salt_id),
        ", which is the salt's id and not the salt. Branches kept as they are: ",
        *_join(map(Data, sorted(branches))),
        ". ",
    ]
    if labelled:
        runs.append("The subject is a label its author chose. ")
    if shifted:
        runs.append("Every time was moved by whole weeks: the dates are not the real ones. ")
    if whole_seconds:
        runs.append("Every time was cut to a whole second. ")
    runs.append(
        "Hours, gaps and the rhythm of the day are as they were, and can still identify a person "
        "to someone who knows their habits."
    )
    return Banner("Redacted report.", tuple(runs))


def build_document(report: Report, banner: Banner | None = RAW) -> Document:
    """The whole report, with `banner` in front: what kind of report it is and what to do with it.
    `RAW` by default, the notice of a report that names what it is about."""
    banners = [] if banner is None else [banner]
    if report.source.synthetic:
        banners.append(SYNTHETIC)
    builders = [_source, _window, _hours, _days, _projects, _sessions, _gaps, _flags, _rhythm]
    sections = [*(build(report) for build in builders), _limits(report)]
    title = f"Report for {report.subject}"
    return Document(title, tuple(banners), summary(report), tuple(sections))


def summary(report: Report) -> Runs:
    """At most `SUMMARY_WORDS` words: what the data is, what each engine credits, and what stands
    out. A test holds every fixture to the limit."""
    hours = {e.engine: e.total.credited_s for e in report.hours.engines}
    credits = ", ".join(f"{name} {duration(seconds)}" for name, seconds in hours.items())
    first, last = report.window.first, report.window.last
    tz = report.window.tz
    span = "no heartbeats" if first is None else f"{day_of(first, tz)} to {day_of(last, tz)}"
    sentences = " ".join(
        [
            f"{report.source.rows:,} heartbeats, {span} ({tz}).",
            f"The engines credit {credits}.",
            f"Days of {STREAK_MINUTES} minutes or more: {report.days.active_days} of "
            f"{len(report.days.days)}, streak {report.days.streak}.",
            f"{count(report.sessions.count, 'session')}.",
            flag_sentence(report),
        ]
    )
    if not report.projects.unmatched:
        return (sentences,)
    return (sentences, " No heartbeat has ", *_join(map(Data, report.projects.unmatched)), ".")


def flag_sentence(report: Report) -> str:
    """What the flags came to, in the summary: which group has evidence, never a verdict. It says
    so when no sign that nobody was attending has evidence, and when only the flags about which tool
    sent the heartbeats do."""
    signs, context = (_with_evidence(report, role) for role in ("evidence", "context"))
    if not signs[0] and not context[0]:
        return "No flag has evidence, which shows nothing either way."
    produced = f"{context[0]} of {context[1]} flags for what produced the heartbeats"
    if not signs[0]:
        return (
            f"No flag for signs that nobody was attending has evidence; {produced} do, which a "
            "person using the same tool shows too."
        )
    return (
        f"{signs[0]} of {signs[1]} flags for signs that nobody was attending have evidence, "
        f"which is not a verdict, and {produced} do."
    )


def _with_evidence(report: Report, role: str) -> tuple[int, int]:
    """How many flags of `role` have evidence, and how many there are."""
    flags = [flag for flag in report.flags.flags if flag.role == role]
    return sum(1 for flag in flags if flag.evidence_count), len(flags)


def _source(report: Report) -> Section:
    s = report.source
    blocks: list[Block] = [
        Paragraph(
            (
                f"{s.rows:,} heartbeats came from {count(s.imports, 'import')} that read "
                f"{count(s.rows_read, 'row')}: {s.rows_inserted:,} kept, {s.rows_duplicate:,} "
                f"already stored and {s.rows_rejected:,} rejected.",
            )
        ),
        Table(
            "Heartbeats by source format",
            ("format", "heartbeats"),
            tuple((c.value, f"{c.rows:,}") for c in s.formats),
        ),
    ]
    if s.rejects:
        blocks += [
            Paragraph(
                ("Rejected rows by reason. A reason can quote the value that failed to parse.",)
            ),
            Table(
                "Rejected rows by reason",
                ("reason", "rows"),
                tuple((r.reason, f"{r.rows:,}") for r in s.rejects),
            ),
        ]
    blocks += [Paragraph(("The file says: ", Data(note))) for note in s.synthetic_notes]
    return Section("source", "Source", tuple(blocks))


def _window(report: Report) -> Section:
    w = report.window
    if w.first is None:
        return Section("window", "Window", (Paragraph(("There are no heartbeats.",)),))
    asked = "the whole history"
    if w.since is not None or w.until is not None:
        start = "the start" if w.since is None else _time(w.since, report)
        end = "the end" if w.until is None else _time(w.until, report)
        asked = f"from {start} to {end}"
    runs = (
        f"Heartbeats run from {_time(w.first, report)} to {_time(w.last, report)} in {w.tz}. "
        f"The report covers {asked}, scope ",
        Code(w.scope),
        ".",
    )
    return Section("window", "Window", (Paragraph(runs),))


def _hours(report: Report) -> Section:
    rows = tuple(
        (
            *(e.engine, e.fidelity, f"{e.timeout_s:g} s", duration(e.total.credited_s)),
            *(f"{e.total.server_s:,}", duration(e.total.lost_s)),
        )
        for e in report.hours.engines
    )
    intro = (
        "Each engine credits the same heartbeats by its own rule; ",
        Code("fidelity"),
        " says how the rule was checked, and ",
        Code("lost"),
        " is the time of gaps it did not credit.",
    )
    header = ("engine", "fidelity", "timeout", "credited", "server s", "lost")
    blocks: list[Block] = [
        Paragraph(intro),
        Table("What each engine credits", header, rows),
    ]
    blocks += [_comparison(c) for c in report.hours.comparisons]
    return Section("hours", "Hours", tuple(blocks))


def _comparison(c: Comparison) -> Sub:
    pairs = tuple(
        (
            *(p.outcome_a, p.outcome_b, f"{p.heartbeats:,}", f"{p.credit_a_s:,.0f}"),
            *(f"{p.credit_b_s:,.0f}", f"{p.difference_s:+,.0f}", p.explanation),
        )
        for p in c.pairs
    )
    header = ("outcome a", "outcome b", "heartbeats", f"{c.a.engine} s", f"{c.b.engine} s")
    more = c.b.credited_s >= c.a.credited_s
    gap = duration(abs(c.b.credited_s - c.a.credited_s))
    return Sub(
        f"{c.a.engine} against {c.b.engine}",
        (
            Paragraph(
                (f"{c.b.engine} credits {gap} {'more' if more else 'less'} than {c.a.engine}.",)
            ),
            Table(
                f"What {c.a.engine} and {c.b.engine} did with the same heartbeats",
                (*header, "difference s", "what happened"),
                pairs,
            ),
        ),
    )


def _days(report: Report) -> Section:
    d = report.days
    shown = d.days[-DAYS_SHOWN:]
    rows = tuple(
        (x.day, f"{x.heartbeats:,}", duration(x.credited_s), "yes" if x.counts else "no")
        for x in shown
    )
    intro = (
        f"{count(len(d.days), 'day')} with heartbeats the streak looks at, of which "
        f"{d.active_days} reach {STREAK_MINUTES} minutes; the streak is {d.streak} as of "
        f"{d.as_of_day}. The last {count(len(shown), 'day')}:",
    )
    header = ("day", "heartbeats", "credited", f"reaches {STREAK_MINUTES} min")
    return Section(
        "days", "Days", (Paragraph(intro), Table("Credited time by local day", header, rows))
    )


def _projects(report: Report) -> Section:
    p = report.projects
    blocks: list[Block] = [Paragraph(("Where the time went by Hackatime's rule.",))]
    if p.named:
        blocks.append(Paragraph(("Named first: ", *_join(map(Data, p.named)), ".")))
    if p.unmatched:
        blocks.append(Paragraph(("No heartbeat has: ", *_join(map(Data, p.unmatched)), ".")))
    tables = [(f"Projects, {a} attribution", p.project[a]) for a in p.project]
    tables += [("Languages", p.language), ("Categories", p.category)]
    blocks += [Sub(title, _breakdown(title, b)) for title, b in tables]
    return Section("projects", "Projects", tuple(blocks))


def _breakdown(title: str, b: Breakdown) -> tuple[Block, ...]:
    rows = tuple(
        (r.value or "(none)", f"{r.heartbeats:,}", duration(r.credited_s), share(r.share))
        for r in b.rows[:ROWS_SHOWN]
    )
    more = len(b.rows) - ROWS_SHOWN
    note = [Paragraph((f"and {more} more rows",))] if more > 0 else []
    table = Table(title, (b.by, "heartbeats", "credited", "share"), rows)
    return (table, *note, Paragraph((f"{_split(b)} {' '.join(b.rule)}",)))


def _split(b: Breakdown) -> str:
    """What the rows add up to against the total: `lost` is negative when they add up to more, and
    a reader should not have to read "lost -1h 36m 28s" as a gain."""
    if b.lost_s >= 0:
        return f"The split lost {duration(b.lost_s)} of {duration(b.total_s)}."
    return (
        f"The rows add up to {duration(-b.lost_s)} more than the {duration(b.total_s)} ungrouped."
    )


def _sessions(report: Report) -> Section:
    s = report.sessions
    if not s.count:
        return Section("sessions", "Sessions", (Paragraph(("There are no sessions.",)),))
    q = s.length_s
    engines = tuple(
        (e.engine, duration(e.inside_s), duration(e.between_s), duration(e.total_s))
        for e in s.engines
    )
    longest = tuple(
        (
            _time(x.start, report),
            duration(x.wall_s),
            f"{x.heartbeats:,}",
            duration(x.credit["hackatime"].credited_s if "hackatime" in x.credit else 0),
            (x.projects[0].value or "(none)") if x.projects else "",
        )
        for x in s.longest
    )
    intro = (
        f"{count(s.count, 'session')}, split where heartbeats are more than {s.threshold_s:g} s "
        f"apart, add up to {duration(s.wall_s)}: half are under {duration(q.p50)}, nine in "
        f"ten under {duration(q.p90)}, and the longest is {duration(q.max)}.",
    )
    blocks = (
        Paragraph(intro),
        Table(
            "Credit inside and between sessions",
            ("engine", "inside sessions", "between sessions", "total"),
            engines,
        ),
        Paragraph(("The longest sessions by Hackatime's credit:",)),
        Table(
            "The longest sessions",
            ("start", "wall", "heartbeats", "credited", "main project"),
            longest,
        ),
    )
    return Section("sessions", "Sessions", blocks)


def _gaps(report: Report) -> Section:
    g = report.gaps
    if not g.gaps:
        return Section("gaps", "Gaps", (Paragraph(("There are no gaps.",)),))
    engines = tuple(
        (
            *(e.engine, f"{e.timeout_s:g} s", f"{e.at_or_above:,}", share(e.at_or_above_share)),
            *(f"{e.short_of_full:,}", duration(e.lost_s)),
        )
        for e in g.engines
    )
    longest = tuple(
        (_time(x.start, report), duration(x.gap_s), x.project_before, x.project_after)
        for x in g.longest
    )
    blocks = (
        Paragraph((f"{count(g.gaps, 'gap')} between heartbeats, by length:",)),
        gap_bins(report),
        Paragraph(("What each engine does with the long ones:",)),
        Table(
            "What each engine does with long gaps",
            ("engine", "timeout", "at or above", "share", "credited less", "short by"),
            engines,
        ),
        Paragraph(("The longest gaps:",)),
        Table(
            "The longest gaps",
            ("start", "length", "project before", "project after"),
            longest,
        ),
    )
    return Section("gaps", "Gaps", blocks)


def gap_bins(report: Report) -> Table:
    """The histogram of gaps as a table: the HTML draws it and keeps this table beside it."""
    bins = tuple(
        (edge(b.low_s, b.high_s), f"{b.gaps:,}", duration(b.seconds), share(b.share))
        for b in report.gaps.bins
    )
    return Table("Gaps by length", ("gap", "gaps", "time", "share"), bins)


def _flags(report: Report) -> Section:
    f = report.flags
    intro = (
        f"{f.note} Sessions are split at {f.session_threshold_s:g} s. The flags come in two "
        "groups: signs that nobody was attending first, then what produced the heartbeats.",
    )
    blocks: list[Block] = [Paragraph(intro)]
    for role, title, what in GROUPS:
        group = [flag for flag in f.flags if flag.role == role]
        if group:
            with_evidence = sum(1 for flag in group if flag.evidence_count)
            said = Paragraph((f"{what} {with_evidence} of {len(group)} flags here have evidence.",))
            blocks.append(Sub(title, (said, *(_flag(flag, report) for flag in group))))
    return Section("flags", "Flags", tuple(blocks))


def _flag(flag: FlagResult, report: Report) -> Sub:
    """One flag: what its rows show, the innocent explanations, where to look next, the settings
    it ran with and the evidence counted in its unit, then the rows."""
    evidence = f". Evidence: {count(flag.evidence_count, flag.unit)}."
    inner: list[Block] = [
        Paragraph((Data(flag.description),)),
        Paragraph(("Innocent explanations: ", Data(flag.caveat))),
    ]
    # the registry writes a column between backticks for the docs; the report shows it as text like
    # the description, so that the page's tags never depend on what the sentence holds. A flag from
    # a report that predates the sentence has none, and the paragraph says so.
    look = flag.look_next.replace("`", "")
    inner.append(Paragraph(("What to look at next: ", Data(look) if look else "not given.")))
    inner.append(Paragraph(("Settings: ", *_settings(flag.settings), evidence)))
    if flag.evidence:
        rows = tuple(
            (_time(e.start_time, report), f"{e.value:,.1f}", e.detail) for e in flag.evidence
        )
        inner.append(Table(f"Evidence for {flag.id}", ("start", "value", "detail"), rows))
    return Sub(flag.id, tuple(inner))


def _rhythm(report: Report) -> Section:
    r = report.rhythm
    by_hour: dict[int, float] = {}
    for cell in r.cells:
        by_hour[cell.hour] = by_hour.get(cell.hour, 0.0) + cell.credited_s
    if not by_hour:
        return Section("rhythm", "Rhythm", (Paragraph(("No time was credited.",)),))
    busiest = min(by_hour, key=lambda hour: (-by_hour[hour], hour))
    rows = tuple((f"{hour:02d}:00", duration(seconds)) for hour, seconds in sorted(by_hour.items()))
    intro = (
        f"{r.engine} credited {duration(r.total_s)} over "
        f"{count(len({c.day for c in r.cells}), 'day')} in {r.tz}; the busiest hour of the "
        f"day is {busiest:02d}:00. Credit by hour of day:",
    )
    table = Table("Credit by hour of day", ("hour", "credited"), rows)
    return Section("rhythm", "Rhythm", (Paragraph(intro), table))


def _limits(report: Report) -> Section:
    intro = "Read everything above with these limits in mind, which are the same in every report:"
    blocks = (Paragraph((intro,)), Bullets(tuple((x,) for x in report.limits)))
    return Section("limits", "What this report cannot tell you", blocks)


def _settings(settings: dict[str, float]) -> Runs:
    """`name` = value for each setting a flag was run with, or the word none."""
    runs: list[Run] = []
    for name, value in settings.items():
        runs += [", "] if runs else []
        runs += [Code(name), f" = {value:g}"]
    return tuple(runs) or ("none",)


def _join(items: Iterable[Run], sep: str = ", ") -> Runs:
    runs: list[Run] = []
    for item in items:
        runs += [sep] if runs else []
        runs.append(item)
    return tuple(runs)


def _time(seconds: float, report: Report) -> str:
    return moment(seconds, report.window.tz)

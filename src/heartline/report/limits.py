"""What a report cannot tell you, the same words in every report (backlog T069).

The text does not depend on the data, so a report cannot leave a limit out or soften it. Each
sentence says something the repository knows about itself: where a default is judgement, where an
engine is documented behaviour and not a copy of a server, and that nothing was checked against a
real export (docs/architecture.md section 11, docs/flags.md).
"""

LIMITS = (
    "A flag is evidence with innocent explanations beside it. It is never a verdict, and nothing "
    "in this report decides whether any time was legitimate.",
    "The thresholds of every flag are judgement. They were chosen by hand and not measured against "
    "labelled data, so a flag can be missing from real misuse and present in honest work.",
    "Only the Hackatime engine is a port of server code that was run against its reference SQL. "
    "The WakaTime engine follows the documented rule and has not been checked against the "
    "service. The Wakapi engine ports its Go code. None was checked against a real server's "
    "totals.",
    "Nothing here was validated on a real Hackatime or WakaTime export. The tool was built and "
    "tested on generated data, so a surprise in real data is more likely a gap in the tool than "
    "a finding.",
    "Time zones, daylight saving and a plugin that stops sending heartbeats all change what "
    "looks like a gap or a night. The report reads times in the zone named at the top.",
)

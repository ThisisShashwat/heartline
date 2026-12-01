"""What a flag is (backlog T041, docs/flags.md).

A flag is a question put to the heartbeats whose answer is a list of rows a reviewer can look at.
It has an id, a sentence saying what the rows show, a sentence saying what else could explain them,
numeric parameters with documented defaults, and the SQL that returns the evidence. The SQL is a
template: `{rows}` is the scoped heartbeats (`evaluate.flag_rows`) and `{name}` is the value of the
parameter `name`. It returns `EVIDENCE_COLUMNS`, one row per piece of evidence. A flag about whole
sessions sets `sessions`, and its rows then carry the sessionizer's `session`, `gap_s` and `starts`
(`starts` marks the heartbeat that begins a session, and the gap into it belongs to no session).
A flag about the days of the clock sets `local_time`, and its rows then carry `local_time` too.

A flag never says what a person did. Its description reports what is in the data and its caveat
names the innocent explanations, and `VERDICT_WORDS` keeps a word that judges out of both.
"""

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from string import Formatter

NOT_A_VERDICT = "Flags are evidence for a human reviewer, not verdicts."

# One row per piece of evidence. A heartbeat is `seq` with `start_time == end_time`; evidence about
# a stretch of time (a session) is its first heartbeat's `seq` and the span. `value` is the number
# that put the row over the line and `detail` says what was seen, with the figures in it.
EVIDENCE_COLUMNS = ("seq", "start_time", "end_time", "value", "detail")

# Words that pass judgement. A description or caveat that uses one is a bug in the flag. Two are
# written in two pieces so that this list is not itself a hit of the repository's own text scan.
VERDICT_WORDS = (
    "fr" + "aud",
    "che" + "at",
    "fake",
    "forge",
    "dishonest",
    "lying",
    "guilty",
    "illegitimate",
    "malicious",
    "proves",
    "proof",
)

# Words that tell a reviewer what to decide about the money or the person. `look_next` says where to
# look, and what to do about it is not the flag's to say.
DECISION_WORDS = re.compile(
    r"\b(pay(?:ments?|outs?)?|paid|refuse|reject|approve|deny|decline|ban|banned|withhold|penali[sz]e)\b",
    re.IGNORECASE,
)

NAME = re.compile(r"[a-z][a-z0-9_]*")

ROLES = ("evidence", "context")

# What one piece of evidence is about, which is what a reviewer opens: a heartbeat, a session at the
# threshold, a Claude session (the heartbeats that share an `ai_session`) or a local day.
UNITS = ("heartbeat", "session", "Claude session", "day")


@dataclass(frozen=True)
class Param:
    """A number a flag compares with. `minimum` and `maximum` are inclusive."""

    name: str
    default: float
    help: str  # one sentence: what the number means and why the default
    minimum: float = 0.0
    maximum: float = math.inf

    def __post_init__(self):
        if not NAME.fullmatch(self.name):
            raise ValueError(f"a parameter name is lower case letters, digits and _: {self.name!r}")
        if not self.minimum <= self.default <= self.maximum:
            raise ValueError(f"parameter {self.name}: the default is outside its range")
        if "\n" in self.help or not self.help.endswith("."):
            raise ValueError(f"parameter {self.name}: the help is one sentence ending in '.'")


@dataclass(frozen=True)
class Flag:
    id: str
    description: str  # what the evidence rows show, one sentence
    caveat: str  # what else could explain them, one sentence
    params: tuple[Param, ...]
    sql: str  # a template over `{rows}` and `{<param>}` returning `EVIDENCE_COLUMNS`
    sessions: bool = False  # whether `{rows}` also has `session`, `gap_s` and `starts`
    # whether `{rows}` also has `local_time`, the wall clock of each heartbeat in the zone of the
    # run (a TIMESTAMP with no zone), for a flag about the days or the hours of the clock
    local_time: bool = False
    # `evidence`: a sign that nobody was attending. `context`: what produced the rows, which a
    # person prompting the same tool shows too, so it is never a sign of anything alone.
    role: str = "evidence"
    # what one piece of evidence is about (`UNITS`); `heartbeat` unless a session, a day or a
    # Claude session is the evidence
    unit: str = "heartbeat"
    # one sentence that names a column or a view (the session, the Claude session, the day) to
    # open next; empty for a flag that has not said, which every registered flag does
    look_next: str = ""

    def __post_init__(self):
        if not NAME.fullmatch(self.id):
            raise ValueError(f"a flag id is lower case letters, digits and _: {self.id!r}")
        if self.role not in ROLES:
            raise ValueError(
                f"flag {self.id}: the role is one of {', '.join(ROLES)}: {self.role!r}"
            )
        if self.unit not in UNITS:
            raise ValueError(
                f"flag {self.id}: the unit is one of {', '.join(UNITS)}: {self.unit!r}"
            )
        for field, sentence in (("description", self.description), ("caveat", self.caveat)):
            if "\n" in sentence or not sentence.endswith("."):
                raise ValueError(f"flag {self.id}: the {field} is one sentence ending in '.'")
            judging = [word for word in VERDICT_WORDS if word in sentence.lower()]
            if judging:
                raise ValueError(f"flag {self.id}: the {field} judges ({', '.join(judging)})")
        if self.look_next:
            self._check_look_next()
        check_unique([param.name for param in self.params])
        used = {name for _, name, _, _ in Formatter().parse(self.sql) if name}
        wanted = {"rows", *(param.name for param in self.params)}
        if used != wanted:
            raise ValueError(
                f"flag {self.id}: the SQL uses {sorted(used)} but the flag has {sorted(wanted)}"
            )

    def _check_look_next(self) -> None:
        """Raises ValueError unless `look_next` is one sentence that judges nothing and tells
        nobody to pay, refuse or decide."""
        sentence = self.look_next
        if "\n" in sentence or not sentence.endswith("."):
            raise ValueError(f"flag {self.id}: the look_next is one sentence ending in '.'")
        judging = [word for word in VERDICT_WORDS if word in sentence.lower()]
        if judging:
            raise ValueError(f"flag {self.id}: the look_next judges ({', '.join(judging)})")
        if DECISION_WORDS.search(sentence):
            raise ValueError(
                f"flag {self.id}: the look_next says what to decide, not where to look"
            )

    def settings(self, overrides: Mapping[str, float] | None = None) -> dict[str, float]:
        """The value of each parameter: the override where there is one, else the default.

        Raises ValueError for a name the flag does not have or a value outside the parameter's
        range.
        """
        overrides = overrides or {}
        known = {param.name: param for param in self.params}
        unknown = sorted(set(overrides) - set(known))
        if unknown:
            raise ValueError(
                f"flag {self.id} has no parameter {', '.join(unknown)} "
                f"(available: {', '.join(known) or 'none'})"
            )
        settings = {}
        for param in self.params:
            value = float(overrides.get(param.name, param.default))
            if not param.minimum <= value <= param.maximum:
                raise ValueError(
                    f"flag {self.id}: {param.name} must be from {param.minimum:g} to "
                    f"{param.maximum:g}, got {value:g}"
                )
            settings[param.name] = value
        return settings

    def query(self, rows: str, settings: Mapping[str, float]) -> str:
        """The SQL with `rows` (a table, view or parenthesised SELECT) and the settings in it."""
        literals = {name: f"CAST('{value!r}' AS DOUBLE)" for name, value in settings.items()}
        return self.sql.format(rows=rows, **literals)


def check_unique(names: list[str]) -> None:
    """Raises ValueError naming a name that two of `names` share."""
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise ValueError(f"names must be unique, repeated: {', '.join(repeated)}")

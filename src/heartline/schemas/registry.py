"""Every schema name, its major version, the model that describes it and what produces it.

A **source** is a command (`durations compare`: `heartline durations compare --json`), an API route
(`GET /api/flags`) or `file` for a document that is a file and not a stream (the model file). A name
can have more than one source when they print the same document, which a test compares. The model is
`module:Class` text, imported by `model_class` only when a schema is built (the evaluation needs
scikit-learn, which the registry itself must not).

The compatibility rule is in docs/schemas.md: a new optional key keeps the major version, a removed,
renamed or retyped key bumps it.
"""

from dataclasses import dataclass
from importlib import import_module

from pydantic import BaseModel

OUTPUTS = "heartline.commands.outputs"
WEB = "heartline.web.models"


@dataclass(frozen=True)
class Entry:
    name: str  # `days`; the schema string is `heartline.days/1`
    major: int
    model: str  # `module:Class`
    sources: tuple[str, ...]

    @property
    def schema(self) -> str:
        return f"heartline.{self.name}/{self.major}"

    @property
    def needs_extra(self) -> bool:
        """Whether importing the model needs the detector's extra (scikit-learn)."""
        return self.model.startswith("heartline.detect.")


def _entry(name: str, model: str, *sources: str, major: int = 1) -> Entry:
    return Entry(name, major, model, sources)


ENTRIES = (
    _entry("durations", f"{OUTPUTS}:Durations", "durations"),
    _entry("durations-compare", f"{OUTPUTS}:DurationsCompare", "durations compare"),
    _entry("days", f"{OUTPUTS}:Days", "days"),
    _entry("sessions", f"{OUTPUTS}:Sessions", "sessions"),
    _entry("breakdown", f"{OUTPUTS}:Breakdown", "breakdown"),
    _entry("gaps", f"{OUTPUTS}:Gaps", "gaps"),
    _entry("flags", f"{OUTPUTS}:Flags", "flags", "GET /api/flags"),
    _entry("database-info", f"{OUTPUTS}:DatabaseInfo", "db info"),
    _entry("inspect-stats", f"{OUTPUTS}:InspectStats", "inspect stats"),
    _entry("inspect-head", f"{OUTPUTS}:InspectHead", "inspect head"),
    _entry("inspect-rejects", f"{OUTPUTS}:InspectRejects", "inspect rejects"),
    _entry("import", f"{OUTPUTS}:Import", "import"),
    _entry("subjects-copy", f"{OUTPUTS}:SubjectsCopy", "subjects copy"),
    _entry("verify", f"{OUTPUTS}:Verify", "verify"),
    _entry("runs", f"{OUTPUTS}:Runs", "runs", "GET /api/runs"),
    _entry(
        "runs-validation", f"{OUTPUTS}:RunsValidation", "runs validate", "GET /api/runs/validation"
    ),
    _entry("privacy-scan", f"{OUTPUTS}:PrivacyScan", "privacy scan"),
    _entry("cohort-table", f"{OUTPUTS}:CohortTable", "cohort table"),
    _entry(
        "cohort-outliers",
        f"{OUTPUTS}:CohortOutliers",
        "cohort outliers",
        "GET /api/cohort/outliers",
    ),
    _entry("cohort-flags", f"{OUTPUTS}:CohortFlags", "cohort flags", "GET /api/cohort/flags"),
    _entry("report", "heartline.report.model:Report", "report"),
    _entry("evaluation", "heartline.detect.evaluate:Evaluation", "detect evaluate"),
    _entry("scores", "heartline.features.scores:ScoreReport", "detect score"),
    _entry("model", "heartline.scoring.model:Model", "file"),
    _entry("api.health", f"{WEB}:Health", "GET /api/health"),
    _entry("api.subjects", f"{WEB}:Subjects", "GET /api/subjects"),
    _entry("api.summary", f"{WEB}:Summary", "GET /api/summary"),
    _entry("api.heartbeats", f"{WEB}:HeartbeatWindow", "GET /api/heartbeats"),
    _entry("api.sessions", f"{WEB}:Sessions", "GET /api/sessions"),
    _entry("api.durations", f"{WEB}:Durations", "GET /api/durations"),
    _entry("api.features", f"{WEB}:SessionFeatures", "GET /api/features"),
    _entry("api.cohort", f"{WEB}:Cohort", "GET /api/cohort"),
)


def by_name() -> dict[str, Entry]:
    return {entry.name: entry for entry in ENTRIES}


def by_source() -> dict[str, Entry]:
    return {source: entry for entry in ENTRIES for source in entry.sources}


def model_class(entry: Entry) -> type[BaseModel]:
    """The model of `entry`, imported now. Raises ImportError for an entry that needs the extra."""
    module, _, name = entry.model.partition(":")
    return getattr(import_module(module), name)

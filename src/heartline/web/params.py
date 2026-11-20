"""The query parameters of the endpoints that read heartbeats, as models, so that they are in the
OpenAPI schema and so that a misspelt one is a 422 and not silently ignored."""

import math
from typing import Annotated

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field

from heartline.cohort.outliers import DEFAULT_LIMIT as DEFAULT_Z_LIMIT
from heartline.durations.base import EngineParams, check_zone
from heartline.flags.evaluate import DEFAULT_LIMIT
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S
from heartline.sessions.timeline import MIN_LIMIT
from heartline.transcripts.verify import DEFAULT_TOLERANCE_S


class Selection(BaseModel):
    """Whose heartbeats, which of them, and the zone days are read in."""

    model_config = ConfigDict(extra="forbid")

    subject: str | None = Field(None, description="The only stored subject when left out.")
    since: float | None = Field(None, description="Start of the window, epoch seconds, included.")
    until: float | None = Field(None, description="End of the window, epoch seconds, not included.")
    tz: str = Field("UTC", description="IANA zone a `day` group is read in.")
    scope: str = Field("all", description="Which heartbeats count: all, coding_only, ...")

    def engine_params(
        self, timeout_s: float | None = None, group_by: tuple[str, ...] = ()
    ) -> EngineParams:
        """Raises ValueError for a zone or a scope that does not exist."""
        check_zone(self.tz)
        return EngineParams(
            timeout_s, group_by, self.tz, _window(self.since, self.until), self.scope
        )


def _window(since: float | None, until: float | None) -> tuple[float, float] | None:
    """`[since, until)` with an open side as infinity, None for no window at all."""
    if since is None and until is None:
        return None
    return (-math.inf if since is None else since, math.inf if until is None else until)


class HeartbeatsQuery(Selection):
    limit: int = Field(
        5000,
        ge=MIN_LIMIT,
        le=100_000,
        description="Most points returned. A window with more heartbeats comes back as at most "
        "this many time buckets.",
    )


class SessionsQuery(Selection):
    engine: list[str] | None = Field(None, description="Repeatable. Every engine when left out.")
    timeout: float | None = Field(None, gt=0, description="Seconds, for every engine.")
    threshold: float = Field(
        DEFAULT_THRESHOLD_S, gt=0, description="Seconds without a heartbeat that end a session."
    )


class DurationsQuery(Selection):
    engine: list[str] | None = Field(None, description="Repeatable. Every engine when left out.")
    timeout: float | None = Field(None, gt=0, description="Seconds, for every engine.")
    group_by: list[str] | None = Field(None, description="Repeatable heartbeat columns, or `day`.")


class FlagsQuery(Selection):
    flag: list[str] | None = Field(
        None, description="Repeatable flag id. Every flag when left out."
    )
    threshold: float = Field(
        DEFAULT_THRESHOLD_S, gt=0, description="Seconds without a heartbeat that end a session."
    )
    limit: int = Field(
        DEFAULT_LIMIT, ge=1, le=1000, description="Most evidence rows shown per flag."
    )
    session: int | None = Field(
        None,
        ge=0,
        description="Only the evidence inside this session (its number as `/api/sessions` "
        "gives it, from 0). The flags are still judged over every heartbeat of the window.",
    )


class FeaturesQuery(Selection):
    session: int = Field(
        ge=0, description="The session's number, as `/api/sessions` numbers them, from 0."
    )
    threshold: float = Field(
        DEFAULT_THRESHOLD_S, gt=0, description="Seconds without a heartbeat that end a session."
    )


class CohortWindow(BaseModel):
    """What every subject of a cohort is looked at with. There is no `subject`: the cohort is all
    of them, and a parameter the endpoint does not have is a 422."""

    model_config = ConfigDict(extra="forbid")

    since: float | None = Field(None, description="Start of the window, epoch seconds, included.")
    until: float | None = Field(None, description="End of the window, epoch seconds, not included.")
    tz: str = Field("UTC", description="IANA zone the active days are counted in.")
    scope: str = Field("all", description="Which heartbeats count: all, coding_only, ...")
    threshold: float = Field(
        DEFAULT_THRESHOLD_S, gt=0, description="Seconds without a heartbeat that end a session."
    )

    def engine_params(self) -> EngineParams:
        """Raises ValueError for a zone or a scope that does not exist."""
        check_zone(self.tz)
        return EngineParams(tz=self.tz, window=_window(self.since, self.until), scope=self.scope)

    def table_key(self) -> tuple:
        """What the cohort table depends on, which is every parameter but the ones that only
        choose how it is shown."""
        return (self.since, self.until, self.tz, self.scope, self.threshold)


class CohortQuery(CohortWindow):
    sort: str | None = Field(
        None,
        description="One column of the table, largest first (a subject with no value last), or "
        "one flag id, the subject with the most sessions of its evidence first. By subject name "
        "when left out. There is no rank.",
    )


class OutliersQuery(CohortWindow):
    column: list[str] | None = Field(
        None, description="Repeatable numeric column. Every numeric column when left out."
    )
    z_limit: float = Field(
        DEFAULT_Z_LIMIT, description="How far from the median, in robust z, is an outlier."
    )


class CohortFlagsQuery(CohortWindow):
    flag: list[str] | None = Field(
        None, description="Repeatable flag id. Every flag when left out."
    )
    sort: str | None = Field(
        None,
        description="Exactly one flag id (the most sessions of its evidence first) or exactly one "
        "column of the answer. By subject name when left out. There is no rank.",
    )


class RunsQuery(BaseModel):
    """Which subjects hold the observed and the predicted heartbeats of the runs, and how to credit
    them. A run decides its own window, so there is no `since` or `until`."""

    model_config = ConfigDict(extra="forbid")

    observed: str | None = Field(None, description="Subject of the heartbeats Hackatime recorded.")
    predicted: str | None = Field(None, description="Subject of `transcripts predict`'s output.")
    engine: list[str] | None = Field(None, description="Repeatable. Hackatime when left out.")
    timeout: float | None = Field(None, gt=0, description="Seconds, for every engine.")
    tz: str = Field("UTC", description="IANA zone.")
    scope: str = Field("all", description="Which heartbeats count: all, coding_only, ...")

    def engine_params(self) -> EngineParams:
        """Raises ValueError for a zone or a scope that does not exist."""
        check_zone(self.tz)
        return EngineParams(self.timeout, tz=self.tz, scope=self.scope)


class ValidationQuery(BaseModel):
    """The two subjects to compare, how close in time a pair must be, and how to credit them."""

    model_config = ConfigDict(extra="forbid")

    observed: str = Field(description="Subject of the heartbeats Hackatime recorded.")
    predicted: str = Field(description="Subject of `transcripts predict`'s output.")
    tolerance: float = Field(
        DEFAULT_TOLERANCE_S,
        gt=0,
        description="Most seconds apart for a predicted and an observed heartbeat to pair.",
    )
    engine: list[str] | None = Field(None, description="Repeatable. Hackatime when left out.")
    tz: str = Field("UTC", description="IANA zone.")

    def engine_params(self) -> EngineParams:
        """Raises ValueError for a zone that does not exist."""
        check_zone(self.tz)
        return EngineParams(tz=self.tz)


HeartbeatsParams = Annotated[HeartbeatsQuery, Query()]
SessionsParams = Annotated[SessionsQuery, Query()]
DurationsParams = Annotated[DurationsQuery, Query()]
FlagsParams = Annotated[FlagsQuery, Query()]
FeaturesParams = Annotated[FeaturesQuery, Query()]
CohortParams = Annotated[CohortQuery, Query()]
OutliersParams = Annotated[OutliersQuery, Query()]
CohortFlagsParams = Annotated[CohortFlagsQuery, Query()]
RunsParams = Annotated[RunsQuery, Query()]
ValidationParams = Annotated[ValidationQuery, Query()]

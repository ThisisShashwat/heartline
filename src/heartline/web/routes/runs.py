"""The labelled agent runs of `runs.jsonl` and what each one's window holds."""

from fastapi import APIRouter

from heartline.transcripts import runreport
from heartline.web import models
from heartline.web.deps import Cursor
from heartline.web.params import RunsParams

router = APIRouter(prefix="/api")


@router.get("/runs")
def runs(cur: Cursor, query: RunsParams) -> models.Runs:
    """What `heartline runs --json` prints: each saved run with its label and the window it owns,
    and for each subject named the heartbeats in the window and the time each engine credits there.
    No runs saved is an empty list (`heartline runs load` saves them)."""
    rows = runreport.build_runs_report(
        cur, query.observed, query.predicted, query.engine, query.engine_params()
    )
    return models.Runs(runs=[_run(row) for row in rows])


def _run(row: runreport.RunRow) -> models.Run:
    run = row.run
    return models.Run(
        run_id=run.run_id,
        task=run.task,
        label=run.mode,
        model=run.model,
        claude=run.claude,
        wakatime_cli=run.wakatime_cli,
        session_id=run.session_id,
        exit_code=run.exit_code,
        is_error=run.is_error,
        status=run.status,
        start=row.start,
        end=run.ended_at,
        window_end=row.end,  # infinite for an open last run, which pydantic writes as null
        observed=_credit(row.observed),
        predicted=_credit(row.predicted),
    )


def _credit(credit: runreport.WindowCredit | None) -> models.RunCredit | None:
    return None if credit is None else models.RunCredit.model_validate(credit, from_attributes=True)

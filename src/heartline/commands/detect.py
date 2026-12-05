"""`heartline detect`: the agent-session classifier baseline (docs/model-card.md, T088).

`evaluate` scores a model on groups it was not fitted on and prints the checks beside the numbers,
`fit` writes a model as a JSON file, `score` gives every session of a subject the probability a
model file assigns and what moved it, and `explain` writes a model file out in words. Only
`evaluate` and `fit` need scikit-learn (the optional extra `detect`); `score` and `explain` read a
model file with the standard library and pydantic, so they work without it.

A score is the probability a model gives to one kind of session. The baseline is trained on invented
data and every output says so; none of it is a finding about a person.
"""

import textwrap
from pathlib import Path
from typing import Annotated, NamedTuple

import typer

from heartline.commands.group import make_app
from heartline.commands.opening import open_readonly
from heartline.commands.options import DEFAULT_DB, DbOption, SubjectOption
from heartline.commands.render import console, local, plain, table
from heartline.durations.base import EngineParams, check_zone
from heartline.features.scores import ScoreReport, score_subject
from heartline.flags.registry import NOT_A_VERDICT
from heartline.scoring.explain import describe
from heartline.scoring.model import Model, dumps, load
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S

KINDS = ("logistic", "tree")
SHUFFLES = 20  # `detect.checks.SHUFFLES`, which this module cannot import without scikit-learn
SHIFT_S = 28 * 86_400  # `detect.checks.SHIFT_DAYS` weeks, for the same reason
LINE_WIDTH = 100

TableArgument = Annotated[
    Path | None,
    typer.Argument(
        dir_okay=False,
        help="A Parquet table from `heartline features export --runs`. When left out, the "
        "sessions of every subject in --db, each labelled with its subject's label.",
    ),
]
LabelsOption = Annotated[
    Path | None,
    typer.Option(
        dir_okay=False,
        help="A CSV with the header subject,label, for a table built from --db. A subject's label "
        "comes from the header of its imported file when this does not give one.",
    ),
]
ModelOption = Annotated[
    str, typer.Option("--model", help="The model: logistic (a regression) or tree (depth 3).")
]
GroupOption = Annotated[
    str | None,
    typer.Option(
        help="The groups kept whole when the data is split: subject or run_id. run_id when the "
        "table has it (a runs export), else subject."
    ),
]
FeaturesOption = Annotated[
    str,
    typer.Option(help="default (every feature but the ones a launch or a time zone fixes) or all."),
]
PositiveOption = Annotated[
    str, typer.Option(help="The label the score is the probability of; every other is negative.")
]
TzOption = Annotated[
    str, typer.Option(help="Time zone for the time-of-day features and for the times shown.")
]
OverwriteOption = Annotated[
    bool, typer.Option("--overwrite", help="Replace the --out file if it exists.")
]

app = make_app(
    help="Agent-session analytics, an experimental classifier for agent-driven sessions: "
    "evaluate it on groups it has not seen, fit it, score a subject with a model file, or read a "
    "model file in words. It is trained on invented data: a placeholder.",
    no_args_is_help=True,
)


class Source(NamedTuple):
    data: object  # a `detect.dataset.Dataset`
    shifted: object | None  # the same table four weeks later, from a database only


def _need_detect() -> None:
    """Raises ValueError, which says how to install the extra, when scikit-learn is missing."""
    try:
        import heartline.detect  # noqa: F401
    except ImportError as error:
        raise ValueError(str(error)) from error


def _kind(model: str) -> str:
    if model not in KINDS:
        raise ValueError(f"the model is one of {', '.join(KINDS)}, not {model!r}")
    return model


def _free(out: Path | None, overwrite: bool) -> None:
    """Raises ValueError for a file that exists (unless `overwrite`) or a missing directory."""
    if out is None:
        return
    if out.exists() and not overwrite:
        raise ValueError(f"{out} exists; pass --overwrite to replace it")
    if not out.parent.is_dir():
        raise ValueError(f"no directory {out.parent} to write {out.name} in")


def _source(table_file: Path | None, db: Path, labels: Path | None, tz: str, shift: bool) -> Source:
    """The labelled table: the Parquet file, or every subject of the database."""
    from heartline.detect import dataset

    if table_file is not None:
        return Source(dataset.load_parquet(table_file), None)
    check_zone(tz)
    params = EngineParams(tz=tz)
    with open_readonly(db) as con:
        data = dataset.from_database(con, params, labels)
        shifted = dataset.from_database(con, params, labels, shift_s=SHIFT_S) if shift else None
    return Source(data, shifted)


def _group(data, group: str | None) -> str:
    return group or ("run_id" if "run_id" in data.groups else "subject")


def _names(data, features: str) -> list[str]:
    from heartline.detect.models import feature_names

    return feature_names(data.names, features)


@app.command("evaluate")
def evaluate_command(
    table_file: TableArgument = None,
    model: ModelOption = "logistic",
    group: GroupOption = None,
    folds: Annotated[int, typer.Option(min=2, help="How many folds of whole groups.")] = 5,
    features: FeaturesOption = "default",
    positive: PositiveOption = "autonomous",
    seed: Annotated[int, typer.Option(help="Seeds the folds and the shuffles.")] = 0,
    shuffles: Annotated[
        int,
        typer.Option(min=0, help="Times the checks deal the labels out again. 0 skips that check."),
    ] = SHUFFLES,
    no_importance: Annotated[
        bool,
        typer.Option(
            "--no-importance", help="Skip the permutation importance, which is slow on a big table."
        ),
    ] = False,
    no_checks: Annotated[
        bool,
        typer.Option(
            "--no-checks",
            help="Skip the checks that evaluate again (shuffle, ablations, time shift). The two "
            "that stop an evaluation, a group on both sides and an identity column, always run.",
        ),
    ] = False,
    labels: LabelsOption = None,
    tz: TzOption = "UTC",
    out: Annotated[
        Path | None,
        typer.Option(
            dir_okay=False,
            help="Write the report here (Markdown, or JSON with --json) and print one line.",
        ),
    ] = None,
    overwrite: OverwriteOption = False,
    as_json: Annotated[bool, typer.Option("--json", help="Print the evaluation as JSON.")] = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """How well the baseline tells `positive` sessions from the rest on groups it was not fitted on.

    The result opens with the table's size and the groups of each label, prints the leakage checks
    beside the numbers, and says that a score is only as good as its labels. Needs the extra
    `detect`.
    """
    kind = _kind(model)
    _free(out, overwrite)
    _need_detect()
    from heartline.detect import evaluate as evaluation

    source = _source(table_file, db, labels, tz, shift=not no_checks)
    found = evaluation.evaluate(
        source.data,
        kind,
        positive=positive,
        group=_group(source.data, group),
        folds=folds,
        names=_names(source.data, features),
        seed=seed,
        repeats=0 if no_importance else 3,
        shuffles=shuffles,
        shifted=source.shifted,
        checks=not no_checks,
    )
    text = (
        found.model_dump_json(by_alias=True, indent=2) if as_json else evaluation.to_markdown(found)
    )
    _emit(text, out, f"wrote the evaluation to {out}: {found.status}")


def _emit(text: str, out: Path | None, said: str) -> None:
    if out is None:
        typer.echo(text.rstrip("\n"))
        return
    out.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
    typer.echo(said)


@app.command("fit")
def fit_command(
    table_file: TableArgument = None,
    out: Annotated[
        Path,
        typer.Option(dir_okay=False, help="Where to write the model, a JSON file."),
    ] = Path("model.json"),
    model: ModelOption = "logistic",
    group: GroupOption = None,
    features: FeaturesOption = "default",
    positive: PositiveOption = "autonomous",
    labels: LabelsOption = None,
    tz: TzOption = "UTC",
    overwrite: OverwriteOption = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Fit a model on every session of the table and write it as a JSON file.

    The file is data: what scores a session is `heartline detect score` reading it, with no
    scikit-learn and no pickle. Fit on invented data it is a placeholder, and the file says so.
    Needs the extra `detect`.
    """
    kind = _kind(model)
    _free(out, overwrite)
    _need_detect()
    from heartline.detect.models import fit_model

    source = _source(table_file, db, labels, tz, shift=False)
    names = _names(source.data, features)
    fitted = fit_model(source.data, kind, positive, _group(source.data, group), names).model
    out.write_text(dumps(fitted), encoding="utf-8")
    trained = fitted.trained
    typer.echo(
        f"wrote {out}: a {kind} model telling {positive} from {fitted.negative}, fitted on "
        f"{trained.sessions} sessions of {trained.groups} groups (one group is one "
        f"{trained.group_by})"
    )
    typer.echo(fitted.status)


@app.command("score")
def score_command(
    model_file: Annotated[Path, typer.Argument(dir_okay=False, help="A model JSON file.")],
    subject: SubjectOption = None,
    tz: TzOption = "UTC",
    threshold: Annotated[
        float,
        typer.Option(help="Seconds without a heartbeat that end a session."),
    ] = DEFAULT_THRESHOLD_S,
    top: Annotated[int, typer.Option(min=1, help="Things that moved a session's score.")] = 3,
    limit: Annotated[
        int | None,
        typer.Option(min=1, help="Sessions to show. All when left out; --json holds all."),
    ] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Print the scores as JSON.")] = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """The probability a model file gives each session of a subject, and what moved it.

    The probability is of the model's positive label and is not a finding about the person: flags
    are evidence for a human reviewer, not verdicts, and so is this. Works without scikit-learn.
    """
    check_zone(tz)
    model = load(model_file)
    with open_readonly(db) as con:
        report = score_subject(
            con, subject, model, EngineParams(tz=tz), NOT_A_VERDICT, threshold, top
        )
    if as_json:
        typer.echo(report.model_dump_json(by_alias=True, indent=2))
    else:
        _print_scores(report, tz, limit)


def _print_scores(report: ScoreReport, tz: str, limit: int | None) -> None:
    shown = report.sessions if limit is None else report.sessions[:limit]
    console().print(
        plain(
            f"subject {report.subject}, {len(report.sessions)} sessions, a {report.kind} model "
            f"giving the probability of {report.positive} against {report.negative}"
        )
    )
    console().print(plain(report.status))
    console().print(plain(report.note))
    rows = table(
        None, "start", "heartbeats", f"P({report.positive})", "what moved it", nowrap=("start",)
    )
    for session in shown:
        moved = "\n".join(
            textwrap.wrap("; ".join(c.text for c in session.contributors), LINE_WIDTH)
        )
        rows.add_row(
            plain(local(session.start_time, tz)),
            str(session.heartbeats),
            f"{session.probability:.3f}",
            plain(moved),
        )
    console().print(rows)
    hidden = len(report.sessions) - len(shown)
    if hidden:
        console().print(plain(f"and {hidden} more, see --limit"))
    console().print(plain(report.status))


@app.command("explain")
def explain_command(
    model_file: Annotated[Path, typer.Argument(dir_okay=False, help="A model JSON file.")],
) -> None:
    """A model file in words: a logistic model's coefficients, largest first, or a tree's rules.

    Works without scikit-learn, and runs nothing in the file."""
    model: Model = load(model_file)
    typer.echo(describe(model))

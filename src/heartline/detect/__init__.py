"""The detector baseline: a labelled table of sessions, grouped folds, models, an evaluation
(backlog T084 to T089, docs/model-card.md).

It needs scikit-learn, which is the optional extra `detect`: `pip install 'heartline[detect]'`, or
`uv sync --extra detect`. The rest of heartline does not, so it is imported only by the command
layer (a contract in pyproject.toml), and a model that has been fitted is scored without it
(`heartline.scoring`).
"""

try:
    import sklearn  # noqa: F401
except ImportError as error:
    raise ImportError(
        "heartline.detect needs scikit-learn, which is the optional extra `detect`: install it "
        "with `pip install 'heartline[detect]'` (or `uv sync --extra detect`)"
    ) from error

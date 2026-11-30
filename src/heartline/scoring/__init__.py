"""Scoring a session with a fitted model, in pure Python (backlog T085, docs/model-card.md).

This package imports nothing but the standard library and pydantic, so `heartline detect score`
and `heartline detect explain` work in an environment without scikit-learn, and a model file is
never run, only read. Fitting a model is `heartline.detect`, which needs the optional extra.
"""

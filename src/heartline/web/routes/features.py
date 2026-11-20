"""The features of one session: what the detector would be given for it."""

from fastapi import APIRouter

from heartline.durations.report import resolve_subject, subject_relation
from heartline.features.assemble import session_features
from heartline.features.groups import all_columns, all_features
from heartline.features.registry import fingerprint
from heartline.web.deps import Cursor
from heartline.web.models import FeatureValue, SessionFeatures
from heartline.web.params import FeaturesParams

router = APIRouter(prefix="/api")


@router.get("/features")
def features(cur: Cursor, query: FeaturesParams) -> SessionFeatures:
    """Every registered feature of one session, computed over the whole subject so that its value
    is the one `heartline features export` writes for it."""
    listed = all_features()
    subject = resolve_subject(cur, query.subject)
    with subject_relation(cur, subject) as relation:
        wanted = (query.session, query.session)  # cut before the windows: see `feature_rows`
        found = session_features(
            cur, relation, query.engine_params(), listed, query.threshold, sessions=wanted
        )
        rows = found.fetchall()
    if not rows:
        raise ValueError(
            f"subject {subject!r} has no session {query.session} at a threshold of "
            f"{query.threshold:g} s"
        )
    _, *values = rows[0]
    return SessionFeatures(
        subject=subject,
        session=query.session,
        threshold_s=query.threshold,
        tz=query.tz,
        feature_version=fingerprint(listed, all_columns()),
        features=[
            FeatureValue(
                name=f.name,
                version=f.version,
                dtype=f.dtype,
                definition=f.definition,
                value=value,
            )
            for f, value in zip(listed, values, strict=True)
        ],
    )

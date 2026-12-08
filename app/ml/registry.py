"""Model registry in Postgres (I2): register artefact versions and switch the active one.

Activation is one transaction: deactivate the current version, activate the new one. The partial
unique index ``ux_model_versions_one_active`` makes two active versions of one name impossible,
even if two operators race. The worker reads the active row on every scoring job and reloads its
cache only when the row's id changes (``app.ml.serving.ModelCache``).
"""

from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.models import ModelVersion


def register(
    db: Session,
    *,
    name: str,
    version: int,
    path: str,
    artefact_sha256: str,
    data_hash: str,
    metrics: dict,
    activate: bool = False,
) -> ModelVersion:
    row = ModelVersion(
        name=name,
        version=version,
        path=path,
        artefact_sha256=artefact_sha256,
        data_hash=data_hash,
        metrics_json=metrics,
        active=False,
    )
    db.add(row)
    db.flush()
    if activate:
        activate_version(db, name, version)
    return row


def activate_version(db: Session, name: str, version: int) -> None:
    target = db.scalar(
        select(ModelVersion).where(ModelVersion.name == name, ModelVersion.version == version)
    )
    if target is None:
        raise LookupError(f"no registered version {version} of model {name!r}")
    db.execute(
        update(ModelVersion)
        .where(ModelVersion.name == name, ModelVersion.active)
        .values(active=False)
    )
    db.flush()  # the old row must be inactive before the partial unique index sees the new one
    target.active = True
    db.flush()


def active_versions(db: Session, names: list[str]) -> list[ModelVersion]:
    return list(
        db.scalars(
            select(ModelVersion)
            .where(ModelVersion.active, ModelVersion.name.in_(names))
            .order_by(ModelVersion.name)
        )
    )


def flagged_sessions(db: Session, model: str | None = None) -> list[tuple[str, float, int]]:
    """Sessions the DECISION model's active version flags: (session_key, score, n_events).

    Only the decision model counts (``DECISION_MODEL``, docs/FUSION.md: logistic regression); the
    other served models' rows are evidence, never a decision. Highest score first.
    """
    from app.core.config import get_settings
    from app.db.models import AnomalyScore

    name = model or get_settings().decision_model
    rows = db.execute(
        select(AnomalyScore.session_key, AnomalyScore.score, AnomalyScore.n_events)
        .join(ModelVersion, ModelVersion.id == AnomalyScore.model_version_id)
        .where(ModelVersion.name == name, ModelVersion.active, AnomalyScore.decision)
        .order_by(AnomalyScore.score.desc(), AnomalyScore.session_key)
    )
    return [(k, float(s), int(n)) for k, s, n in rows]

"""Promote or roll back the operating model: first the Deployment, then the champion alias.

The state is saved before every step that changes something, so a restarted worker continues where it stopped.
"""

import logging

from backend.serving.deployment import ReleaseError
from backend.serving.registry import CHALLENGER, CHAMPION, MODEL_NAME, is_missing_alias
from backend.serving.transitions import previous_version, record

LOG = logging.getLogger(__name__)


def advance(db, row, deployment, registry):
    """Finish one request as applied, rejected or failed. Failed means the previous version operates again."""
    key, current, target = row["id"], row["previous_version"], row["target_version"]
    if row["state"] == "queued":
        try:
            current, target = prepare(db, row, deployment, registry)
        except ReleaseError as error:
            record(db, key, state="rejected", error=str(error))
            return
    if row["state"] != "restoring":
        try:
            apply(deployment, registry, current, target)
        except Exception as error:
            reason = str(error) if isinstance(error, ReleaseError) else "transition_failed"
            LOG.warning("Transition %s failed (%s)", key, type(error).__name__)
            record(db, key, state="restoring", error=reason)
        else:
            record(db, key, state="applied", error=None)
            return
    # Persisted recovery runs before any subsequent requests, including after a worker restart.
    restore(deployment, registry, current, target)
    record(db, key, state="failed")


def prepare(db, row, deployment, registry):
    """Check that the request still fits what is operating, and return (current, target)."""
    current = row["expected_version"]
    running = deployment.request()
    if (deployment.version(running) != current or champion(registry) != current
            or not deployment.verified(running, current)):
        raise ReleaseError("operating_version_changed_or_unready")
    if row["action"] == "rollback":
        target = previous_version(db, current)
        if target is None:
            raise ReleaseError("no_previous_version")
    else:
        target = row["requested_version"]
        require_candidate(registry, target)
    record(db, row["id"], state="running", previous_version=current, target_version=target)
    return current, target


def require_candidate(registry, version):
    """Only the version that the retraining pipeline registered as challenger can be promoted."""
    try:
        candidate = registry.get_model_version_by_alias(MODEL_NAME, CHALLENGER)
    except Exception as error:
        if is_missing_alias(error):
            raise ReleaseError("candidate_not_verified") from error
        raise
    if str(candidate.version) != version or candidate.status != "READY" or not candidate.tags.get("fraudops_run_key"):
        raise ReleaseError("candidate_not_verified")


def apply(deployment, registry, current, target):
    if champion(registry) not in (current, target):
        raise ReleaseError("registry_version_changed")
    deployment.roll(current, target)
    deployment.wait(target)
    live = champion(registry)
    if live == current:
        set_champion(registry, target)
    elif live != target:
        raise ReleaseError("registry_version_changed")
    if champion(registry) != target:
        raise ReleaseError("registry_update_unconfirmed")


def restore(deployment, registry, current, target):
    live = champion(registry)
    if live not in (current, target):
        raise ReleaseError("registry_version_changed")
    deployment.roll(target, current)
    deployment.wait(current)
    if live == target:
        if champion(registry) != target:
            raise ReleaseError("registry_version_changed")
        set_champion(registry, current)
    if champion(registry) != current:
        raise ReleaseError("registry_restore_unconfirmed")


def champion(registry):
    return str(registry.get_model_version_by_alias(MODEL_NAME, CHAMPION).version)


def set_champion(registry, version):
    registry.set_registered_model_alias(MODEL_NAME, CHAMPION, version)

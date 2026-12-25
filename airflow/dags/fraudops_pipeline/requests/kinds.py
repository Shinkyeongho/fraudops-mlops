"""Which request a DAG run carries, and what that kind of request does at each task.

The DAG has the same six tasks for every request. Instead of asking "is this a service request?" in
each task, the kinds are listed once in REQUEST_KINDS. A new kind of request is a new module with these
five functions, an entry here and a folder name in data/request_store.py; the DAG file and the other
kinds stay as they are.
"""

from collections.abc import Callable
from dataclasses import dataclass

from fraudops_pipeline.requests import admin, service, snapshot
from fraudops_pipeline.requests.run import Run


@dataclass(frozen=True)
class RequestKind:
    """The steps of one kind of request, as plain functions."""
    validate: Callable[[dict], None]        # refuse a wrong DAG conf before anything is read
    fetch: Callable[[Run], dict]
    check: Callable[[Run], dict]            # its 'should_train' decides which task runs next
    train: Callable[[Run, dict], dict]      # the second argument is what check returned
    skip: Callable[[Run, dict], dict]
    allows_two_candidates: bool = True      # may compare LightGBM and XGBoost in one run


# The request named in the DAG conf decides the kind.
REQUEST_KINDS = {
    'service_request': RequestKind(validate=service.validate_conf, fetch=service.fetch, check=service.check,
                                   train=service.train, skip=service.skip),
    # Skipping goes through train as well: the shared runner writes the skip result without fitting a model.
    'admin_request': RequestKind(validate=snapshot.validate_conf, fetch=snapshot.fetch, check=admin.check,
                                 train=admin.train, skip=admin.train, allows_two_candidates=False),
}
# A run without a request works on the prepared snapshot as a whole.
SNAPSHOT_RUN = RequestKind(validate=snapshot.validate_conf, fetch=snapshot.fetch, check=snapshot.check,
                           train=snapshot.train, skip=snapshot.train)


def kind_of(conf: dict) -> RequestKind:
    asked = [name for name in REQUEST_KINDS if name in conf]
    if len(asked) > 1:
        raise ValueError(f"Choose {' or '.join(asked)}")
    return REQUEST_KINDS[asked[0]] if asked else SNAPSHOT_RUN


def validate_conf(conf: dict) -> None:
    kind = kind_of(conf)
    register = conf.get('register_challenger', False)
    if type(register) is not bool:
        raise ValueError('register_challenger must be a boolean')
    if conf.get('candidate_model') == 'both' and (register or not kind.allows_two_candidates):
        raise ValueError('Use two-candidate mode for comparison without automatic registration')
    kind.validate(conf)


def fetch(run: Run) -> dict:
    validate_conf(run.conf)
    return kind_of(run.conf).fetch(run)


def check(run: Run) -> dict:
    return kind_of(run.conf).check(run)


def train(run: Run, checked: dict) -> dict:
    return kind_of(run.conf).train(run, checked)


def skip(run: Run, checked: dict) -> dict:
    return kind_of(run.conf).skip(run, checked)

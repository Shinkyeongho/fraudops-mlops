"""The folder of one retraining request: what was asked, how far it got, and a lock.

    <output root>/<service-requests or admin-requests>/<key of the request ID>/
        request.json    the contract; fixed by the first run of the request
        status.json     the state that administrators read (running, completed, skipped, failed)
        request.lock

Service and administrator requests share this class because they need the same guarantees: one run at
a time, the same answer for a repeated request ID, and no status that stays 'running' after a failure.
"""

from contextlib import contextmanager
from pathlib import Path

from filelock import FileLock

from fraudops_pipeline.core.files import read_json, short_key, write_json
from fraudops_pipeline.rules.error_codes import failure_fields
from fraudops_pipeline.rules.score_policy import same_contract

# Name of the request in the DAG conf -> folder of its requests under the output root.
REQUEST_FOLDERS = {'service_request': 'service-requests', 'admin_request': 'admin-requests'}
FINISHED = ('completed', 'skipped')


class RequestFolder:
    def __init__(self, output_root: Path | str, kind: str, request_id: str):
        self.request_id = request_id
        self.path = Path(output_root) / REQUEST_FOLDERS[kind] / short_key(request_id)
        self.contract_path = self.path / 'request.json'
        self.status_path = self.path / 'status.json'

    def lock(self) -> FileLock:
        """A second run of the same request stops at once instead of training it at the same time."""
        self.path.mkdir(parents=True, exist_ok=True)
        return FileLock(str(self.path / 'request.lock'), timeout=0)

    def stored_contract(self) -> dict | None:
        return read_json(self.contract_path) if self.contract_path.exists() else None

    def keep_contract(self, contract: dict) -> None:
        """The first run decides what the request ID stands for; a later run must ask for the same."""
        stored = self.stored_contract()
        if stored is not None and not same_contract(stored, contract):
            raise ValueError('request_id already exists with different inputs')
        if stored != contract:
            write_json(self.contract_path, contract)

    def status(self) -> dict:
        return read_json(self.status_path) if self.status_path.exists() else {}

    def finished_status(self, run_id: str) -> dict | None:
        """The stored answer when the request is already done, with this run added to its history."""
        status = self.status()
        if status.get('state') not in FINISHED:
            return None
        status['dag_run_ids'] = self._run_ids(run_id)
        write_json(self.status_path, status)
        return status

    @contextmanager
    def running(self, run_id: str, *, failed_phase: str, **fields):
        """Hand out the status of a started run, then store how it ended.

        failed_phase names the step in a failure when the status itself has no 'phase'.
        """
        status = {'request_id': self.request_id, 'dag_run_ids': self._run_ids(run_id), 'state': 'running',
                  'status_path': str(self.status_path), **fields}
        write_json(self.status_path, status)
        try:
            yield status
            write_json(self.status_path, status)
        except BaseException as error:  # a task timeout is a BaseException; Exception would leave 'running' behind
            status.update(state='failed', **failure_fields(error, status.get('phase', failed_phase)))
            write_json(self.status_path, status)
            raise

    def _run_ids(self, run_id: str) -> list[str]:
        return list(dict.fromkeys([*self.status().get('dag_run_ids', []), run_id]))

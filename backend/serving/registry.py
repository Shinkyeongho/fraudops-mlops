"""The MLflow model registry: one registered model, whose aliases say which version operates."""

import logging
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

LOGGER = logging.getLogger(__name__)
MODEL_NAME = "fraud-model"
CHAMPION = "champion"
CHALLENGER = "challenger"
MISSING_ALIAS_CODES = {"INVALID_PARAMETER_VALUE", "RESOURCE_DOES_NOT_EXIST"}


def is_missing_alias(error):
    """MLflow servers answer an unknown alias with either code."""
    return getattr(error, "error_code", None) in MISSING_ALIAS_CODES


class RegistryLookup:
    """Read alias versions without letting a slow registry hold up the caller."""

    def __init__(self, tracking_uri, timeout=2):
        self.tracking_uri = tracking_uri
        self.timeout = timeout
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.lock = Lock()
        self.pending = None

    def close(self):
        self.worker.shutdown(wait=False, cancel_futures=True)

    def version(self, alias=CHAMPION):
        import mlflow
        from mlflow import MlflowClient

        mlflow.set_tracking_uri(self.tracking_uri)
        client = MlflowClient(tracking_uri=self.tracking_uri)
        return client.get_model_version_by_alias(MODEL_NAME, alias).version

    def versions(self):
        """Return {alias: version}. A slow lookup keeps running, and later calls wait for the same one."""
        try:
            with self.lock:
                if self.pending is None or self.pending.done():
                    self.pending = self.worker.submit(self._read_versions)
                lookup = self.pending
            return lookup.result(timeout=self.timeout)
        except Exception as error:
            LOGGER.warning("model_registry_unavailable error_type=%s", type(error).__name__)
            return {}

    def _read_versions(self):
        versions = {}
        for alias in (CHAMPION, CHALLENGER):
            try:
                versions[alias] = str(self.version(alias))
            except Exception as error:
                # No challenger is normal; a missing champion is not.
                if alias != CHALLENGER or not is_missing_alias(error):
                    LOGGER.warning("model_registry_unavailable alias=%s error_type=%s", alias, type(error).__name__)
        return versions


def model_info(versions, serving):
    """The answer of /admin/models/current."""
    return {"model_name": MODEL_NAME, "registry_version": versions.get(CHAMPION),
            "challenger_version": versions.get(CHALLENGER), "serving": serving}

"""Risk scores for payments. A scorer never raises: without a score it returns the reason."""

import logging
import math
import os
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from socket import gethostname
from threading import BoundedSemaphore

from backend.serving.registry import RegistryLookup, model_info
from backend.serving.review_signals import new_category_reasons

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class Score:
    value: Decimal | None
    version: str
    reason: str
    review_reasons: tuple[str, ...] = ()


class DemoScorer:
    """Use the amount as the score, up to 100."""

    def score(self, amount, features, *, currency="USD"):
        return Score(min(amount, Decimal(100)) / 100, "demo", "SCORED")


class MLflowScorer:
    """Score with the registered model, one payment at a time and within a time limit."""

    def __init__(self, tracking_uri, artifact_dir, timeout=3, *, pinned_version=None, model_uri=None):
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("Model timeout must be a positive number of seconds")
        self.artifact_dir = artifact_dir
        self.model_uri = model_uri
        self.pinned_version = pinned_version
        self.timeout = timeout
        self.version = "unresolved"
        self.predictor = None
        self.registry = RegistryLookup(tracking_uri)
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.slot = BoundedSemaphore(1)

    def close(self):
        self.worker.shutdown(wait=False, cancel_futures=True)
        self.registry.close()

    def load(self):
        """Load the model and publish it only after its features and sample scores check out."""
        from ml.serving.predictor import FraudPredictor

        version = self.pinned_version if self.pinned_version is not None else self.registry.version()
        self.version = str(version)
        predictor = FraudPredictor.load(self.version, artifacts_root=str(self.artifact_dir), model_uri=self.model_uri)
        if predictor.meta.get("algorithm") == "xgboost":
            model_features = getattr(predictor.model, "feature_names_in_", None)
        else:
            model_features = predictor.model.feature_name_
        if model_features is None or list(model_features) != list(predictor.fb.feature_names):
            raise ValueError("Model and preprocessor feature contracts differ")
        verification = predictor.self_check()
        self.predictor = predictor
        return verification

    def model_info(self):
        return model_info(self.registry.versions(), self._serving_info(self.predictor))

    @staticmethod
    def _serving_info(predictor):
        if predictor is None:
            return None
        meta = predictor.meta
        return {
            "instance": gethostname(),
            "version": predictor.model_version,
            "algorithm": meta.get("algorithm"),
            "feature_count": len(predictor.fb.feature_names),
            "trained_at": meta.get("trained_at"),
            "validation_ap": (meta.get("valid_metrics") or {}).get("pr_auc"),
            "validation_period": meta.get("fixed_validation_set"),
        }

    def score(self, amount, features, *, currency="USD"):
        if currency != "USD":
            return self._no_score("MODEL_CURRENCY_UNSUPPORTED")
        if not self.slot.acquire(blocking=False):
            return self._no_score("MODEL_BUSY")
        try:
            future = self.worker.submit(self._predict, amount, features)
        except RuntimeError:
            self.slot.release()
            return self._no_score("MODEL_UNAVAILABLE")
        # A prediction that times out here keeps the slot until it really ends.
        future.add_done_callback(lambda _: self.slot.release())
        try:
            return future.result(timeout=self.timeout)
        except TimeoutError:
            return self._no_score("PREDICTION_TIMEOUT")
        except Exception as error:
            return self._no_score("MODEL_UNAVAILABLE", "prediction_unavailable", error)

    def _predict(self, amount, features):
        if self.predictor is None:
            try:
                self.load()
            except Exception as error:
                return self._no_score("MODEL_LOAD_FAILED", "model_load_failed", error)
        try:
            from ml.serving.predictor import to_frame

            frame = to_frame([{**features, "TransactionAmt": float(amount)}], self.predictor.schema)
            inputs = self.predictor.fb.transform(frame)
            value = float(self.predictor.model.predict_proba(inputs)[0, 1])
        except Exception as error:
            return self._no_score("PREDICTION_FAILED", "prediction_failed", error)
        if not math.isfinite(value) or not 0 <= value <= 1:
            return self._no_score("INVALID_MODEL_SCORE")
        try:
            review_reasons = new_category_reasons(frame, self.predictor.fb)
        except Exception as error:
            self._warn("review_detection_failed", error)
            review_reasons = ()
        return Score(Decimal(str(value)), self.version, "SCORED", review_reasons)

    def _no_score(self, reason, event=None, error=None):
        if event is not None:
            self._warn(event, error)
        return Score(None, self.version, reason)

    def _warn(self, event, error):
        LOGGER.warning("%s version=%s error_type=%s", event, self.version, type(error).__name__)


def scorer_from_env():
    if os.getenv("FRAUDOPS_DEMO_SCORER") == "1":
        return DemoScorer()
    return MLflowScorer(
        os.getenv("MLFLOW_TRACKING_URI", "http://127.0.0.1:5000"),
        Path(os.getenv("FRAUDOPS_MODEL_ARTIFACTS", "ml/artifacts/models")),
        timeout=float(os.getenv("FRAUDOPS_MODEL_TIMEOUT_SECONDS", "3")),
    )

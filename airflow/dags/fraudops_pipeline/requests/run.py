"""The DAG run that a request step works for. Kept free of heavy imports; the DAG file loads it."""

from dataclasses import dataclass

from fraudops_pipeline.core.files import short_key


@dataclass(frozen=True)
class Run:
    run_id: str
    conf: dict

    @property
    def key(self) -> str:
        """Names the files of this run; a retried task of the same run finds them again."""
        return short_key(self.run_id)

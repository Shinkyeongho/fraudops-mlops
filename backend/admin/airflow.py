"""The Airflow REST API, as far as the administrator screens need it."""

import json
import logging
import os
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from fastapi import HTTPException

LOGGER = logging.getLogger(__name__)


def dag_path(dag_id):
    return f"/api/v2/dags/{dag_id}"


def runs_path(dag_id):
    return f"{dag_path(dag_id)}/dagRuns"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class AirflowClient:
    def __init__(self):
        self.origin = os.getenv("FRAUDOPS_AIRFLOW_URL", "").rstrip("/")
        self.username = os.getenv("FRAUDOPS_AIRFLOW_USERNAME")
        self.password = os.getenv("FRAUDOPS_AIRFLOW_PASSWORD")
        self.opener = build_opener(NoRedirect())

    def token(self):
        if not (self.origin and self.username and self.password):
            raise HTTPException(503, "Airflow API is not configured")
        data = self.request("/auth/token", body={"username": self.username, "password": self.password})
        token = data.get("access_token")
        if not isinstance(token, str) or not token:
            raise HTTPException(503, "Airflow did not issue an access token")
        return token

    def request(self, path, *, token=None, body=None, allowed_status=()):
        """Return the JSON object, or None for an allowed status. Any other failure answers 503."""
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = Request(self.origin + path, data=None if body is None else json.dumps(body).encode(),
                          headers=headers)
        try:
            with self.opener.open(request, timeout=4) as response:
                data = json.load(response)
            if not isinstance(data, dict):
                raise ValueError("Invalid Airflow response")
            return data
        except HTTPError as error:
            error.close()
            if error.code in allowed_status:
                return None
            LOGGER.warning("Airflow API returned HTTP %s", error.code)
        except (URLError, OSError, ValueError) as error:
            LOGGER.warning("Airflow API unavailable: %s", type(error).__name__)
        raise HTTPException(503, "Airflow API unavailable")

    def final_result(self, run_path, token):
        """What the finalize_result task of a run returned, or None. Raise ValueError if it is not JSON."""
        entry = self.request(run_path + "/taskInstances/finalize_result/xcomEntries/return_value",
                             token=token, allowed_status=(404,))
        value = (entry or {}).get("value")
        return json.loads(value) if isinstance(value, str) else value

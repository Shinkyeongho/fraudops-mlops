"""Change the model version of the backend Deployment and check it on every pod."""

import json
import ssl
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from time import monotonic, sleep
from urllib.request import Request, urlopen

NAMESPACE = "fraudops-local"
ANNOTATION = "fraudops/model-version"
SERVICE_ACCOUNT = Path("/var/run/secrets/kubernetes.io/serviceaccount")
DEPLOYMENT_URL = (f"https://kubernetes.default.svc/apis/apps/v1/namespaces/{NAMESPACE}"
                  "/deployments/fraudops-backend")
ENDPOINTS_URL = f"https://kubernetes.default.svc/api/v1/namespaces/{NAMESPACE}/endpoints/fraudops-backend"


class ReleaseError(Exception):
    """A stable code safe to include in administrator history."""


class Deployment:
    """The backend Deployment, read and changed through the Kubernetes API."""

    def __init__(self):
        self.tls = ssl.create_default_context(cafile=str(SERVICE_ACCOUNT / "ca.crt"))

    def request(self, patch=None, *, url=DEPLOYMENT_URL):
        token = (SERVICE_ACCOUNT / "token").read_text().strip()
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        if patch is not None:
            headers["Content-Type"] = "application/merge-patch+json"
        request = Request(url, headers=headers,
                          data=json.dumps(patch).encode() if patch is not None else None,
                          method="PATCH" if patch is not None else "GET")
        with urlopen(request, context=self.tls, timeout=6) as response:
            return json.load(response)

    @staticmethod
    def version(data):
        """The version of the pod template. Both containers must read it from the annotation that roll() sets."""
        template = data["spec"]["template"]
        api = named(template["spec"]["containers"], "api")
        bundle = named(template["spec"]["initContainers"], "reference-bundle")
        if not all(reads_annotation(container) for container in (api, bundle)):
            raise ReleaseError("deployment_not_configured")
        fallback = named(api["env"], "FRAUDOPS_REFERENCE_VERSION")["value"]
        return template["metadata"].get("annotations", {}).get(ANNOTATION) or fallback

    @staticmethod
    def ready(data):
        status, spec = data.get("status", {}), data["spec"]
        count = spec.get("replicas", 1)
        return (count > 0 and status.get("observedGeneration", 0) >= data["metadata"]["generation"] and
                all(status.get(field, 0) == count for field in ("replicas", "updatedReplicas", "availableReplicas")))

    def roll(self, expected, target):
        data = self.request()
        current = self.version(data)
        if current == target:
            return
        if current != expected:
            raise ReleaseError("deployment_version_changed")
        self.request({"metadata": {"resourceVersion": data["metadata"]["resourceVersion"]},
                      "spec": {"template": {"metadata": {"annotations": {ANNOTATION: target}}}}})

    def verified(self, data, target):
        if not self.ready(data):
            return False
        subsets = self.request(url=ENDPOINTS_URL).get("subsets", ())
        addresses = {address["ip"] for subset in subsets for address in subset.get("addresses", ())}
        if len(addresses) != data["spec"].get("replicas", 1):
            return False
        for address in addresses:
            connection = HTTPConnection(address, 8000, timeout=2)
            try:
                connection.request("GET", "/health/model")
                response = connection.getresponse()
                if response.status != 200 or str(json.loads(response.read(8192)).get("model_version")) != target:
                    return False
            except (OSError, ValueError, HTTPException):
                return False
            finally:
                connection.close()
        return True

    def wait(self, target):
        end = monotonic() + 210
        while monotonic() < end:
            data = self.request()
            if self.version(data) != target:
                raise ReleaseError("deployment_version_changed")
            if self.verified(data, target):
                return
            sleep(3)
        raise ReleaseError("rollout_timeout")


def named(items, name):
    return next(item for item in items if item["name"] == name)


def reads_annotation(container):
    path = f"metadata.annotations['{ANNOTATION}']"
    return any(env["name"] == "FRAUDOPS_DEPLOYED_MODEL_VERSION"
               and env.get("valueFrom", {}).get("fieldRef", {}).get("fieldPath") == path for env in container["env"])

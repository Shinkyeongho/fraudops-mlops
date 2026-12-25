"""Serve the project app with local administrator sessions."""

import os
from pathlib import Path

import uvicorn
from fastapi.responses import JSONResponse
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from backend.admin.redis_state import RedisAdminState
from backend.admin.sessions import AdminSessions
from backend.main import create_app
from backend.serving.scoring import MLflowScorer


def main():
    scorer = MLflowScorer(
        os.environ['MLFLOW_TRACKING_URI'], Path(os.environ['FRAUDOPS_MODEL_ARTIFACTS']),
        timeout=20, pinned_version=os.getenv('FRAUDOPS_DEPLOYED_MODEL_VERSION') or os.environ['FRAUDOPS_REFERENCE_VERSION'],
    )
    verification = scorer.load()
    with Redis(host=os.environ['FRAUDOPS_REDIS_HOST'], password=os.environ['FRAUDOPS_REDIS_PASSWORD'],
               socket_connect_timeout=1, socket_timeout=1, retry=Retry(NoBackoff(), 0)) as redis:
        admin = AdminSessions(
            os.environ['LOCAL_ADMIN_USERNAME'], os.environ['LOCAL_ADMIN_PASSWORD'],
            origins={'http://localhost:5175', 'http://127.0.0.1:5175'}, secure_cookie=False,
            state=RedisAdminState(redis),
        )
        app = create_app(scorer=scorer, admin_sessions=admin)

        @app.exception_handler(RedisError)
        async def redis_unavailable(_request, _error):
            return JSONResponse(status_code=503, content={'detail': 'Administrator session store unavailable'})

        @app.get('/health/model')
        def model_health():
            return verification

        uvicorn.run(app, host='0.0.0.0', port=8000, proxy_headers=False)


if __name__ == '__main__':
    main()

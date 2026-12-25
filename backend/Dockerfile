FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    FRAUDOPS_DB_HOST=host.docker.internal \
    MLFLOW_TRACKING_URI=http://host.docker.internal:5000

WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt backend/requirements.txt
RUN python -m pip install --no-cache-dir -r backend/requirements.txt \
    mlflow==3.18.1 pyarrow==26.0.1 skops==0.16.0 \
    pandas==3.1.2 numpy==2.5.5 scipy==1.18.1 lightgbm==4.7.0 scikit-learn==1.10.0 \
    xgboost-cpu==3.4.1

COPY . backend/
COPY --from=ml /config.py ml/
COPY --from=ml /preprocessing/__init__.py /preprocessing/features.py /preprocessing/silver.py ml/preprocessing/
COPY --from=ml /serving/__init__.py /serving/predictor.py ml/serving/

USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).close()"]
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]

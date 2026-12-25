ARG AIRFLOW_BASE=fraudops-retraining:integrated-8b6b809
FROM ${AIRFLOW_BASE}

ENV PYTHONPATH=/opt/fraudops/shared
COPY --chown=airflow:root backend/smtp_mail.py /opt/fraudops/shared/backend/smtp_mail.py
COPY --chown=airflow:root airflow/dags/.airflowignore airflow/dags/fraudops_retraining*.py airflow/dags/fraudops_drift*.py /opt/fraudops/dags/
COPY --chown=airflow:root airflow/dags/fraudops_pipeline/ /opt/fraudops/dags/fraudops_pipeline/
COPY --chown=airflow:root ml/config.py /team/ml/config.py
COPY --chown=airflow:root ml/training/ /team/ml/training/
COPY --chown=airflow:root ml/preprocessing/ /team/ml/preprocessing/
COPY --chown=airflow:root ml/serving/ /team/ml/serving/
# --build-arg FRAUDOPS_CODE_VERSION=$(git rev-parse HEAD): the commit that retraining results name.
ARG FRAUDOPS_CODE_VERSION=
ENV FRAUDOPS_CODE_VERSION=${FRAUDOPS_CODE_VERSION}

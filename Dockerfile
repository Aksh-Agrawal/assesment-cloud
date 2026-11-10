FROM python:3.14.5-slim
WORKDIR /srv/cloud
COPY backend/requirements.lock backend/requirements.lock
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.lock -r backend/requirements.txt
COPY backend backend
COPY shared shared
COPY schemas schemas
COPY content/sample_set_*.json content/
ENV PYTHONPATH=/srv/cloud
EXPOSE 8000
CMD ["sh", "-c", "python -m uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000} --log-level ${LOG_LEVEL:-info} --no-access-log"]

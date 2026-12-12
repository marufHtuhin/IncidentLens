# IncidentLens backend — FastAPI + LangGraph + Chroma
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app/ ./app/
COPY alembic.ini alembic.ini
COPY alembic/ ./alembic/
COPY .env.example .env.example

# Non-root user; data dir is a volume in compose / Render disk.
RUN useradd -m appuser && mkdir -p /app/data && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000
# Apply migrations, then serve. In production SECRET_KEY is REQUIRED
# (the app refuses to start without it — see app/config.py).
CMD ["sh", "-c", "python -m alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]

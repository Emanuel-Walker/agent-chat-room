FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

COPY src/ src/
COPY scripts/ scripts/

# Run as a normal user, not root.
RUN useradd --create-home --uid 10001 room && mkdir -p /data /app/scratch && chown room:room /data /app/scratch && chmod -R a+rX /app
USER room

ENV PYTHONPATH=/app/src
ENV DATA_DIR=/data
ENV SCRATCH_ROOT=/app/scratch
# 0.0.0.0 is the container's own network only. docker-compose.yml publishes it
# on 127.0.0.1:8080 of your computer. Do not publish this port publicly.
ENV HOST=0.0.0.0
ENV PORT=8080
ENV ALLOW_NONLOCAL_BIND=1

EXPOSE 8080

CMD ["python", "-m", "uvicorn", "agent_room.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8080"]

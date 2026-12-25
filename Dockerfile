FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN python -c "from benchmate.sentinel.sim.bench import load; load()"
CMD ["sh", "-c", "uvicorn benchmate.server:app --host 0.0.0.0 --port ${PORT:-8000}"]

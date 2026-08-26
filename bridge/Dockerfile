# Tiny, GPU-free bridge container. Runs continuously for ~pennies/month on
# any free-tier VM or as a background process alongside the Next.js app host.
FROM python:3.11-slim

WORKDIR /app
COPY bridge/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY bridge/redis_to_runpod.py .

CMD ["python", "redis_to_runpod.py"]

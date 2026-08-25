"""
Redis-to-RunPod bridge.

This is a tiny, cheap, ALWAYS-ON process (runs on a $0-ish free-tier box, or
even folded into the existing Next.js host as a background task — it uses no
GPU and negligible CPU/RAM). Its only job:

    BLPOP generation-jobs:queue  -->  POST job to RunPod Serverless /run

Why this exists: RunPod Serverless is invocation-based (submit a job via
their API, they spin up a GPU container to handle it, bill per-second while
it runs, scale back to zero after). It does not sit around polling an
external Redis queue itself. To preserve the RPUSH/BLPOP contract already
agreed with Claude Code on the app side (so the Next.js app doesn't need to
know or care that RunPod is invocation-based), this bridge is the adapter
between "the app pushes to Redis" and "RunPod expects an API call."

Deployment: this can run anywhere with network access to both Redis and the
public internet — a $0/mo free-tier VM, a tiny always-on RunPod Pod (not
Serverless), or a background worker on whatever host runs the Next.js app
itself. It holds no GPU, so it's essentially free to run continuously.
"""
import json
import logging
import os
import sys
import time

import redis
import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] bridge: %(message)s",
)
logger = logging.getLogger(__name__)

REDIS_URL = os.environ["REDIS_URL"]
QUEUE_KEY = os.environ.get("GENERATION_QUEUE_KEY", "generation-jobs:queue")
BLPOP_TIMEOUT_SECONDS = int(os.environ.get("BLPOP_TIMEOUT_SECONDS", "30"))

RUNPOD_API_KEY = os.environ["RUNPOD_API_KEY"]
RUNPOD_ENDPOINT_ID = os.environ["RUNPOD_ENDPOINT_ID"]  # the Serverless endpoint created for this worker image
RUNPOD_RUN_URL = f"https://api.runpod.ai/v2/{RUNPOD_ENDPOINT_ID}/run"

MAX_SUBMIT_RETRIES = 3
RETRY_BACKOFF_SECONDS = 5


def submit_to_runpod(payload: dict) -> None:
    """Fire-and-forget async submission to RunPod (/run, not /runsync) — the
    GPU worker itself reports completion via the generation-callback route,
    so the bridge doesn't need to wait for or relay the RunPod response body."""
    body = {"input": payload}
    headers = {
        "Authorization": f"Bearer {RUNPOD_API_KEY}",
        "Content-Type": "application/json",
    }

    for attempt in range(1, MAX_SUBMIT_RETRIES + 1):
        try:
            resp = requests.post(RUNPOD_RUN_URL, json=body, headers=headers, timeout=15)
            resp.raise_for_status()
            data = resp.json()
            logger.info(
                "Submitted job %s to RunPod (runpod_job_id=%s)",
                payload.get("jobId"), data.get("id"),
            )
            return
        except requests.RequestException:
            logger.exception(
                "RunPod submit attempt %d/%d failed for job %s",
                attempt, MAX_SUBMIT_RETRIES, payload.get("jobId"),
            )
            if attempt < MAX_SUBMIT_RETRIES:
                time.sleep(RETRY_BACKOFF_SECONDS * attempt)
            else:
                # NOTE: if this keeps failing, the GenerationJob will be
                # stuck in PENDING. Consider posting a FAILED callback
                # directly from here as a follow-up hardening step.
                logger.error(
                    "Giving up on job %s after %d attempts",
                    payload.get("jobId"), MAX_SUBMIT_RETRIES,
                )


def main() -> None:
    logger.info("Starting Redis->RunPod bridge, watching '%s'", QUEUE_KEY)
    r = redis.from_url(REDIS_URL, decode_responses=True)

    while True:
        try:
            item = r.blpop(QUEUE_KEY, timeout=BLPOP_TIMEOUT_SECONDS)
        except redis.exceptions.ConnectionError:
            logger.exception("Redis connection error, retrying...")
            time.sleep(2)
            continue

        if item is None:
            continue

        _, raw_payload = item
        try:
            payload = json.loads(raw_payload)
        except json.JSONDecodeError:
            logger.error("Malformed job payload, dropping: %s", raw_payload)
            continue

        submit_to_runpod(payload)


if __name__ == "__main__":
    sys.exit(main())

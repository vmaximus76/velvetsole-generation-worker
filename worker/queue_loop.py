"""
Redis BLPOP consumer loop — used when the worker is deployed as a long-running
process (RunPod Pod, Vast.ai instance, bare metal) rather than RunPod
Serverless's request/response invocation model.

Matches the RPUSH/BLPOP pattern already used by the existing restyle worker
against render-jobs:queue, just pointed at generation-jobs:queue.
"""
import json
import logging
import sys

import redis

from .config import Config
from .job_processor import process_job_safe

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def main() -> None:
    logger.info("Starting generation worker queue loop on '%s'", Config.QUEUE_KEY)
    r = redis.from_url(Config.REDIS_URL, decode_responses=True)

    while True:
        try:
            item = r.blpop(Config.QUEUE_KEY, timeout=Config.BLPOP_TIMEOUT_SECONDS)
        except redis.exceptions.ConnectionError:
            logger.exception("Redis connection error, retrying...")
            continue

        if item is None:
            continue  # timeout elapsed, no job — loop again

        _, raw_payload = item
        try:
            payload = json.loads(raw_payload)
        except json.JSONDecodeError:
            logger.error("Received malformed job payload, skipping: %s", raw_payload)
            continue

        try:
            process_job_safe(payload)
        except Exception:
            # Already logged + FAILED callback attempted inside process_job_safe.
            # Continue the loop so one bad job doesn't kill the worker.
            continue


if __name__ == "__main__":
    sys.exit(main())

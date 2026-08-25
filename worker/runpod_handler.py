"""
RunPod Serverless entrypoint. This is what actually runs *inside* the GPU
container when RunPod invokes it. It does NOT poll Redis directly — RunPod
Serverless is invocation-based (you POST a job to RunPod's API and it spins a
GPU worker up on demand). The Redis-to-RunPod bridge (see bridge/redis_to_runpod.py)
is what watches generation-jobs:queue and forwards each job to RunPod's API.

This keeps the existing RPUSH/BLPOP contract intact for the app side, while
still getting RunPod Serverless's true scale-to-zero GPU billing.
"""
import logging

import runpod

from .job_processor import GenerationJobPayload, process_job_safe

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def handler(event: dict) -> dict:
    """RunPod calls this once per submitted job. `event["input"]` is exactly
    the same JSON payload that would otherwise have been RPUSH'd to Redis."""
    payload: GenerationJobPayload = event["input"]

    try:
        process_job_safe(payload)
        return {"status": "COMPLETED", "jobId": payload.get("jobId")}
    except Exception as exc:
        logger.exception("RunPod handler failed for job %s", payload.get("jobId"))
        return {"status": "FAILED", "jobId": payload.get("jobId"), "error": str(exc)}


runpod.serverless.start({"handler": handler})

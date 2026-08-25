"""
Posts job completion/failure back to the Next.js app, matching the exact
contract of the existing /api/worker/callback route:
  - header: X-Worker-Secret
  - body: { jobId, status, resultS3Url }
  - status enum: PROCESSING | COMPLETED | FAILED

Sent instead to /api/worker/generation-callback so GenerationJob (not
RenderJob) gets updated on the app side.
"""
import logging

import requests

from .config import Config

logger = logging.getLogger(__name__)


def post_callback(job_id: str, status: str, result_s3_url: str | None = None) -> None:
    payload = {"jobId": job_id, "status": status}
    if result_s3_url:
        payload["resultS3Url"] = result_s3_url

    resp = requests.post(
        Config.CALLBACK_URL,
        json=payload,
        headers={"X-Worker-Secret": Config.WORKER_SECRET},
        timeout=15,
    )

    if not resp.ok:
        logger.error(
            "Callback failed (job_id=%s, status=%s): %s %s",
            job_id, status, resp.status_code, resp.text,
        )
        resp.raise_for_status()

    logger.info("Callback delivered: job_id=%s status=%s", job_id, status)

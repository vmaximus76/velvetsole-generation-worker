"""
Core job-processing logic, decoupled from *how* a job arrives (Redis BLPOP loop
vs. RunPod Serverless handler invocation) so the same code path works in both
deployment modes described in GENERATION_WORKER_DESIGN.md.
"""
import logging
import uuid
from typing import Any, TypedDict

from . import comfy_client, s3_client
from .callback_client import post_callback
from .config import Config

logger = logging.getLogger(__name__)


class GenerationJobPayload(TypedDict, total=False):
    """Matches the actual RPUSH payload shape shipped by
    src/app/actions/generation-queue.ts (createGenerationJob):
        { jobId, digitalModelId, prompt, poseReferenceS3Key, parameters }
    Note: tenantId is NOT included (consistent with the existing restyle
    queue's render-jobs:queue payload, which also omits it) — output S3 keys
    are namespaced by jobId instead.

    digitalModelId is an ID only, NOT the LoRA file location. The worker has
    no direct database access (isolated microservice by design), so it can't
    resolve identityAssetKey from just the ID. Two ways to close this gap —
    see resolve_lora_key() below for how it's actually handled for now.
    """
    jobId: str
    digitalModelId: str | None
    prompt: str
    poseReferenceS3Key: str | None
    parameters: dict[str, Any]  # e.g. { numFrames, denoiseStrength, seed }


def resolve_lora_key(job_id: str, digital_model_id: str | None, payload: GenerationJobPayload) -> str:
    """Resolve a local filesystem path to the LoRA weights to use for this job.

    Preferred path: the app includes the resolved S3 key directly in the
    queue payload (e.g. `digitalModelLoraKey`), since createGenerationJob()
    already looks up the DigitalModel row and has identityAssetKey on hand.
    This is a one-line addition on the app side, not yet shipped as of the
    current generation-queue.ts.

    Fallback path (used for now, so nothing is blocked): assume LoRA weights
    are uploaded to S3 at a predictable convention keyed by digitalModelId,
    matching how DigitalModel.identityAssetKey is described in the schema
    comment ("S3 key for trained LoRA weights / embedding"):
        digital-models/{digitalModelId}/lora.safetensors
    This only works if LoRA files are actually uploaded to that path — a
    manual step for v1, per the "manual for v1" decision already agreed.
    """
    explicit_key = payload.get("digitalModelLoraKey")
    if explicit_key:
        return s3_client.fetch_lora_cached(digital_model_id or "unknown", explicit_key)

    if not digital_model_id:
        raise ValueError(
            f"GenerationJob {job_id} has no digitalModelId and no explicit "
            "digitalModelLoraKey — cannot resolve LoRA weights."
        )

    conventional_key = f"digital-models/{digital_model_id}/lora.safetensors"
    logger.warning(
        "GenerationJob %s: no digitalModelLoraKey in payload, falling back "
        "to conventional path %s. Recommend adding digitalModelLoraKey to "
        "the RPUSH payload in generation-queue.ts to avoid relying on this "
        "convention.",
        job_id, conventional_key,
    )
    return s3_client.fetch_lora_cached(digital_model_id, conventional_key)


def process_job(payload: GenerationJobPayload) -> None:
    """Runs one generation job end-to-end: fetch inputs -> submit to ComfyUI ->
    wait for output -> upload result -> report status via callback.

    Any exception here is caught by the caller (queue loop or serverless
    handler), which is responsible for posting a FAILED callback so a job
    never silently disappears without updating GenerationJob.status.
    """
    job_id = payload["jobId"]
    prompt = payload["prompt"]
    pose_reference_key = payload.get("poseReferenceS3Key")
    digital_model_id = payload.get("digitalModelId")
    params = payload.get("parameters", {})

    logger.info("Processing GenerationJob %s", job_id)
    post_callback(job_id, "PROCESSING")

    # 1. Fetch pose reference image
    if not pose_reference_key:
        raise ValueError(f"GenerationJob {job_id} missing poseReferenceS3Key")
    local_pose_path = f"/tmp/{job_id}_pose.png"
    s3_client.download_object(pose_reference_key, local_pose_path)

    # 2. Fetch (or reuse cached) LoRA weights for the chosen DigitalModel.
    #
    # GAP: the actual RPUSH payload from createGenerationJob() only includes
    # digitalModelId, not the resolved identityAssetKey (LoRA S3 key). The
    # worker has no direct DB access by design, so it needs the key handed
    # to it directly. Recommended fix (one-line change on the app side):
    # include `digitalModelLoraKey: digitalModel.identityAssetKey` in the
    # RPUSH payload in generation-queue.ts, resolved via the existing
    # DigitalModel lookup that already happens in createGenerationJob().
    #
    # Until that's added, resolve_lora_key() supports two paths so nothing
    # is blocked: (a) use it directly if present in the payload, or
    # (b) fall back to a naming convention so a manual LoRA upload still works.
    local_lora_path = resolve_lora_key(job_id, digital_model_id, payload)

    # 3. Submit to ComfyUI and wait for completion
    prompt_id = comfy_client.submit_job(
        prompt=prompt,
        pose_reference_local_path=local_pose_path,
        lora_local_path=local_lora_path,
        num_frames=params.get("numFrames", 121),
        denoise_strength=params.get("denoiseStrength", 0.75),
        seed=params.get("seed"),
    )
    local_output_path = comfy_client.wait_for_output(prompt_id)

    # 4. Upload result to S3. tenantId is not in the queue payload (same as
    #    the existing restyle queue), so the output key is namespaced by
    #    jobId instead of tenantId/category — still globally unique and easy
    #    to trace back to the GenerationJob row via jobId alone.
    output_filename = f"{uuid.uuid4()}.mp4"
    result_s3_key = f"generation/{job_id}/{output_filename}"
    s3_client.upload_object(local_output_path, result_s3_key)

    # 5. Report success
    post_callback(job_id, "COMPLETED", result_s3_url=result_s3_key)
    logger.info("GenerationJob %s completed -> %s", job_id, result_s3_key)


def process_job_safe(payload: GenerationJobPayload) -> None:
    """Wrapper that guarantees a FAILED callback is sent if anything raises,
    so GenerationJob never gets stuck in PENDING/PROCESSING indefinitely."""
    job_id = payload.get("jobId", "unknown")
    try:
        process_job(payload)
    except Exception:
        logger.exception("GenerationJob %s failed", job_id)
        try:
            post_callback(job_id, "FAILED")
        except Exception:
            logger.exception("Also failed to deliver FAILED callback for job %s", job_id)
        raise

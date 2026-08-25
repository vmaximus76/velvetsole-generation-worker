"""
Environment-driven configuration for the generation worker.
All values are read from env vars so the same Docker image is portable
across RunPod Serverless, RunPod Pods, Vast.ai, or bare metal.
"""
import os


def _require(name: str) -> str:
    val = os.environ.get(name)
    if not val:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return val


class Config:
    # Redis queue (same instance/queue family as the main app's render-jobs queue,
    # just a distinct key so the two pipelines never collide).
    REDIS_URL: str = _require("REDIS_URL")
    QUEUE_KEY: str = os.environ.get("GENERATION_QUEUE_KEY", "generation-jobs:queue")
    BLPOP_TIMEOUT_SECONDS: int = int(os.environ.get("BLPOP_TIMEOUT_SECONDS", "30"))

    # Callback to the Next.js app — same contract/shape as the existing
    # /api/worker/callback route, just a different endpoint for GenerationJob.
    CALLBACK_URL: str = _require("GENERATION_CALLBACK_URL")  # e.g. https://app.example.com/api/worker/generation-callback
    WORKER_SECRET: str = _require("WORKER_CALLBACK_SECRET")

    # S3 / object storage (same bucket/credentials pattern as src/lib/s3.ts)
    S3_BUCKET: str = _require("S3_BUCKET")
    S3_REGION: str = os.environ.get("S3_REGION", "us-east-1")
    AWS_ACCESS_KEY_ID: str = _require("AWS_ACCESS_KEY_ID")
    AWS_SECRET_ACCESS_KEY: str = _require("AWS_SECRET_ACCESS_KEY")

    # ComfyUI local API (runs inside the same container)
    COMFYUI_HOST: str = os.environ.get("COMFYUI_HOST", "127.0.0.1")
    COMFYUI_PORT: int = int(os.environ.get("COMFYUI_PORT", "8188"))
    COMFYUI_POLL_INTERVAL_SECONDS: float = float(os.environ.get("COMFYUI_POLL_INTERVAL_SECONDS", "2"))
    COMFYUI_JOB_TIMEOUT_SECONDS: int = int(os.environ.get("COMFYUI_JOB_TIMEOUT_SECONDS", "600"))

    # Local cache for downloaded LoRA weights, keyed by DigitalModel id,
    # so repeat jobs against the same worker instance skip the S3 fetch.
    LORA_CACHE_DIR: str = os.environ.get("LORA_CACHE_DIR", "/workspace/ComfyUI/models/loras/cache")
    WORKFLOW_TEMPLATE_PATH: str = os.environ.get(
        "WORKFLOW_TEMPLATE_PATH", "/workspace/workflows/wan22_i2v_pose_workflow.json"
    )

"""
Minimal client for ComfyUI's local HTTP API (headless mode, no browser UI).
Submits the Wan2.2 I2V workflow with per-job substitutions and polls the
history endpoint until the output video is ready.
"""
import json
import logging
import time
import uuid
from pathlib import Path
from typing import Any

import requests

from .config import Config

logger = logging.getLogger(__name__)


class ComfyJobFailed(Exception):
    pass


class ComfyJobTimeout(Exception):
    pass


def _base_url() -> str:
    return f"http://{Config.COMFYUI_HOST}:{Config.COMFYUI_PORT}"


def _load_workflow_template() -> dict[str, Any]:
    with open(Config.WORKFLOW_TEMPLATE_PATH, "r") as f:
        return json.load(f)


def _substitute_placeholders(
    workflow: dict[str, Any],
    *,
    prompt: str,
    pose_reference_image_name: str,
    lora_filename: str,
    num_frames: int,
    denoise_strength: float,
    seed: int,
) -> dict[str, Any]:
    """Walk the workflow dict and replace the __PLACEHOLDER__ tokens with
    actual per-job values. Simple string-level substitution is sufficient
    since placeholders are unique sentinel tokens."""
    raw = json.dumps(workflow)
    raw = raw.replace("__PROMPT__", prompt.replace('"', '\\"'))
    raw = raw.replace("__POSE_REFERENCE_IMAGE__", pose_reference_image_name)
    raw = raw.replace("__DIGITAL_MODEL_LORA__", lora_filename)
    raw = raw.replace('"__NUM_FRAMES__"', str(num_frames))
    raw = raw.replace('"__DENOISE_STRENGTH__"', str(denoise_strength))
    raw = raw.replace('"__SEED__"', str(seed))
    # Strip the informational _comment key ComfyUI doesn't expect.
    parsed = json.loads(raw)
    parsed.pop("_comment", None)
    return parsed


def upload_input_image(local_image_path: str) -> str:
    """Upload the pose-reference image into ComfyUI's /input directory via
    its API so the LoadImage node can reference it by filename."""
    with open(local_image_path, "rb") as f:
        files = {"image": (Path(local_image_path).name, f, "image/png")}
        resp = requests.post(f"{_base_url()}/upload/image", files=files, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    return data["name"]


def submit_job(
    *,
    prompt: str,
    pose_reference_local_path: str,
    lora_local_path: str,
    num_frames: int = 121,
    denoise_strength: float = 0.75,
    seed: int | None = None,
) -> str:
    """Submits a generation job to ComfyUI and returns the ComfyUI prompt_id."""
    workflow_template = _load_workflow_template()

    pose_image_name = upload_input_image(pose_reference_local_path)
    lora_filename = Path(lora_local_path).name  # must already be placed in models/loras/cache

    job_seed = seed if seed is not None else int(uuid.uuid4().int % (2**32))

    graph = _substitute_placeholders(
        workflow_template,
        prompt=prompt,
        pose_reference_image_name=pose_image_name,
        lora_filename=lora_filename,
        num_frames=num_frames,
        denoise_strength=denoise_strength,
        seed=job_seed,
    )

    client_id = str(uuid.uuid4())
    resp = requests.post(
        f"{_base_url()}/prompt",
        json={"prompt": graph, "client_id": client_id},
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    prompt_id = data["prompt_id"]
    logger.info("Submitted ComfyUI job, prompt_id=%s", prompt_id)
    return prompt_id


def wait_for_output(prompt_id: str) -> str:
    """Poll ComfyUI's /history endpoint until the job completes, then return
    the local filesystem path to the produced video file."""
    deadline = time.time() + Config.COMFYUI_JOB_TIMEOUT_SECONDS

    while time.time() < deadline:
        resp = requests.get(f"{_base_url()}/history/{prompt_id}", timeout=15)
        resp.raise_for_status()
        history = resp.json()

        if prompt_id in history:
            entry = history[prompt_id]
            status = entry.get("status", {})

            if status.get("status_str") == "error":
                raise ComfyJobFailed(f"ComfyUI job {prompt_id} failed: {status}")

            outputs = entry.get("outputs", {})
            for node_output in outputs.values():
                for video in node_output.get("gifs", []) + node_output.get("videos", []):
                    filename = video["filename"]
                    subfolder = video.get("subfolder", "")
                    out_dir = f"/workspace/ComfyUI/output/{subfolder}".rstrip("/")
                    return f"{out_dir}/{filename}"

        time.sleep(Config.COMFYUI_POLL_INTERVAL_SECONDS)

    raise ComfyJobTimeout(f"ComfyUI job {prompt_id} did not complete within timeout")

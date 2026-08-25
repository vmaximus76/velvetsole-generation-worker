"""
Thin S3 wrapper for the worker: fetch pose-reference images and LoRA weights,
upload finished generation output.

Mirrors the object-key conventions already used by src/lib/s3.ts in the main
app (buildObjectKey(tenantId, category, filename)) so keys are interchangeable
between the Next.js app and this worker without translation.
"""
import logging
import os

import boto3
from botocore.config import Config as BotoConfig

from .config import Config

logger = logging.getLogger(__name__)

_s3_client = None


def get_s3_client():
    global _s3_client
    if _s3_client is None:
        _s3_client = boto3.client(
            "s3",
            region_name=Config.S3_REGION,
            aws_access_key_id=Config.AWS_ACCESS_KEY_ID,
            aws_secret_access_key=Config.AWS_SECRET_ACCESS_KEY,
            config=BotoConfig(retries={"max_attempts": 3, "mode": "standard"}),
        )
    return _s3_client


def download_object(s3_key: str, local_path: str) -> str:
    """Download an S3 object to a local path, creating parent dirs as needed."""
    os.makedirs(os.path.dirname(local_path), exist_ok=True)
    logger.info("Downloading s3://%s/%s -> %s", Config.S3_BUCKET, s3_key, local_path)
    get_s3_client().download_file(Config.S3_BUCKET, s3_key, local_path)
    return local_path


def upload_object(local_path: str, s3_key: str, content_type: str = "video/mp4") -> str:
    """Upload a local file to S3 and return its S3 key (not a full URL —
    the app's existing createPlaybackUrl()/buildPublicAssetUrl() helpers own
    URL construction, so we just report the key back via the callback)."""
    logger.info("Uploading %s -> s3://%s/%s", local_path, Config.S3_BUCKET, s3_key)
    get_s3_client().upload_file(
        local_path,
        Config.S3_BUCKET,
        s3_key,
        ExtraArgs={"ContentType": content_type},
    )
    return s3_key


def fetch_lora_cached(digital_model_id: str, lora_s3_key: str) -> str:
    """Return a local path to the LoRA weights for a DigitalModel, downloading
    once and reusing the cache directory across jobs on this worker instance."""
    local_path = os.path.join(Config.LORA_CACHE_DIR, f"{digital_model_id}.safetensors")
    if os.path.exists(local_path):
        logger.info("LoRA cache hit for DigitalModel %s", digital_model_id)
        return local_path
    return download_object(lora_s3_key, local_path)

#!/usr/bin/env bash
# Downloads the Wan2.2 I2V-A14B checkpoint + VAE + text encoder into ComfyUI's
# models directory, if not already present. Intended to run against a persistent
# network volume so this only happens once per volume, not once per container boot.
set -euo pipefail

MODELS_DIR="${COMFYUI_PATH:-/workspace/ComfyUI}/models"
CHECKPOINT_DIR="${MODELS_DIR}/diffusion_models"
VAE_DIR="${MODELS_DIR}/vae"
TEXT_ENCODER_DIR="${MODELS_DIR}/text_encoders"
LORA_CACHE_DIR="${MODELS_DIR}/loras/cache"

mkdir -p "$CHECKPOINT_DIR" "$VAE_DIR" "$TEXT_ENCODER_DIR" "$LORA_CACHE_DIR"

download_if_missing() {
  local url="$1"
  local dest="$2"
  if [ -f "$dest" ]; then
    echo "[fetch_models] Already present: $dest"
  else
    echo "[fetch_models] Downloading: $url -> $dest"
    wget -q --show-progress -O "$dest" "$url"
  fi
}

# NOTE: Exact HuggingFace repo paths should be pinned to a specific commit/revision
# before production use. Placeholder URLs below — fill in during first real deploy.
download_if_missing \
  "https://huggingface.co/Wan-AI/Wan2.2-I2V-A14B/resolve/main/wan2.2_i2v_a14b.safetensors" \
  "${CHECKPOINT_DIR}/wan2.2_i2v_a14b.safetensors"

download_if_missing \
  "https://huggingface.co/Wan-AI/Wan2.2-I2V-A14B/resolve/main/wan2.2_vae.safetensors" \
  "${VAE_DIR}/wan2.2_vae.safetensors"

download_if_missing \
  "https://huggingface.co/Wan-AI/Wan2.2-I2V-A14B/resolve/main/umt5_xxl_text_encoder.safetensors" \
  "${TEXT_ENCODER_DIR}/umt5_xxl_text_encoder.safetensors"

echo "[fetch_models] Done."

#!/usr/bin/env bash
# Downloads Wan2.2 I2V-A14B checkpoint + VAE + text encoder into ComfyUI's
# models directory. Runs against a persistent network volume so downloads
# only happen once per volume, not once per container boot.
set -euo pipefail

MODELS_DIR="${COMFYUI_PATH:-/workspace/ComfyUI}/models"
MODEL_DIR="${MODELS_DIR}/diffusion_models/Wan2.2-I2V-A14B"
HIGH_NOISE_DIR="${MODEL_DIR}/high_noise_model"
LOW_NOISE_DIR="${MODEL_DIR}/low_noise_model"
VAE_DIR="${MODELS_DIR}/vae"
TEXT_ENCODER_DIR="${MODELS_DIR}/text_encoders"
TOKENIZER_DIR="${TEXT_ENCODER_DIR}/google/umt5-xxl"
LORA_CACHE_DIR="${MODELS_DIR}/loras/cache"

mkdir -p "$HIGH_NOISE_DIR" "$LOW_NOISE_DIR" "$VAE_DIR" "$TEXT_ENCODER_DIR" \
         "$TOKENIZER_DIR" "$LORA_CACHE_DIR" "$MODEL_DIR"

HF_BASE="https://huggingface.co/Wan-AI/Wan2.2-I2V-A14B/resolve/main"

download_if_missing() {
  local url="$1"
  local dest="$2"
  if [ -f "$dest" ]; then
    echo "[fetch_models] Already present: $dest"
  else
    echo "[fetch_models] Downloading: $(basename $dest)"
    wget -q --show-progress -O "$dest" "$url"
  fi
}

echo "[fetch_models] Downloading Wan2.2 I2V-A14B model shards..."

# High-noise model (6 shards)
for i in 1 2 3 4 5 6; do
  SHARD=$(printf "diffusion_pytorch_model-%05d-of-00006.safetensors" $i)
  download_if_missing "${HF_BASE}/high_noise_model/${SHARD}" "${HIGH_NOISE_DIR}/${SHARD}"
done

# Low-noise model (6 shards)
for i in 1 2 3 4 5 6; do
  SHARD=$(printf "diffusion_pytorch_model-%05d-of-00006.safetensors" $i)
  download_if_missing "${HF_BASE}/low_noise_model/${SHARD}" "${LOW_NOISE_DIR}/${SHARD}"
done

# Model index files
download_if_missing "${HF_BASE}/high_noise_model/diffusion_pytorch_model.safetensors.index.json" \
  "${HIGH_NOISE_DIR}/diffusion_pytorch_model.safetensors.index.json" 2>/dev/null || true
download_if_missing "${HF_BASE}/low_noise_model/diffusion_pytorch_model.safetensors.index.json" \
  "${LOW_NOISE_DIR}/diffusion_pytorch_model.safetensors.index.json" 2>/dev/null || true

# Configuration
download_if_missing "${HF_BASE}/configuration.json" "${MODEL_DIR}/configuration.json"

echo "[fetch_models] Downloading VAE..."
download_if_missing "${HF_BASE}/Wan2.1_VAE.pth" "${VAE_DIR}/Wan2.1_VAE.pth"

echo "[fetch_models] Downloading text encoder..."
download_if_missing "${HF_BASE}/models_t5_umt5-xxl-enc-bf16.pth" \
  "${TEXT_ENCODER_DIR}/models_t5_umt5-xxl-enc-bf16.pth"

# Tokenizer files
for f in special_tokens_map.json spiece.model tokenizer.json tokenizer_config.json; do
  download_if_missing "${HF_BASE}/google/umt5-xxl/${f}" "${TOKENIZER_DIR}/${f}"
done

echo "[fetch_models] Done."

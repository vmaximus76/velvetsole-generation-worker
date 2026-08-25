# VelvetSole Couture — AI Generation Worker
# Base: RunPod's official PyTorch/CUDA image (works on RunPod, Vast.ai, or any NVIDIA-GPU host)
FROM runpod/pytorch:2.4.0-py3.11-cuda12.4.1-devel-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    COMFYUI_PATH=/workspace/ComfyUI

WORKDIR /workspace

# --- System deps ---
RUN apt-get update && apt-get install -y --no-install-recommends \
    git wget curl ffmpeg libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# --- ComfyUI ---
RUN git clone --depth 1 https://github.com/comfyanonymous/ComfyUI.git ${COMFYUI_PATH}
WORKDIR ${COMFYUI_PATH}
RUN pip install --no-cache-dir -r requirements.txt

# --- Custom nodes required for Wan2.2 I2V + LoRA loading ---
# ComfyUI-WanVideoWrapper provides Wan2.2 model loaders / samplers.
RUN git clone --depth 1 https://github.com/kijai/ComfyUI-WanVideoWrapper.git \
    custom_nodes/ComfyUI-WanVideoWrapper \
    && pip install --no-cache-dir -r custom_nodes/ComfyUI-WanVideoWrapper/requirements.txt || true

# ComfyUI Manager (useful for debugging/ops, not required at runtime)
RUN git clone --depth 1 https://github.com/ltdrdata/ComfyUI-Manager.git \
    custom_nodes/ComfyUI-Manager

# --- Model weights ---
# Wan2.2 I2V-A14B checkpoint + companion VAE/text-encoder are large (tens of GB).
# They are intentionally NOT baked into the image build here — pulled at first boot
# into a persistent network volume (RunPod Network Storage) so image builds stay fast
# and the same volume is reused across worker restarts. See scripts/fetch_models.sh.
COPY scripts/fetch_models.sh /workspace/scripts/fetch_models.sh
RUN chmod +x /workspace/scripts/fetch_models.sh

# --- Worker code ---
WORKDIR /workspace
COPY worker/ /workspace/worker/
COPY workflows/ /workspace/workflows/
RUN pip install --no-cache-dir -r worker/requirements.txt

# --- Entrypoint ---
# start.sh: fetches models (if missing on the mounted volume), launches ComfyUI headless,
# then starts the RunPod serverless handler which polls the Redis queue.
COPY start.sh /workspace/start.sh
RUN chmod +x /workspace/start.sh

CMD ["/workspace/start.sh"]

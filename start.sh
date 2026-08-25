#!/usr/bin/env bash
# Container entrypoint. Behavior depends on RUN_MODE:
#   RUN_MODE=serverless (default) -> starts ComfyUI headless + RunPod serverless handler
#                                     (used when deployed as a RunPod Serverless endpoint)
#   RUN_MODE=queue                -> starts ComfyUI headless + the Redis BLPOP queue loop
#                                     (used when deployed as a long-running Pod/Vast.ai/bare-metal box)
set -euo pipefail

RUN_MODE="${RUN_MODE:-serverless}"

echo "[start.sh] Ensuring model weights are present..."
/workspace/scripts/fetch_models.sh

echo "[start.sh] Launching ComfyUI (headless, API mode) on 127.0.0.1:8188..."
cd "${COMFYUI_PATH:-/workspace/ComfyUI}"
python main.py --listen 127.0.0.1 --port 8188 --disable-auto-launch &
COMFY_PID=$!

# Wait for ComfyUI's API to be ready before starting the job consumer.
echo "[start.sh] Waiting for ComfyUI API to become ready..."
until curl -sf "http://127.0.0.1:8188/system_stats" > /dev/null 2>&1; do
  sleep 1
done
echo "[start.sh] ComfyUI is ready."

cd /workspace

if [ "$RUN_MODE" = "queue" ]; then
  echo "[start.sh] Starting Redis queue-loop worker..."
  python -m worker.queue_loop
else
  echo "[start.sh] Starting RunPod serverless handler..."
  python -m worker.runpod_handler
fi

# If either foreground process exits, bring down ComfyUI too.
kill "$COMFY_PID" 2>/dev/null || true

# VelvetSole Couture — AI Generation Worker

Standalone service, separate from the Next.js app repo, that consumes
`generation-jobs:queue` and produces synthetic pose videos using Wan2.2 I2V
+ per-DigitalModel LoRA. See `../generation-worker-spec/GENERATION_WORKER_DESIGN.md`
for the full design rationale (GPU hosting choice, model choice, architecture).

## Two deployment modes, one Docker image

The GPU worker image (`Dockerfile`) supports two modes via the `RUN_MODE` env var:

### 1. `RUN_MODE=serverless` (recommended — matches the "no budget, pay-as-you-go" requirement)

- Deploy the image as a **RunPod Serverless** endpoint.
- RunPod spins up a GPU container **only when invoked**, bills per-second, scales to zero when idle.
- Because RunPod Serverless is invocation-based (not a queue-watcher), a tiny separate
  **bridge** process (`bridge/`) watches `generation-jobs:queue` via Redis BLPOP and forwards
  each job to RunPod's `/run` API. This bridge needs no GPU and costs pennies/month to run
  continuously (a free-tier VM, or folded into wherever the Next.js app itself runs).
- Flow: `Next.js app -> RPUSH generation-jobs:queue -> [bridge] BLPOP -> POST RunPod /run
  -> [GPU worker spins up] -> generates video -> POST /api/worker/generation-callback`

### 2. `RUN_MODE=queue` (alternative — no bridge needed, but no scale-to-zero)

- Deploy the same image as a long-running instance (RunPod Pod, Vast.ai, bare-metal GPU box).
- The worker itself runs the Redis BLPOP loop directly (`worker/queue_loop.py`) — no bridge required.
- Simpler topology, but you pay for the GPU the whole time it's running, not just per-job.
- Useful fallback if RunPod Serverless cold-start latency becomes an issue, or once volume
  is high enough that a dedicated instance is cheaper than serverless per-job pricing.

Both modes call the exact same job-processing code (`worker/job_processor.py`), so switching
between them is a deployment/config change, not a code change.

## Directory layout

```
generation-worker/
├── Dockerfile                 # GPU worker image: ComfyUI + Wan2.2 + worker code
├── start.sh                   # Entrypoint: launches ComfyUI, then handler or queue loop
├── scripts/
│   └── fetch_models.sh        # Downloads Wan2.2 checkpoint/VAE/text-encoder on first boot
├── workflows/
│   └── wan22_i2v_pose_workflow.json   # ComfyUI API-format graph, prompt/pose/LoRA substituted per job
├── worker/
│   ├── config.py               # Env-driven config (portable across hosts)
│   ├── s3_client.py             # S3 fetch/upload + LoRA cache
│   ├── comfy_client.py          # Talks to ComfyUI's local HTTP API
│   ├── callback_client.py       # Posts { jobId, status, resultS3Url } to the app
│   ├── job_processor.py         # Core per-job logic, shared by both run modes
│   ├── queue_loop.py             # RUN_MODE=queue entrypoint (Redis BLPOP loop)
│   └── runpod_handler.py         # RUN_MODE=serverless entrypoint (RunPod SDK)
├── bridge/                     # Separate tiny image — only needed for serverless mode
│   ├── Dockerfile
│   └── redis_to_runpod.py       # BLPOP generation-jobs:queue -> POST RunPod /run
└── .env.example
```

## What the app side (Claude Code) needs to expose for this to work

Already agreed in `GENERATE_STUDIO_SPEC.md` / follow-up discussion — no changes needed
beyond what's already planned:

- `RPUSH generation-jobs:queue` with a JSON payload shaped like:
  ```json
  {
    "jobId": "uuid",
    "tenantId": "uuid",
    "prompt": "string",
    "poseReferenceS3Key": "tenant/pose-refs/xyz.png",
    "digitalModelId": "uuid",
    "digitalModelLoraS3Key": "tenant/digital-models/xyz.safetensors",
    "parameters": { "numFrames": 121, "denoiseStrength": 0.75, "seed": 12345 }
  }
  ```
- `POST /api/worker/generation-callback` accepting `{ jobId, status, resultS3Url }` with
  `X-Worker-Secret` header auth — identical contract to the existing `/api/worker/callback`.

## Not yet done / next steps

- Pin exact HuggingFace revision/commit for Wan2.2 I2V-A14B weights in `fetch_models.sh`
  (placeholder URLs currently) once ready to do a real deploy.
- Build and push the Docker image to a registry RunPod can pull from.
- Create the RunPod Serverless endpoint from the pushed image, capture its endpoint ID.
- Deploy the bridge (`bridge/`) somewhere always-on and cheap.
- First real `DigitalModel` LoRA needs to be trained (manual, offline, per the spec's
  "manual for v1" decision) before an end-to-end test can run.

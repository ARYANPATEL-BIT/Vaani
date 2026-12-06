# 35 - Vaani on a Vultr GPU server: a CUDA image, Compose, Caddy

Branch `feat/vultr-gpu` (uncommitted). Packaging and configuration only: no file under
`backend/vaani/` changed, and neither did `Dockerfile` or `render.yaml`. Builds on doc 24
(Render). Runbook with every command: `docs/deploy/vultr-gpu.md`.

## 1. What

A second way to run Vaani: on one rented Vultr server with a slice of an NVIDIA A16 GPU (8 GB),
the whole speech stack runs on the server itself. That is Silero VAD, Whisper large-v3 on the GPU,
and Piper. Only the language model stays hosted (Groq, with Gemini as failover). New files:
`Dockerfile.gpu` (the image), `deploy/vultr/docker-compose.yml` (what runs, and how),
`deploy/vultr/Caddyfile` (the HTTPS front door), `deploy/vultr/.env.example` (the variable
names) and `deploy/vultr/backup.sh` (the daily database copy).

## 2. Why

The under-1,000 ms target needs Whisper large-v3 on a GPU: cpu/small cannot transcribe Hinglish
(`docs/spikes/asr-hinglish.md`). The Render deployment runs on 0.1 of a CPU. It measured 2354 ms
p50 from mic stop to first audio (`docs/findings/render-deploy/gate_20261125-200939.txt`), so it
can show the app but not the real-time demo. Until now, the GPU path ran only on the laptop.
This image, run on the laptop GPU with the server's settings, reached `/health` 20.2 s after a
restart, with Whisper warmed up on cuda/float16 in 7.4 s and about 3.9 GB of GPU memory in use
(`docs/findings/vultr-gpu/local_gpu_run_20261206.txt`, run B).

## 3. How

**Container image.** A container image is a frozen copy of a small Linux system plus our
program. Any machine with Docker runs it the same way. `Dockerfile.gpu` builds it in two stages,
like doc 24's `Dockerfile`. Stage 1: Node builds the browser app. Stage 2 is the one that ships.
It starts from NVIDIA's CUDA image `nvidia/cuda:12.9.1-runtime-ubuntu24.04`. **CUDA** is
NVIDIA's way for programs to run maths on the GPU. **cuBLAS** is its matrix-maths library, and
that image contains it. Whisper's engine, CTranslate2 4.8.2, wants CUDA 12 and loads cuBLAS.
It does not use **cuDNN** (NVIDIA's neural-network-layer library): its Linux wheels are built
without it since 4.6.3. A first build on the larger `-cudnn-runtime` image showed the server
never loading it, so the plain image is used. If a later CTranslate2 needs cuDNN, Whisper's
test decode fails at startup and the server refuses to start. uv then installs Python 3.11 and
the locked dependencies (`uv.lock`), the same versions as the laptop and the Render image.

**Voices before code.** Docker caches each step ("layer"). It reruns a step only if a file that
step copied has changed. So the image fetches the four Piper voices (about 250 MB, sha256-checked
by `scripts/fetch_models.py`) after copying only the four files that script needs:
`config.toml`, `vaani/__init__.py`, `vaani/config.py` and the script itself. Only then is the
rest of `backend/` copied. A code change reuses the voice layer, and a change to the voice list
in `config.toml` refetches.

**What runs.** **Docker Compose** starts several containers from one file, with their settings.
`deploy/vultr/docker-compose.yml` starts two:
- **app**, from that image, with the GPU handed in by a "device reservation". This needs the
  NVIDIA Container Toolkit on the server.
- **caddy**, a web server.

Two **named volumes** are folders Docker keeps outside the image, so they survive rebuilds. One
holds `backend/data` (the SQLite file and lecture audio). The other holds the Hugging Face cache,
where Whisper large-v3 (about 3 GB) downloads on the first start only (`HF_HOME`). app listens on
`127.0.0.1:8000`, the server's own loopback address, so the internet cannot reach it.

**HTTPS and the WebSocket.** Caddy is a **reverse proxy**: it takes every request from the
internet and passes it to app. It also gets a free HTTPS certificate from Let's Encrypt for the
hostname in `VAANI_HOST`, and renews it. **sslip.io** is a free DNS service: the name
`203-0-113-7.sslip.io` points to the IP `203.0.113.7`, so no domain has to be bought. The live call
is a WebSocket (`/ws/session`), one long connection per call. Caddy proxies WebSockets without
extra setup. The Caddyfile only writes out a 24-hour limit and a 5-minute grace on reload, so a
config change does not cut live calls. Uploads are capped at 200 MiB, the backend's own
`[lecture] max_upload_mb` (the backend counts 1 MB as 1024 x 1024 bytes).

**Configuration.** Nothing in `config.toml` changed. `config.py` already lets any setting be
overridden by an environment variable, with `__` between levels:
`VAANI_ASR__WHISPER__DEVICE=cuda` overrides `[asr.whisper] device`. Compose sets large-v3, cuda,
float16 and the per-turn language pick. It sets two Piper syntheses at once with one thread each,
which leaves the third vCPU for the event loop and VAD. It leaves `served_personas` unset, so all
three personas are served. Secrets come from `deploy/vultr/.env` on the server only.
`VAANI_ASR__ENGINE=groq` in that file switches speech to Groq with no rebuild. The Groq code path
is untouched.

**Warm-up** needed no new code: `app.py` already loads VAD, Whisper (with one test decode on the
GPU) and every served voice before the server answers. Compose's health check waits for
`/health`.

## 4. When

At build: the browser app, Python, and the voices (cached across code changes). At first
start: the Whisper download (once per volume), then warm-up. Later starts: warm-up only. Every
request: Caddy, then app. Daily at 03:15 UTC (cron): `backup.sh`.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Plain CUDA runtime image (cuBLAS, no cuDNN) | The `-cudnn-runtime` image the faster-whisper README names | It adds 1.76 GB on disk (9.57 against 7.81 GB) for a library the server never loaded (findings, runs A and B). The only gain would be that a future CTranslate2 needing cuDNN still works, and that case fails loudly at startup anyway |
| float16 Whisper weights | int8_float16 (8-bit weights, about half the VRAM) | int8's Hinglish accuracy was never measured, and float16 fits in 8 GB (section 6) |
| Caddy | nginx plus certbot | Two programs and a renewal job to set up, and WebSocket upgrade headers written by hand. Caddy does HTTPS and WebSockets by itself |
| sslip.io hostname | A bought domain | It costs money and takes setup. DuckDNS is the free fallback if Google rejects sslip.io as a sign-in origin |
| SQLite backup API (`backup.sh`) | `cp` of `vaani.db` | The server writes while cron runs. `cp` can catch the file half-written, and the backup API cannot |

## 6. Known issues

- Measured on the laptop's RTX 5070, not the A16: about 3.9 GB of GPU memory after warm-up, of
  8 GB. The peak during a live turn plus a lecture chunk is not measured yet (runbook section 8,
  step 7).
- Not run on Vultr yet: the A16's latency, the vGPU driver version, and whether Google accepts
  an sslip.io origin are all unknown until the runbook's smoke test.
- `NVIDIA_DISABLE_REQUIRE` for a 12.x driver below 12.9 rests on NVIDIA's documented rule for
  CUDA 12. It has not been tried on a vGPU guest.
- A fractional A16 shares the chip with other customers through time-slicing, so turn latency
  may vary more than on the laptop. Not measured.
- `VAANI_TTS__PIPER__INTRA_OP_THREADS=1` was chosen for 3 vCPUs, not measured on them.
  Spend caps reset on every container restart, as on Render.

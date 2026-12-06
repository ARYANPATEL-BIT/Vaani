# Runbook: Vaani on a Vultr CPU server (4 vCPU, 8 GB, no GPU)

The CPU-only variant of [the GPU runbook](vultr-gpu.md). Silero VAD and Piper run on
the server's CPU, with all four voices and every persona. Speech to text runs on **Groq**,
because there is no GPU for Whisper. The language model stays on Groq, with Gemini as the
failover. Caddy is still the only thing the internet can reach.

- Files: `Dockerfile` (the same one Render builds, with the `PIPER_PERSONAS` build arg),
  `deploy/vultr/docker-compose.cpu.yml`. Shared with the GPU variant, unchanged:
  `deploy/vultr/Caddyfile`, `deploy/vultr/.env.example`, `deploy/vultr/backup.sh`.
- Why it is built this way: `docs/learning/backend-learning/36-vultr-cpu-deploy.md`.
- **PowerShell** = on your PC, **bash** = on the server over SSH. `203.0.113.7` stands
  for your server's IP.

**Read the GPU runbook's section 11, "Stop the bill", before you create anything.** A CPU
server is billed the same way: every hour it exists, until it is destroyed.

---

## 1. Choose the instance (Vultr console)

1. Deploy, choose **Cloud Compute** (not Cloud GPU), and a plan with **4 vCPU and 8 GB RAM**.
2. Location: India (Mumbai, Delhi or Bangalore), or Singapore. Closer means less network
   delay on every turn, and every turn now also makes a round trip to Groq.
3. Image: **Ubuntu 24.04 LTS**. No NVIDIA image or driver is needed.
4. Add your SSH public key and create the instance.
5. **Write down the hourly price shown on the deploy page.** This runbook does not state one.

## 2. The steps shared with the GPU runbook

Follow [vultr-gpu.md](vultr-gpu.md) section by section, with these changes:

| GPU runbook section | On the CPU server |
|---|---|
| 2. First login and the driver | **Skip.** There is no GPU driver. Only log in as root once. |
| 3. Non-root user, SSH and the firewall | As written. |
| 4. Docker and the NVIDIA Container Toolkit | Install **Docker only**. Skip the NVIDIA Container Toolkit and the `nvidia-smi` check. |
| 5. Get the code and create `.env` | As written, **plus** the `COMPOSE_FILE` line below. |
| 6. Google sign-in | As written. |
| 7. Start it | The same commands. The log lines to expect are in section 3 below. |
| 8. Smoke test | Steps 1 to 5. Skip 6 and 7 (they check the GPU). |
| 9. If the GPU misbehaves | Does not apply: speech is already on Groq. |
| 10. Update, logs, backups | The same commands and the same cron line for `backup.sh`. |
| 11. Stop the bill | As written. |

**The one extra line in `.env`.** The folder `deploy/vultr` holds two compose files, and
plain `docker compose` reads `docker-compose.yml`, the GPU one. In `.env`, remove the
`#` in front of this line:

    COMPOSE_FILE=docker-compose.cpu.yml

Compose reads that line from `.env` by itself, so every command in the GPU runbook, and
`backup.sh`, then use the CPU file. Check it before the first build (bash):

    cd ~/Vaani-OJT/deploy/vultr
    docker compose config --images

It must print `vaani-cpu` (and `caddy:2`). If it prints `vaani-gpu`, the line is still
commented out. A build would then fail on the missing NVIDIA GPU.

## 3. What the first start looks like

`docker compose up -d --build` builds the image from scratch: the browser app, the Python
packages and four Piper voices (about 63 MB each, each checked against its sha256 in
`config.toml`). The image is about 1.5 GB (1.54 GB as Docker reported it on a local
build). Nothing is downloaded when the container starts. In
`docker compose logs -f app`, ready means:

- `asr engine groq: whisper-large-v3, audio is sent to https://api.groq.com/openai/v1`
- one `piper ... loaded and warmed up` line per voice (4)
- uvicorn's `Application startup complete`

There is no `whisper ... on cuda` line. Note the warm-up seconds: they are this server's
real numbers. Then `docker compose ps` should show `app` as `healthy`.

## 4. Groq speech to text: what it means

- **Privacy.** Every turn's audio leaves the server and goes to Groq.
- **Groq's limits** (`backend/config.toml`, `[asr.groq]`, read from Groq's rate-limit page,
  which calls them Developer-plan base limits; your key's own limits are at
  console.groq.com/settings/limits): 20 requests a minute, 2,000 a day, 7,200 audio
  seconds an hour, 28,800 a day. Every request is billed as at least 10 s of audio.
- **Two requests per turn.** `[asr.groq] pick_language = true` sends each turn twice (one
  auto-detected, one forced to Hindi) to pick the language. So the limits above mean at
  most **10 turns a minute** and **1,000 turns a day**, for everyone together.
- **Shared with lectures.** Groq counts per organisation, so lecture transcription on
  Observe uses the same limits (`docs/learning/backend-learning/27-lecture-mode.md`).
- **Our own cap.** The server counts its own Groq speech requests and refuses more than
  200 per process (`[asr.groq] max_requests_per_process`). A turn counts 2, so that is
  **100 turns**; after that, every turn fails until the app restarts. Live language-model
  requests have their own cap of 200.
- **What a user sees.** Past our cap, or when Groq answers HTTP 429 (its limit), the turn
  has no transcript: the server sends the browser an `ASR_FAILED` error for that turn
  (`backend/vaani/asr/groq.py`, `runner.py`).

## 5. Before a demo: reset the per-process cap

The cap in section 4 counts from the moment the app process started. Before a demo,
restart the app container so the demo starts with the full 200 (bash):

    cd ~/Vaani-OJT/deploy/vultr && docker compose restart app

- It ends any live call, so do it when nobody is talking to Vaani.
- Wait until `docker compose ps` shows `app` as `healthy` again (the voices warm up first).
- It does **not** reset Groq's own limits (section 4), which Groq counts on its side.
- No rebuild and no data loss: the database is in the `vaani-data` volume.

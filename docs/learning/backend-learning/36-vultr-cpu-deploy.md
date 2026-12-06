# 36 - Vaani on a Vultr CPU server: Render's image with every voice

Branch `feat/vultr-cpu` (uncommitted). Packaging and docs only: no file under `backend/vaani/`
changed, and neither did `render.yaml` or anything the GPU variant uses except the comments in
`.env.example`. Builds on doc 24 (Render) and doc 35 (Vultr GPU). Runbook: `docs/deploy/vultr-cpu.md`.

## 1. What

A third way to run Vaani: one rented Vultr server with **no GPU** (4 vCPU, 8 GB, Ubuntu 24.04).
Silero VAD and Piper run on its CPU, with all four voices and all three personas. Speech to text
runs on Groq. Changed: `Dockerfile` gets a build argument, `PIPER_PERSONAS`, that says whose voices
to download. New: `deploy/vultr/docker-compose.cpu.yml`. Reused as they are: the GPU variant's
`Caddyfile` and `backup.sh`; `.env.example` gained one commented line.

## 2. Why

The GPU server is the only setup that meets the latency target for Hinglish (doc 35), but it costs
GPU prices. Render's free plan runs on 0.1 of a CPU and serves only the default persona (doc 24).
A small CPU server sits between them: whole cores, every persona, no laptop. Nothing about its
latency was measured: no turn has run on a Vultr CPU server yet.

## 3. How

**One image, two sizes.** A **build argument** ("build arg") is a value given to `docker build`
that the Dockerfile can read while it builds, then forgets; it is not in the running container's
settings. `Dockerfile` now declares `PIPER_PERSONAS`, default `default`. The download step passes
it to `scripts/fetch_models.py`, which fetches the Hindi and English voice of each named persona
and checks each file's sha256 against `config.toml`. Render never sets this argument, so Render
still gets the default persona's two voices. The CPU compose file passes `default tutor support`:
four voices, because `support` reuses the default persona's files.

**Voices before code.** Docker caches each build step ("layer") and reruns a step only if what it
copied changed. The download used to run after the whole `backend/` folder was copied, so any code
change downloaded the voices again. It now runs after copying only the four files the script
needs (`config.toml`, `vaani/__init__.py`, `vaani/config.py`, the script), as `Dockerfile.gpu`
already did (doc 35). For Render the result is the same image content; section 6 says how that
was checked.

**What runs.** `deploy/vultr/docker-compose.cpu.yml` is the GPU compose file without the GPU: the
same two containers (**app**, and **caddy**, the HTTPS front door), app on `127.0.0.1:8000` only,
the same health check and restart policy, and named volumes (folders Docker keeps outside the
image) for the database and Caddy's certificates. There is no model-cache volume: nothing is
downloaded at startup.

**Overriding the image.** The image's own settings (its `ENV` lines) say: Groq speech to text,
only `["default"]` served, one Piper thread. A container's environment can **replace** an image's
variable but cannot **remove** it. So compose cannot "unset" `VAANI_SERVED_PERSONAS` to mean
"every persona"; it lists all three. That list must match `PIPER_PERSONAS`: a persona listed
without its voice file stops the server at startup (`tts/piper.py` checks every voice file).

**Threads.** With speech to text on Groq, the CPU does VAD, Piper and the event loop. Compose
allows three syntheses at once (`VAANI_TTS__MAX_CONCURRENT=3`), each with one **ONNX Runtime**
thread (the library that runs Piper's neural network). That uses three cores for Piper and leaves
the fourth for the event loop, VAD and Caddy. Both values can be overridden in `.env`.

**Which compose file.** `deploy/vultr` now holds two compose files, and plain `docker compose`
reads `docker-compose.yml`, the GPU one. Compose also reads a variable `COMPOSE_FILE` from the
`.env` beside it. On the CPU server, `.env` sets `COMPOSE_FILE=docker-compose.cpu.yml`, so every
command in the GPU runbook, and `backup.sh` (which runs plain `docker compose exec`), use the CPU
file with no edits.

## 4. When

At build: the browser app, Python packages, then the four voices (reused across code changes).
At start: VAD and four voices load and warm up; no Whisper, nothing downloaded. Every turn: the
audio goes to Groq (two requests with the language pick), the reply is synthesised locally. Daily
at 03:15 UTC: `backup.sh`, as on the GPU server. Before a demo: `docker compose restart app`
resets the per-process Groq cap (runbook section 5).

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| A build arg on Render's `Dockerfile` | A third file, `Dockerfile.cpu` | Two CPU Dockerfiles that must stay identical except for one line; a fix to one would be missed in the other |
| The arg is a list of persona names | A yes/no arg such as `ALL_VOICES=true` | It needs a shell `if` in the Dockerfile and a special value, and does not line up with the persona list compose already has to write |
| Groq speech to text | CPU Whisper (`small`, int8) inside the image | No audio would leave the server, but `small` cannot transcribe Hinglish (`docs/spikes/asr-hinglish.md`), and it would share the 4 vCPUs with Piper |
| Three syntheses, one thread each | Two syntheses, two threads each | One synthesis might be faster, but with two running all four cores are busy and VAD and the event loop must wait. Neither was measured |
| `COMPOSE_FILE` in `.env` | `-f docker-compose.cpu.yml` on every command, and in `backup.sh` | Easy to forget once; then compose reads the GPU file, and `backup.sh` would need a change |
| A complete, separate compose file | Compose `extends` to reuse the GPU file's Caddy block | Less copying, but a reader would need two files open to know what runs |

## 6. Known issues

- Not run on Vultr: warm-up time, the thread split and turn latency (Groq from Vultr's network)
  are unmeasured. The 2-minute health-check grace is a guess.
- Groq caps everyone together: 20 requests a minute, 2,000 a day, and a turn is two requests, so
  10 turns a minute (`config.toml` `[asr.groq]`). Our own cap is 200 requests, 100 turns, per
  process; it resets only on restart.
- Adding a persona needs both lists in the compose file updated; one forgotten means a startup
  failure or a persona silently not served.
- Checked locally, from a clean copy of HEAD: the old and new `Dockerfile` (no build arg) gave
  images with the same settings (environment, command, user, folder), the same two voices and the
  same 4,782 files with the same owners and permissions. The one difference is uv's install
  timestamp in `vaani-0.1.0.dist-info/uv_cache.json` (and that file's hash in `RECORD`). The CPU
  image (all four voices, hashes checked) is 1.54 GB as Docker reports it. Not started locally.
- Those builds needed a scratch-only patch to the frontend: `dev`'s `ReportScreen.jsx` imports two
  names `config.js` does not export, so `npm run build` fails on `dev`. Fixed separately (frontend
  doc 33); without that fix, Render and both Vultr builds fail.

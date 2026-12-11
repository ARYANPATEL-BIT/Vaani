# Vaani: the whole system, as it is on `dev`

This file describes the code on `dev` as it is today (after
`feat/database`, `fix/frontend-demo`, `fix/cut-turn-race`, `feat/guardrails`, `feat/reply-language`, `feat/google-auth`, `feat/frontend-auth`, `feat/render-deploy`, `feat/lecture-mode-core`, `feat/lecture-quality`, `feat/observe-analysis`, `feat/observe-ui`, `feat/notes-history`, `feat/observe-trust`, `feat/vultr-gpu` and `feat/vultr-cpu`). It is built from the code, not from older learning
documents. If this file and the code disagree, the code is right and this file
needs fixing. Every PR that changes the flow, the stack or the database updates
this file in the same PR.

## a. The project in 5 lines

1. Vaani is a voice agent: you speak Hindi, English or a mix of both (Hinglish) in a browser and it answers out loud.
2. The browser streams the microphone to a Python server over one WebSocket (a connection that stays open so both sides can send at any time). Only Google accounts on the server's allowlist can sign in and open it (section c, step 0b).
3. The server detects speech, decides when you have finished, transcribes it, asks a hosted language model for a reply and speaks the reply with a local voice.
4. You can interrupt it (barge-in): once 200 ms of your speech is heard over it, it goes silent and listens to you. In push-to-talk mode (section d2) you press "speak" and "stop" instead, and a press interrupts it.
5. Every session and turn is recorded in a SQLite file (section f), for latency statistics and, since `feat/notes-history`, for the signed-in user's history page (section d6: a past conversation read as a chat, or deleted); nothing reads it back into a live conversation. Phase 2's voice studio is built (section d3): you enrol your own voice and get a typed script back as audio in it, from a second server process; the lip-synced video is not built.
6. Lecture mode, called **Vaani Observe** in docs and user-facing text (the code keeps the `lectures` names), is built (section d4): upload a lecture recording, and the server transcribes it with timestamps and reports, against the lecture's plan (topics, each with an optional "today's scope"), audience and expectations, what code measured (late start, minutes and share per topic, a timeline of speech and pauses, questions and how each was handled, dead time and raised voice) and, apart from that and marked as AI, a class summary (per topic the concepts covered, not covered or planned for later; topics taught outside the plan; the Q&A with the teacher's own answers) and feedback for the educator, from three model stages. It downloads as Markdown or prints to two PDFs: study notes for students and an educator review. The agent never speaks in it. Its browser page is built too (`/lecture`, section d4).

## b. The stack

| Component | Library or model | What it does | Why this one | One alternative and why not |
|---|---|---|---|---|
| WebSocket server | FastAPI on uvicorn (`backend/vaani/app.py`, `gateway.py`) | Serves `/ws/session` and `/health`; one coroutine owns each connection. When `frontend/dist` exists (the Docker image, feat/render-deploy) it also serves the built browser app at `/`, every unknown non-API path answered with `index.html` (`_serve_frontend`) | Async, so one process can read audio from many sockets while it waits on the network | Flask: synchronous, a poor fit for long-lived real-time sockets |
| Voice activity detection (VAD) | Silero VAD v6.2.3, ONNX file run with onnxruntime on CPU (`vad.py`) | Says, for each 20 ms frame, whether it holds speech, and turns that into `speech_started` / `speech_ended` | A small neural model, accurate on noise, no PyTorch needed | WebRTC VAD: fast, but marks much noise and music as speech |
| Endpointing | Our own rule, counted in frames (`endpoint.py`) | Decides the user's turn is over after 700 ms of silence following `speech_ended` | No timers and no I/O, so it is exact in tests and safe in the hot path | Semantic endpointing (a model reads the words): needs a transcript first and usually a network call, which is banned in the endpointing hot path |
| Push-to-talk turns (protocol v0.9) | Our own press buffer (`ptt.py`), used instead of endpointing when `session.start` says `"mode": "ptt"` | Keeps the frames between `ptt.start` and `ptt.end` and counts the voiced ones, so an empty press is dropped before Whisper | No wait at all: the stop press ends the turn | Drive the `Endpointer` with fake events: three special cases inside endpointing (ignore VAD's own end, no pre-roll, the cap's reopen) |
| Speech recognition (ASR) | faster-whisper (Whisper weights on CTranslate2); committed default `small` / `cpu` / `int8` (`asr/whisper.py`). Second engine (feat/groq-stt): Groq's hosted `whisper-large-v3` (`asr/groq.py`), chosen by `[asr].engine` | Turns each finished utterance into text, on its own thread pool; or uploads it to Groq, for a machine with no GPU | Several times faster than the original Whisper and needs no PyTorch | The original PyTorch Whisper: slower and pulls in PyTorch |
| LLM providers | Groq `openai/gpt-oss-20b`, Gemini `gemini-3.5-flash-lite`, and (feat/provider-chain) Cerebras and OpenRouter through one OpenAI-compatible provider (`providers/openai_compat.py`), all over REST with httpx (`providers/`). One chain per job (`[chains]` in `config.toml`, `providers/chains.py`): talk, judge, planner, scoring, Observe analysis | Streams the reply text; moves to the next entry only before the first word, when one is skipped (daily budget, Retry-After) or fails over | Plain HTTP lets us close the stream ourselves on a barge-in; vendors stay config values | The vendors' Python SDKs: they hide the HTTP stream, so we could not be sure a cancel closes the connection |
| Daily request budgets (feat/provider-chain) | Our own counter per provider and model (`providers/budget.py`), persisted in SQLite (`provider_usage`, schema v11) through the one writer; caps in `[budget.caps]`; `python -m vaani.usage` prints them | Skips a chain entry from 90% of its free-tier daily cap until its reset (midnight Pacific for Gemini, UTC for the rest), and an entry inside a 429's Retry-After | Counting before sending costs microseconds (`docs/findings/provider-chain/chain_overhead_20261210.txt`); a 429 costs a round trip on every call once the cap is hit | Waiting for the vendor's 429 each time: every call past the cap would add a failed request before the failover |
| Clock line (feat/guardrails) | Python's `zoneinfo` with the `tzdata` package (`persona.py`, `reply.py`, `[llm].timezone`) | Gives the model the current date and time, as one line at the end of the system prompt | A named IANA zone follows any daylight-saving rule by itself; `tzdata` supplies the zone database Windows lacks | A fixed UTC offset (+05:30) in config: no dependency, but wrong twice a year for any zone with daylight saving, and it prints no zone name |
| Chunking | Our own clause chunker (`chunker.py`) | Cuts the streaming reply into pieces to speak: the first piece at the earliest sentence or clause end, later ones at sentence ends | Speech starts while the model is still writing | Cut by time ("no token for N ms"): a model pauses mid-sentence for its own reasons and the cut would split a phrase |
| Speech synthesis (TTS) | Piper (espeak-ng plus a VITS network on onnxruntime), local CPU (`tts/piper.py`, `speaker.py`) | Turns each chunk into audio, on a shared thread pool | Local: no network round trip and no per-call cost on every chunk | A hosted voice (ElevenLabs, Sarvam): adds a network hop and a cost to every chunk |
| Voices | Piper voices from a pinned `piper-voices` revision; per persona, one Hindi and one English (`[tts.piper.voices]` in `config.toml`, `language.py`). Only the personas in `served_personas` (default: all) load their voices, about 100 MB of RAM each (feat/render-deploy) | The reply's first chunk picks the voice by script: any Devanagari is Hindi, none is English; the voice is then kept for the whole reply. In a session that forces a reply language (protocol v0.10) that language picks the voice instead, whatever the script | The script is what the voice has to read; checking it costs nothing | One multilingual voice (XTTS): a larger model meant for cloning, never measured on the reply path |
| Frontend audio capture | Web Audio `AudioWorklet` (`frontend/public/audio-processor.js`, `src/hooks/useAudioCapture.js`) | Takes the mic at 16 kHz, builds 20 ms frames of 16-bit PCM, sends them as binary WebSocket messages | Runs on the audio thread, so UI work cannot drop audio | `ScriptProcessorNode`: runs on the main UI thread, drops frames under load, and is deprecated |
| Frontend push-to-talk (fix/frontend-demo) | Our own press state machine (`src/ptt/pttPress.js`) and the Studio dock's Talk/Stop button (`src/talk/StudioDock.jsx`, feat/landing-on-air), driven by `useAudioCapture.js` | Mode switch before connect; Talk/Stop button (click to toggle) and hold-Space; frames sent only during a press; `ptt.end` only after the worklet's last frame (or after `PTT_END_FALLBACK_MS`, 300 ms, `src/config.js`) | The worklet's port keeps message order, so its end marker proves every frame of the press was sent | A fixed delay before `ptt.end`: too short cuts the last syllable, too long adds wait to every turn |
| Frontend flushed-turn filter (fix/frontend-demo) | Our own set of flushed `turn_id`s (`src/turnState/turnFilter.js`) | Drops audio frames, `audio.start`/`audio.end` and `agent.text`/`agent.done` of a flushed turn before the page sees them | Frames carry no `turn_id`, so they are matched to the latest `audio.start`'s turn | One true/false flag (the old code): any `audio.start` cleared it, so an old turn could not be told from a new one |
| Frontend playback | Web Audio scheduling on the `AudioContext` clock (`src/hooks/usePlaybackQueue.js`) | Plays each received frame right after the previous one, at the rate `audio.start` declared | The audio clock is steady whatever JavaScript is doing, so there are no gaps | `setTimeout` timers: fire late when the page is busy, which makes audible gaps |
| Voice studio server (feat/voice-studio, STUDIO API v0.1) | Its own FastAPI app and uv project, `studio/voice_studio/`, on `127.0.0.1:8100`, reached through Vite's `/studio` proxy | Enrols a voice and turns a script into a WAV in it (section d3). Checks the backend's `vaani_session` cookie with the backend's own `read_cookie` and secret: `studio/` depends on `backend/` as an editable package | A separate process keeps torch and Chatterbox (about 3.3 GB of GPU memory, `docs/findings/voice-studio/notes_20261126.txt`) out of `backend/uv.lock`, the Render image and the voice agent's memory | Routes inside the backend: torch in the backend's lock and image, and a GPU out-of-memory inside the agent's own process |
| Voice cloning | Chatterbox Multilingual v3 (Resemble AI, MIT), `chatterbox-tts` pinned to GitHub commit `ab55923` (v3 is not on PyPI), weights `ResembleAI/chatterbox` at a pinned revision, torch 2.8.0 cu128 (`studio/voice_studio/model.py`) | One model speaks Hindi and English in the enrolled voice, one sentence at a time; loaded on the first generate; every output carries the Perth watermark. CPU in committed config, GPU by `VAANI_STUDIO__DEVICE=cuda` | MIT code and weights, both languages in one model, a built-in watermark (`backend-learning/25-voice-studio.md`) | XTTS-v2: faster on the GPU in the spike (RTF 0.29, `docs/findings/voice-cloning/xtts_cuda_clip_a_take1_run_20261121-211638.txt`), but a non-commercial licence (CPML), and it failed 2 of 11 spike clips |
| Enrolment checks (ETH-1 to ETH-3) | Our own (`studio/voice_studio/enrol.py`, `audio_checks.py`, `verify.py`); the challenge is heard by the backend's `WhisperRecognizer` given `small` / CPU; the speaker match uses Chatterbox's own voice encoder on CPU | Consent text, a live random 5-word phrase, a 10 to 30 s sample, SNR of at least 20 dB on both recordings, 4 of 5 phrase words heard, speaker cosine of at least 0.75 (`docs/findings/voice-studio/calibration_20261126-151301.txt`) | A downloaded clip of someone else fails: it cannot contain words drawn after it was made, and the live reading is a different voice | A separate speaker model (SpeechBrain ECAPA, the spike's scorer): one more dependency and download for the same job |
| Frontend voice studio (feat/voice-studio) | `/voice`, "Voice studio" in the sidebar (`src/voice/VoiceStudioPage.jsx`, `EnrolPanel.jsx`, `GeneratePanel.jsx`, `useMicRecorder.js`, `src/api/studioApi.js`) | Consent checkbox, record or upload the sample, record the challenge; then generate, play, download, delete. The route loader asks `GET /studio/voice` first. The mic opens with auto gain, noise suppression and echo cancellation OFF. Replaces the four `/enrol` pages, which called `/api/enrol/*` routes that never existed | `MediaRecorder` makes the file; the studio decodes WebM, M4A, MP3 and WAV with PyAV | Keep the `/enrol` pages and serve their routes: their flow (spoken consent, a fixed phrase, 30 to 60 s, an approve step) has no live random phrase and no upload, so every page needed rewriting anyway |
| Frontend layout (feat/enrol-verify-ui) | Plain CSS media queries (`src/components/AppLayout.css`, a 640 px block in each page's CSS) | For the voice studio and loopback pages (not `/talk`, which has its own layout, next row): over 1100 px a 230 px sidebar; 641 to 1100 px a 68 px icon rail; 640 px and under the same sidebar becomes a bottom bar with 44 px targets. The sidebar shows Conversation (links to `/talk`), Voice studio (`/voice`) and History (disabled); other items carry `hidden: true` in `Sidebar.jsx` | One component and one set of theme tokens for every width, so dark mode and the nav list cannot drift apart | A second, phone-only nav component: duplicates the item list and the theme toggle |
| Database | SQLite 3.45 through Python's standard `sqlite3`, raw SQL, WAL mode (`backend/vaani/db.py`, `schema.sql`, `turn_log.py`) | Records one row per session and one per turn (text, outcome, provider, five timings); never audio, never read back into a conversation. One writer thread owns the connection; the event loop only queues rows. `scripts/turn_stats.py` prints count, p50 and p95 per stage | A single file inside our own process: no server, no new dependency | PostgreSQL: a server to install and run, and a driver dependency, for a few rows a minute on one machine |
| Frontend routes and landing page (landing page work, feat/profiles-ui) | React Router's `createBrowserRouter` (`frontend/src/router.jsx`); the landing page is plain React, canvas and CSS in `frontend/src/landing/` | `/` is the public landing page, with no sidebar; the voice app is at `/talk`; `/login` is the sign-in page (`src/login/`, feat/login-page), also with its own layout; `/loopback` and `/voice` sit in the sidebar layout; lecture mode, called "Observe" on screen, is at `/observe` (feat/lecture-mode-ui; moved from `/lecture` in feat/sign-and-text-input, frontend-learning/29) with the same "On Air" shell as `/talk` (`src/talk/OnAirShell.jsx`: the icon rail `RailNav.jsx` with Talk, Observe and History, the paper or ink colours of `useInkMode.js`); `/lecture` is now only a redirect: its loader sends the visitor to `/observe` with the same query string (`src/lecture/observeRedirect.js`). The paths are `OBSERVE_PATH` and `OLD_LECTURE_PATH` in `src/config.js`; the folder `src/lecture/`, its file names and the API `/api/lectures` keep the word "lecture". The same Paper / Ink switch (`useInkMode.js`, saved as `vaani-theme`) is also in the headers of `/` and `/login`. `/talk`, `/observe` and the sidebar layout each have a route loader, the sign-in gate (`src/login/requireSignIn.js`, feat/frontend-auth), that asks `GET /auth/me` before the page is drawn and sends a 401 to `/login`; `/` and `/login` are public. The landing page never asks for the mic and never opens a WebSocket: its demo card is a scripted loop and every button links to `/talk` | The landing route is `lazy`, so its code, CSS and self-hosted fonts are a separate download and `/talk` does not fetch them (`docs/findings/landing-page/landing_perf_20261114.md`) | Keep the app at `/` and put the landing page at `/welcome`: no links to move, but a visitor to the site's address never sees it |
| Sign-in (feat/google-auth, protocol v0.11) | google-auth 2.62.2 (with `requests`) checks Google ID tokens, only in `backend/vaani/auth.py`; our own HMAC-SHA256 cookie (standard `hmac`); FastAPI's `CORSMiddleware` (`app.py`) | `POST /auth/google` checks the token (on a worker thread), `email_verified` and `[auth] allowed_emails`, then sets the `vaani_session` cookie (`HttpOnly`, `SameSite=Lax`, 7 days). `/ws/session` refuses the handshake (HTTP 403) without an allowed `Origin` and a valid cookie. `[auth] enabled = false` turns all of it off. In the browser (feat/login-page): `/login` loads Google Identity Services (Google's own button) with a plain `<script>` tag, no npm package, and sends the ID token to `POST /auth/google`; the client ID comes from `VITE_GOOGLE_CLIENT_ID` (`src/config.js`). Since feat/frontend-auth the page and the API are one origin: the browser calls relative URLs (`src/api/authApi.js`, `sessionSocketUrl()` in `src/config.js`) and Vite's dev-server proxy (`frontend/vite.config.js`) forwards `/auth`, `/health` and `/ws` to the backend, so the cookie needs no CORS and works through a Cloudflare tunnel | Google checks who the person is, so we store no passwords; the signed cookie needs no sessions table; the allowlist keeps the free LLM quota for chosen users (`backend-learning/22-google-auth.md`) | A JWT in `localStorage`: readable by any script in the page, and a browser WebSocket cannot carry it in a header |
| Lecture mode (feat/lecture-mode-core, LECTURE API v0.2) | Our own FastAPI router, worker and analysis (`backend/vaani/lectures/`); PyAV (already installed by faster-whisper) decodes uploads; the analysis model is `[chains].observe_analysis` (Gemini, then Groq, then OpenRouter; feat/provider-chain) | Decodes webm/opus, wav, mp3 or m4a to 16 kHz mono, cuts it into chunks at pauses Silero VAD finds (30 to 45 s; feat/lecture-quality), transcribes them one at a time in the background with the configured recogniser's new `transcribe_segments`, then asks the model which topic each segment is and which segments are questions, and (feat/observe-analysis, feat/observe-ui) to judge each topic's concepts; every minute and timing, and the needs-more-time rule, is computed in code | HTTP chunks survive a dropped network and can be retried; plain code for every number means the model cannot get a sum wrong | One request with the whole transcript: over Groq's 8,000 tokens a minute, and the model would have to do the arithmetic (`backend-learning/27-lecture-mode.md`) |
| Delivery metrics (feat/observe-trust) | Our own YIN pitch tracker in numpy (`backend/vaani/lectures/pitch.py`; numpy is already installed with faster-whisper), words a minute and loudness spread (`lectures/delivery.py`) | Per segment, while its chunk is transcribed: pace, loudness spread and pitch spread, stored with the segment (schema v7); the report's "Delivery (measured)" sums them up in code: pace overall and per topic, monotone and low-energy stretches, factual sentences | No new dependency, about 100 lines, and validated before use on tones, synthetic vowels and the synthetic lecture (`docs/findings/lecture-mode/pitch_validation_20261206.txt`, learning doc 34) | librosa's pYIN: a better-studied tracker, but a large new dependency (scipy, numba, soundfile) for one number per segment |
| Testing | pytest with fakes for ASR, TTS and HTTP (`backend/tests/`); real Whisper only under `pytest -m slow`; frontend: plain Node test scripts (`npm test`) | Checks every stage without models, keys or network | The default run is fast and needs nothing downloaded | Real models in every test: a few hundred MB of download and seconds of CPU per test |
| CI | GitHub Actions: ruff and pytest on every PR into `dev` or `main` (`.github/workflows/ci.yml`), slow ASR tests in `asr-slow.yml` | Installs the exact locked versions (`uv sync --frozen`), fetches the default persona's voices, lints, tests | Every PR is checked the same way on a clean machine | Slow ASR tests in every PR: they run only when ASR code, config or dependencies change, because of the model download and CPU time |
| Deployment (feat/render-deploy) | One Docker image (`Dockerfile` at the repo root: a Node stage builds `frontend/dist`, a Python stage installs the backend with uv from `uv.lock` and, before copying the backend code, downloads the voices of the personas in the `PIPER_PERSONAS` build arg, sha256-checked; its default `default` gives Render the default persona's two voices) as one free Render web service (`render.yaml`) | The image fixes Groq speech to text, `served_personas = ["default"]` and one ONNX Runtime thread for Piper; Render supplies the secrets and `PORT`; FastAPI serves the page and the API from one origin, so the cookie and the WebSocket need no CORS | Runs with the laptop off, for free; one origin means no second service and no proxy | Two services (a static site plus the API): two origins, so the `SameSite=Lax` cookie and the WebSocket `Origin` check would need cross-site handling, and two things to deploy |
| Deployment, GPU server (feat/vultr-gpu) | A second image, `Dockerfile.gpu` (the same Node stage; the Python stage on `nvidia/cuda:12.9.1-runtime-ubuntu24.04`, which has cuBLAS and no cuDNN because CTranslate2 4.8.2 never loads it, uv's CPython 3.11, every persona's voices fetched before the backend code is copied), run by `deploy/vultr/docker-compose.yml` with Caddy (`deploy/vultr/Caddyfile`) on one Vultr A16 8 GB server; runbook `docs/deploy/vultr-gpu.md` | Compose's environment sets Whisper large-v3 on cuda/float16 with the language pick, one Piper thread per synthesis, every persona; secrets from the server's `deploy/vultr/.env`; `VAANI_ASR__ENGINE=groq` there switches to Groq speech to text without a rebuild. Named volumes keep the SQLite file and the Whisper download across rebuilds; the app listens on 127.0.0.1 only and Caddy is the public HTTPS entry | The whole speech stack local on a GPU, the only setup that meets the latency target for Hinglish, without the laptop | Whisper on Groq as on Render: every turn's audio leaves the server, and Groq's free tier allows 20 requests a minute |
| Deployment, CPU server (feat/vultr-cpu) | The Render `Dockerfile`, built with `PIPER_PERSONAS="default tutor support"` (all four voices), run by `deploy/vultr/docker-compose.cpu.yml` with the same Caddy, `.env.example` and `backup.sh` on one Vultr 4 vCPU 8 GB CPU server; runbook `docs/deploy/vultr-cpu.md` | Compose sets Groq speech to text, `VAANI_SERVED_PERSONAS` to every persona (the image says `["default"]`), three syntheses at once with one Piper thread each; `COMPOSE_FILE=docker-compose.cpu.yml` in the server's `.env` makes plain `docker compose` and `backup.sh` use this file. One named volume for the SQLite file, two for Caddy; the app listens on 127.0.0.1 only | Every persona with the laptop off and without a GPU server; the image is Render's, so there is no third Dockerfile to keep in step | A CPU Whisper (`small`, int8) in the image: no audio leaves the server, but each turn's transcription would run on the same 4 vCPUs as Piper, not measured there |

There is no CI job for the frontend.

## c. One turn, end to end

From the user's voice in the mic to the agent's voice in the speaker. "Turn"
means one user utterance; its `turn_id` is made when speech starts, and the
transcript, the reply text and the reply audio all carry it.

0. **Server start.** File: `backend/vaani/app.py`. What: loads the Silero model (checks its sha256), loads and warms up Whisper (or, with `[asr].engine = "groq"`, never imports faster-whisper and only checks that `VAANI_GROQ_API_KEY` is set and partials are off, `asr/__init__.py`), builds the provider chain (refuses to start if a listed provider has no API key) loads every persona's two Piper voices, and opens the SQLite database (`db.py`): a file that cannot be opened stops the server, naming `[db].enabled = false`; then starts the one database writer thread. When: once, when the server starts; every session shares these. Database query (`db.py`, `open_db`): `PRAGMA journal_mode = WAL`, `PRAGMA foreign_keys = ON`, `PRAGMA user_version` (must be 0 to 9), then every migration script above the file's version (feat/lecture-mode-core): `vaani/schema.sql` for a new file (`CREATE TABLE IF NOT EXISTS sessions (...)`, `CREATE TABLE IF NOT EXISTS turns (...)`, `CREATE INDEX IF NOT EXISTS turns_by_session ON turns(session_id)`, `PRAGMA user_version = 1`), then `vaani/schema_v2.sql` (section f), which ends `PRAGMA user_version = 2`. With `[lecture].enabled` and `[db].enabled` the lecture router is mounted, and at startup the lecture worker re-queues every chunk still `queued` (section d4). Before all of that, with `[auth] enabled = true`, `check_settings` (`auth.py`) refuses to start if `VAANI_AUTH__GOOGLE_CLIENT_ID` or `VAANI_AUTH__SESSION_SECRET` is missing (or the secret is under 32 characters), or the allowlist or origin list is empty, naming the variable, never its value.
0b. **Sign in.** Files: `backend/vaani/auth.py` (`google_sign_in`, `verify_google`, `sign_cookie`), `app.py` (CORS). What: the browser posts the ID token Google's button gave it to `POST /auth/google`. The route refuses an `Origin` not in `[auth] allowed_origins` (`AUTH_BAD_ORIGIN`); checks the token with google-auth on a worker thread (`asyncio.to_thread`: google-auth downloads Google's certificates on every call, with our 5 s timeout), giving `AUTH_INVALID_TOKEN` (401) or `AUTH_UNAVAILABLE` (503); requires `email_verified` (`AUTH_EMAIL_UNVERIFIED`) and the lowercased email in `[auth] allowed_emails` (`AUTH_NOT_ALLOWED`); then sets the `vaani_session` cookie: `sub|email|expiry|name`, base64url, plus an HMAC-SHA256 under the session secret. `GET /auth/me` returns `{email, name}` or 401 `AUTH_REQUIRED`; `POST /auth/logout` clears the cookie. Browser side (feat/login-page): `/login` (`frontend/src/login/LoginPage.jsx`) first asks `GET /auth/me` and goes on to `/talk` if already in (or if auth is off: `{email: null}`); otherwise it shows Google's button (`GoogleButton.jsx`), posts the token it gets, and turns the answer into a view (`loginState.js`: onair, refused or error). On air, it opens `/talk` after 1.5 s (`LOGIN_ONAIR_HOLD_MS`). Before `/talk` or any sidebar page is drawn, the gate (`frontend/src/login/requireSignIn.js`, a React Router loader wired in `src/router.jsx`) asks `GET /auth/me`: 401 sends the visitor to `/login`; a user, or nulls when auth is off, is handed to the page; no answer within 5 s (`AUTH_CHECK_TIMEOUT_MS`), or a 5xx, lets the visitor in as nobody. The sidebar, the `/talk` rail and the phone sheet show that user's name and initial ("Operator" when auth is off) and a Sign out that posts `/auth/logout`, then opens `/login`; with auth off there is no Sign out. The public landing page's header (`frontend/src/landing/HeaderAuth.jsx`, from `Hero.jsx`'s own `GET /auth/me`) shows the first name and a Log out button when signed in (Log out posts `/auth/logout`, asks `/auth/me` again and stays on `/`), nothing when auth is off, and a Sign in link for anything else, a 401, a 5xx, the dev proxy's 502 or no answer within 5 s (fix/language-and-login; before, only a 401 showed it). If the `/ws/session` handshake fails before the socket opens, `useAudioCapture.js` asks `/auth/me`: 401 opens `/login`, anything else shows the usual connection error. When: before the first session, then about once every `cookie_days` (7). Database query: none.
1. **Connect.** File: `frontend/src/hooks/useAudioCapture.js`, called from `src/pages/ConversationPage.jsx`. What: asks for the mic with echo cancellation, noise suppression and auto gain on, opens an `AudioContext` at 16 kHz, loads the worklet, opens the WebSocket to `/ws/session` and sends `session.start` with the persona, the input mode chosen in the page's mode picker (`vad` or `ptt`), the reply language chosen in its "Reply" picker (`any`, `en` or `hi`, protocol v0.10; the message is built by `buildSessionStart` in `src/turnState/turnContracts.js`) and the audio format. The UI then follows the mode and the reply language `session.started` confirms. The mic part (permission, `AudioContext`, worklet) is built and taken apart by `src/hooks/micGraph.js` (feat/sign-and-text-input), so a session can also open without it: see section d5 step 0a. When: the user clicks Talk on the conversation page (`/talk`; the landing page at `/` links there). Database query: none.
2. **Session start.** File: `backend/vaani/gateway.py`. What: before accepting the socket, `handshake_refusal` (`auth.py`) checks the `Origin` header is in `[auth] allowed_origins` and the `vaani_session` cookie is signed, unexpired and for an email still on the allowlist; if not, the gateway closes before `accept()`, uvicorn answers HTTP 403 and no socket opens (protocol v0.11; 0.017 ms p50, `docs/findings/google-auth/handshake_20261116.txt`). Then it checks the audio format matches `config.toml`, the persona is a key of `[personas]`, and it is one this server serves (`served_personas`; otherwise `PERSONA_NOT_SERVED`, protocol v0.12, and no session starts) (an unknown `mode` or `reply_language` already failed validation in `protocol.py`: `BAD_MESSAGE`), then creates the `Session` (`session.py`, which keeps the mode and the reply language for the whole session), its `Telemetry` and its `TurnPipeline` (`turns.py`) with the persona's voices and its `TurnLog` (`turn_log.py`), and replies `session.started`, which echoes the mode and the reply language. A second `session.start` gets the same `session.started` and changes nothing. When: once per connection. Database query (queued by `TurnLog.__init__`, `turn_log.py`; run by the writer thread): `INSERT INTO sessions (id, started_at, persona, mode) VALUES (:id, :started_at, :persona, :mode)`.
3. **Capture.** File: `frontend/public/audio-processor.js`, then `useAudioCapture.js`. What: the worklet collects samples into 320-sample frames, converts them to 16-bit little-endian PCM (640 bytes) and hands each to the page, which sends it as a binary message. When: every 20 ms, from `session.started` until disconnect. Database query: none.
4. **Ingest.** File: `gateway.py`. What: checks a session exists and the frame is exactly the size config implies, counts it and passes it to `TurnPipeline.on_frame`. When: every frame. Database query: none.
5. **VAD.** File: `vad.py`, called from `turns.py`. What: converts the frame to floats, runs Silero each time 512 samples have built up, and applies hysteresis: 4 speech frames in a row give `speech_started`, 10 silent frames give `speech_ended`. When: every frame, on the event loop. Database query: none.
6. **Turn opens.** Files: `endpoint.py`, `turns.py`, `session.py`, `turn_state.py`. What: on `speech_started` while the agent is idle, the endpointer opens an utterance (with 300 ms of audio from before speech began, so the first syllable is kept), the session makes a new `turn_id`, and the state machine moves to `listening` and sends `turn.state`. When: the first frame VAD calls speech. Database query: none.
7. **Endpointing.** File: `endpoint.py`, then `turns.py`. What: after `speech_ended` it waits 700 ms of silence, counted in frames; speech resuming cancels the wait. Too little voiced audio is discarded as a cough; 30 s forces an end. When the turn ends, `turns.py` records the `turn_ended` and `speech_end` spans (`speech_end` is when VAD's `speech_ended` fired: the start of the row's two end-to-end timings), moves to `thinking` and asks ASR for the final transcript. When: every frame while an utterance is open. Database query: none.
8. **Transcription.** Files: `asr/runner.py`, `asr/whisper.py` or `asr/groq.py`. What: the runner queues the job and a background task runs it; Whisper decodes on its own thread pool (forced to Hindi, with a romanized Hinglish prompt, one decode, no retries). With `[asr.whisper] pick_language` on (off in committed config, on for large-v3 on a GPU through `backend/.env`), `detect_language` runs first and the decode is forced to English when English's probability is at least `english_min_prob` (0.5), else to Hindi (fix/language-and-login, `backend-learning/26-language-follow-and-guard.md`). With `[asr].engine = "groq"` the turn's audio is wrapped as a WAV in memory and uploaded to Groq's `/audio/transcriptions` with the same prompt; with `[asr.groq] pick_language` (on in committed config) TWO requests go at once, one auto-detected and one forced to Hindi, and the auto text is kept only if Groq says it heard English (both counted against `[asr.groq].max_requests_per_process` before either is sent; `asyncio.TaskGroup` cancels the other if one fails); a cancel aborts the uploads at once (`backend-learning/23-groq-stt.md`). It sends `transcript.final`, or `ASR_FAILED` after `timeout_s`, and hands the text, and the language it picked (`Transcript.picked`: `en`, `hi`, or none when forced), back to `turns.py`. Partial transcripts are off in config. When: right after the turn ends, off the frame loop. Database query: none.
9. **Reply starts.** Files: `turns.py`, `reply.py`. What: joins any words carried from an interrupted turn (section d) with the new transcript and starts a background reply with its own cancellation token (an `asyncio.Event` that a barge-in sets), passing on the language the ASR picked. When: as soon as the transcript arrives. Database query: none.
10. **Guardrail and prompt.** File: `persona.py`, called from `reply.py`. What: checks the raw transcript against the `[guardrail]` patterns (a match sends `INPUT_REJECTED` and goes idle), then builds the request: persona system prompt, the session's history, this transcript. `reply.py` reads the clock once per reply (`datetime.now` in the `[llm].timezone` zone, `Asia/Kolkata`) and `persona.assemble` adds one **clock line** at the end of the system prompt: "Current date and time (Asia/Kolkata): Wednesday, 14 October 2026, 15:23." The persona text before it is the same on every turn; only that line changes. In a session started with `reply_language` `en` or `hi` (protocol v0.10), `assemble` adds one more line after the clock line, last of all: "Reply language: English (Latin script)." or "Reply language: Hindi (Devanagari script)." (`REPLY_LANGUAGE_LINES`, `persona.py`); `any` adds nothing. Then a per-turn **reply-language note** goes after this turn's words only (fix/language-and-login; `[reply_language.reminders]`, chosen by `language.turn_language`): the forced language if the session has one, else the language the ASR picked: `en`, `hi`, or `hinglish` for a picked-Hindi turn with Latin words in it; nothing picked, no note. The hi and hinglish notes ask for every English word, name, brand, abbreviation and formula in Devanagari and no code. History keeps the words as spoken, without the note. The prompts (`[personas]` in `config.toml`, all rules written in English) tell the model: reply in the user's language, an English message always in English, unless a "Reply language" line ends the prompt or a "(Reply language for this message" note follows the message, which overrides every language rule (feat/reply-language, `backend-learning/21-reply-language.md`); a Hindi or Hinglish reply entirely in Devanagari, abbreviations and brand names included; its own gender for its own verbs, and आप with masculine plural forms for the user; it has no tools (it never says it sent, set or booked anything, and offers a message's text instead); the date and time come only from the clock line, named by its words ("Current date and time"), since it is not the last line when a reply-language line follows; weather, news and prices are refused (feat/guardrails, `backend-learning/20-guardrails.md`). When: once per reply, before any network call. Database query: none.
11. **Language model.** Files: `providers/chains.py` (builds `[chains].talk` at startup), `chain.py`, `budget.py`, `gemini.py`, `groq.py`, `openai_compat.py`, `streaming.py`, `spend.py`. What: the request cap is checked before each paid request; the talk chain streams from Groq, then Gemini and Cerebras (no OpenRouter: too slow to a first token), moving on only before the first word: when an entry is skipped (its daily budget at 90%, or a 429's Retry-After; nothing is sent) or fails over (429, 413, timeout, 5xx). Every request is counted per provider and model (`budget.py`, one queued write). When every entry is skipped or failed, `reply.py` makes the busy line (`[reply_language.busy]`) the reply: `agent.text`, audio, `agent.done`, idle, not kept in history, the turn row `failed`. A Gemini error event that arrives after the 200 headers (a late 503) raises the same typed error as an HTTP 503 (fix/pre-demo): after the first word that is `LLM_FAILED`, never a failover, so no word is spoken twice; before it, a failover. Gemini logs one info line per call: `finishReason` and token counts, never the text. Talk sends no `json_schema`, so its request is unchanged. Each piece of text is sent to the browser as `agent.text`. When: during `thinking`, as the model writes. Database query: none.
12. **Chunking.** Files: `chunker.py`, called from `reply_stream.py` (the stream loop, moved out of `reply.py` by fix/language-and-login). What: the first chunk is cut at the earliest sentence end or comma (or a conjunction once it has 8 characters, or the last space at 60); later chunks wait for a sentence end. In a session that forces `en` or `hi`, `agent.text` is held until the first chunk is cut; a first chunk in the other script closes the stream unseen and `reply.py` retries once with `[reply_language] retry_note` added to the note, then says `[reply_language.fallback]`'s line (each retry is another paid request). When: on every piece of text. Database query: none.
13. **Synthesis.** Files: `speaker.py`, `language.py`, `tts/piper.py`. What: the first chunk picks the Hindi or English voice by script and locks it for the reply; in a session forcing `en` or `hi` that language's voice is locked instead, and the **forced-language guard** applies: a chunk in the other script is not spoken (logged), and in forced Hindi every Latin letter is removed from the voice's copy of the chunk (`language.strip_latin`; the screen keeps the chunk as written; each strip is one warning log line with the letter count, never the text); the first spoken chunk's script is what the turn's row records as `reply_script`; under `any`, a Devanagari chunk of a Hindi reply that still holds Latin words gets one warning log line naming them (`language.latin_words`, about 2 us a chunk), and is said anyway; Piper synthesises the chunk on a thread. On the first audio the state moves to `speaking` and `audio.start` declares the voice's sample rate; the audio goes out as binary frames of 20 ms at that rate. The cancellation token is checked before every send. When: each chunk, while the model is still writing. Database query: none.
14. **Playback.** Files: `StudioPage.jsx`, `usePlaybackQueue.js`, `useTranscript.js`, `talk/LiveLine.jsx`, `talk/ScriptColumn.jsx`. What: `audio.start` sets the playback rate; each frame becomes an audio buffer scheduled right after the previous one on the `AudioContext` clock; the browser resamples to the speaker's rate. The reply text appears as `agent.text` arrives. When: as frames arrive. Database query: none.
15. **Turn ends.** Files: `reply.py`, `speaker.py`, `session.py`, `turn_state.py`, `turn_log.py`. What: sends `agent.done` and `audio.end`, stays `speaking` until the audio should have finished playing (an estimate), then stores the exchange in history and moves to `idle`. When: after the last chunk. Database query (on the move to `idle`, `TurnLog.state_changed`, called inside `TurnStateMachine.move_to`; run later by the writer thread): `INSERT INTO turns (id, session_id, turn_index, outcome, user_text, user_script, reply_script, reply_generated, reply_heard, llm_provider, llm_model, error_code, end_to_asr_ms, asr_ms, llm_first_token_ms, tts_first_chunk_ms, end_to_first_audio_ms) VALUES (:id, :session_id, ...)`, with outcome `replied`, the five timings from this turn's spans.

16. **Session ends.** Files: `gateway.py`, `turns.py` (`close`), `turn_log.py` (`session_closed`). What: the gateway decides the end reason (`client_end` after `session.end`, `disconnect` when the socket just closes, `error` if the session loop raised); `close` stops every reply, then a turn still live is recorded as `closed`. When: once, when the connection ends. Database query: (only if a turn was live) the `INSERT INTO turns` of step 15 with outcome `closed`; then `UPDATE sessions SET ended_at = :ended_at, end_reason = :end_reason WHERE id = :id`. At server shutdown the writer gets `[db].close_timeout_s` (2 s) to finish its queue, then logs how many rows were not written.

Failures end the same way: an `error` message (`ASR_FAILED`, `LLM_FAILED`,
`TTS_FAILED` or `INPUT_REJECTED`), then `turn.state idle`. The browser shows the
code in a banner. The move to `idle` queues the same `INSERT INTO turns` as step 15, with outcome `failed` and `error_code` set (or `empty` when there was nothing to answer: too short, or the recogniser heard no words).

## d. Barge-in, end to end

The user talks while the agent is `thinking` or `speaking`.

1. **Routing.** File: `turns.py`. What: while the agent is busy, every frame goes to the barge-in judge instead of the endpointer. When: every frame during `thinking` or `speaking`. Database query: none.
2. **Judging.** File: `barge_in.py`. What: after `speech_started`, it counts frames whose speech probability reaches `[barge_in].threshold`, starting from VAD's 4; at `min_speech_ms` (200 ms) it is an interruption. A `speech_ended` first means it was a noise and the reply goes on. All frames since speech began are held. When: every frame of that speech. Database query: none.
3. **Stop.** Files: `barge_in.py`, `reply.py`, `session.py`. What: records the `barge_in` span, sets the reply's cancellation token (no more audio can be sent after this line), marks the turn flushed and sends `audio.flush` as the first message out. When: the frame that decides it. Database query: none.
4. **Upstream stops.** Files: `providers/streaming.py`, `speaker.py`, `tts/piper.py`, `asr/runner.py`. What: the model's HTTP stream is closed at once, even mid-wait; the speaker sends nothing more; a Piper synthesis already running finishes on its thread and its audio is thrown away. A transcript still being made is kept and carried into the next reply. If that transcript (or its `ASR_FAILED`) arrives while `audio.flush` or `cancelling` is still being sent, the cut turn is still the current one; `_on_final` (`turns.py`) sees it is flushed and carries its words instead of starting a reply for it, and `_interrupt` has already reset the "answer carried words now" flag before the first send (fix/cut-turn-race, `backend-learning/19-cut-turn-race.md`). When: right after the token is set. Database query: none.
5. **Browser stops.** Files: `useAudioCapture.js`, `usePlaybackQueue.js`, `StudioPage.jsx`. What: on `audio.flush` it fades every scheduled sound to zero in 10 ms, stops them, resets the queue, replies `flush.ack` and marks the agent's text as interrupted (also a reply already complete with `agent.done` but still playing). The Studio page shows CUT from `cancelling` or `audio.flush` until the next `thinking`, `speaking` or `idle`. From then on `turnFilter.js` drops every frame, `audio.start`/`audio.end` and `agent.text`/`agent.done` of that turn. When: when `audio.flush` arrives. Database query: none.
6. **What was heard.** File: `barge_in.py` (`heard_text`), using `speaker.py`'s play-out estimates. What: estimates how much of the reply had played and records only that part in history. If nothing was heard, the user's words are carried and answered together with what they say next. When: during the stop, before the new turn opens. Database query: none.
7. **New turn.** Files: `turns.py`, `turn_state.py`. What: moves to `cancelling`, then `listening` with a new `turn_id`, and replays the held frames into the endpointer, so the new turn starts at the user's first sound. From here it is a normal turn (section c, step 7). If the new speech is too short to be a turn but words were carried, those words are answered. When: straight after the stop. Database query (on the move to `cancelling`, `TurnLog.state_changed`): `INSERT INTO turns (id, session_id, turn_index, outcome, user_text, user_script, reply_script, reply_generated, reply_heard, llm_provider, llm_model, error_code, end_to_asr_ms, asr_ms, llm_first_token_ms, tts_first_chunk_ms, end_to_first_audio_ms) VALUES (:id, :session_id, ...)` for the CUT turn, with outcome `cut`, `reply_heard` = the heard part (NULL if nothing was heard), and only the timings stamped before the cut.
8. **Ack.** File: `session.py`. What: `flush.ack` is matched to the flushed turn and the round trip is logged (`flush_acked` span). When: when the ack arrives, usually after the new turn is current. Database query: none.

## d2. Push-to-talk (protocol v0.9)

Sections c and d are the hands-free mode (`"vad"`). A session can instead be
push-to-talk (`"ptt"`). The protocol details are in `contracts.md` section 2.8.

**The mode switch.** File: `gateway.py`, then `session.py` and `turns.py`. What: `session.start` may carry `"mode": "ptt"` (default `"vad"`). The gateway stores it on the `Session` and `session.started` sends it back. `TurnPipeline` then builds a `PttBuffer` (`ptt.py`) in place of the `Endpointer`, so endpointing and the speech-judged barge-in never run in that session. A second `session.start` changes nothing. `ptt.start` or `ptt.end` in a vad session gets `BAD_MESSAGE`. When: once, at `session.start`. Database query: the `INSERT INTO sessions` of section c step 2, with `mode` = `'ptt'`.

One ptt turn (where it differs from section c):

1. **Speak pressed.** Files: browser (`talk/StudioDock.jsx`: click Talk, or hold Space, auto-repeat ignored; `useAudioCapture.js` `pttStart`; `pttPress.js`), `gateway.py`, `turns.py` (`on_ptt_start`), `vad.py`, `ptt.py`. What: the browser sends `ptt.start` and only then starts sending mic frames (the mic stays open between presses; its frames are just not sent). The server opens a turn (`listening`, new `turn_id`), wipes Silero's memory of the previous press (`VadStream.reset`) and opens the press. A second `ptt.start` while pressed is ignored. When: on the press. Database query: none.
2. **While pressed.** Files: `turns.py` (`on_frame`), `vad.py`, `ptt.py`. What: every frame runs through Silero; `PttBuffer` keeps it and counts it voiced if its speech probability reaches `[vad].threshold`. Silence does not end the turn. A press that reaches `max_utterance_ms` (30 s) ends as if stop were pressed. Frames with no press open are dropped. When: every frame of the press. Database query: none.
3. **Stop pressed.** Files: browser (`talk/StudioDock.jsx`: click Stop, or let go of Space; `useAudioCapture.js` `pttStop`; `pttPress.js`; `public/audio-processor.js`), `gateway.py`, `turns.py` (`on_ptt_end`, `_release`), `ptt.py`. What: the browser asks the worklet for the samples it still holds, sent as one last frame padded with silence, then an end marker; on the marker (or after 300 ms, with a `console.warn`) it sends `ptt.end`. The press closes at once. Fewer voiced frames than `[endpoint].min_utterance_ms` means an empty press: `_discard_turn`, then `idle` with no transcription. Otherwise `_end_turn` records `turn_ended` and moves to `thinking`, and steps 8 to 15 of section c run unchanged. `ptt.end` with no press open is ignored. When: on the stop press. Database query: for an empty press, on the move to `idle`, `INSERT INTO turns (id, session_id, turn_index, outcome, user_text, user_script, reply_script, reply_generated, reply_heard, llm_provider, llm_model, error_code, end_to_asr_ms, asr_ms, llm_first_token_ms, tts_first_chunk_ms, end_to_first_audio_ms) VALUES (:id, :session_id, ...)` with outcome `empty` and no timings; otherwise none here (section c step 15 writes the row; `end_to_asr_ms` and `end_to_first_audio_ms` start at this `ptt.end`).
4. **Socket closed mid-press.** File: `turns.py` (`close`), `ptt.py`. What: the press's audio is thrown away and logged; nothing is transcribed. When: on disconnect. Database query (`TurnLog.session_closed`): `INSERT INTO turns (id, session_id, turn_index, outcome, user_text, user_script, reply_script, reply_generated, reply_heard, llm_provider, llm_model, error_code, end_to_asr_ms, asr_ms, llm_first_token_ms, tts_first_chunk_ms, end_to_first_audio_ms) VALUES (:id, :session_id, ...)` with outcome `closed`, then `UPDATE sessions SET ended_at = :ended_at, end_reason = :end_reason WHERE id = :id`.

One ptt interruption:

1. **Speak pressed while the agent is busy.** Files: browser (`useAudioCapture.js` `pttStart`, `turnFilter.js`, `usePlaybackQueue.js`), `turns.py` (`on_ptt_start`, `_interrupt`). What: the browser does not wait for the server: it marks the agent's turn (from the last `turn.state` thinking or speaking) flushed, stops playback, marks the reply interrupted, then sends `ptt.start`. On the server, in `thinking` or `speaking`, `ptt.start` is a barge-in at once, with no speech judging. When the server's `audio.flush` comes back, the browser logs local stop to `audio.flush` in ms (`console.info`). When: on the press. Database query: none.
2. **Stop the reply.** Files: `barge_in.py` (`stop_reply`), `reply.py`, `session.py`. What: exactly steps 3, 4 and 6 of section d: the reply's token is set, `audio.flush` is the first message out, the model stream closes, synthesis in flight is discarded, history keeps what was heard (or the words are carried). A press during a slow transcription is the usual way to hit section d step 4's guard: the cut turn's transcript arriving during the stop is carried, never answered as the cut turn. When: straight after the press. Database query: none.
3. **New turn.** Files: `turns.py`, `turn_state.py`, `vad.py`, `ptt.py`. What: `cancelling`, then `listening` with a new `turn_id`; VAD is reset and the press opens. From here it is a ptt turn (above, step 2). An empty press after a cut that the user heard none of answers the cut question (`thinking`, later `idle`), as in hands-free mode. When: straight after the stop. Database query (on the move to `cancelling`): `INSERT INTO turns (id, session_id, turn_index, outcome, user_text, user_script, reply_script, reply_generated, reply_heard, llm_provider, llm_model, error_code, end_to_asr_ms, asr_ms, llm_first_token_ms, tts_first_chunk_ms, end_to_first_audio_ms) VALUES (:id, :session_id, ...)` for the cut turn, outcome `cut`, as in section d step 7.

## d3. Voice studio (phase 2, STUDIO API v0.1)

A second server, `studio/voice_studio/`, started on its own (`uv run python -m voice_studio`
in `studio/`). The voice agent never calls it and is not changed by it. Routes:
[`docs/contracts.md` section 4](../contracts.md). Settings: `studio/config.toml`.

1. **Page load.** `/voice`'s route loader calls `GET /studio/voice` through Vite's `/studio`
   proxy. The studio reads the `vaani_session` cookie with `vaani.auth.read_cookie` and the
   backend's own `[auth]` settings (`access.py`); no valid cookie is 401. Each user is a
   folder `backend/data/studio/<sha256(email)[:16]>/` (`store.py`, gitignored).
2. **Enrol (ETH-1 to ETH-3).** The page shows the consent text from the studio, a checkbox,
   a recorder or file picker for the 10 to 30 s sample, and a phrase from
   `POST /studio/challenge` (5 random words, valid 5 minutes, in memory only).
   `POST /studio/enrol` (`enrol.py`) then checks, cheapest first: the exact consent text; a
   live phrase; the sample decodes (PyAV) and its length; SNR of both recordings at least
   20 dB (`audio_checks.py`); Whisper `small` on CPU hears at least 4 of the 5 words; the
   voice encoder's cosine between sample and phrase is at least 0.75. Only then are
   `reference.wav` (24 kHz), `embedding.npy` and `consent.json` written, consent last.
3. **Generate (ETH-3, ETH-5).** `POST /studio/generate` (`generate.py`) refuses without
   `consent.json`, then checks the script caps (300 characters, 250 a sentence), the daily
   cap (30 in any 24 hours, counted from `provenance.jsonl`) and that no other generation
   runs. `script.py` splits the script into sentences; any Devanagari makes a sentence Hindi
   (`vaani/language.py`'s rule). `model.py` loads Chatterbox on the first call, conditions on
   the sample and generates sentence by sentence on a worker thread, checking a stop event
   between sentences; the route sets it if the browser disconnects. The sentences are joined
   with 300 ms of silence and saved with a provenance note in the WAV comment; a line goes
   to `provenance.jsonl` (user id, time, script hash, duration; no text). CUDA out of memory
   is `503 STUDIO_GPU_BUSY`, and the next request tries again.
4. **Delete (ETH-4).** `DELETE /studio/voice` removes the user's whole folder (sample,
   embedding, consent, generated audio) and any pending phrase. `provenance.jsonl` keeps its
   lines: they hold no voice data, and the daily cap is counted from them.

## d4. Lecture mode, Vaani Observe (LECTURE API v0.6)

Listen only: the agent never speaks. HTTP routes, not the WebSocket: the live voice path
(`gateway.py`, `turns.py`, barge-in, TTS) is not touched. Routes:
[`docs/contracts.md` section 5](../contracts.md). Design: `docs/design/lecture-mode-lld.md`.
Settings: `[lecture]` in `backend/config.toml`. The server is build step 1 (items 1 to 5 below); the
browser page (`/observe`, "Observe" on screen; `/lecture` until feat/sign-and-text-input) is build step 2 (item 6; `feat/lecture-mode-ui`, learning doc frontend-learning/25).

1. **Create.** `POST /api/lectures` (`lectures/api.py`). A router dependency checks the cookie
   (and, for anything but GET, the Origin) before the body is read. The plan is stored with the
   owner's email, the purpose (`classroom` only, a pydantic `Literal`), the audience and the
   expectations (optional, feat/observe-ui; at most `[lecture].max_expectations_chars`, 1000; at most `max_topics`, 12, topics;
   feat/observe-analysis), and the report language (`report_language`, `en` or `hi`, a pydantic
   `Literal`; feat/observe-trust, schema v7). A topic is a name and an optional scope note (at most
   `max_scope_note_chars`, 300), never planned minutes (feat/observe-ui, schema v5). Database query:
   `INSERT INTO lectures (...)` and one `INSERT INTO lecture_topics (lecture_id, idx, name, scope_note)`
   per topic, one transaction, through the writer thread; the route waits for the commit
   (`DbWriter.submit`, `lectures/store.py`).
2. **Audio in.** `POST /api/lectures/{id}/upload`: the raw body is streamed to
   `[lecture].audio_dir/<id>/upload.part` (refused past `max_upload_mb`), then
   `lectures/audio.py` decodes it with PyAV on a worker thread and writes WAV chunks
   `<seq>.audio` (refused past `max_lecture_minutes`). Each chunk is cut in the middle of the
   first pause (`split_min_pause_ms`, 500, without speech by Silero, `vad.speech_probabilities`)
   after `chunk_seconds` (30), or at `max_chunk_seconds` (45) if there is none. Or `POST .../chunks?seq=&offset_ms=` stores
   one chunk as sent (a repeated `seq` is ignored). Database query:
   `INSERT OR IGNORE INTO lecture_chunks (..., status) VALUES (..., 'queued')`.
3. **Transcribe.** `lectures/transcribe.py`: one queue, `max_concurrent_chunks` (1) consumer
   tasks. Per chunk: decode (worker thread), `recognizer.transcribe_segments` (faster-whisper on
   asyncio's default thread pool, not the live ASR pool, with the English-or-Hindi pick when
   `[lecture].pick_language`; or one forced `verbose_json` Groq request, from a second
   `GroqRecognizer` with lecture mode's own cap and at least `groq_min_interval_s` between
   requests). Since feat/provider-chain the recogniser is `[chains].observe_stt` (`asr/fallback.py`
   `SttChain`): Groq's Whisper (daily budget checked and counted), then `local` faster-whisper (the live
   model on a faster-whisper machine; on a Groq server `[local_stt]` small/CPU/int8, loaded on first
   use on a worker thread); segments from `local` set `lectures.transcribed_locally`. Times clamped to the chunk and shifted by its offset, loudness (RMS dBFS) per
   segment, and the delivery numbers per segment (feat/observe-trust, `lectures/delivery.py`
   `segment_features`, on a worker thread because the pitch tracker is numpy work): words a minute,
   the spread of loudness over 50 ms frames, and the spread of pitch in semitones (`lectures/pitch.py`,
   YIN). Before those (fix/observe-pauses, learning doc 37): Silero VAD over the whole chunk on a
   worker thread (`vad.speech_probabilities`), turned into speech runs (`lectures/speech.py` `runs`);
   a segment with speech under less than `min_speech_fraction` (0.15) of its length is a
   hallucination and is dropped, a kept one is trimmed to the speech inside it (`speech.keep`), so
   the numbers above measure speech only. All of it is taken now because the chunk's audio is
   deleted next. Then `INSERT OR REPLACE INTO lecture_segments ...` for each kept segment and
   `UPDATE lecture_chunks SET status = 'done', ..., speech_json = :speech` (the runs, absolute ms)
   in one transaction; the log line gives the dropped count and the VAD time; the audio file is deleted
   (`keep_audio = false`). A failure is retried once after `retry_delay_s`, then the chunk is
   `failed` and the report shows its stretch as a gap.
4. **Finish.** `POST .../finish` sets `processing` and `finished_at` (feat/topic-completion, schema v9,
   `backend-learning/39-topic-completion.md`). With `{ completed_topics }` (the upload form's "which topics
   did you complete?") the answer is stored at once (`completion` 'teacher'); with no body (a live
   recording) the lecture is 'waiting' and `lectures/completion.py` starts a timer: the Processing
   screen asks the question (`POST .../completion`, or Skip), and at `finished_at` +
   `completion_wait_s` (300 s) the timer stores 'timeout' (every topic not completed). Answer and
   timer both write `WHERE completion = 'waiting'`, so only the first counts (the other gets 409); at
   server start every waiting lecture's timer is restarted from its stored `finished_at`. Database
   query: `UPDATE lectures SET status = 'processing', finished_at = ..., completion = ...`, and one
   `UPDATE lecture_topics SET completed = ...` per topic. When no chunk is `queued` and the answer is
   in (a lecture finished before v9, completion NULL, never waits), the worker starts
   `lectures/analyze.py` (feat/observe-analysis, learning doc 30), which runs, one request at a time,
   each paced at least `analysis_min_interval_s` (6 s) after the last across the process
   (`lectures/model.py`, which retries only an invalid reply, once, and counts the requests):
   **stage 1, structure** (`lectures/structure.py`): the whole transcript in one model request when
   its size (characters / 4) is under `stage1_max_tokens` (30,000), else one per 10-minute window
   with a 2-minute overlap (one finding per question, `metrics.merge_question`); the model gives a
   topic for every segment, names topics taught that are not in the plan (feat/observe-ui; code keeps
   one only with `discovered_min_minutes`, 1.0, of speech, else its lines stay off topic), the Q&A
   pairs (outcome, topic), and which carried-over open questions were addressed. **Expectations**
   (`lectures/expectations.py`): typed ones are used as they are; left empty, one request on the plan
   alone (never the transcript) infers them, and every judge gets that one text; if it fails twice,
   the judges infer a bar each and the report says the expectations were unavailable. **Facts** (code,
   `metrics.py`): timing and late start (the first kept segment); the pauses, one rule
   (feat/notes-history, measured from the audio since fix/observe-pauses, `speech.pauses`): every
   stretch of at least `pause_s` (20 s) with no speech run of `pause_min_speech_ms` (250) or more,
   between the first segment's start and the last one's end, wherever it falls, never in a
   chunk with no runs (failed, or before v8), listed with start, end and length, counted and totalled; the timeline
   of speech blocks and those pauses; minutes and share per topic, the planned topics not found, off-topic minutes,
   open items, raised voice. **Stage 2, judge** (`lectures/judge.py`): one request per topic that has
   segments (discovered ones too), with only that topic's lines, its scope note, its Q&A pairs, the
   audience, the expectations and the other topics' names; it lists the concepts the topic should
   include, each covered (with segment ids), not covered or planned for later, plus a verdict per
   question and up to 3 tips. Code marks a covered concept with no valid ids `unverified`, turns
   "planned for later" without a scope note into not covered, and sets `needs_more_time` exactly when
   a concept is not covered; each concept also gets a one-line `what_it_is`. **Study notes**
   (`lectures/study_notes.py`, feat/notes-history): one request per topic with segments, given only
   that topic's lines, its scope note and the audience, told to write only what the teacher said
   ("[unclear in recording]" where unclear): sections with headings and points, each citing its
   segments; a section citing another topic's lines is dropped. "Not taught in this lecture" is code,
   from stage 2: the not-covered concepts with their `what_it_is` line, and those planned for later.
   **Interview questions** (`lectures/questions.py`, feat/interview-questions) come in the same
   study-notes reply, no extra request: the prompt lists the topic's stage 2 concepts by index, and
   the model writes questions with a level, 2 to 5 key points (the answer outline) and a scope,
   "taught" (citing this topic's lines) or "beyond" (general knowledge). Code checks each one alone,
   so a bad question never costs the notes: a malformed one, an unknown level, scope or concept, too
   few key points, or a taught one citing no line of its topic is dropped and counted; not-covered
   and planned-for-later concepts get only beyond questions. Then taught first (basic to scenario),
   then beyond, capped at 4 per concept and 12 per topic (`[lecture]` in config.toml). A topic stage 2
   could not judge has notes but no questions.
   **Stage 3, notes** (`lectures/notes.py`): one request on the results above, never the transcript,
   for strengths and top improvements (the study notes replaced its key points). Top improvements are
   cross-topic (feat/observe-trust): the prompt says so, and code (`notes.drop_repeats`) drops one whose
   normalised text (case, punctuation, spacing ironed out) is a stage 2 tip again.
   **Topic completion** (feat/topic-completion): each topic's study-notes request is told whether the
   teacher completed it (`lectures/interview_prompt.py`). Completed: beyond questions on the whole topic
   (4 of the 12 slots kept for them) and `important_for_interviews` (general knowledge, at most 6);
   stage 2's "for later" concepts become not covered (typed expectations) or interview entries
   (inferred expectations, no time verdict; `judge.py`). Not completed, and every discovered topic:
   taught questions only; beyond questions and interview entries are dropped and counted
   (`questions.py`). A basic question may have one key point, the other levels 2 to 5. A lecture
   from before v9 runs as before (2 points for every level). The report gains `completion`.
   **Report language** (feat/observe-trust): every request that writes words a reader sees (the
   expectations inference, stage 2, the study notes, stage 3) ends its rules with
   `prompts.language_rule`, English or Hindi in Devanagari; stage 1 writes no prose and is not told.
   **Delivery** (code, `delivery.summary`, feat/observe-trust): from the numbers stored per segment,
   pace (all words over all speech time), each topic's pace with "faster" or "slower than this
   session's average" past `pace_off_ratio` (25%), the median loudness and its spread, the median pitch
   spread, monotone stretches (segments in a row under `monotone_max_st`, 1.0 semitones, for 3 minutes
   or more) and low-energy stretches (10 dB or more under the median for a minute or more), and the
   same facts as sentences (`lines`), never emotion words.
   **Sections** (code, `lectures/sections.py`): the class summary (concepts, topics not found, the
   Q&A list with the teacher's answer copied from the transcript, cut at
   `answer_excerpt_chars`, 300) and the educator feedback (topics that needed more time with their
   missing concepts, answers to improve, deferred questions, tips, strengths, top improvements).
   **JSON** (fix/pre-demo, `backend-learning/43-pre-demo-fixes.md`): stage 2, the study notes and
   stage 3 ask for JSON mode, `ModelCaller.ask(..., json_schema)` through the chain to Gemini
   (`responseMimeType: application/json`, `responseJsonSchema`; Groq ignores it). The schemas are
   written by hand, without `$ref`, in `lectures/json_schemas.py`; a test keeps them in step with
   the pydantic shapes. Every reply is still parsed (`model._parse`: the FIRST JSON value from the
   first `{`, anything after it ignored) and fully validated. Stage 2's improvement tips are checked
   one by one (`judge._tips`): a bad or 4th tip is dropped and counted, the topic keeps its concepts.
   The analysis model is `[chains].observe_analysis` (Gemini, Groq, OpenRouter). A Gemini that
   refuses as busy (503 or 429) before any text is tried again after 10 s, then 30 s, then the
   chain moves on (`[lecture] analysis_overload_waits_s`, `[chains] overload_wait_providers`, inside
   `providers/chain.py` since feat/provider-chain; also the interview's planning and scoring, never
   talk). When the whole chain is skipped or failed, `ModelCaller` raises `Exhausted` (not a step
   failure): the lecture stays `processing` and `Analyzer.run` analyses it again, after the next
   budget reset when every entry was over budget, else after 10 min, at most 6 times, then
   after the reset (`ExhaustedRetry`, `[chains] failed_retry_s`, `failed_retries`).
   Every stage's evidence check drops a claim citing a segment it was not given. A failed stage 1
   skips stages 2 and 3; a failed topic is `assessment_unavailable`; a failed study-notes topic is in
   `notes.unavailable`; a failed stage 3 leaves no strengths. At most 3 + 2 x (topics with segments)
   requests (one less with typed expectations) plus one retry each for an invalid reply (a failed
   request is never resent: the provider chain already failed over); the count and the budget are
   logged, and the count stored as `llm_calls`. Database query: `UPDATE lectures SET status = 'ready',
   report_json = ...` (report version 3: `expectations`, `measured` with `delivery`, `class_summary`,
   `notes` (with optional `questions` per topic since LECTURE API v0.8), `educator_feedback`).
5. **Read and delete.** `GET /api/lectures`, `GET .../{id}` (plan, chunk counts, report),
   `GET .../{id}/transcript`, and `GET .../{id}/summary.md` (`lectures/summary.py`: the report v3 as
   Markdown, built in code, no model request). Someone else's id answers `LECTURE_NOT_FOUND`. `DELETE` cancels the
   lecture's work, deletes its rows from all four tables and its audio folder.
6. **The page.** `frontend/src/lecture/` (one route, `/observe`, "Observe" on screen, signed-in only; old `/lecture` links redirect there with their query kept, in the "On Air"
   shell shared with `/talk`: `talk/OnAirShell.jsx` draws the rail and colours, and at phone width
   a bottom bar instead of the rail (`talk/PhoneNav.jsx`); each screen draws
   its own header with the Plan, Tape, Processing, Report step dial, `LectureHeader.jsx`;
   learning doc frontend-learning/27).
   Vite forwards `/api` to the backend like `/auth` and `/ws` (`vite.config.js`), so the cookie goes
   along. The form ("Topics to cover": a name and an optional "today's scope" per row; expectations;
   feat/observe-ui; "Report language", English or Hindi, feat/observe-trust) is checked in the browser (`lectureForm.js`), then `POST /api/lectures`. Audio: an
   upload (`uploadRecording`, XMLHttpRequest for the progress bar; an optional "Recording started
   at" goes along as `recording_started_at`, so the report can say On time or Late by) or the browser recorder
   (`useLectureRecorder.js`: a new MediaRecorder every 30 s so each chunk is a complete file; chunks go
   through the in-memory retry queue `chunkQueue.js`, tried again every 5 s, with a countdown on
   screen read from that timer). Then `finish`; the upload form sends its "which topics did you
   complete?" checklist with it, while after a live recording `ProcessingScreen.jsx` shows the
   checklist (`CompletionChecklist.jsx`, `completion.js`) with Save, Skip and a countdown to the
   server's deadline (feat/topic-completion, `frontend-learning/35-topic-completion.md`). The page polls
   `GET /api/lectures/{id}` (and, while processing, `GET .../transcript` for the "transcript so far")
   every 3 s until ready or failed. One `Deck.jsx` draws the tape deck on every screen and in the
   intro; its state (rec, fast, rew, failed) picks its CSS motion. `reportView.js` turns the report
   v3 into what `ReportScreen.jsx` draws (feat/observe-ui, frontend-learning/30): the measured strip
   and minutes per topic (`ReportTopics.jsx`), the "Pauses" list (`ReportPauses`), "Delivery (measured)"
   (`ReportDelivery`, the server's sentences as they are; feat/observe-trust), the "Study notes"
   with each topic's interview questions (`ReportQuestions.jsx` and `questionView.js`,
   feat/interview-questions: taught and beyond apart, grouped by concept, the answer outline behind
   "Show answer outline", always shown in the print view) and "Not taught in this lecture"
   (`ReportNotes.jsx`, feat/notes-history), "Class summary" (`ReportSummary.jsx`) and "Feedback
   for the educator" (`ReportFeedback.jsx`), both labelled AI assessment. A part the analysis could
   not generate (`report.errors`) is named at the top, "<part>: this part couldn't be generated for
   this lecture.", with the server's text behind a "Details" toggle (`SectionErrors.jsx`,
   `reportErrors.js`; fix/pre-demo). "Download (Markdown)" is a link to `summary.md`. Two PDFs
   (fix/pre-demo, `printView.js`): "Download study notes (PDF)" opens `/observe?id=&print=notes`
   (title, date, topics, study notes, interview questions with outlines) and "Download educator
   review (PDF)" opens `&print=review` (expectations, timing, minutes per topic, pauses, delivery,
   class summary, feedback, evidence check); the old `&print=1` opens the review. `PrintReport.jsx`
   draws the sections on a white page in a new tab and calls `window.print()`. A section the lecture
   does not have prints "Not available for this lecture."; no error text is ever printed. The print view uses
   static system fonts (Arial, Arial Narrow for the condensed headings; `lecturePrint.css`,
   feat/observe-trust): Chrome stores the app's variable Archivo font as Type 3 drawings in a PDF, and
   tools that find word breaks from letter positions then read "SYSTEMDESIGN". `npm run check:pdf`
   (`frontend/scripts/pdf-check.mjs`) prints both views with headless Chrome and checks the text. A report older than
   v3 is not drawn. `tapeStrip.js` lays topics, silences, untranscribed
   parts, questions and louder moments along the recording's time line from each topic's
   `segment_ids` and the transcript's times (a topic block covers its segments' own start to end;
   same-topic neighbours join only across a pause under `LECTURE_TAPE_JOIN_MS`, 5 s); a click on
   any item scrolls the transcript to its segment, turning the transcript column on first if it
   was off. A side-panel button (`ReportScreen.jsx` `PanelButton`, one fixed spot at the top right:
   the transcript heading's row, or the lecture line when the column is hidden) shows or hides that
   column at once; the choice is kept per user in localStorage (`transcriptPref.js`, key prefix
   `LECTURE_TRANSCRIPT_KEY`), and with nothing stored it is on from `LECTURE_TRANSCRIPT_MIN_WIDTH`
   (1200 px) up, off below. The expectations sit in a box under the lecture line, folded to their
   first point (`ReportExpectations.jsx`; `expectationPoints.js` splits numbered text into points)
   with "Show all N" / "Show less", two columns when the box is 900 px or wider; the PDF view always
   shows them in full (feat/observe-report-fixes, docs/design/observe-report, frontend-learning/32). The list numbers lectures from the oldest (001).
   The plan form defaults to today (next 5 minutes, 50 minutes long) and refuses an end on another
   day or more than `LECTURE_MAX_SPAN_MIN` (180) after the start; the report drops "Late by" for a
   recording more than 180 min off the scheduled start, and shows minutes over 90 as "2 h 10 min".

## d6. History (HISTORY API v0.1)

The signed-in user's past conversations and lectures, at `/history` (the rail's History icon, the
phone bar and the sidebar; feat/notes-history). Routes: [`docs/contracts.md` section 6](../contracts.md).

1. **Recording the owner.** `gateway.py` reads the account's email from the cookie the WebSocket
   handshake already checked (`auth.owner_of`, one HMAC, at connect time, never per turn; `local`
   with sign-in off), `session.py` keeps it, and `turn_log.py` writes it on the session's row
   (schema v6). Each turn's row already held the user's words (`user_text`) and the model's whole
   reply (`reply_generated`): nothing more is written per turn.
2. **Reading it.** `vaani/history.py`: `GET /api/history` (my conversations, those with at least one
   turn with words, and my lectures, newest first, a page at a time), `GET` and `DELETE
   /api/history/conversations/{id}`. Owner-only through the lecture routes' dependency
   (`lectures/api.py` `signed_in`); someone else's id, or a session from before v6, is `404
   HISTORY_NOT_FOUND`. Settings: `[history]` (`page_size` 20, `max_page_size` 100,
   `first_line_chars` 120).
3. **The page.** `frontend/src/history/`: `HistoryPage.jsx` picks the screen from the query string
   (`?tab=lectures`, `?tab=interviews`, `?conversation=<id>`, `?lecture=<id>`, `?interview=<id>`) inside the same On Air shell, with a
   one-line note that conversations are saved to the account and can be deleted. `HistoryLists.jsx`
   holds the three tabs (Interviews: section d7), "Show more" and the inline delete confirm; `ConversationView.jsx` shows a
   conversation as a chat (You / Vaani); a lecture opens `lecture/LectureDetail.jsx`, so its report,
   Markdown and PDF downloads are the Observe page's own.

## d7. Mock interview (INTERVIEW API v0.2, SHARED PROTOCOL v0.14)

A student picks their own analysed lectures and is interviewed on exactly what they taught,
then gets a scored report (feat/mock-interview). Routes: [`docs/contracts.md` section
7](../contracts.md) and the session §2.11. Settings: `[interview]` and `[interview.lines]` in
`config.toml`. Per-PR documents: `backend-learning/40-mock-interview-planner-scoring.md`
(planning, storage, API, first scoring), `41-interviewer-mode.md` (the session, one question
at a time) and `42-interview-evaluation.md` (scoring and the report, version 2); the page:
`frontend-learning/36-interview-setup.md`, `37-interview-results.md` and
`38-interview-screens.md` (the session screens and report v2 on the page).

1. **What may be asked.** `vaani/interviews/sources.py` reads each lecture's stored Observe
   report. A lecture is selectable only with stored interview questions (LECTURE API v0.8+);
   a concept is eligible only if stage 2 marked it `covered` with lines; each topic gets its
   allowed lines (its labelled segments plus its covered concepts' segments).
2. **Planning.** `POST /api/interviews` (`interviews/api.py`) checks the request, builds the
   catalog and quotas (`interviews/planner.py`: proportional to taught concepts, up to 2
   cross-lecture slots in multi mode), refuses material over `planner_max_tokens`, stores the
   row (`planning`) and answers 202. `interviews/jobs.py` sends ONE request to
   `[lecture]`'s analysis model through `lectures/model.py` (`ModelCaller`, the process's
   one `Pacer`, which `app.py` now shares between Observe's `Analyzer` and the interview).
   The prompt shows each taught concept with the study-note points on its lines, the
   class's own questions without their key points (each has one, and the model copied that
   pattern), and one worked 3-point example on an unrelated topic.
   `interviews/plan_checks.py` drops and counts every question that names an unknown or
   untaught concept, has the wrong number of key points (2 to 5; an easy question may have
   1, `min_outline_points_easy`, as Observe's basic questions) or whose key points cite
   lines outside their topic, dedupes by concept, fills quotas, then cross questions, then
   spares, and orders easy to hard. Never padded: fewer questions come with a `notice`.
   When anything is dropped, the raw replies go to `backend/data/debug/plan_raw_<id>.txt`
   (`plan_debug_dir`, gitignored, never printed). Synthetic lecture on real Gemini: 0 of 7
   kept before these changes, 6 of 7 after (`scripts/plan_debug.py`, 2026-12-09).
3. **Ending and scoring.** Any ending (the session, or `POST .../end`) moves `planned`/`live`
   to `scoring` with a guarded UPDATE. `interviews/jobs.py` reads each lecture's lines
   (`store.lecture_lines`). `interviews/scoring.py` sends ONE request for the whole interview,
   showing each question only the lines its key points cite (labelled `L1:4012`): per key
   point covered / partly / missed with quotes, the wrong statements (quote, why, correct
   version, cited lines) and 1-2 lines on how to improve. Code checks everything: quotes must
   be in the student's own words (a point with none becomes missed, a wrong statement with
   none is dropped), cites must be that question's own lines (others dropped), every
   correction counted. A question with a follow-up shows the follow-up question and its
   answer too, and the two answers are judged TOGETHER (a quote may come from either; no
   penalty for having one; `scoring.said`). The schema is in the prompt text, and the request asks Gemini for
   JSON mode with a hand-written copy of it (`interviews/scoring_schema.py`, no `$ref`; a
   drift test, `tests/test_scoring_schema.py`, keeps the two in step). The job's database
   reads are inside its `try`, so a failed read also ends in `score_failed`, which "Score
   again" retries. `interviews/report.py` computes
   every number and verdict (covered 1, partly 0.5, missed 0; hint cap 0.5; correct /
   partly correct / incorrect / not answered from the score and the wrong statements), per
   lecture and per concept, strong and weak, missing, wrong, and focus next (the key points to
   study, every one of a skipped question's, with line times);
   `interviews/report_md.py` writes the Markdown.
4. **Restart.** At startup `planning` becomes `plan_failed`, `live` is ended
   (`server_restart`) and scored, `scoring` is scored again.
5. **The session** (`gateway.py`, `turns.py`, `interviews/interviewer.py`, `flow.py`).
   `session.start` with `interview_id` (the owner's own, `planned`; it becomes `live`); the
   mode is forced to push-to-talk. `TurnPipeline` builds an `Interviewer` in the responder's
   place, so push-to-talk, speech to text, Piper, barge-in and `user.text` are shared with
   talk unchanged. The agent opens the first turn itself (`idle -> thinking`, legal only with
   `TurnStateMachine(agent_opens=True)`): question 1 is opened and saved, then the greeting (`[interview.lines]
   greeting` for a voice interview, `greeting_typed`, naming no button, for a typed one)
   and the question are spoken in English. One question at a time: every press or typed
   message is a piece ADDED to the answer (`TurnPipeline._reply` calls `add_piece`: saved,
   sent back as `interview.answer`; nothing spoken). Buttons (`interview.command`: next,
   redo, repeat, hint, skip, end) run as agent-opened turns; one that arrives while the
   interviewer speaks cuts it first (barge-in's steps, then `cancelling -> thinking`), one
   that arrives while a press is still being transcribed is held until its words are added.
   Nothing advances by itself. **Follow-ups** (the interview's `settings.follow_ups`, on by
   default; off = no model request at all): `next` on an answer with no follow-up yet sends
   `interview.judging`, speaks "Okay." while ONE judge request runs
   (`interviews/follow_up.py`: `[chains].judge`, `app.state.judge_llm`, Groq then Gemini when Groq
   is skipped or fails over, one attempt, the whole chain inside `[interview] judge_timeout_s` =
   4 s; an exhausted chain moves on like the timeout, parsed by the shared
   `lectures/model.parse_reply`). Partial: a code-checked follow-up (one copying 4 words in a
   row from a key point, or longer than `follow_up_max_chars`, becomes
   `lines.follow_up_generic`) is saved, sent (`interview.follow_up`) and spoken; pieces then
   fill `follow_up_answer`, and the next `next` always moves on. Anything else (complete,
   no_answer, any failure or timeout, logged): the next question. A cut while judging
   changes nothing. Answers (and `follow_up_text`, `follow_up_answer`) are written
   on every change (`store.save_answer`). The pipeline uses a copy of `[asr]` with a 30 s
   timeout; English answers send one forced English request
   (`Recognizer.transcribe(language="en")`); the Groq cap (`AsrCapError`) ends the interview
   as `asr_cap`. Endings: completed, student_ended (button or route, via
   `app.state.live_interviews`, one dict in the single worker process), disconnect,
   asr_cap; each is scored. No TurnLog rows.
6. **Budget.** Gemini: two requests per interview (one plan, one scoring), at most three
   each with `ModelCaller`'s retries, plus the overload waits (a 503 or 429 is tried again
   after 10 s, then 30 s); none for scoring when nothing was answered. Planning is
   `[chains].planner`, scoring `[chains].scoring` (feat/provider-chain): with every entry used up,
   planning ends `plan_failed` ("Vaani is busy right now. Please try again later.") and scoring
   stays `scoring` and runs again as Observe's analysis does (`ExhaustedRetry`, `interviews/jobs.py`). Scoring for 15
   questions is estimated (not measured) at ~11k input and ~5k output tokens, one request.
   Groq: with follow-ups on, one judge request per judged `next` (at most one per question,
   so at most 10 in a 10-question interview; none for an empty `next` or a skip; a failover
   adds one Gemini request); speech to text one request per press for
   English answers, two for Hindi or Hinglish (the language pick), 0 typed; with local
   faster-whisper, none at all. One real typed run with follow-ups: 1 plan + 5 judges + 1
   scoring, 0 judge failures, wait after next median 547 ms, worst 687 ms
   (`docs/findings/interview/run_20261210-123856.txt`).
7. **The page (`/interview`).** `frontend/src/interview/`, one route whose query string
   picks the screen (`InterviewPage.jsx`, lazy-loaded), linked from the rail, the phone bar
   and the sidebar, between Observe and History:
   - Setup: `PickList.jsx` and `SettingsForm.jsx`, with the rules in `setup.js`. A lecture
     that is not selectable is greyed out with the server's reason; 8 lectures at most;
     5 to 15 questions; difficulty; answer language; voice (click to talk) or typing;
     follow-up questions on (default) or off.
     From the first pick, a clipboard panel beside the list (`ClipPanel.jsx`, `ClipBoard.jsx`,
     `ClipArt.jsx`; on a phone a bottom tray) shows the running order: the newest pick as a
     card, older picks as tickets, each with a "Remove" button that unticks the same row,
     coverage by subject and Next. Its rules are pure in `clipboard.js`; `useClipQueue.js`
     lets quick clicks arrive one card at a time; sizes and times are `INTERVIEW_CLIP` in
     `config.js` (fix/tape-label, `frontend-learning/40-interview-clipboard.md`). Data only
     from `GET /api/interviews/lectures`; no backend change.
   - One interview: `InterviewDetail.jsx` polls `GET /api/interviews/{id}` every 2 s while
     `planning`, `live` or `scoring` and the tab is visible (a failed request tries again),
     and draws the state (`interviewState.js`). Planned: the count, the server's `notice`
     first, Start, and "End and score"; never the questions.
   - The session (`SessionScreen.jsx`, `useInterviewSession.js`, `sessionState.js`):
     Start opens the shared socket through `hooks/useAudioCapture.js` with `interview_id`
     (talk's messages are unchanged), the interviewer's speech plays through
     `usePlaybackQueue`; `sessionState.reduce` turns every socket message and local action
     into one phase (connecting, speaking, ready, recording, transcribing, waiting,
     judging, ended, dropped), and `buttonsFor` says what may be pressed (only End while
     judging, shown as "Thinking..."). A follow-up shows under the question, the first
     answer stays above, dimmed, and "your answer so far" becomes the follow-up's answer.
     "Question 3 of 9", replay, a big **click-to-talk** button (`TalkToggle.jsx`: click to
     start, a red pulsing button with a running timer, click again to send; `aria-pressed`;
     the space bar toggles it in voice mode, keydown only, never from a text field) or a text
     box, "your answer so far", Redo, Hint, Skip, Next ("Finish" on the last), End (asked
     first). The talk logic is `talkControl.js` (pure, node-tested): the same `ptt.start` /
     `ptt.end` as talk mode's press. A recording is sent in pieces under the server's 30 s
     press cap (`[endpoint] max_utterance_ms`): from 20 s into a piece, 300 ms of quiet
     (mic level below 0.01, read every 100 ms) splits it, else it splits at 25 s
     (`INTERVIEW_SPLIT_AT_MS` in `src/config.js`, kept below the server's cap by hand).
     A split is `pttPress.split()` (via `useAudioCapture.pttSplit`): `ptt.end` and
     `ptt.start` back to back in the worklet's answer handler, so no frame is lost; the
     server carries the first piece's words into the second and adds them as one answer.
     Next, Finish and End work while recording: the recording is sent first and the button
     goes out after its `ptt.end` (the server holds it until the words are added). A drop
     while recording stops the mic. A refused piece or button (`BAD_MESSAGE`)
     returns to ready. A dropped socket says so and offers the results. In a tab that did not
     start it, `live` shows "In progress" with End.
   - Scoring: polled; `score_failed` shows the server's reason and "Score again".
   - Results (report v2): `resultsView.js` turns it into what `ResultsScreen.jsx`,
     `ResultsSummary.jsx` (strong, weak, focus next with links to the lecture lines, what was
     missing, what was wrong with corrections) and `ResultsQuestions.jsx` (a card per
     question: verdict, answer, the follow-up and its answer if one was asked, key points marked, wrong statements, how to improve, the
     outline collapsed) draw; the print view (`InterviewPrint.jsx`) never prints error text.
     Links open the Observe report at the line (`/observe?id=...&seg=<segment id>`). An old
     v1 report shows the server's "outdated" message.
   - History has an Interviews tab that opens the results (no delete: the API has none).

## d5. Text input (protocol v0.13)

A finished typed message instead of speech (`docs/contracts.md` section 2.10). The browser
sends it from the Write in box on `/talk`, always shown: under the Script on a wide screen,
under the short Script on a phone.

**Sign input: removed in feat/observe-trust, see git history** (the Sign panel, its camera
hand tracking with MediaPipe, taught signs; `frontend/src/sign/`, `talk/signSession.js`).

0. **Sent by the page.** Files: `talk/WriteIn.jsx`, then `talk/useWriteIn.js`,
   `talk/writeIn.js`, `hooks/useAudioCapture.js` (`sendUserText`).
   What: the page first checks the same three refusals itself (over 500 characters, the user
   speaking, under 1000 ms since its last accepted send; limits from
   `turnState/turnContracts.js`) and shows a quiet note instead of sending. Otherwise it
   sends `user.text` and keeps the text in the box until the server answers: `turn.state
   listening` means accepted (the box empties; the next `transcript.final` is tagged
   "You · typed" in the Script), `error BAD_MESSAGE` means refused (the server's message
   becomes the note; the error banner is skipped). When: on Enter or Send. Measured: Enter
   to socket send about 0.1 ms (feat/sign-and-text-input's
   `docs/findings/sign-input/latency_20261205.txt`, in git history).

0a. **No session open: one without the mic.** Files: `talk/StudioPage.jsx`
   (`openTextSession`), `talk/useWriteIn.js`, `hooks/useAudioCapture.js` (`startCapture`
   with `withMic` false), `hooks/micGraph.js`. What: a Send with no session open or opening
   opens one exactly as Talk does (WebSocket, `session.start`) but with no mic: no
   permission prompt and no audio frames, because someone who types may not want to, or be
   able to, speak. The message waits in `useWriteIn.js` and goes out when `session.started`
   arrives; only a session that fails to open shows a note. End closes it; Talk opens a
   normal spoken session. No server change: the server has no idle or no-audio timeout.
   Tested: `talk/talkPage.test.js` renders `/talk` (Vite compiles it for Node, React renders
   it to HTML) and checks the box is there and no Sign button is, and that `useWriteIn`
   sends a typed message, trimmed, or asks the page for a session when none is open.

1. **Arrives.** `gateway.py` checks the `user.text` shape (`protocol.py` `UserText`) and
   calls `TurnPipeline.on_user_text` (`turns.py`). Audio frames never pass through it.
2. **Checked.** Spaces trimmed. Refused with `BAD_MESSAGE`, changing nothing, when empty,
   over `[gateway] max_user_text_chars` (500), within `min_text_interval_ms` (1000) of the
   session's last accepted one, or while `listening` (the user is speaking). The refusal is
   logged without the text.
3. **Opens a turn.** Idle: `listening` with a new `turn_id`. Thinking or speaking: the
   same `_interrupt` as a spoken barge-in (section d, steps 1 to 4); speech the barge-in
   judge was still weighing goes to the endpointer as silence. Then `thinking`, and
   `transcript.final` with the text (`duration_ms` 0, `language` null).
4. **Answered.** `_reply`, as in section c from step 9: carried words first, then the
   guardrail, the spend cap and the reply language in `reply.py`. Database query (on the
   move to `idle` or `cancelling`): the usual `INSERT INTO turns ...`, with
   `input = 'text'` (`TurnLog.mark_text`), `end_to_asr_ms` and `asr_ms` NULL, and
   `end_to_first_audio_ms` measured from the text's arrival.

## e. Where the conversation context lives today

- **Where:** `Session.history` in `backend/vaani/session.py`: a list in the server's memory, one per WebSocket connection. Nothing is shared between sessions. The database (section f) keeps a RECORD of every turn on disk, but nothing ever reads it back into a conversation: the context is this list only.
- **What is kept:** the last `history_turns` exchanges (6 in `config.toml`). One exchange is the user's transcript plus what the user heard of the reply: the whole reply if it played to the end, the heard part if it was cut. It is re-sent to the model with every new turn (`persona.py`), after the persona's system prompt. The persona and the reply language are fixed at `session.start`.
- **Also in memory:** words carried from an interrupted turn (`TurnPipeline` in `turns.py`), until the next reply uses them. The browser's transcript is React state (`useTranscript.js`), cleared on every connect.
- **What is lost, and when:**
  - Exchanges older than the last 6: dropped on the next new exchange, not summarised.
  - A turn that failed (`ASR_FAILED`, `LLM_FAILED`, `TTS_FAILED`) or was blocked (`INPUT_REJECTED`): never stored.
  - Everything: when the socket closes (session end, page closed, network drop) or the server restarts. Reconnecting starts a new, empty session. Its turns stay in the database as rows, unused by the agent.
  - The paid request counter (`spend.py`) is per process: it resets when the server restarts.

## f. Database

SQLite, one file: `[db].path` in `config.toml` (`backend/data/vaani.db`, gitignored).
All writes go through ONE writer thread (`db.py` `DbWriter`). A caller that waits for its write
(`submit`, lecture and interview routes) gets a `concurrent.futures.Future`; if the waiting task is
cancelled, that Future is cancelled too. Since fix/pre-demo the thread marks each Future running
before the write (`set_running_or_notify_cancel`) and answers only one still waiting, so a
cancelled waiter no longer kills the thread (it used to, and every later write was lost). The
write itself still runs.
WAL mode (a write is appended to a side file, so a reader can read while the server
writes). Schema in `backend/vaani/schema.sql` (v1), `schema_v2.sql` (v2, lecture mode),
`schema_v3.sql` (v3, `turns.input`), `schema_v4.sql` (v4, `lectures.purpose` and
`expectations`), `schema_v5.sql` (v5, `lecture_topics.scope_note`, `planned_minutes` dropped) and
`schema_v6.sql` (v6, `sessions.owner_email`, for the history page) and `schema_v7.sql` (v7,
`lecture_segments.wpm`, `loudness_sd_db`, `pitch_sd_st` and `lectures.report_language`;
feat/observe-trust) and `schema_v8.sql` (v8, `lecture_chunks.speech_json`; fix/observe-pauses) and
`schema_v9.sql` (v9, `lectures.completion` and `finished_at`, `lecture_topics.completed`;
feat/topic-completion) and `schema_v10.sql` (v10, the four mock-interview tables;
feat/mock-interview) and `schema_v11.sql` (v11, `provider_usage` and
`lectures.transcribed_locally`; feat/provider-chain), version 11 in `PRAGMA user_version`; `db.py`'s `MIGRATIONS` runs each script once, in order.
Every write runs on ONE writer thread (`DbWriter`, `db.py`), in the order queued; the
event loop only queues. A failed write logs a warning (statement and error, never the
row's text) and the writer goes on. `[db].enabled = false` runs without it.

Tables: `sessions` (id, started_at, ended_at, persona, mode, end_reason; since v6 owner_email,
the signed-in account or `local`, NULL before v6) and `turns`
(id, session_id, turn_index, outcome, user_text, user_script, reply_script,
reply_generated, reply_heard, llm_provider, llm_model, error_code, and five timings in
ms: end_to_asr_ms, asr_ms, llm_first_token_ms, tts_first_chunk_ms,
end_to_first_audio_ms; since v3 `input`, `'voice'` or `'text'`). Since v2: `lectures` (id, owner_email, title, subject, audience, since v4 purpose and expectations,
scheduled_start, scheduled_end, recording_started_at, status, error, report_json,
created_at; since v7 report_language; since v9 completion and finished_at), `lecture_topics` (lecture_id, idx, name; since v5 scope_note, and no
planned_minutes; since v9 completed), `lecture_chunks` (since v8 speech_json: Silero's speech runs, JSON, absolute
ms) and `lecture_segments` (text, times,
language and loudness; since v7 wpm, loudness_sd_db and pitch_sd_st; never audio). Column meanings are in the comments of `schema.sql`
and `schema_v2.sql`. Since v10: `interviews` (id, owner_email, mode, input, settings_json, state,
end_reason, plan_json, report_json, score_pct, error, four timestamps), `interview_lectures`
(the lectures drawn on, title copied, quota), `interview_questions` (sources, type, difficulty,
text, hint, key points with segment ids) and `interview_answers` (status, answer, hint and
repeat counts, results, score; its two follow-up columns are no longer written and stay NULL); column meanings in `schema_v10.sql`. Since v11: `provider_usage` (day in the provider's reset zone, provider, model, requests) and `lectures.transcribed_locally` (0 or 1); `schema_v11.sql`. Lecture writes go through the same writer thread, as a group of
statements in one transaction whose commit the route waits for (`DbWriter.submit`);
lecture reads open their own read-only connection on a worker thread (`lectures/store.py`).

| Table | Query | Sent from which file | When | Why this query and not another |
|---|---|---|---|---|
| (file) | `PRAGMA journal_mode = WAL`; `PRAGMA foreign_keys = ON`; `PRAGMA user_version` | `db.py` `open_db` | Server start | WAL so `turn_stats.py` can read during writes; foreign keys are off by default in SQLite; the version decides whether the schema is created (0), current (1) or refused |
| sessions, turns | `schema.sql`: `CREATE TABLE IF NOT EXISTS ...`, `CREATE INDEX IF NOT EXISTS turns_by_session ...`, `PRAGMA user_version = 1` | `db.py` `open_db` | Server start, version 0 only | Creates a new file's v1 tables |
| lectures, lecture_topics, lecture_chunks, lecture_segments | `schema_v2.sql`: `BEGIN; CREATE TABLE ...; CREATE INDEX lectures_by_owner ...; PRAGMA user_version = 2; COMMIT;` | `db.py` `open_db` | Server start, version 1 only | One transaction: a crash halfway leaves v1, and the next start runs it again |
| turns | `schema_v3.sql`: `BEGIN; ALTER TABLE turns ADD COLUMN input TEXT NOT NULL DEFAULT 'voice' CHECK (input IN ('voice', 'text')); PRAGMA user_version = 3; COMMIT;` | `db.py` `open_db` | Server start, version 2 only | `ALTER TABLE ADD COLUMN` keeps every row; the default marks the old ones `voice`, which they all were |
| lectures | `schema_v4.sql`: `BEGIN; ALTER TABLE lectures ADD COLUMN purpose TEXT NOT NULL DEFAULT 'classroom'; ALTER TABLE lectures ADD COLUMN expectations TEXT NOT NULL DEFAULT ''; PRAGMA user_version = 4; COMMIT;` | `db.py` `open_db` | Server start, version 3 only | No CHECK on `purpose`: SQLite cannot change a CHECK without rebuilding the table, and `caregiving` is to come; the API refuses other values |
| sessions | `schema_v6.sql`: `BEGIN; ALTER TABLE sessions ADD COLUMN owner_email TEXT; CREATE INDEX sessions_by_owner ON sessions(owner_email, started_at); PRAGMA user_version = 6; COMMIT;` | `db.py` `open_db` | Server start, version 5 only | Older sessions stay NULL: nobody can be shown as their owner, so the history page never lists them |
| sessions, turns | `SELECT s.id, ... (SELECT COUNT(*) FROM turns ...) ... FROM sessions s WHERE s.owner_email = :owner AND EXISTS (... user_text IS NOT NULL) ORDER BY s.started_at DESC LIMIT :limit OFFSET :offset`; `DELETE FROM turns WHERE session_id = :id`, `DELETE FROM sessions WHERE id = :id` | `history.py` `HistoryStore` | `GET /api/history`, `DELETE /api/history/conversations/{id}` | Reads on their own read-only connection; the delete through the writer thread in one transaction, turns first (they reference the session) |
| lecture_segments, lectures | `schema_v7.sql`: `BEGIN; ALTER TABLE lecture_segments ADD COLUMN wpm REAL; ... ADD COLUMN loudness_sd_db REAL; ... ADD COLUMN pitch_sd_st REAL; ALTER TABLE lectures ADD COLUMN report_language TEXT NOT NULL DEFAULT 'en'; PRAGMA user_version = 7; COMMIT;` | `db.py` `open_db` | Server start, version 6 only | Old segments stay NULL (their audio is gone, so nothing can be measured): the report then has no delivery section. Old lectures get `en`, the language they were written in |
| lecture_chunks | `schema_v8.sql`: `BEGIN; ALTER TABLE lecture_chunks ADD COLUMN speech_json TEXT; PRAGMA user_version = 8; COMMIT;` | `db.py` `open_db` | Server start, version 7 only | Old chunks stay NULL (their audio is gone): the report never counts a pause in them |
| lecture_topics | `schema_v5.sql`: `BEGIN; ALTER TABLE lecture_topics ADD COLUMN scope_note TEXT NOT NULL DEFAULT ''; ALTER TABLE lecture_topics DROP COLUMN planned_minutes; PRAGMA user_version = 5; COMMIT;` | `db.py` `open_db` | Server start, version 4 only | `DROP COLUMN` (SQLite 3.35+) removes the column in place, no hand-written table copy; stored reports are JSON and keep their old shape |
| lectures, lecture_topics | `INSERT INTO lectures ...`; `INSERT INTO lecture_topics ...` per topic | `lectures/store.py` `create` | `POST /api/lectures` | One transaction, so a plan is never half stored |
| lecture_chunks | `INSERT OR IGNORE INTO lecture_chunks ... 'queued'` | `store.py` `add_chunks` | Upload or chunk | `OR IGNORE` makes a re-sent `seq` a no-op (idempotent) |
| lecture_segments, lecture_chunks | `INSERT OR REPLACE INTO lecture_segments ... SELECT ... WHERE EXISTS (the chunk)` per kept segment; `UPDATE lecture_chunks SET status = 'done', ..., speech_json = :speech ...` | `store.py` `finish_chunk` | A chunk is transcribed | One transaction, so a chunk is never done without its speech runs; `WHERE EXISTS` leaves no orphan rows when the lecture was deleted mid-chunk |
| lectures | `UPDATE lectures SET status = :status, error = :error, report_json = :report WHERE id = :id` | `store.py` `set_status` | Finish, report ready, analysis failed | The report is one JSON column: it is only ever read whole |
| lectures, lecture_* | `SELECT ... WHERE id = :id` / `owner_email = :owner` / `status = 'queued'` | `store.py` (read-only connection) | Every GET, the owner check, startup re-queue | `mode=ro`: a read can never write |
| all four lecture tables | `DELETE FROM ... WHERE lecture_id = :id`; `DELETE FROM lectures WHERE id = :id` | `store.py` `delete` | `DELETE /api/lectures/{id}` | One transaction: everything goes, or nothing |
| interviews, interview_* | `schema_v10.sql`: `BEGIN; CREATE TABLE interviews ...; CREATE INDEX interviews_by_owner ...; CREATE TABLE interview_lectures / interview_questions / interview_answers ...; PRAGMA user_version = 10; COMMIT;` | `db.py` `open_db` | Server start, version 9 only | New tables only: no v9 row is read or changed |
| provider_usage, lectures | `schema_v11.sql`: `BEGIN; CREATE TABLE provider_usage (day, provider, model, requests, PRIMARY KEY (day, provider, model)) STRICT; ALTER TABLE lectures ADD COLUMN transcribed_locally INTEGER NOT NULL DEFAULT 0; PRAGMA user_version = 11; COMMIT;` | `db.py` `open_db` | Server start, version 10 only | One new table and one defaulted column: every v10 row is kept, every old lecture reads 0 |
| provider_usage | `INSERT INTO provider_usage ... VALUES (:day, :provider, :model, :n) ON CONFLICT (day, provider, model) DO UPDATE SET requests = requests + :n` | `providers/budget.py` `Budget.count` | Every provider request, live Groq Whisper too (n = 2 for the language pick), and every `local` Observe chunk; fire-and-forget | An upsert is one statement, so no read-then-write race; the count in memory is what the chain checks, so the write is never awaited |
| provider_usage | `SELECT day, provider, model, requests FROM provider_usage WHERE day IN (...)` | `budget.py` `load_rows` | Server start | Today's counts only, so a restart keeps the day's budget |
| provider_usage | `SELECT * FROM provider_usage` on a `mode=ro` connection | `vaani/usage.py` | `python -m vaani.usage`, by hand | Read-only: safe while the server runs, never migrates |
| lectures | `UPDATE lectures SET transcribed_locally = 1 WHERE id = :lecture_id`, in `finish_chunk`'s transaction | `lectures/store.py` `finish_chunk` | A chunk transcribed by `local` | In the chunk's own transaction: the flag and the segments land together |
| interviews, interview_lectures | `INSERT INTO interviews ... 'planning'`; `INSERT INTO interview_lectures ...` per lecture | `interviews/store.py` `create` | `POST /api/interviews` | One transaction, so an interview never exists without its lectures |
| interview_questions, interview_lectures, interviews | `INSERT INTO interview_questions ...` per question; `UPDATE interview_lectures SET quota ...`; `UPDATE interviews SET state = 'planned' ... WHERE id = :id AND state = 'planning'` | `store.py` `planned` | The planner job finishes | One transaction; the state guard means a plan landing after a restart marked it failed changes nothing |
| interviews | `UPDATE interviews SET state = 'scoring', end_reason, ended_at ... WHERE id = :id AND state IN ('planned', 'live')` (and `'score_failed'` -> `'scoring'` for a retry) | `store.py` `end`, `rescore` | `POST .../end`, `POST .../score`, startup | A compare-and-set: of two racing ends, only one changes a row; the other gets 409 |
| interview_answers | `INSERT OR REPLACE INTO interview_answers ...` | `store.py` `save_answer` | Each answer, on every change: a piece added, redo, skip, hint, repeat | One row per question, replaced as it changes, so an interview cut short keeps what was said |
| interview_answers, interviews | `UPDATE interview_answers SET results_json, score ...`; `UPDATE interviews SET state = 'scored', report_json, score_pct ... WHERE state = 'scoring'` | `store.py` `scored` | The scoring job finishes | One transaction: the report and the per-answer scores land together |
| sessions | `INSERT INTO sessions (id, started_at, persona, mode) VALUES (...)` | `turn_log.py` `TurnLog.__init__` | `session.start` | One row per connection, written first so its turns can reference it |
| turns | `INSERT INTO turns (id, session_id, turn_index, outcome, ..., end_to_first_audio_ms) VALUES (...)` | `turn_log.py` `TurnLog.state_changed` / `session_closed` | A turn ends: move to `idle` or `cancelling`, or the socket closes mid-turn | Built when the turn is over, so it is never between end of speech and first audio; one INSERT of a finished row, never updated |
| sessions | `UPDATE sessions SET ended_at = :ended_at, end_reason = :end_reason WHERE id = :id` | `turn_log.py` `TurnLog.session_closed` | The connection ends | The end is only known then; one UPDATE of the row inserted at start |
| turns, sessions | `SELECT t.outcome, t.end_to_asr_ms, ... FROM turns t JOIN sessions s ON s.id = t.session_id WHERE ...` (optional `date(s.started_at, 'localtime') = :date`, `t.session_id = :session`, `s.mode = :mode`; `t.input = :input`, `voice` unless `--input text` or `all`) | `backend/scripts/turn_stats.py` | Run by hand | Read-only (`mode=ro`); percentiles are computed in Python with the same nearest-rank p95 as `telemetry.py` |

## g. Where the details live

- The WebSocket protocol (every message, field, error code and version): [`docs/contracts.md`](../contracts.md); the voice studio's routes are its section 4, lecture mode's its section 5, the mock interview's its section 7.
- Every voice studio setting, with the reason for its value: `studio/config.toml`; the measurements behind them: `docs/findings/voice-studio/`.
- The latency numbers and the budget: [`docs/findings/perf-1-latency-budget.md`](../findings/perf-1-latency-budget.md).
- Every runtime setting, with the reason for its value: `backend/config.toml`.
- How each step was built and why: the per-PR documents in `backend-learning/` and `frontend-learning/`.
- Every stack choice, the protocol messages and the SQL, each with the alternative we rejected: [`STACK.md`](STACK.md).
- The backend in the order it runs, function by function, with an index of every backend file: [`BACKEND_WALKTHROUGH.md`](BACKEND_WALKTHROUGH.md).

## Known gaps on `dev`

- Provider chains (feat/provider-chain, `backend-learning/44-provider-chains.md`): only daily request caps are counted; per-minute limits (Gemini 15 a minute, Groq's 8K tokens a minute) are left to the vendors' 429 and Retry-After. Smoke runs (`docs/findings/provider-chain/smoke_20261210.txt`, n = 1 each): talk on Groq through the new chain, first token 837 ms; talk on OpenRouter `meta/muse-ember-1.1:free`, first token 8200 ms with the whole reply arriving at once, so OpenRouter was removed from the talk chain (it stays in planner, scoring and Observe analysis); OpenRouter JSON mode returned valid JSON. Gemini and Cerebras not called live. A model value or chain entry that looks like an API key stops startup (`chains.refuse_keys`, `[chains] secret_prefixes`), after one leaked through `VAANI_OPENROUTER__MODEL` in a smoke run.
- Observe's JSON (fix/pre-demo): one real re-analysis of the lecture that had failed with
  invalid JSON passed both old failures, with no invalid JSON in 10 JSON-mode replies, but
  lost a different topic's assessment to two Gemini 503s in a row (13 requests,
  `docs/findings/observe-json/reanalyse_4d6e0a89_20261209.txt`). A failed part can only be
  redone with `scripts/lecture_reanalyse.py`; the page has no re-run button. JSON mode was
  tried on that one lecture only.
- Groq's free tier is shared by everyone using the key; past its limit it answers HTTP 429 and the chain fails over to Gemini. For `openai/gpt-oss-20b` the limits are 1000 requests a day and 8000 tokens a minute; how many turns a minute that allows was not measured (`backend-learning/15c-groq-primary.md`).
- LLM requests sometimes fail without a rate limit. On 2026-10-14, Groq failed 4 of 138 probe requests (3 timeouts after 10.0, 17.7 and 10.0 s; 1 connect error after 18.8 s) and Gemini 1 of 21 (a timeout after 11.3 s); none was an HTTP 429 (`docs/findings/guardrails/timeouts_20261014.txt`, `summary_20261014.txt`). `timeout_s` (10 s for both) counts each step of a request, so the wait can be longer than 10 s in total. In a live turn the user would hear nothing for that long, and then get Gemini's reply (failover is allowed before the first word). Slow answers are a second problem: Groq's first token had p95 6973 ms over the 37 round-3 probes, and Gemini's p50 was 2413 ms over 8. Not seen in a live session yet. Planned fix, not built: a **first-token deadline**, one limit on the whole wait for the first word, after which the chain fails over at once.
- The persona prompts (round 3 of `feat/guardrails`, `backend-learning/20-guardrails.md`) still fail 4 of the 8 pass criteria on Groq, over 37 probe questions judged by Claude, not by a person (`docs/findings/guardrails/judged_round3_groq_claude.txt`): English questions answered in Hindi 6 of 12 (limit 2); "I'll remind you" promises 6 (limit 1); the user addressed with feminine verbs 3, all by the female default persona (limit 0); Latin words in a Hindi reply 4 (limit 1), which the Hindi voice misreads (`speaker.py` logs them). Claimed actions, invented live data, a wrong date or time, over-refusals and personal names: 0. Gemini had none of the four failures, on 8 replies only (`judged_round3_gemini_claude.txt`). Since fix/language-and-login the server gives that hint per turn when the ASR picked the language (`pick_language`: on for Groq and for large-v3 on a GPU, off on the committed CPU config), as a note after the user's message (`backend-learning/26-language-follow-and-guard.md`); with the pick off, mirroring still depends on the prompt alone. What exists since feat/reply-language is a user's choice, not a hint: a session can force English or Hindi (protocol v0.10). On the same 12 English probes, forced English was answered in English 11 of 12 and forced Hindi in Hindi 12 of 12, against 6 of 12 in Hindi under mirroring in round 3; forced Hindi still addressed the user with feminine forms twice and left Latin words in 2 replies (`docs/findings/reply-language/judged_reply_language_groq_claude.txt`, judged by Claude). `any`, the default, is round 3's behaviour, unchanged.
- The backend sends no `telemetry` message. The conversation page's latency panel (`LatencyHud`), which never had data to show, was removed (`frontend-learning/17-conversation-ui-polish.md`); the browser-side parser (`useLatencyTelemetry.js`, `latencyTelemetry.js` and its test) is kept for that message after phase 1. The Studio page wires it to its "First sound · last turn" footer, which therefore always shows "---" and "Not measured yet".
- Seen in the live demo (2026-10-08/09), not measured in a run file: long sentences hit the 5 s ASR timeout (15 s was used, as a local `.env` override only); noise or echo caused false barge-ins that produced short made-up Hindi transcripts.
- After `ASR_FAILED` the pill and the orb stayed on "thinking" (live demo 2026-10-08/09; not reproduced since). Every `ASR_FAILED` path read in the fix/frontend-demo audit is followed by `turn.state idle`, and the browser only shows `turn.state`. Likely cause, not proven: after a timeout, the next turn's final waits for the timed-out decode's thread (`asr/runner.py`, `_run`), and its own `timeout_s` starts only when it runs, so `thinking` lasts that leftover decode plus up to 5 s. To settle with real mic data (the ASR timeout). Since fix/cut-turn-race, `test_cut_turn_race.py` checks `error ASR_FAILED` then `idle` for a recogniser error and a timeout in both `vad` and `ptt` sessions (fakes only), and a cut turn's failed transcript no longer moves the state.
- Push-to-talk in the browser (fix/frontend-demo) has not been run in a real browser session: the worklet's end marker, Space handling and the local stop are checked by reading the code, and `npm test` covers only `pttPress.js` and `turnFilter.js`. Stop press to first audible sample was not measured.
- A turn cut while it is still being transcribed still sends its `transcript.final` (contracts.md section 2.4), or `ASR_FAILED` if transcription fails; the error banner can then show for a turn the user already abandoned. The cut-turn race fix (`backend-learning/19-cut-turn-race.md`) is checked with fakes only, not in a live run.
- After `TTS_FAILED` the streamed reply stays on screen as an ordinary line; only the banner says it was not spoken.
- With `[asr].engine = "groq"` (feat/groq-stt) every turn's audio is uploaded to Groq. `whisper-large-v3` is used because `-turbo` with our romanized prompt wrote even pure Hindi in Latin letters (`docs/findings/groq-stt/smoke_20261125.txt`); large-v3 wrote Hindi in Devanagari and English in Latin, but on 2 clips only, one request each (`docs/findings/groq-stt/script_20261125.txt`). Its latency through the runner was not measured. The turn log does not record which ASR engine ran (no column; schema unchanged). Groq's free-tier STT limits were not read from the console; the 20 a minute / 2,000 a day in `config.toml` are the docs' Developer-plan numbers.
- Text input (protocol v0.13, section d5): a text sent while the user is speaking is refused, not queued. The server's refusal carries no request id, so the page links a `BAD_MESSAGE` to its text by timing; a `BAD_MESSAGE` from another cause while a text is in flight would show as the box's note, not the banner. The server-refusal path was not reproduced in a live run (the page's own checks caught every case tried).
- `backend/tests/test_turn_log.py::test_a_socket_closed_mid_reply_is_a_closed_row` fails on `dev` as of 2026-12-05 (no `turns` row written; 3 of 3 runs). Not investigated.
- Files over the ~300-line limit: `backend/vaani/turns.py` (509 since feat/lecture-quality added `on_user_text`, 630 since feat/mock-interview's interviewer wiring and button routing; to be split into one module per input path, speech, push-to-talk and text, in its own PR), `config.py` (611: 585 since feat/lecture-mode-core added `[lecture]`, then feat/lecture-quality's lecture and text-input keys; feat/render-deploy added `served_personas`, its check, `[frontend]` and the Piper thread count, and fix/language-and-login the pick and `[reply_language]` settings, so it should be split into one module per settings group), `protocol.py` (451 since v0.14), `gateway.py` (423 since v0.14); `reply.py` went down from 329 to 300 when fix/language-and-login moved its stream loop to `reply_stream.py`; `frontend/src/hooks/useAudioCapture.js` (543: grew from 369 with push-to-talk, the flushed-turn filter, the reply language and text input to 591, then down when feat/sign-and-text-input moved the mic graph to `micGraph.js` and feat/observe-trust removed `stopMic`; 573 now, with the interview's `pttSplit`), `frontend/src/pages/ConversationPage.jsx` (464), `backend/vaani/lectures/analyze.py` (312, since feat/observe-trust's delivery lines). `StudioPage.jsx` is back under the limit (285) with the Sign wiring gone. `turns.py` is to be split in a follow-up PR; `useAudioCapture.js` after phase 1.
- The enrolment endpoints the browser calls (`/api/enrol/upload`, `/status`, and the assumed `/api/enrol/verify/{id}/render` and `/approve`) are not served by the backend and not in `contracts.md`; every enrolment screen past recording shows a "not available" error against the real server. Files over ~300 lines in the frontend enrolment code: `src/api/enrolApi.js` (409), `EnrolRecordPage.jsx` (550) and the consent, record and validation stylesheets.
- Database timings: "end of speech" in hands-free mode is VAD's `speech_ended`, which lags the last sound (`perf-1-latency-budget.md`); "first audio" is the first frame sent, not heard. No `measure_turn.py` run has checked the rows against a real turn (`backend-learning/18-database.md`).
- The database writer's queue is unbounded: a stalled disk would hold rows in memory. A row whose write fails is lost (logged as a warning).
- The "hmm after a barge-in" discard works only under a test override (`min_utterance_ms=300` in `test_barge_in.py`); at the default (40) a barge-in's turn always has enough voiced frames, so the "hmm" is answered (`backend-learning/14-tuning.md`).
- Sign-in (feat/google-auth) has no early revocation: a copied cookie works until it expires (7 days); removing the email from `[auth] allowed_emails` or changing the session secret stops it, after a restart. Who opened a session is not recorded in the database. A cookie that expires mid-conversation is only noticed at the next connect, and the browser cannot read the 403 (it sees close code 1006). The scripts that open `/ws/session` (`fake_client.py`, `measure_turn.py` and the like) send no cookie or Origin, so their server needs `VAANI_AUTH__ENABLED=false`. No sign-in against Google has been timed. The `/login` page (feat/login-page) has not signed in against Google at all yet: only its DEV previews were checked in a browser; the full flow needs a Google OAuth client with `http://localhost:5173` as an authorised origin and auth turned on. feat/frontend-auth was checked with tests, lint, a build and a WebSocket timing script only, not in a browser: the gate, the refused-handshake path, the dark `/login` and a real Google sign-in have not been seen running. The Vite proxy adds about 3.5 ms p50 to the handshake and 0.2 ms p50 per message (`docs/findings/frontend-auth/proxy_20261118.txt`); mic-stop to first audio through the proxy was not measured. A quick Cloudflare tunnel gets a new address each run, which must be added to `[auth] allowed_origins` (`VAANI_AUTH__ALLOWED_ORIGINS`) and to the Google client's authorised origins every time.
- The session's reply language (protocol v0.10) is not in the database: `sessions` has no column for it (schema v1, no migrations), so `turn_stats.py` cannot split turns by it. A forced reply's voice is also not recorded; `reply_script` is the script of the first chunk SPOKEN, which in a forced session is now always the forced one (fix/language-and-login: the wrong-script reply is retried or replaced, never said). The language the ASR picked is not recorded either.
- The Render deployment (feat/render-deploy, `backend-learning/24-render-deploy.md`) runs on 0.1 of a CPU. Measured at `docker run --cpus=0.1 --memory=512m` with the shipped settings, not on Render itself: Piper's real-time factor (synthesis time over audio length) was 0.78 to 1.12 per chunk, so a chunk takes about as long to make as to play and gaps between chunks are likely (not listened to); mic stop to first audio p50 2354 ms over 2 turns; 29.4 s from start to the first `/health` answer (`docs/findings/render-deploy/gate_20261125-200939.txt`). It is a fallback for showing the app with the laptop off, not the real-time demo: the under-1,000 ms target needs a machine with real CPU.
- On Render the SQLite file (`backend/data/vaani.db`) is on a disk that is wiped whenever the instance stops: on every redeploy, restart, and spin-down after about 15 minutes idle. The server starts with an empty database each time (`open_db` creates the schema), so nothing breaks, but every recorded session and turn is lost.
- Spend caps reset on every cold start: `RequestCap` counts per process (200 LLM and 200 Groq speech-to-text requests for live turns, and a separate 2,000 for lecture chunks since feat/lecture-quality), and a Render free instance is a new process after each spin-down. The real ceiling there is Groq's own free-tier rate limit on the shared key (HTTP 429), not our cap.
- The browser still offers all three personas: its list is hardcoded in `frontend/src/talk/talkContent.js`. On Render only `default` is served, so picking tutor or support gets `PERSONA_NOT_SERVED` (protocol v0.12) shown in the error banner with the server's message. The frontend's `ERROR_CODES` list (`src/turnState/turnContracts.js`) does not have the new code yet; the banner falls back to the server's message.
- The Vultr GPU deployment (feat/vultr-gpu, `backend-learning/35-vultr-gpu-deploy.md`) has been built and warmed up only on the laptop GPU, not on Vultr: the A16's latency, its vGPU driver version and Google's acceptance of an sslip.io origin are unmeasured. Spend caps still reset on every container restart.
- The Vultr CPU deployment (feat/vultr-cpu, `backend-learning/36-vultr-cpu-deploy.md`) has been built locally, not on Vultr: warm-up time, the thread split (three syntheses, one thread each) and turn latency with Groq speech to text from Vultr are unmeasured. With the language pick, a turn costs two Groq speech requests, so the per-process cap of 200 is 100 turns until the app restarts.
- Lecture mode (`backend-learning/27-lecture-mode.md`, `28-lecture-quality.md`, `30-observe-analysis.md`) has been run only on a 169 s synthetic English lecture (Windows SAPI voices) on large-v3 on the GPU: `scripts/lecture_eval.py` passes 12 of 12 checks on it with the three-stage analysis, 5 model requests (`docs/findings/lecture-mode/eval_synthetic_20261205.txt`, `report_v2_20261205.json`); with report v3 and a scope note on the third law (feat/observe-ui), 16 of 16, 5 model requests (`eval_synthetic_v3_20261205.txt`, `report_v3_20261205.json`). The browser page still reads report v1 and does not send `purpose` or `expectations`, so creating a lecture from it fails until the frontend follows. Never on a real classroom, on Hindi or Hinglish speech, or on a lecture longer than one 10-minute analysis window. With `[asr].engine = "groq"` lectures were never sent to the real API; Groq's daily audio limit allows at most 8 lecture-hours a day, shared with live turns (doc 27). There are no browser pages yet.
- Delivery (measured, feat/observe-trust) has been run only on the synthetic lecture (Windows voices): pace 175 wpm, pitch spread 2.38 semitones, no monotone or low-energy stretch (`docs/findings/lecture-mode/eval_synthetic_trust_20261206.txt`, `report_v3_trust_20261206.json`). The pitch tracker is validated on tones and synthetic vowels (median error at most 0.67%), but `monotone_max_st` (1.0) is not calibrated on a real classroom: pitch spread is measured inside each segment, and three real speech clips read 1.02 to 2.00 semitones (`pitch_validation_20261206.txt`). Pace counts words split by spaces, so a Hindi transcript's pace is in Whisper's words, not syllables.
- The Hindi report language (feat/observe-trust) is tested with a scripted model only: no report has been written in Hindi by the real analysis model yet.
- When a local `frontend/dist` exists (it is gitignored, and left over from any `npm run build`), the local backend on :8000 also serves that build at `/`, possibly stale. Vite on :5173 is unaffected.
- Mock interview (feat/mock-interview, section d7): planning, the session and scoring have run only against fakes and scripted models in tests; planning was measured on the synthetic lecture only (6 of 7 kept); no real scoring request has completed yet, so scoring agreement and whether a planted wrong statement is caught are not measured (`backend/scripts/interview_eval.py` and `interview_run.py` are ready). Scoring has no JSON mode until the provider fix from dev is merged. Version 1 reports (stored before report version 2) are not rebuilt: both report routes answer `409 INTERVIEW_REPORT_OUTDATED`. Lectures analysed before LECTURE API v0.8 are not selectable until re-analysed. The server must run a single worker: live interviews are found through an in-memory dict.
- `db.py`'s writer thread stops for good if a coroutine awaiting `DbWriter.submit` is cancelled before the write lands: `set_result` on a cancelled future raises `InvalidStateError` in the writer thread (found by feat/mock-interview's socket-drop test; the interview end is now shielded from it, other callers are not). Not fixed: outside that PR's files.
- The server is started with `uvicorn vaani.app:create_app --factory` (feat/mock-interview): there is no module-level `app`, so importing `vaani.app` (a test helper, a script) never opens or migrates the database.

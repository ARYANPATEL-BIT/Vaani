"""FastAPI application for the Vaani backend.

Builds the app with an "application factory" — `create_app()` returns a fresh
FastAPI instance rather than creating one at import time. That keeps tests
isolated (each test can build its own app) and keeps construction explicit.
There is NO module-level app (feat/mock-interview): uvicorn builds it with
`uvicorn vaani.app:create_app --factory`, so importing this module (a test
helper, a script) never opens or migrates the database or loads a model.

Routes: GET /health here, a liveness check that reports status and version
and DELIBERATELY exposes no configuration or secrets; the /ws/session
WebSocket, defined in gateway.py; Google sign-in (/auth/google, /auth/me,
/auth/logout), defined in auth.py; and lecture mode (/api/lectures/...),
defined in lectures/api.py; the history page's API (/api/history/...),
defined in history.py; and the mock interview (/api/interviews/...),
defined in interviews/api.py. All are added with include_router.
When frontend/dist exists (the Docker image), every other GET path serves
the built browser app (_serve_frontend, feat/render-deploy).

The session and turn database (db.py) is opened here, at startup, and its
writer thread is stopped on shutdown (the lifespan below).
"""

import logging
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from vaani import __version__
from vaani.asr import Recognizer, build_recognizer
from vaani.asr.fallback import build_observe_stt
from vaani.auth import check_settings
from vaani.auth import router as auth_router
from vaani.auth import verify_google as google_verifier
from vaani.config import AuthSettings, Settings, get_settings
from vaani.db import DbWriter, open_db, resolve
from vaani.gateway import router as gateway_router
from vaani.history import HistoryStore
from vaani.history import router as history_router
from vaani.interviews.api import router as interview_router
from vaani.interviews.jobs import InterviewJobs
from vaani.interviews.store import InterviewStore
from vaani.language import LANGUAGES
from vaani.lectures.analyze import Analyzer
from vaani.lectures.api import LectureError, error_response
from vaani.lectures.api import router as lecture_router
from vaani.lectures.model import Pacer
from vaani.lectures.store import LectureStore
from vaani.lectures.transcribe import LectureWorker
from vaani.providers.base import LLMProvider
from vaani.providers.budget import open_budget
from vaani.providers.chains import build_job_chains
from vaani.spend import RequestCap
from vaani.tts import Synthesizer, TtsError, build_synthesizers
from vaani.vad import load_model

log = logging.getLogger("vaani.app")
# First path segments the frontend fallback never answers: an unknown
# /auth/... or /ws/... is a real 404, not the app's HTML page.
API_PREFIXES = {"auth", "ws", "health", "api"}
# Config paths are relative to backend/, whatever the working directory.
_BACKEND_ROOT = Path(__file__).resolve().parent.parent


def _configure_logging() -> None:
    """Make the project's own INFO logs visible.

    Uvicorn only configures its own loggers, and Python's root logger defaults
    to WARNING with no handler — so our INFO lines (like the per-second frame
    count) would be dropped. We attach one handler to the top-level "vaani"
    logger and set it to INFO. `propagate` stays True so pytest's caplog, which
    listens at the root logger, still captures these records in tests. The
    guard makes this safe to call once per created app without stacking
    duplicate handlers.
    """
    logger = logging.getLogger("vaani")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s: %(name)s: %(message)s"))
        logger.addHandler(handler)


def create_app(
    settings: Settings | None = None,
    recognizer: Recognizer | None = None,
    llm: LLMProvider | None = None,
    synthesizer: Synthesizer | None = None,
    verify_google: Callable[[str, AuthSettings], dict] | None = None,
    analysis_llm: LLMProvider | None = None,
) -> FastAPI:
    """Build and return a configured FastAPI application.

    Reads settings once (cached) to title the app, registers routes, and hands
    back the instance. No global app object is created at import time.

    `settings` is normally left as None and pulled from `get_settings()`. Tests
    pass an explicit Settings object to, for example, shrink the gateway's
    frame-log interval without touching the environment.

    `recognizer`, `llm`, `synthesizer`, `verify_google` and `analysis_llm`
    (lecture analysis) are for tests only: stand-ins used instead of the
    real ones (no test calls Google).
    """
    settings = settings or get_settings()
    _configure_logging()
    # Sign-in first of all: enabled with a missing client ID, secret or
    # allowlist raises AuthConfigError naming the variable (never its value).
    if settings.auth.enabled:
        check_settings(settings.auth)
    # The database first: a file that cannot be opened raises DbOpenError and
    # the server refuses to start, its message naming [db].enabled = false.
    db = None
    if settings.db.enabled:
        db = DbWriter(open_db(settings.db.path), settings.db.close_timeout_s)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """Runs around the server's life. At start: the lecture worker (its
        queued chunks re-queued). At shutdown: the worker stops, then the
        database writer finishes its queue (for at most close_timeout_s)."""
        worker = getattr(app.state, "lecture_worker", None)
        jobs = getattr(app.state, "interview_jobs", None)
        if worker is not None:
            await worker.start()
        if jobs is not None:
            await jobs.start()
        yield
        if jobs is not None:
            await jobs.stop()
        if worker is not None:
            await worker.stop()
        if db is not None:
            db.close()

    app = FastAPI(title=settings.app_name, version=__version__, lifespan=lifespan)
    # The writer, shared by every session (None: [db] disabled).
    app.state.db = db
    # Stash settings so the WebSocket endpoint can read them off the app.
    app.state.settings = settings
    # What POST /auth/google calls to check a Google ID token.
    app.state.verify_google = verify_google or google_verifier
    # The browser app (e.g. http://localhost:5173) is another origin than this
    # server (:8000), so its fetch() calls need CORS: these headers tell the
    # browser that page may call us and read the answer. allow_credentials
    # lets the cookie go along; it requires an exact origin list, never "*".
    # WebSockets are not covered by CORS: gateway.py checks their Origin.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.auth.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type"],
    )
    # Load the VAD model now, at startup, never per session or per frame.
    # load_model is cached, so every app built in this process (tests build
    # many) shares the one loaded copy; the load time is logged once.
    if settings.vad.enabled:
        app.state.vad_model = load_model(
            settings.vad.model_path, settings.vad.model_sha256
        )
    # Same for speech recognition: load (and warm up) once at startup, so a
    # bad model name or a missing GPU fails here, not on a user's first turn.
    # build_recognizer caches the Whisper model. With [asr].engine = "groq"
    # there is no model: a missing VAANI_GROQ_API_KEY fails here instead. A
    # misconfiguration raises: the server refuses to start rather than run
    # without transcripts.
    # ONE Budget (the daily request counts, today's loaded from the
    # database) for the process: live Groq Whisper and every chain below.
    budget = open_budget(settings.budget, db, resolve(settings.db.path))
    if recognizer is not None:
        app.state.recognizer = recognizer
    elif settings.asr.enabled:
        app.state.recognizer = build_recognizer(
            settings.asr, settings.audio.sample_rate, settings.groq_api_key, budget
        )
    # The provider chains, one per job ([chains], providers/chains.py), built
    # once and shared by every session: their HTTP clients keep connections
    # open between turns. ONE RequestCap (the per-process spend limit) and
    # the one Budget for every chain. A provider without its key is dropped
    # with a log line; a chain left empty raises here, naming the job: the
    # server refuses to start. A test's `llm` stands in for talk and judge.
    cap = RequestCap(settings.llm.max_requests_per_process)
    chains = {}
    if llm is not None:
        app.state.llm = app.state.judge_llm = llm
    elif settings.llm.enabled:
        chains = build_job_chains(settings, cap, budget)
        app.state.llm, app.state.judge_llm = chains["talk"], chains["judge"]

    # The voices, loaded (and warmed up) once at startup and shared, like
    # Whisper: persona key -> language -> synthesiser (day 15; per language
    # since feat/english-voice). A persona missing a voice for any language,
    # or a missing or wrong voice file, raises: the server refuses to start
    # rather than reply in silence. A test's single stand-in speaks for every
    # served persona in every language. Only SERVED personas get voices
    # (feat/render-deploy): the others are refused at session.start.
    if synthesizer is not None:
        app.state.synthesizers = {
            persona: dict.fromkeys(LANGUAGES, synthesizer)
            for persona in settings.served_personas
        }
    elif settings.tts.enabled:
        voices = settings.tts.piper.voices
        voiceless = sorted(
            f"{persona}.{language}"
            for persona in settings.served_personas
            for language in LANGUAGES
            if language not in voices.get(persona, {})
        )
        if voiceless:
            raise TtsError(f"no [tts.piper.voices] entry for {voiceless}")
        # Hand over only the served personas' voices, so only they load:
        # each holds about 100 MB of RAM (render-deploy step 0). A copy, so
        # the shared Settings object keeps every persona's voices.
        tts = settings.tts.model_copy(deep=True)
        tts.piper.voices = {p: voices[p] for p in settings.served_personas}
        app.state.synthesizers = build_synthesizers(tts)

    @app.get("/health")
    def health() -> dict[str, str]:
        """Liveness probe.

        Returns only a fixed status string and the app version. It reads
        nothing from Settings and touches no secret, so this endpoint can never
        leak configuration even if Settings later grows sensitive fields.
        """
        return {"status": "ok", "version": __version__}

    # The /ws/session WebSocket endpoint (session lifecycle + audio ingest).
    app.include_router(gateway_router)
    # POST /auth/google, GET /auth/me, POST /auth/logout.
    app.include_router(auth_router)
    # Lecture mode: a lecture lives in the database, so it needs [db] too.
    if settings.lecture.enabled and db is not None:
        # A test's one `analysis_llm` stands in for all three analysis jobs.
        def job_llm(job: str) -> LLMProvider | None:
            return analysis_llm if analysis_llm is not None else chains.get(job)

        store = LectureStore(db, resolve(settings.db.path))
        app.state.lecture_store = store
        # ONE pacer for every analysis-model request of the process: lecture
        # reports and mock-interview planning and scoring share its slots.
        pacer = Pacer(settings.lecture.analysis_min_interval_s)
        # Uploads are cut at pauses Silero finds: the same cached model as
        # live turns, loaded even when [vad].enabled is false (that switch
        # is for measuring the live path).
        app.state.lecture_vad = load_model(
            settings.vad.model_path, settings.vad.model_sha256
        )
        lecture_recognizer = getattr(app.state, "recognizer", None)
        # Observe's speech-to-text chain (asr/fallback.py): Groq, then this
        # machine's faster-whisper. A test's recogniser is used as it is.
        if recognizer is None and lecture_recognizer is not None:
            lecture_recognizer = build_observe_stt(settings, lecture_recognizer, budget)
        app.state.lecture_worker = LectureWorker(
            store,
            settings.lecture,
            _BACKEND_ROOT / settings.lecture.audio_dir,
            lecture_recognizer,
            Analyzer(
                store,
                settings.lecture,
                job_llm("observe_analysis"),
                pacer,
                chains=settings.chains,
            ),
            app.state.lecture_vad,
            settings.vad.threshold,
        )
        app.include_router(lecture_router)
        app.add_exception_handler(LectureError, error_response)
        # Mock interview: it reads analysed lectures, so it needs lecture mode.
        if settings.interview.enabled:
            interview_store = InterviewStore(db, resolve(settings.db.path))
            app.state.interview_store = interview_store
            app.state.interview_jobs = InterviewJobs(
                interview_store,
                settings.interview,
                job_llm("planner"),
                job_llm("scoring"),
                pacer,
                settings.chains,
            )
            # Interview id -> its running Interviewer, so the end route can
            # stop a live session. In memory: correct only because the server
            # runs ONE worker process (every Dockerfile and compose file).
            app.state.live_interviews = {}
            app.include_router(interview_router)
    # The history page's API: past conversations and lectures, per account.
    if settings.history.enabled and db is not None:
        app.state.history_store = HistoryStore(db, resolve(settings.db.path))
        app.include_router(history_router)
        app.add_exception_handler(LectureError, error_response)
    # Last: its catch-all route must come after every API route, because
    # routes are matched in the order they were added.
    dist = _BACKEND_ROOT / settings.frontend.dist_dir
    if dist.is_dir():
        _serve_frontend(app, dist.resolve())

    return app


def _serve_frontend(app: FastAPI, dist: Path) -> None:
    """Serve the Vite build (frontend/dist) at /, from this same origin.

    A file that exists (/assets/index-abc.js, /favicon.svg) is sent as is.
    Any other path gets index.html, and the browser's router (react-router)
    then draws /login, /talk and so on: a "single-page app" has one HTML
    page for every address. A WebSocket upgrade never matches a GET route,
    so /ws/session is unaffected.
    """
    index = dist / "index.html"

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str) -> FileResponse:
        if path.split("/", 1)[0] in API_PREFIXES:
            raise HTTPException(status_code=404)
        file = (dist / path).resolve()
        # resolve() collapses any "..", then is_relative_to checks the result
        # is still inside dist: "../../etc/passwd" can never be sent.
        if file.is_file() and file.is_relative_to(dist):
            return FileResponse(file)
        return FileResponse(index)

    log.info("serving the frontend build from %s", dist)

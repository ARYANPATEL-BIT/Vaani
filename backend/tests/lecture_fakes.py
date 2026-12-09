"""Stand-ins and helpers shared by the lecture-mode tests.

SegmentRecognizer: a recogniser whose transcribe_segments returns fixed
segments (no model). ScriptedAnalysisLLM: a language model that returns
fixed replies, in order, and records what it was asked. make_audio: a tone
encoded with PyAV into any container, so no binary fixture is committed.
structure / judgement / notes: valid replies for the three analysis stages.
"""

import asyncio
import json
import threading
from pathlib import Path

import av
import numpy as np
from fastapi.testclient import TestClient

from vaani.app import create_app
from vaani.asr.base import AsrError, Recognizer, Segment, Transcript
from vaani.auth import COOKIE_NAME, sign_cookie
from vaani.config import AuthSettings, DbSettings, LectureSettings, Settings
from vaani.providers.base import LLMProvider, TextChunk

SECRET = "s" * 32
ORIGIN = "http://localhost:5173"
OWNER = "teacher@example.com"
OTHER = "someone@example.com"
RATE = 16000


class SegmentRecognizer(Recognizer):
    """Every chunk gets two segments, at 1-4 s and 5-9 s of the chunk.

    The calls numbered in `fail_calls` (1 = the first) raise AsrError;
    `gate`, when cleared, holds every call until a test sets it.
    """

    def __init__(self, fail_calls: set[int] = frozenset()) -> None:
        self.calls = 0
        self.picks: list[bool] = []  # pick_language of each call
        self.fail_calls = fail_calls
        self.gate = threading.Event()
        self.gate.set()

    async def transcribe(self, pcm, cancel) -> Transcript | None:
        raise AssertionError("lecture mode must not call transcribe()")

    async def transcribe_segments(
        self, pcm, cancel, pick_language
    ) -> list[Segment] | None:
        self.picks.append(pick_language)
        self.calls += 1
        while not self.gate.is_set():
            if cancel.is_set():
                return None
            await asyncio.sleep(0.01)
        if self.calls in self.fail_calls:
            raise AsrError("scripted failure")
        return [
            Segment(1000, 4000, f"call {self.calls} part one", "en"),
            Segment(5000, 9000, f"call {self.calls} part two", "en"),
        ]


class ScriptedAnalysisLLM(LLMProvider):
    """Returns `replies[i]` for the i-th request (the last one repeats).

    Study-notes requests (one per topic, study_notes.py) are answered on the
    side, so the scripts for the other stages keep their order: recorded in
    `study_calls`, answered with `study(messages)` (default: one valid
    section citing the first segment the request was given).
    """

    def __init__(self, replies: list[str], study=None) -> None:
        self.replies = replies
        self.calls: list[list] = []
        self.study_calls: list[list] = []
        self.study = study or study_reply
        # The json_schema of every request, in order (None: no JSON mode).
        self.schemas: list[dict | None] = []

    async def stream(self, messages, cancel, json_schema=None):
        self.schemas.append(json_schema)
        if messages[0].content.startswith(STUDY_PROMPT_START):
            self.study_calls.append(list(messages))
            yield TextChunk(self.study(messages))
            return
        self.calls.append(list(messages))
        yield TextChunk(self.replies[min(len(self.calls), len(self.replies)) - 1])

    @property
    def total(self) -> int:
        """Every request, study notes included: what llm_calls counts."""
        return len(self.calls) + len(self.study_calls)

    async def aclose(self) -> None:
        pass


def lecture_settings(tmp_path: Path, **overrides) -> LectureSettings:
    """The committed [lecture] values, with audio in tmp_path, no retry or
    analysis pacing pause, and FIXED cuts every chunk_seconds
    (max_chunk_seconds = chunk_seconds leaves no stretch to search for a
    pause): these tests upload a tone, and check offsets, not pauses. Pause
    cutting: tests/test_lecture_audio.py.

    min_speech_fraction 0 keeps every segment: Silero hears no speech in a
    440 Hz tone, so the hallucination check would drop them all. The check
    and the pauses, on real speech: tests/test_lecture_speech_audio.py."""
    base = Settings(_env_file=None).lecture.model_dump()
    base.update(
        audio_dir=str(tmp_path / "audio"),
        retry_delay_s=0.0,
        analysis_min_interval_s=0.0,
        # No real 10 s / 30 s waits for a busy provider: the tests that
        # check them pass a fake wait (tests/test_model_overload.py).
        analysis_overload_waits_s=[],
        max_chunk_seconds=base["chunk_seconds"],
        min_speech_fraction=0.0,
        # No wait for "which topics did you complete?": a lecture finished
        # without an answer times out at once (every topic not completed).
        # tests/test_lecture_completion.py sets its own wait.
        completion_wait_s=0.0,
    )
    base.update(overrides)
    return LectureSettings(**base)


def make_app(tmp_path, recognizer=None, llm=None, auth=True, **lecture):
    settings = Settings(
        _env_file=None,  # a developer's backend/.env must not change these tests
        db=DbSettings(enabled=True, path=str(tmp_path / "v.db")),
        lecture=lecture_settings(tmp_path, **lecture),
        auth=AuthSettings(
            enabled=auth,
            google_client_id="test-client-id",
            session_secret=SECRET,
            allowed_emails=[OWNER, OTHER],
            allowed_origins=[ORIGIN],
        ),
    )
    return create_app(
        settings,
        recognizer=recognizer or SegmentRecognizer(),
        analysis_llm=llm,
    )


def headers(email: str = OWNER) -> dict:
    value = sign_cookie("sub", email, "T", 4102444800, SECRET)  # year 2100
    return {"origin": ORIGIN, "cookie": f"{COOKIE_NAME}={value}"}


PLAN = {
    "title": "Newton's laws",
    "subject": "Physics",
    "purpose": "classroom",
    "audience": "Class 9 A",
    "expectations": "explain and apply Newton's first two laws",
    "scheduled_start": "2026-12-03T10:00:00+05:30",
    "scheduled_end": "2026-12-03T10:05:00+05:30",
    "topics": [
        {"name": "First law"},
        {"name": "Second law", "scope_note": "only the definition today"},
    ],
}


def create_lecture(client: TestClient, email: str = OWNER) -> str:
    response = client.post("/api/lectures", json=PLAN, headers=headers(email))
    assert response.status_code == 201, response.text
    return response.json()["id"]


def tone(seconds: float, amplitude: float = 0.3) -> np.ndarray:
    t = np.arange(int(seconds * RATE)) / RATE
    return (amplitude * 32767 * np.sin(2 * np.pi * 440 * t)).astype(np.int16)


def make_audio(path: Path, seconds: float, codec: str, rate: int = 48000) -> Path:
    """Encode a 440 Hz tone (stereo, `rate` Hz) into `path` with `codec`."""
    t = np.arange(int(seconds * rate)) / rate
    mono = (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    with av.open(str(path), "w") as out:
        stream = out.add_stream(codec, rate=rate, layout="stereo")
        frame_size = stream.codec_context.frame_size or 1024
        fmt = stream.codec_context.format.name
        for i in range(0, len(mono), frame_size):
            piece = mono[i : i + frame_size]
            if len(piece) < frame_size and codec != "pcm_s16le":
                piece = np.pad(piece, (0, frame_size - len(piece)))
            planar = np.stack([piece, piece])
            frame = av.AudioFrame.from_ndarray(
                _as_format(planar, fmt), format=fmt, layout="stereo"
            )
            frame.sample_rate = rate
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode(None):
            out.mux(packet)
    return path


def _as_format(planar: np.ndarray, fmt: str) -> np.ndarray:
    """PyAV wants planar formats as (channels, n) and packed as (1, n*ch)."""
    data = planar
    if fmt.startswith("s16"):
        data = (planar * 32767).astype(np.int16)
    elif fmt.startswith("s32"):
        data = (planar * 2147483647).astype(np.int32)
    elif fmt.startswith("flt"):
        data = planar.astype(np.float32)
    if not fmt.endswith("p"):  # packed: channels interleaved in one row
        data = data.T.reshape(1, -1)
    return data


# --- valid model replies for the three analysis stages ------------------------


def structure(
    labels: dict[int, int], pairs: list[dict] = (), new_topics: list[str] = ()
) -> str:
    """Stage 1: {segment id: topic idx}, Q&A pairs and new topics as given."""
    return json.dumps(
        {
            "new_topics": list(new_topics),
            "labels": [{"segment_id": k, "topic_idx": v} for k, v in labels.items()],
            "qa_pairs": list(pairs),
            "addressed_open_items": [],
        }
    )


def pair(question: list[int], answer: list[int], outcome: str, topic: int) -> dict:
    return {
        "question_segment_ids": question,
        "answer_segment_ids": answer,
        "outcome": outcome,
        "topic_idx": topic,
    }


def judgement(
    concepts: list[tuple[str, str, list[int]]] = (("an example", "not_covered", []),),
    verdicts: list[tuple[list[int], str]] = (),
    tips: list[str] = ("tip one",),
) -> str:
    """Stage 2 for one topic: concepts (name, status, ids) and verdicts."""
    return json.dumps(
        {
            "concepts": [
                {
                    "concept": c,
                    "status": status,
                    "segment_ids": ids,
                    "what_it_is": f"what {c} is",
                }
                for c, status, ids in concepts
            ],
            "qa_verdicts": [
                {
                    "question_segment_ids": ids,
                    "verdict": verdict,
                    "explanation": "the teacher said so",
                    "complete_answer_should_include": "the reason",
                }
                for ids, verdict in verdicts
            ],
            "improvement_tips": list(tips),
        }
    )


def notes() -> str:
    """Stage 3: strengths and top improvements."""
    return json.dumps(
        {
            "strengths": ["clear start", "good pace"],
            "top_improvements": ["add an example"],
        }
    )


STUDY_PROMPT_START = "You write study notes for ONE topic"


def study(
    sections: list[tuple[str, list[str], list[int]]], questions: object = None
) -> str:
    """Study notes for one topic: (heading, points, segment ids) per section,
    and, when given, the reply's "questions" value exactly as passed (so a
    test can send a malformed one)."""
    reply: dict = {
        "sections": [
            {"heading": h, "points": points, "segment_ids": ids}
            for h, points, ids in sections
        ]
    }
    if questions is not None:
        reply["questions"] = questions
    return json.dumps(reply)


def question(
    concept_idx: int = 0,
    level: str = "basic",
    scope: str = "taught",
    ids: list[int] = (0,),
    text: str = "What is it?",
    points: list[str] = ("point one", "point two"),
) -> dict:
    """One interview question as the model writes it (questions.Question)."""
    return {
        "concept_idx": concept_idx,
        "level": level,
        "scope": scope,
        "question": text,
        "key_points": list(points),
        "segment_ids": list(ids),
    }


def study_reply(messages) -> str:
    """The default: one section citing the first line the request was given."""
    first = int(messages[1].content.split("]", 1)[0].lstrip("["))
    return study([("As taught", ["the teacher's words"], [first])])

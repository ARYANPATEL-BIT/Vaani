"""Follow-up questions (interviews/follow_up.py, flow.py), end to end on
/ws/session with a SCRIPTED judge in place of the [llm] chain: partial ->
one follow-up; complete, no_answer, a timeout or any failure -> move on;
at most one follow-up per question; a follow-up that gives the answer away
is replaced; redo, skip, repeat and end during a follow-up; a cut while
judging; the setting off; a dropped socket; and the follow-up in scoring
and the report. No real model request."""

import asyncio
import json
import time

import pytest
from fastapi.testclient import TestClient

from tests.fake_tts import FakeSynthesizer
from tests.interview_fakes import interview_settings
from tests.lecture_fakes import ScriptedAnalysisLLM, lecture_settings
from tests.test_interview_scoring import answer, build, check, entry, question
from tests.test_interview_session import (  # noqa: F401 (scripted_vad: autouse)
    LINES,
    LangRecognizer,
    add_interview,
    begin,
    button,
    interview_events,
    of,
    rows,
    said,
    scripted_vad,
    state,
    text,
    wait_scored,
)
from tests.test_turn_tts import is_, until
from vaani.app import create_app
from vaani.config import DbSettings, GatewaySettings, Settings
from vaani.interviews import report_md, scoring
from vaani.providers.base import LLMProvider, ProviderUnavailableError, TextChunk
from vaani.spend import SpendCapExceededError

FOLLOW_UP = "What happens to it when nothing pushes it?"
PARTIAL = json.dumps({"verdict": "partial", "follow_up": FOLLOW_UP})
COMPLETE = json.dumps({"verdict": "complete", "follow_up": None})
NO_ANSWER = json.dumps({"verdict": "no_answer", "follow_up": None})
HANG = object()  # a step that never answers: only a timeout or a cut ends it
ANSWER = "it is about motion"  # shares no key point words


class Judge(LLMProvider):
    """The live chain, scripted: request i takes steps[i], a reply text, an
    exception to raise, or HANG. Like the real providers, it stops as soon
    as the token is set (streaming.until_cancelled)."""

    def __init__(self, *steps) -> None:
        self.steps = list(steps)
        self.prompts: list[list] = []
        self.schemas: list[dict | None] = []
        self.cut = False  # the token stopped a request

    @property
    def calls(self) -> int:
        return len(self.prompts)

    async def stream(self, messages, cancel, json_schema=None):
        self.prompts.append(list(messages))
        self.schemas.append(json_schema)
        step = self.steps[len(self.prompts) - 1]
        if step is HANG:
            await asyncio.wait_for(cancel.wait(), 30)  # the timeout cancels it
            self.cut = True
            return
        if isinstance(step, Exception):
            raise step
        yield TextChunk(step)

    async def aclose(self) -> None:
        pass


def make(tmp_path, judge: Judge, follow_ups=True, **cfg) -> TestClient:
    base = Settings(_env_file=None)
    settings = Settings(
        _env_file=None,
        gateway=GatewaySettings(echo_enabled=False, min_text_interval_ms=0),
        asr=base.asr.model_copy(update={"enabled": True}),
        db=DbSettings(enabled=True, path=str(tmp_path / "v.db")),
        lecture=lecture_settings(tmp_path),
        interview=interview_settings(**{"judge_timeout_s": 0.5, **cfg}),
    )
    app = create_app(
        settings,
        recognizer=LangRecognizer(),
        llm=judge,
        synthesizer=FakeSynthesizer(audio_ms_per_char=0.05),
        analysis_llm=ScriptedAnalysisLLM([json.dumps({"answers": []})]),
    )
    client = TestClient(app)
    client.__enter__()
    add_interview(client)
    if follow_ups:  # add_interview writes settings without the key: off
        on = {"question_count": 5, "difficulty": "mixed", "answer_language": "en",
              "follow_ups": True}  # fmt: skip
        client.app.state.db.submit(
            "test",
            [("UPDATE interviews SET settings_json = :s", {"s": json.dumps(on)})],
        ).result(timeout=5)
    return client


@pytest.fixture
def clients():
    made: list[TestClient] = []
    yield made
    for client in made:
        client.__exit__(None, None, None)


def row(tmp_path, idx=0) -> tuple:
    """(status, answer_text, follow_up_text, follow_up_answer)."""
    return rows(
        tmp_path,
        "SELECT status, answer_text, follow_up_text, follow_up_answer FROM "
        f"interview_answers WHERE question_idx = {idx}",
    )[0]


def judged_to_follow_up(ws) -> list:
    text(ws, ANSWER)
    return button(ws, "next")


# --- partial: one follow-up --------------------------------------------------------


def test_a_partial_answer_gets_one_follow_up(tmp_path, clients) -> None:
    # The object written twice: what broke Observe's parsing ("trailing
    # characters"). parse_reply reads the first value only.
    judge = Judge(f"{PARTIAL}\n{PARTIAL}")
    clients.append(client := make(tmp_path, judge))
    with client.websocket_connect("/ws/session") as ws:
        seen = begin(ws)
        seen += (judged := judged_to_follow_up(ws))
        assert interview_events(judged) == ["interview.judging", "interview.follow_up"]
        assert of(judged, "interview.follow_up") == [
            {"type": "interview.follow_up", "index": 0, "text": FOLLOW_UP}
        ]
        assert said(judged) == f"{LINES.judging_ack} {FOLLOW_UP} "
        # Pieces now answer the follow-up, sent back on their own.
        seen += (more := text(ws, "it keeps going"))
        assert of(more, "interview.answer") == [
            {"type": "interview.answer", "index": 0, "text": "it keeps going"}
        ]
        seen += (moved := button(ws, "next"))  # always moves on: no judge
        assert interview_events(moved) == ["interview.question"]
    assert judge.calls == 1
    assert row(tmp_path) == ("answered", ANSWER, FOLLOW_UP, "it keeps going")
    # The key points go to the judge, never to the socket.
    prompt = judge.prompts[0][1].content
    assert "inertia resists any change of motion" in prompt and ANSWER in prompt
    assert judge.schemas[0]["properties"]["verdict"]["enum"] == [
        "complete", "partial", "no_answer"
    ]  # fmt: skip
    assert not [m for m in seen if isinstance(m, dict) and "inertia" in json.dumps(m)]


@pytest.mark.parametrize("reply", [COMPLETE, NO_ANSWER])
def test_complete_or_no_answer_moves_on(tmp_path, clients, reply) -> None:
    judge = Judge(reply)
    clients.append(client := make(tmp_path, judge))
    with client.websocket_connect("/ws/session") as ws:
        begin(ws)
        moved = judged_to_follow_up(ws)
        assert interview_events(moved) == ["interview.judging", "interview.question"]
        assert said(moved) == f"{LINES.judging_ack} Question number 1? "
    assert judge.calls == 1
    assert row(tmp_path) == ("answered", ANSWER, None, None)


@pytest.mark.parametrize(
    "step, logged",
    [
        (HANG, "no reply within"),
        (ProviderUnavailableError("down"), "ProviderUnavailableError"),
        (SpendCapExceededError("cap"), "SpendCapExceededError"),
        ("not json at all", "invalid reply"),
        (json.dumps({"verdict": "maybe"}), "unknown verdict"),
    ],
)
def test_a_judge_failure_or_timeout_moves_on(
    tmp_path, clients, caplog, step, logged
) -> None:
    judge = Judge(step)
    clients.append(client := make(tmp_path, judge, judge_timeout_s=0.3))
    with client.websocket_connect("/ws/session") as ws:
        begin(ws)
        started = time.monotonic()
        moved = judged_to_follow_up(ws)
        assert time.monotonic() - started < 3
        assert interview_events(moved) == ["interview.judging", "interview.question"]
    assert row(tmp_path) == ("answered", ANSWER, None, None)
    assert logged in caplog.text and "moving on" in caplog.text


def test_at_most_one_follow_up_per_question(tmp_path, clients) -> None:
    judge = Judge(PARTIAL, PARTIAL, PARTIAL)
    clients.append(client := make(tmp_path, judge))
    with client.websocket_connect("/ws/session") as ws:
        begin(ws)
        judged_to_follow_up(ws)
        text(ws, "more")
        assert interview_events(button(ws, "next")) == ["interview.question"]
        assert judge.calls == 1  # the follow-up's next is never judged
        again = judged_to_follow_up(ws)  # a new question may get its own
        assert of(again, "interview.follow_up")[0]["index"] == 1
    assert judge.calls == 2


@pytest.mark.parametrize(
    "follow_up, cfg",
    [
        # Four words in a row from key point 0: it gives the answer away.
        ("Does it stay that way unless a force acts?", {}),
        (FOLLOW_UP, {"follow_up_max_chars": 20}),  # too long
        ("", {}),  # partial with no follow-up written
    ],
)
def test_a_follow_up_that_gives_too_much_is_replaced(
    tmp_path, clients, follow_up, cfg
) -> None:
    judge = Judge(json.dumps({"verdict": "partial", "follow_up": follow_up}))
    clients.append(client := make(tmp_path, judge, **cfg))
    with client.websocket_connect("/ws/session") as ws:
        begin(ws)
        judged = judged_to_follow_up(ws)
    generic = LINES.follow_up_generic
    assert of(judged, "interview.follow_up")[0]["text"] == generic
    assert said(judged) == f"{LINES.judging_ack} {generic} "
    assert row(tmp_path)[2] == generic


# --- the buttons during a follow-up ------------------------------------------------


def test_redo_repeat_and_skip_during_a_follow_up(tmp_path, clients) -> None:
    clients.append(client := make(tmp_path, Judge(PARTIAL)))
    with client.websocket_connect("/ws/session") as ws:
        begin(ws)
        judged_to_follow_up(ws)
        text(ws, "a wrong start")
        redone = button(ws, "redo")  # clears only the follow-up's answer
        assert of(redone, "interview.answer") == [
            {"type": "interview.answer", "index": 0, "text": ""}
        ]
        assert row(tmp_path) == ("answered", ANSWER, FOLLOW_UP, None)
        assert said(button(ws, "repeat")) == f"{FOLLOW_UP} "  # the follow-up
        text(ws, "half a thought")
        skipped = button(ws, "skip")  # moves on, keeps the original answer
        assert interview_events(skipped) == ["interview.question"]
    assert row(tmp_path) == ("answered", ANSWER, FOLLOW_UP, None)


def test_end_during_a_follow_up_keeps_both_answers(tmp_path, clients) -> None:
    clients.append(client := make(tmp_path, Judge(PARTIAL)))
    with client.websocket_connect("/ws/session") as ws:
        begin(ws)
        judged_to_follow_up(ws)
        text(ws, "it keeps going")
        ended = button(ws, "end")
        assert of(ended, "interview.ended")[0]["reason"] == "student_ended"
    assert row(tmp_path) == ("answered", ANSWER, FOLLOW_UP, "it keeps going")


def test_end_while_judging_stops_the_request_and_asks_nothing(
    tmp_path, clients
) -> None:
    judge = Judge(HANG)
    clients.append(client := make(tmp_path, judge, judge_timeout_s=10))
    with client.websocket_connect("/ws/session") as ws:
        begin(ws)
        text(ws, ANSWER)
        ws.send_json({"type": "interview.command", "command": "next"})
        until(ws, is_("interview.judging"))
        ws.send_json({"type": "interview.command", "command": "end"})
        rest = until(ws, is_("idle"))
        assert of(rest, "interview.ended")[0]["reason"] == "student_ended"
        assert not of(rest, "interview.follow_up")
        assert not of(rest, "interview.question")
    assert judge.cut  # the token stopped the request, well before 10 s
    assert row(tmp_path) == ("answered", ANSWER, None, None)
    assert state(tmp_path)[1] == "student_ended"


# --- no judge call -----------------------------------------------------------------


def test_next_with_no_answer_skips_without_a_judge_call(tmp_path, clients) -> None:
    judge = Judge(PARTIAL)
    clients.append(client := make(tmp_path, judge))
    with client.websocket_connect("/ws/session") as ws:
        begin(ws)
        moved = button(ws, "next")
        assert interview_events(moved) == ["interview.question"]
        assert said(moved) == "Question number 1? "  # no "Okay."
    assert judge.calls == 0
    assert row(tmp_path) == ("skipped", None, None, None)


def test_follow_ups_off_means_no_judge_call(tmp_path, clients) -> None:
    judge = Judge(PARTIAL)
    clients.append(client := make(tmp_path, judge, follow_ups=False))
    with client.websocket_connect("/ws/session") as ws:
        begin(ws)
        moved = judged_to_follow_up(ws)
        assert interview_events(moved) == ["interview.question"]
        assert said(moved) == "Question number 1? "
    assert judge.calls == 0


# --- saved as it happens, scored together ----------------------------------------


def test_a_dropped_socket_mid_follow_up_keeps_and_reports_both(
    tmp_path, clients
) -> None:
    clients.append(client := make(tmp_path, Judge(PARTIAL)))
    with client.websocket_connect("/ws/session") as ws:
        begin(ws)
        judged_to_follow_up(ws)
        text(ws, "it keeps going")
    # The socket is gone: the interview ended as a disconnect and was scored.
    assert wait_scored(tmp_path) == ("scored", "disconnect")
    assert row(tmp_path) == ("answered", ANSWER, FOLLOW_UP, "it keeps going")
    report = json.loads(rows(tmp_path, "SELECT report_json FROM interviews")[0][0])
    first = report["questions"][0]
    assert (first["follow_up"], first["follow_up_answer"]) == (
        FOLLOW_UP,
        "it keeps going",
    )


def test_scoring_reads_the_answer_and_the_follow_up_together() -> None:
    rows_ = {
        0: answer(text="it keeps moving", follow_up=FOLLOW_UP,
                  follow_up_answer="inertia resists the change"),
        1: answer(text="no follow-up here"),
    }  # fmt: skip
    qs = [question(0), question(1)]
    system, user = scoring.messages(qs, rows_, "en", {0: {}, 1: {}})
    assert "FOLLOW-UPS" in system.content and "never a penalty" in system.content
    assert f"Follow-up question: {FOLLOW_UP}" in user.content
    assert "inertia resists the change" in user.content
    assert user.content.count("Follow-up question") == 1  # only question 0's
    # A quote from the follow-up's answer counts like one from the answer.
    results, why = check(
        [entry(0, [(0, "covered", ["keeps moving"]), (1, "covered", ["resists"])])],
        [qs[0]],
        rows_,
    )
    assert [p["result"] for p in results[0]["points"]] == ["covered", "covered"]
    assert not why


def test_without_follow_ups_the_scoring_prompt_is_unchanged() -> None:
    system, user = scoring.messages([question(0)], {0: answer(text="x")}, "en", {0: {}})
    assert "FOLLOW-UPS" not in system.content and "Follow-up" not in user.content


def test_the_report_and_its_download_show_the_follow_up() -> None:
    rows_ = {0: answer(text="a", follow_up=FOLLOW_UP, follow_up_answer=None),
             1: answer(text="b")}  # fmt: skip
    built, _ = build([question(0), question(1)], rows_, {})
    q0, q1 = built["questions"]
    assert (q0["follow_up"], q0["follow_up_answer"]) == (FOLLOW_UP, None)
    assert q1["follow_up"] is None
    text_ = report_md.markdown(built, "2026-12-08T10:00:00+00:00")
    assert f"Follow-up: {FOLLOW_UP}" in text_ and "(no answer)" in text_
    assert text_.count("Follow-up:") == 1

"""The interviewer's parts, each on its own: what an interview pipeline is
built with (push-to-talk, talk's own endpointing, a longer ASR timeout),
the agent-opens moves, and the speech-to-text changes (one forced request
for English answers, the cap, talk's requests unchanged). Fakes only: no
model, no network."""

import asyncio
from time import perf_counter

import httpx
import pytest
from pydantic import SecretStr

from tests.interview_fakes import interview_settings
from tests.test_asr_groq import KEY, PCM, form_fields, groq_cfg
from vaani.asr import AsrError, Transcript
from vaani.asr.base import AsrCapError
from vaani.asr.groq import GroqRecognizer
from vaani.asr.runner import AsrRunner
from vaani.config import Settings
from vaani.interviews.interviewer import InterviewSetup
from vaani.protocol import TurnState
from vaani.session import Session
from vaani.spend import RequestCap
from vaani.telemetry import Telemetry
from vaani.turn_state import IllegalTransition, TurnStateMachine
from vaani.turns import TurnPipeline

CFG = interview_settings()


def setup(answer_language: str = "en") -> InterviewSetup:
    return InterviewSetup("i1", [], answer_language, None, None, {}, CFG)


def pipeline(interview: InterviewSetup | None, mode: str = "vad") -> TurnPipeline:
    settings = Settings(_env_file=None)
    session = Session("s", "default", mode=mode, interview_id=interview and "i1")
    return TurnPipeline(
        settings, session, Telemetry("s"), None, None, object(), object(), None,
        None, None, interview,
    )  # fmt: skip


def test_an_interview_keeps_talks_ptt_and_only_waits_longer_for_asr() -> None:
    talk = pipeline(None, "ptt")
    interview = pipeline(setup(), "ptt")  # the gateway makes every interview ptt
    # A press is capped as in talk: 30 s / 20 ms frames.
    assert talk._ptt._max_frames == interview._ptt._max_frames == 1500
    assert talk._asr._timeout_s == 5.0 and talk._asr._language is None
    assert interview._asr._timeout_s == 30.0 and interview._asr._language == "en"
    assert pipeline(setup("hinglish"), "ptt")._asr._language is None  # the pick
    # The shared settings are untouched.
    assert Settings(_env_file=None).asr.timeout_s == 5.0


def test_only_an_interview_machine_lets_the_agent_open_a_turn() -> None:
    async def sent(_):
        pass

    async def moves(machine, *states):
        for state in states:
            await machine.move_to(state)

    talk = TurnStateMachine(Session("s", "default"), sent)
    with pytest.raises(IllegalTransition):
        asyncio.run(talk.move_to(TurnState.THINKING))
    cut = (TurnState.THINKING, TurnState.SPEAKING, TurnState.CANCELLING)
    talk = TurnStateMachine(Session("s", "default"), sent)
    with pytest.raises(IllegalTransition):  # a cut reply hands over to the user
        asyncio.run(moves(talk, TurnState.LISTENING, *cut, TurnState.THINKING))
    interview = TurnStateMachine(Session("s", "default"), sent, agent_opens=True)
    asyncio.run(moves(interview, *cut, TurnState.THINKING))  # a button's turn
    assert interview.state is TurnState.THINKING


# --- speech to text -------------------------------------------------------------------


def recorder(seen):
    def handler(request: httpx.Request) -> httpx.Response:
        fields = form_fields(request)
        seen.append({k: v for k, v in fields.items() if k != "file"})
        auto = b"language" not in fields
        body = {"text": "hello", "language": "English" if auto else ""}
        return httpx.Response(200, json=body)

    return handler


def groq(seen, pick: bool, cap: RequestCap) -> GroqRecognizer:
    client = httpx.AsyncClient(transport=httpx.MockTransport(recorder(seen)))
    return GroqRecognizer(groq_cfg(pick=pick), 16000, SecretStr(KEY), cap, client)


BASE = {"model": b"whisper-large-v3", "temperature": b"0.0"}


@pytest.mark.parametrize("pick", [True, False])
def test_talk_sends_exactly_the_same_groq_requests_as_before(pick) -> None:
    seen: list[dict] = []
    cap = RequestCap(10)
    result = asyncio.run(groq(seen, pick, cap).transcribe(PCM, asyncio.Event()))
    prompt = Settings(_env_file=None).asr.initial_prompt.encode()
    forced = {**BASE, "prompt": prompt, "response_format": b"json", "language": b"hi"}
    if pick:  # two at once: auto-detected (verbose_json) and forced hi
        auto = {**BASE, "prompt": prompt, "response_format": b"verbose_json"}
        assert sorted(seen, key=len) == [auto, forced] and cap.used == 2
        assert result == Transcript("hello", "en", picked="en")
    else:
        assert seen == [forced] and cap.used == 1
        assert result == Transcript("hello", "hi")


@pytest.mark.parametrize("pick", [True, False])
def test_an_english_interview_answer_is_one_forced_english_request(pick) -> None:
    seen: list[dict] = []
    cap = RequestCap(10)
    rec = groq(seen, pick, cap)
    result = asyncio.run(rec.transcribe(PCM, asyncio.Event(), language="en"))
    assert len(seen) == 1 and seen[0]["language"] == b"en" and cap.used == 1
    assert seen[0]["response_format"] == b"json"
    assert result == Transcript("hello", "en")


def test_the_cap_is_its_own_error_and_still_an_asr_error() -> None:
    rec = groq([], True, RequestCap(1))  # the pick needs 2
    with pytest.raises(AsrCapError) as caught:
        asyncio.run(rec.transcribe(PCM, asyncio.Event()))
    assert isinstance(caught.value, AsrError)


class CapRecognizer:
    """Raises the cap error; records the language each call was given."""

    def __init__(self):
        self.calls: list[tuple] = []

    async def transcribe(self, pcm, cancel, **kwargs):
        self.calls.append(tuple(kwargs.items()))
        raise AsrCapError("groq stt: request cap reached: 200/200 this process")


def run_runner(on_cap, language=None):
    sent, capped, finals = [], [], []

    async def send(message):
        sent.append(message)

    async def on_final(turn_id, text, picked):
        finals.append((turn_id, text))

    async def scenario():
        rec = CapRecognizer()
        cfg = Settings(_env_file=None).asr
        cap = None
        if on_cap:

            async def cap(turn_id):
                capped.append(turn_id)

        runner = AsrRunner(rec, cfg, 20, send, Telemetry("s"), on_final, language, cap)
        runner.request_final("t1", b"\x00\x00" * 160, 10, perf_counter())
        await asyncio.sleep(0.05)
        await runner.close()
        return rec

    rec = asyncio.run(scenario())
    return sent, capped, finals, rec


def test_talk_still_fails_the_turn_when_the_cap_is_hit() -> None:
    sent, capped, finals, rec = run_runner(on_cap=False)
    assert [m["code"] for m in sent] == ["ASR_FAILED"] and finals == [("t1", None)]
    assert capped == [] and rec.calls == [()]  # transcribe(pcm, cancel): no kwargs


def test_an_interview_hears_the_cap_instead_of_a_failed_turn() -> None:
    sent, capped, finals, rec = run_runner(on_cap=True, language="en")
    assert capped == ["t1"] and sent == [] and finals == []
    assert rec.calls == [(("language", "en"),)]

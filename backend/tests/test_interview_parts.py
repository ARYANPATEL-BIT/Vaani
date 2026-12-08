"""The interviewer's parts, each on its own: command matching, the live
judge, Endpointer.finish_now, the agent-opens move, the interview's own end
of turn (talk unchanged), and the speech-to-text changes (one forced
request for English answers, the cap, talk's requests unchanged). Fakes
only: no model, no network."""

import asyncio
import json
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
from vaani.endpoint import Endpointer
from vaani.interviews import commands, follow_up
from vaani.interviews.interviewer import InterviewSetup
from vaani.protocol import TurnState
from vaani.providers.base import LLMProvider, ProviderUnavailableError, TextChunk
from vaani.session import Session
from vaani.spend import RequestCap
from vaani.telemetry import Telemetry
from vaani.turn_state import IllegalTransition, TurnStateMachine
from vaani.turns import TurnPipeline
from vaani.vad import SPEECH_ENDED, SPEECH_STARTED, SpeechEvent

CFG = interview_settings()

# --- commands ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "said, command",
    [
        ("Repeat.", "repeat"),
        ("can you repeat that please", "repeat"),
        ("दोबारा", "repeat"),
        ("skip", "skip"),
        ("Next question!", "skip"),
        ("अगला सवाल", "skip"),
        ("hint please", "hint"),
        ("give me a hint", "hint"),
        ("I don't know.", "dont_know"),
        ("pata nahi", "dont_know"),
        ("मुझे नहीं पता", "dont_know"),
        ("end interview", "end"),
        ("okay, end the interview", "end"),
    ],
)
def test_every_command_is_recognised_in_latin_and_devanagari(said, command) -> None:
    assert commands.match(said, CFG) == command


@pytest.mark.parametrize(
    "said",
    [
        "I'd skip the cache layer here",  # contains "skip": still an answer
        "a hint of friction acts on it",
        "it depends, I don't know the exact value but it is mass times g",
        "skip skip skip skip skip skip skip",  # 7 words: over the limit
    ],
)
def test_an_answer_that_contains_a_command_word_stays_an_answer(said) -> None:
    assert commands.match(said, CFG) is None


def test_a_trailing_done_is_stripped_from_the_answer() -> None:
    assert commands.strip_done("A body keeps moving. Done.", CFG) == (
        "A body keeps moving."
    )
    assert commands.strip_done("inertia hai, bas", CFG) == "inertia hai,"
    assert commands.strip_done("it resists change, that's it, done", CFG) == (
        "it resists change,"
    )
    assert commands.strip_done("उसमें जड़त्व है हो गया", CFG) == "उसमें जड़त्व है"
    assert commands.strip_done("done", CFG) == ""
    assert commands.strip_done("I'm done with friction, then", CFG) == (
        "I'm done with friction, then"
    )


def test_a_control_message_stands_for_its_first_phrase() -> None:
    for command in commands.COMMANDS:
        assert commands.match(commands.phrase_for(command, CFG), CFG) == command


# --- the live judge ---------------------------------------------------------------

QUESTION = {
    "text": "Why does a passenger lurch forward when a bus brakes?",
    "key_points": [
        {"text": "a body in motion keeps moving unless a force acts"},
        {"text": "the passenger's body has inertia"},
    ],
}


class Judge(LLMProvider):
    """Replies `reply`; `hang` waits forever (until cancelled); `fail`
    raises like a provider that is down."""

    def __init__(self, reply: str = "", hang: bool = False, fail: bool = False):
        self.reply, self.hang, self.fail = reply, hang, fail
        self.closed = False

    async def stream(self, messages, cancel):
        try:
            if self.fail:
                raise ProviderUnavailableError("down")
            if self.hang:
                await asyncio.Event().wait()
            yield TextChunk(self.reply)
        finally:
            self.closed = True  # the stream (its HTTP request) was closed

    async def aclose(self) -> None:
        pass


def judge(chain, cfg=CFG):
    return asyncio.run(
        follow_up.judge(chain, QUESTION, "it moves", cfg, asyncio.Event())
    )


def verdict(v: str, f: str | None = None) -> str:
    return json.dumps({"verdict": v, "follow_up": f})


def test_a_partial_answer_gets_the_models_follow_up() -> None:
    asked = "What happens to your body when the bus suddenly stops?"
    assert judge(Judge(verdict("partial", asked))) == ("partial", asked)


def test_complete_and_no_answer_get_no_follow_up() -> None:
    assert judge(Judge(verdict("complete", "ignored"))) == ("complete", None)
    assert judge(Judge(verdict("no_answer"))) == ("no_answer", None)


@pytest.mark.parametrize(
    "leaky",
    [
        "Can you say why the passenger's body has inertia here?",  # a key point
        "x" * 201,  # longer than follow_up_max_chars
        "",
    ],
)
def test_a_follow_up_that_gives_the_answer_away_is_replaced(leaky) -> None:
    assert judge(Judge(verdict("partial", leaky))) == (
        "partial",
        CFG.lines.follow_up_generic,
    )


def test_any_failure_counts_as_complete() -> None:
    assert judge(Judge("not json")) == ("complete", None)
    assert judge(Judge(verdict("excellent"))) == ("complete", None)
    assert judge(Judge(fail=True)) == ("complete", None)


def test_a_slow_judge_times_out_as_complete_and_its_stream_is_closed() -> None:
    slow = Judge(hang=True)
    started = perf_counter()
    assert judge(slow, interview_settings(judge_timeout_s=0.2)) == ("complete", None)
    assert perf_counter() - started < 2 and slow.closed


# --- end of turn --------------------------------------------------------------------


def ended(at: int) -> SpeechEvent:
    return SpeechEvent(SPEECH_ENDED, at, perf_counter())


def test_finish_now_ends_an_open_utterance_at_once() -> None:
    cfg = Settings(_env_file=None).endpoint
    ep = Endpointer(cfg, 20, 0.5)
    assert ep.finish_now() is None  # nothing open
    ep.push(b"a", SpeechEvent(SPEECH_STARTED, 0, perf_counter()), 1.0)
    for _ in range(1, 10):
        ep.push(b"a", None, 1.0)
    turn = ep.finish_now()  # mid-speech: everything so far
    assert turn is not None and turn.frame_count == 10 and not ep.utterance_open
    ep.push(b"a", SpeechEvent(SPEECH_STARTED, 10, perf_counter()), 1.0)
    for _ in range(5):
        ep.push(b"a", None, 1.0)
    ep.push(b"s", ended(16), 0.0)  # silence window open: no turn yet
    turn = ep.finish_now()
    assert turn is not None and turn.end_frame == 16 and not turn.forced


def setup(answer_language: str = "en") -> InterviewSetup:
    return InterviewSetup("i1", [], answer_language, None, None, {}, CFG)


def pipeline(interview: InterviewSetup | None) -> TurnPipeline:
    settings = Settings(_env_file=None)
    session = Session("s", "default", interview_id=interview and "i1")
    return TurnPipeline(
        settings, session, Telemetry("s"), None, None, object(), object(), None,
        None, None, interview,
    )  # fmt: skip


def test_the_long_end_of_turn_is_for_interviews_only() -> None:
    talk, interview = pipeline(None), pipeline(setup())
    # 700 ms / 20 ms frames = 35; 3000 ms = 150; caps 30 s and 120 s.
    assert talk._endpointer._silence_frames == 35
    assert talk._endpointer._max_frames == 1500
    assert talk._asr._timeout_s == 5.0 and talk._asr._language is None
    assert interview._endpointer._silence_frames == 150
    assert interview._endpointer._max_frames == 6000
    assert interview._asr._timeout_s == 30.0 and interview._asr._language == "en"
    assert pipeline(setup("hinglish"))._asr._language is None  # the pick
    # The shared settings are untouched.
    assert Settings(_env_file=None).endpoint.end_of_turn_silence_ms == 700


def test_only_an_interview_machine_lets_the_agent_open_a_turn() -> None:
    async def sent(_):
        pass

    talk = TurnStateMachine(Session("s", "default"), sent)
    with pytest.raises(IllegalTransition):
        asyncio.run(talk.move_to(TurnState.THINKING))
    interview = TurnStateMachine(Session("s", "default"), sent, agent_opens=True)
    asyncio.run(interview.move_to(TurnState.THINKING))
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

"""One real planner request on the synthetic lecture, to see WHY its
questions are dropped.

    uv run python scripts/plan_debug.py

Plans one interview (single mode, 6 questions, mixed) from the stored
report docs/findings/lecture-mode/report_v3_completion_20261208.json with
the REAL analysis model ([lecture] analysis_provider, keys from
backend/.env, never printed), through planner.plan exactly as the server
does.

BUDGET: 1 request; ModelCaller retries a failed request or an invalid reply
once, so at most 3.

The raw reply (every request's streamed text, in order) is written UTF-8 to
backend/data/debug/plan_raw_<yyyymmdd-hhmmss>.txt: gitignored, and never
printed, because it holds lecture content. The console gets counts only,
per question: how many key points arrived, how many of them cite at least
one line, the shape of a key point, and the reason code's checks give
(plan_checks: "kept", or the drop reason).
"""

import asyncio
import json
import sys
from contextlib import aclosing
from datetime import datetime
from pathlib import Path

from pydantic import ValidationError

from vaani.config import Settings
from vaani.interviews import plan_checks, planner
from vaani.lectures.analyze import build_analysis_llm
from vaani.lectures.model import ModelCaller, Pacer
from vaani.providers.base import LLMProvider
from vaani.spend import RequestCap

BACKEND = Path(__file__).resolve().parents[1]
REPORT = (
    BACKEND.parent / "docs/findings/lecture-mode/report_v3_completion_20261208.json"
)
DEBUG = BACKEND / "data/debug"
SETTINGS = {"question_count": 6, "difficulty": "mixed", "answer_language": "en"}


class Recorder(LLMProvider):
    """Passes every request through, and keeps each reply's text."""

    def __init__(self, inner: LLMProvider) -> None:
        self.inner = inner
        self.replies: list[list[str]] = []

    async def stream(self, messages, cancel, json_schema=None):
        parts: list[str] = []
        self.replies.append(parts)
        async with aclosing(self.inner.stream(messages, cancel, json_schema)) as chunks:
            async for chunk in chunks:
                parts.append(chunk.text)
                yield chunk

    async def aclose(self) -> None:
        await self.inner.aclose()


def shape(point: object) -> str:
    """A key point's shape, never its text: 'dict(cites,text)' or 'str'."""
    if isinstance(point, dict):
        return f"dict({','.join(sorted(point))})"
    return type(point).__name__


def has_cite(point: object) -> bool:
    cites = point.get("cites") if isinstance(point, dict) else None
    return isinstance(cites, list) and any(
        isinstance(c, dict) and c.get("segment_ids") for c in cites
    )


def reason(item: object, cat: dict, cfg) -> str:
    try:
        q = plan_checks.PlannedQuestion.model_validate(item)
    except ValidationError as exc:
        first = exc.errors(include_input=False)[0]
        where = ".".join(str(p) for p in first["loc"])
        return f"{plan_checks.MALFORMED} ({where}: {first['msg']})"
    checked = plan_checks._one(q, cat, SETTINGS, cfg)
    return checked if isinstance(checked, str) else "kept"


async def main() -> int:
    settings = Settings()
    cfg = settings.interview
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    cat = planner.catalog(
        [{"lecture_id": "truth", "title": "Newton", "subject": "Physics",
          "report": report}]
    )  # fmt: skip
    goal = planner.targets(cat, SETTINGS, cfg)
    llm = Recorder(
        build_analysis_llm(settings, RequestCap(settings.llm.max_requests_per_process))
    )
    caller = ModelCaller(
        llm,
        Pacer(settings.lecture.analysis_min_interval_s),
        settings.lecture.analysis_overload_waits_s,
    )
    try:
        picked = await planner.plan(caller, cat, goal, SETTINGS, cfg, asyncio.Event())
    finally:
        await llm.aclose()
    DEBUG.mkdir(parents=True, exist_ok=True)
    path = DEBUG / f"plan_raw_{datetime.now():%Y%m%d-%H%M%S}.txt"
    text = "\n\n----- next request -----\n\n".join("".join(r) for r in llm.replies)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")
    last = "".join(llm.replies[-1])
    body = json.loads(last[last.find("{") : last.rfind("}") + 1])
    items = body.get("questions", [])
    print(f"requests sent: {caller.calls}; questions in the reply: {len(items)}")
    print(f"allowed key points: easy {cfg.min_outline_points_easy} to "
          f"{cfg.max_outline_points}, medium and hard {cfg.min_outline_points} "
          f"to {cfg.max_outline_points}")  # fmt: skip
    for n, item in enumerate(items, 1):
        item = item if isinstance(item, dict) else {}
        points = item.get("key_points")
        points = points if isinstance(points, list) else []
        shapes = sorted({shape(p) for p in points}) or ["-"]
        concept = (item.get("sources") or [{}])[0].get("concept", "?")
        print(
            f"Q{n}: {item.get('difficulty', '?')}, concept {concept}, "
            f"key points {len(points)}, with cites "
            f"{sum(has_cite(p) for p in points)}, shape {'/'.join(shapes)}, "
            f"-> {reason(item, cat, cfg)}"
        )
    print(f"kept {len(picked.questions)}; dropped {dict(picked.dropped)}")
    print(f"raw reply written: {path.relative_to(BACKEND).as_posix()} (not printed)")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

"""Optional expectations (LECTURE API v0.4): left empty, ONE request before
stage 2 infers them from the plan, and every judge gets that same text.

Typed expectations cost no request; a failed inference still gives a report,
with the judges told to infer a bar and the report saying it is unavailable.
Scripted replies from tests/lecture_fakes.py.
"""

import json

from fastapi.testclient import TestClient

from tests.lecture_fakes import (
    PLAN,
    ScriptedAnalysisLLM,
    headers,
    judgement,
    make_app,
    notes,
)
from tests.test_lecture_api import upload, wait_for
from tests.test_lecture_observe import STRUCTURE, run_lecture
from vaani.lectures.expectations import FALLBACK

ASKED = "You set the bar"  # the inference prompt's first words
INFERRED = json.dumps({"expectations": "Students can state both laws and use F = ma."})


def run_without_expectations(tmp_path, replies, **plan):
    """A lecture with expectations left empty; returns (body, llm, summary.md)."""
    llm = ScriptedAnalysisLLM(replies)
    with TestClient(make_app(tmp_path, llm=llm)) as client:
        created = client.post(
            "/api/lectures",
            json={**PLAN, "expectations": "", **plan},
            headers=headers(),
        )
        assert created.status_code == 201, created.text
        lecture_id = created.json()["id"]
        upload(client, lecture_id, seconds=35)
        client.post(f"/api/lectures/{lecture_id}/finish", headers=headers())
        body = wait_for(client, lecture_id, "ready", "failed")
        md = client.get(f"/api/lectures/{lecture_id}/summary.md", headers=headers())
    assert body["status"] == "ready", body["error"]
    return body, llm, md.text


def asked(llm) -> list[int]:
    return [i for i, call in enumerate(llm.calls) if ASKED in call[0].content]


def test_empty_expectations_cost_exactly_one_inference_request(tmp_path) -> None:
    replies = [STRUCTURE, INFERRED, judgement(), judgement(), notes()]
    body, llm, md = run_without_expectations(tmp_path, replies)
    report = body["report"]
    assert asked(llm) == [1]  # after stage 1, before the judges
    assert report["llm_calls"] == 7  # 3 + 2 x 2 topics
    assert report["expectations"] == {
        "text": "Students can state both laws and use F = ma.",
        "source": "ai_inferred",
        "ai_generated": True,
    }
    # Every judge, and the notes, get the same inferred text.
    for call in llm.calls[2:]:
        sent = " ".join(m.content for m in call)
        assert "Students can state both laws and use F = ma." in sent
    # The inference sees the plan, never the transcript.
    inference = llm.calls[1][0].content + llm.calls[1][1].content
    assert "Second law (today's scope: only the definition today)" in inference
    assert "call 1 part one" not in inference
    assert "- Expectations (AI-inferred): Students can state both laws" in md


def test_typed_expectations_make_no_inference_request(tmp_path) -> None:
    report, llm = run_lecture(tmp_path, [STRUCTURE, judgement(), judgement(), notes()])
    assert asked(llm) == []
    assert report["llm_calls"] == 6
    assert report["expectations"] == {
        "text": PLAN["expectations"],
        "source": "user",
        "ai_generated": False,
    }


def test_a_failed_inference_still_gives_a_report(tmp_path) -> None:
    replies = [STRUCTURE, "{}", "{}", judgement(), judgement(), notes()]
    body, llm, md = run_without_expectations(tmp_path, replies)
    report = body["report"]
    assert "invalid twice" in report["errors"]["expectations"]
    assert report["expectations"]["text"] is None
    assert report["expectations"]["source"] == "ai_inferred"
    assert len(report["class_summary"]["topics"]) == 2  # still judged...
    assert all(FALLBACK in call[0].content for call in llm.calls[3:5])  # ...so
    assert "- Expectations (AI-inferred): unavailable" in md


def test_a_long_inferred_text_is_cut_at_a_word(tmp_path) -> None:
    long = json.dumps({"expectations": "word " * 200})  # 1000 characters
    body, _, _ = run_without_expectations(
        tmp_path, [STRUCTURE, long, judgement(), judgement(), notes()]
    )
    text = body["report"]["expectations"]["text"]
    assert len(text) <= 603 and text.endswith("word...")  # 600 + "..."


def test_expectations_may_be_left_out_of_the_request(tmp_path) -> None:
    plan = {k: v for k, v in PLAN.items() if k != "expectations"}
    with TestClient(make_app(tmp_path)) as client:
        response = client.post("/api/lectures", json=plan, headers=headers())
        assert response.status_code == 201
        lecture_id = response.json()["id"]
        got = client.get(f"/api/lectures/{lecture_id}", headers=headers()).json()
    assert got["expectations"] == ""

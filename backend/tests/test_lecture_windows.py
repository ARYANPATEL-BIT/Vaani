"""Lecture analysis across a window boundary (feat/lecture-quality).

A question asked at the end of one 10-minute window and answered at the
start of the next: with overlapping windows, the second window's request
sees both, and the report keeps one finding for the question.

Since feat/observe-analysis the windows are stage 1's FALLBACK: a
transcript this small would go in one request, so these tests set
[lecture].stage1_max_tokens to 1 to force the windows.
"""

from fastapi.testclient import TestClient

from tests.lecture_fakes import (
    ScriptedAnalysisLLM,
    SegmentRecognizer,
    create_lecture,
    headers,
    judgement,
    notes,
    pair,
    structure,
)
from tests.lecture_fakes import make_app as make_lecture_app
from tests.test_lecture_api import wait_for, wav_bytes


def test_a_question_and_its_answer_either_side_of_a_window_boundary(
    tmp_path,
) -> None:
    # Requests in order: structure w0, structure w1, judge topic 0 (it has
    # the question's segments), notes. Window 0 ends before the answer: the
    # model says no answer. Window 1 repeats the question (overlap) and
    # sees the answer.
    llm = ScriptedAnalysisLLM(
        [
            structure({}, [pair([1001], [], "no_answer", 0)]),
            structure({}, [pair([1001], [2000], "answered", 0)]),
            judgement(verdicts=[([1001], "correct")]),
            notes(),
        ]
    )
    recognizer = SegmentRecognizer()
    app = make_lecture_app(
        tmp_path, recognizer=recognizer, llm=llm, stage1_max_tokens=1
    )
    with TestClient(app) as client:
        lecture_id = create_lecture(client)
        # The fake puts two segments in each chunk, at 1 s and 5 s into it.
        # Chunk 1 at 9:50 -> segments 1000 (9:51) and 1001 (9:55): window 0.
        # Chunk 2 at 10:10 -> segments 2000 (10:11) and 2001: window 1.
        for seq, offset_ms in ((0, 0), (1, 590_000), (2, 610_000)):
            response = client.post(
                f"/api/lectures/{lecture_id}/chunks",
                params={"seq": seq, "offset_ms": offset_ms},
                content=wav_bytes(10),
                headers=headers(),
            )
            assert response.status_code == 202
        client.post(f"/api/lectures/{lecture_id}/finish", headers=headers())
        body = wait_for(client, lecture_id, "ready", "failed")

    assert body["status"] == "ready", body["error"]
    report = body["report"]
    # The second window's request carried the question (overlap).
    assert "[1001]" in llm.calls[1][-1].content
    assert "[0]" not in llm.calls[1][-1].content  # 0:01 is not in its overlap
    # Two windows + one topic + notes: the window fallback's budget.
    assert report["llm_calls"] == 4
    assert report["ai_assessment"]["not_found_in_recording"] == ["Second law"]
    # Found in both windows, kept once: the later, better-informed finding.
    assert report["measured"]["questions"] == [
        {
            "outcome": "answer_found",
            "topic_idx": 0,
            "question_segment_ids": [1001],
            "answer_segment_ids": [2000],
            "at_ms": 595_000,
        }
    ]
    assert report["dropped_findings"] == 0
    # [lecture].pick_language reached the recogniser for every chunk.
    assert recognizer.picks == [True, True, True]

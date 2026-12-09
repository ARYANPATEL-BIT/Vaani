"""Stand-ins and helpers shared by the mock-interview tests.

lecture_report: a stored Vaani Observe report (version 3) with exactly the
parts the interview reads. LECTURE_A / LECTURE_B: two small lectures with
covered, not covered, planned-for-later and unverified concepts, one topic
completed and one not. pq: one planner question as the model writes it.
make_app: an app with a temporary database and a scripted analysis model.
"""

import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from tests.lecture_fakes import (
    OTHER,
    OWNER,
    SECRET,
    ScriptedAnalysisLLM,
    lecture_settings,
)
from vaani.app import create_app
from vaani.config import AuthSettings, DbSettings, InterviewSettings, Settings
from vaani.lectures.model import ModelCaller, Pacer

ORIGIN = "http://localhost:5173"


def lecture_report(topics: list[dict]) -> dict:
    """topics: {name, own, concepts: [(name, status, ids)], completed,
    questions: [stored question dicts], sections: [(heading, points, ids)]}."""
    return {
        "version": 3,
        "measured": {
            "topics": [
                {"idx": i, "name": t["name"], "segment_ids": t["own"]}
                for i, t in enumerate(topics)
            ]
        },
        "class_summary": {
            "topics": [
                {
                    "idx": i,
                    "name": t["name"],
                    "concepts": [
                        {"concept": c, "status": s, "segment_ids": ids}
                        for c, s, ids in t["concepts"]
                    ],
                }
                for i, t in enumerate(topics)
            ]
        },
        "notes": {
            "detailed": [
                {
                    "topic_idx": i,
                    "topic": t["name"],
                    "completed": t.get("completed"),
                    "sections": [
                        {"heading": h, "points": p, "segment_ids": ids}
                        for h, p, ids in t.get("sections", [])
                    ],
                    "questions": t.get("questions", []),
                }
                for i, t in enumerate(topics)
            ]
        },
    }


def stored_question(concept: str, ids: list[int], scope: str = "taught") -> dict:
    return {
        "concept": concept,
        "level": "basic",
        "question": f"What is {concept}?",
        "key_points": [f"{concept} point"],
        "scope": scope,
        "segment_ids": ids if scope == "taught" else [],
    }


# Lecture A. Catalog ids (planner.catalog numbers every concept in order):
# T0: C1 Inertia, C2 Law statement, C3 Momentum (not taught);
# T1 (not completed): C4 Force equation, C5 Units (later), C6 Weight (unverified).
LECTURE_A = lecture_report(
    [
        {
            "name": "First law",
            "own": [1, 2, 3],
            "completed": True,
            "concepts": [
                ("Inertia", "covered", [1, 2]),
                ("Law statement", "covered", [2]),
                ("Momentum", "not_covered", []),
            ],
            "questions": [
                stored_question("Inertia", [1]),
                stored_question("Momentum", [], scope="beyond"),
            ],
            "sections": [("Inertia", ["A body keeps its state of motion"], [1, 2])],
        },
        {
            "name": "Second law",
            "own": [1000, 1001, 1002],
            "completed": False,
            "concepts": [
                ("Force equation", "covered", [1000, 1001]),
                ("Units", "planned_for_later", []),
                ("Weight", "unverified", []),
            ],
            "sections": [("F = ma", ["Force is mass times acceleration"], [1000])],
        },
    ]
)
# Lecture B: T0: C7 Static friction, C8 Kinetic friction; T1: C9 Drag (not
# taught), with a study-notes section that must never reach the prompt.
LECTURE_B = lecture_report(
    [
        {
            "name": "Friction",
            "own": [5, 6, 7],
            "completed": True,
            "concepts": [
                ("Static friction", "covered", [5, 6]),
                ("Kinetic friction", "covered", [7]),
            ],
            "sections": [("Friction", ["Friction opposes sliding"], [5])],
        },
        {
            "name": "Air resistance",
            "own": [8],
            "completed": False,
            "concepts": [("Drag", "not_covered", [])],
            "sections": [("SECRET-DRAG-SECTION", ["drag words"], [8])],
        },
    ]
)


def pq(
    sources: list[tuple[str, int, str]] = (("L1", 0, "C1"),),
    difficulty: str = "easy",
    kind: str = "conceptual",
    points: list[tuple[str, list[tuple[str, list[int]]]]] = (
        ("first point", [("L1", [1])]),
        ("second point", [("L1", [2])]),
    ),
    text: str = "Why does a bus passenger lurch forward when it brakes?",
    hint: str = "Think about what a body does when nothing acts on it.",
) -> dict:
    """One planner question as the model writes it."""
    return {
        "sources": [{"lecture": a, "topic": t, "concept": c} for a, t, c in sources],
        "type": kind,
        "difficulty": difficulty,
        "question": text,
        "hint": hint,
        "key_points": [
            {
                "text": p,
                "cites": [{"lecture": a, "segment_ids": ids} for a, ids in cites],
            }
            for p, cites in points
        ],
    }


def plan_reply(questions: list[dict]) -> str:
    return json.dumps({"questions": questions})


def interview_settings(**overrides) -> InterviewSettings:
    base = Settings(_env_file=None).interview.model_dump()
    base.update(overrides)
    return InterviewSettings(**base)


def caller(replies: list[str]) -> tuple[ModelCaller, ScriptedAnalysisLLM]:
    llm = ScriptedAnalysisLLM(replies)
    return ModelCaller(llm, Pacer(0.0), []), llm


def make_app(tmp_path: Path, llm=None, **interview):
    settings = Settings(
        _env_file=None,
        db=DbSettings(enabled=True, path=str(tmp_path / "v.db")),
        lecture=lecture_settings(tmp_path),
        # The planner's debug file goes to the test's own folder, never to
        # backend/data/debug.
        interview=interview_settings(
            **{"plan_debug_dir": str(tmp_path / "debug"), **interview}
        ),
        auth=AuthSettings(
            enabled=True,
            google_client_id="test-client-id",
            session_secret=SECRET,
            allowed_emails=[OWNER, OTHER],
            allowed_origins=[ORIGIN],
        ),
    )
    return create_app(settings, analysis_llm=llm or ScriptedAnalysisLLM(["{}"]))


def insert_lecture(
    app,
    lecture_id: str,
    report: dict | None,
    title: str = "Lecture",
    owner: str = OWNER,
    status: str = "ready",
    at: str = "2026-12-01T10:00:00+00:00",
) -> None:
    """A lecture row as Vaani Observe leaves it, written straight to the DB."""
    row = {
        "id": lecture_id,
        "owner": owner,
        "title": title,
        "status": status,
        "report": None if report is None else json.dumps(report),
        "at": at,
    }
    app.state.db.submit(
        "test_lecture",
        [
            (
                "INSERT INTO lectures (id, owner_email, title, subject, purpose, "
                "audience, expectations, report_language, scheduled_start, "
                "scheduled_end, status, created_at, report_json) VALUES (:id, "
                ":owner, :title, 'Physics', 'classroom', 'class 9', '', 'en', "
                ":at, :at, :status, :at, :report)",
                row,
            )
        ],
    ).result(timeout=5)


def insert_answer(app, interview_id: str, idx: int, **row) -> None:
    values = {
        "status": "answered",
        "answer_text": None,
        "follow_up_text": None,
        "follow_up_answer": None,
        "hint_used": 0,
        "repeats": 0,
        **row,
    }
    app.state.db.submit(
        "test_answer",
        [
            (
                "INSERT OR REPLACE INTO interview_answers (interview_id, "
                "question_idx, status, answer_text, follow_up_text, "
                "follow_up_answer, hint_used, repeats, updated_at) VALUES (:id, "
                ":idx, :status, :answer_text, :follow_up_text, :follow_up_answer, "
                ":hint_used, :repeats, '2026-12-08T10:00:00+00:00')",
                {"id": interview_id, "idx": idx, **values},
            )
        ],
    ).result(timeout=5)


def set_state(app, interview_id: str, state: str) -> None:
    app.state.db.submit(
        "test_state",
        [
            (
                "UPDATE interviews SET state = :state WHERE id = :id",
                {"id": interview_id, "state": state},
            )
        ],
    ).result(timeout=5)


def wait_state(
    client: TestClient, interview_id: str, headers: dict, until: tuple[str, ...]
) -> dict:
    """Poll GET .../{id} until its state is one of `until` (jobs run in the
    background on the client's event loop)."""
    deadline = time.monotonic() + 5
    while True:
        body = client.get(f"/api/interviews/{interview_id}", headers=headers).json()
        if body["state"] in until or time.monotonic() > deadline:
            return body
        time.sleep(0.02)

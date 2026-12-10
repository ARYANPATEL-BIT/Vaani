"""Interview rows in SQLite (schema_v10.sql): every read and write the mock
interview makes.

The same two rules as lectures/store.py: WRITES go through the process's one
DbWriter and are awaited (a route answers only once its row is really
there); READS open a short-lived read-only connection on a worker thread.
A state change is guarded by the state it comes from ("WHERE state = ..."),
so two requests racing to end or score one interview cannot both win: the
second changes no row and is answered 409.
"""

import asyncio
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from vaani.db import DbWriter, Statement


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


class InterviewStore:
    def __init__(self, writer: DbWriter, db_file: Path) -> None:
        self._writer = writer
        self._uri = f"{db_file.resolve().as_uri()}?mode=ro"

    async def _write(self, name: str, statements: list[Statement]) -> int:
        return await asyncio.wrap_future(self._writer.submit(name, statements))

    def _read_sync(self, sql: str, params: dict) -> list[dict]:
        conn = sqlite3.connect(self._uri, uri=True)
        try:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute(sql, params)]
        finally:
            conn.close()

    async def _read(self, sql: str, **params) -> list[dict]:
        return await asyncio.to_thread(self._read_sync, sql, params)

    # --- the student's lectures (read only) -------------------------------------

    async def owner_lectures(self, owner: str) -> list[dict]:
        return await self._read(
            "SELECT id, title, subject, status, created_at, report_json "
            "FROM lectures WHERE owner_email = :owner ORDER BY created_at DESC",
            owner=owner,
        )

    # --- interviews -------------------------------------------------------------

    async def create(self, row: dict, lectures: list[dict]) -> None:
        """`row`: id, owner_email, mode, input, settings_json, created_at;
        `lectures`: [{lecture_id, title}] in the student's order."""
        statements: list[Statement] = [
            (
                "INSERT INTO interviews (id, owner_email, mode, input, "
                "settings_json, state, created_at) VALUES (:id, :owner_email, "
                ":mode, :input, :settings_json, 'planning', :created_at)",
                row,
            )
        ]
        statements += [
            (
                "INSERT INTO interview_lectures (interview_id, lecture_id, "
                "position, title) VALUES (:id, :lecture_id, :position, :title)",
                {"id": row["id"], "position": i, **lec},
            )
            for i, lec in enumerate(lectures)
        ]
        await self._write("create_interview", statements)

    async def interview(self, interview_id: str) -> dict | None:
        rows = await self._read(
            "SELECT * FROM interviews WHERE id = :id", id=interview_id
        )
        return rows[0] if rows else None

    async def list_for(self, owner: str) -> list[dict]:
        return await self._read(
            "SELECT i.id, i.state, i.mode, i.input, i.settings_json, "
            "i.end_reason, i.score_pct, i.created_at, i.ended_at, "
            "(SELECT COUNT(*) FROM interview_questions q "
            " WHERE q.interview_id = i.id) AS question_count "
            "FROM interviews i WHERE i.owner_email = :owner "
            "ORDER BY i.created_at DESC",
            owner=owner,
        )

    async def lectures(self, interview_id: str) -> list[dict]:
        return await self._read(
            "SELECT lecture_id, title, quota FROM interview_lectures "
            "WHERE interview_id = :id ORDER BY position",
            id=interview_id,
        )

    async def questions(self, interview_id: str) -> list[dict]:
        rows = await self._read(
            "SELECT idx, sources_json, type, difficulty, text, hint, "
            "key_points_json FROM interview_questions "
            "WHERE interview_id = :id ORDER BY idx",
            id=interview_id,
        )
        return [
            {
                "index": r["idx"],
                "sources": json.loads(r["sources_json"]),
                "type": r["type"],
                "difficulty": r["difficulty"],
                "text": r["text"],
                "hint": r["hint"],
                "key_points": json.loads(r["key_points_json"]),
            }
            for r in rows
        ]

    async def answers(self, interview_id: str) -> dict[int, dict]:
        """question index -> its answer row, for every question asked."""
        rows = await self._read(
            "SELECT * FROM interview_answers WHERE interview_id = :id",
            id=interview_id,
        )
        return {r["question_idx"]: r for r in rows}

    async def by_state(self, state: str) -> list[str]:
        rows = await self._read(
            "SELECT id FROM interviews WHERE state = :state", state=state
        )
        return [r["id"] for r in rows]

    # --- planning ---------------------------------------------------------------

    async def planned(
        self,
        interview_id: str,
        questions: list[dict],
        quota: dict[str, int],
        plan: dict,
    ) -> None:
        """The plan's questions, each lecture's quota, state 'planned'."""
        key = {"id": interview_id}
        statements: list[Statement] = [
            (
                "INSERT INTO interview_questions (interview_id, idx, "
                "sources_json, type, difficulty, text, hint, key_points_json) "
                "VALUES (:id, :idx, :sources, :type, :difficulty, :text, :hint, "
                ":key_points)",
                {
                    **key,
                    "idx": i,
                    "sources": json.dumps(q["sources"]),
                    "type": q["type"],
                    "difficulty": q["difficulty"],
                    "text": q["text"],
                    "hint": q["hint"],
                    "key_points": json.dumps(q["key_points"]),
                },
            )
            for i, q in enumerate(questions)
        ]
        statements += [
            (
                "UPDATE interview_lectures SET quota = :quota "
                "WHERE interview_id = :id AND lecture_id = :lecture_id",
                {**key, "lecture_id": lecture_id, "quota": n},
            )
            for lecture_id, n in quota.items()
        ]
        statements.append(
            (
                "UPDATE interviews SET state = 'planned', plan_json = :plan "
                "WHERE id = :id AND state = 'planning'",
                {**key, "plan": json.dumps(plan)},
            )
        )
        await self._write("interview_planned", statements)

    async def plan_failed(
        self, interview_id: str, error: str, plan: dict | None = None
    ) -> None:
        await self._write(
            "interview_plan_failed",
            [
                (
                    "UPDATE interviews SET state = 'plan_failed', error = :error, "
                    "plan_json = :plan WHERE id = :id AND state = 'planning'",
                    {
                        "id": interview_id,
                        "error": error,
                        "plan": None if plan is None else json.dumps(plan),
                    },
                )
            ],
        )

    # --- the session ------------------------------------------------------------

    async def save_answer(self, interview_id: str, idx: int, row: dict) -> None:
        """Insert or replace question `idx`'s answer row as it stands now
        (the interviewer writes it after every change, so an interview cut
        short keeps what was said). `row`: status, answer_text,
        follow_up_text, follow_up_answer (NULL unless a follow-up was
        asked: flow.py), hint_used, repeats."""
        await self._write(
            "interview_answer",
            [
                (
                    "INSERT OR REPLACE INTO interview_answers (interview_id, "
                    "question_idx, status, answer_text, follow_up_text, "
                    "follow_up_answer, hint_used, repeats, updated_at) VALUES "
                    "(:id, :idx, :status, :answer_text, :follow_up_text, "
                    ":follow_up_answer, :hint_used, :repeats, :at)",
                    {"id": interview_id, "idx": idx, "at": now_iso(), **row},
                )
            ],
        )

    async def start(self, interview_id: str) -> bool:
        """'planned' -> 'live' (a session.start). True if this call won."""
        return (
            await self._write(
                "interview_start",
                [
                    (
                        "UPDATE interviews SET state = 'live', started_at = :at "
                        "WHERE id = :id AND state = 'planned'",
                        {"id": interview_id, "at": now_iso()},
                    )
                ],
            )
            > 0
        )

    async def end(self, interview_id: str, reason: str) -> bool:
        """'planned' or 'live' -> 'scoring'. True if this call ended it."""
        return (
            await self._write(
                "interview_end",
                [
                    (
                        "UPDATE interviews SET state = 'scoring', end_reason = "
                        ":reason, ended_at = :at WHERE id = :id AND state IN "
                        "('planned', 'live')",
                        {"id": interview_id, "reason": reason, "at": now_iso()},
                    )
                ],
            )
            > 0
        )

    # --- scoring ----------------------------------------------------------------

    async def lecture_lines(self, lecture_id: str) -> dict[int, dict]:
        """A lecture's lines: segment id -> {text, start_ms}. The scoring
        prompt shows the lines a question's key points cite, and the report
        turns start_ms into timestamps. A deleted lecture gives {}."""
        rows = await self._read(
            "SELECT id, text, start_ms FROM lecture_segments WHERE lecture_id = :id",
            id=lecture_id,
        )
        return {r["id"]: {"text": r["text"], "start_ms": r["start_ms"]} for r in rows}

    async def rescore(self, interview_id: str) -> bool:
        """'score_failed' -> 'scoring'. True if this call moved it."""
        return (
            await self._write(
                "interview_rescore",
                [
                    (
                        "UPDATE interviews SET state = 'scoring', error = NULL "
                        "WHERE id = :id AND state = 'score_failed'",
                        {"id": interview_id},
                    )
                ],
            )
            > 0
        )

    async def scored(
        self, interview_id: str, report: dict, scores: dict[int, tuple[str, float]]
    ) -> None:
        """The report, each answer's results and score (all from code),
        state 'scored'. `scores`: question index -> (results JSON, score)."""
        key = {"id": interview_id}
        statements: list[Statement] = [
            (
                "UPDATE interview_answers SET results_json = :results, score = "
                ":score WHERE interview_id = :id AND question_idx = :idx",
                {**key, "idx": idx, "results": results, "score": score},
            )
            for idx, (results, score) in scores.items()
        ]
        statements.append(
            (
                "UPDATE interviews SET state = 'scored', report_json = :report, "
                "score_pct = :pct, scored_at = :at, error = NULL "
                "WHERE id = :id AND state = 'scoring'",
                {
                    **key,
                    "report": json.dumps(report),
                    "pct": report["summary"]["overall_pct"],
                    "at": now_iso(),
                },
            )
        )
        await self._write("interview_scored", statements)

    async def score_failed(self, interview_id: str, error: str) -> None:
        await self._write(
            "interview_score_failed",
            [
                (
                    "UPDATE interviews SET state = 'score_failed', error = :error "
                    "WHERE id = :id AND state = 'scoring'",
                    {"id": interview_id, "error": error},
                )
            ],
        )

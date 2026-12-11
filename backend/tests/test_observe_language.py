"""Report language (LECTURE API v0.5, schema v7) and the stage 3 dedupe
(feat/observe-trust).

Language: the lecture form sends report_language "en" or "hi"; it is stored
per lecture, and every request that writes words a reader sees (stage 2,
study notes, stage 3, inferred expectations) is told to write in it. Stage 1
(structure only) is not. Measured labels stay English.

Dedupe: stage 3's top improvements are cross-topic; one that repeats a stage
2 tip (normalised text) is dropped in code.
"""

import json
import sqlite3

from fastapi.testclient import TestClient

from tests.lecture_fakes import (
    PLAN,
    STUDY_PROMPT_START,
    ScriptedAnalysisLLM,
    headers,
    judgement,
    make_app,
    study,
)
from tests.test_lecture_api import upload, wait_for
from tests.test_lecture_db import V9_UNDO
from tests.test_lecture_observe import STRUCTURE, run_lecture
from vaani.db import open_db
from vaani.lectures.notes import drop_repeats, normalised
from vaani.lectures.prompts import LANGUAGE_RULES

HINDI = LANGUAGE_RULES["hi"]
TIP_HI = "हर नियम के बाद एक उदाहरण दें।"
NOTE_HI = "जड़त्व का अर्थ है वस्तु अपनी अवस्था बनाए रखती है।"
IMPROVE_HI = "दोनों विषयों में प्रश्न पूछने के लिए समय रखें।"


def notes_reply(strengths, improvements) -> str:
    return json.dumps({"strengths": strengths, "top_improvements": improvements})


def run_in(tmp_path, language, replies, expectations=PLAN["expectations"]):
    def study_hi(messages):
        first = int(messages[1].content.split("]", 1)[0].lstrip("["))
        return study([("जड़त्व", [NOTE_HI], [first])])

    llm = ScriptedAnalysisLLM(replies, study=study_hi)
    plan = {**PLAN, "expectations": expectations}
    if language is not None:
        plan["report_language"] = language
    with TestClient(make_app(tmp_path, llm=llm)) as client:
        created = client.post("/api/lectures", json=plan, headers=headers())
        assert created.status_code == 201, created.text
        lecture_id = created.json()["id"]
        upload(client, lecture_id, seconds=35)
        client.post(f"/api/lectures/{lecture_id}/finish", headers=headers())
        body = wait_for(client, lecture_id, "ready", "failed")
        md = client.get(f"/api/lectures/{lecture_id}/summary.md", headers=headers())
    assert body["status"] == "ready", body["error"]
    return body, llm, md.text


# --- report language ----------------------------------------------------------


def test_the_form_value_is_stored_and_defaults_to_english(tmp_path) -> None:
    with TestClient(make_app(tmp_path)) as client:
        hi = client.post(
            "/api/lectures", json={**PLAN, "report_language": "hi"}, headers=headers()
        )
        plain = client.post("/api/lectures", json=PLAN, headers=headers())
        bad = client.post(
            "/api/lectures", json={**PLAN, "report_language": "fr"}, headers=headers()
        )
        get = lambda r: client.get(f"/api/lectures/{r.json()['id']}", headers=headers())  # noqa: E731
        assert get(hi).json()["report_language"] == "hi"
        assert get(plain).json()["report_language"] == "en"
    assert bad.status_code == 422


def test_hindi_reaches_every_writing_prompt_and_the_report(tmp_path) -> None:
    replies = [
        STRUCTURE,
        json.dumps({"expectations": "छात्र दोनों नियम समझा सकें।"}),
        judgement(tips=[TIP_HI]),
        judgement(tips=[]),
        notes_reply(["स्पष्ट शुरुआत", "अच्छी गति"], [IMPROVE_HI]),
    ]
    body, llm, md = run_in(tmp_path, "hi", replies, expectations="")
    systems = [call[0].content for call in llm.calls]
    assert HINDI not in systems[0]  # stage 1: structure only, no prose
    assert all(HINDI in s for s in systems[1:])  # expectations, judges, stage 3
    assert all(HINDI in call[0].content for call in llm.study_calls)
    assert llm.study_calls[0][0].content.startswith(STUDY_PROMPT_START)

    report = body["report"]
    assert report["expectations"]["text"] == "छात्र दोनों नियम समझा सकें।"
    assert report["notes"]["detailed"][0]["sections"][0]["points"] == [NOTE_HI]
    assert report["educator_feedback"]["improvement_tips"][0]["tip"] == TIP_HI
    assert report["educator_feedback"]["overall"]["top_improvements"] == [IMPROVE_HI]
    # The Markdown carries the Hindi as it is; the measured labels stay English.
    assert TIP_HI in md and NOTE_HI in md
    assert "## Timing (measured)" in md and "## Delivery (measured)" in md


def test_english_is_asked_for_by_default(tmp_path) -> None:
    replies = [STRUCTURE, judgement(), judgement(), notes_reply(["a", "b"], [])]
    _, llm, _ = run_in(tmp_path, None, replies)
    assert all(LANGUAGE_RULES["en"] in call[0].content for call in llm.calls[1:])
    assert not any(HINDI in call[0].content for call in llm.calls)


def test_v6_lectures_get_english_and_old_segments_no_numbers(tmp_path) -> None:
    path = tmp_path / "v.db"
    conn = open_db(str(path))
    conn.close()
    # Back to v6 by hand: drop what v7 and v8 added, as a v6 file has it.
    raw = sqlite3.connect(path)
    raw.executescript(
        V9_UNDO + "ALTER TABLE lecture_chunks DROP COLUMN speech_json;"
        "ALTER TABLE lectures DROP COLUMN report_language;"
        "ALTER TABLE lecture_segments DROP COLUMN wpm;"
        "ALTER TABLE lecture_segments DROP COLUMN loudness_sd_db;"
        "ALTER TABLE lecture_segments DROP COLUMN pitch_sd_st;"
        "PRAGMA user_version = 6;"
        "INSERT INTO lectures (id, owner_email, title, subject, audience, "
        "scheduled_start, scheduled_end, status, created_at) VALUES ('L', 'o', 't', "
        "'s', 'a', '2026-12-01T10:00', '2026-12-01T11:00', 'ready', '2026-12-01');"
        "INSERT INTO lecture_segments (lecture_id, id, start_ms, end_ms, text, "
        "language, loudness_db) VALUES ('L', 0, 0, 1000, 'hi', 'en', -20.0);"
    )
    raw.commit()
    raw.close()
    conn = open_db(str(path))
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 11
    assert conn.execute("SELECT report_language FROM lectures").fetchone()[0] == "en"
    row = conn.execute("SELECT wpm, loudness_sd_db, pitch_sd_st FROM lecture_segments")
    assert row.fetchone() == (None, None, None)
    conn.close()


# --- stage 3 dedupe -------------------------------------------------------------


def test_normalised_irons_out_case_punctuation_and_spacing() -> None:
    assert normalised("  Pause after EACH law! ") == "pause after each law"
    assert normalised("Use F = ma, then check units.") == "use f ma then check units"
    # Devanagari keeps its vowel signs; only punctuation goes.
    assert normalised("हर नियम के बाद, एक उदाहरण दें।") == "हर नियम के बाद एक उदाहरण दें"


def test_drop_repeats() -> None:
    tips = ["Pause after each law.", "हर नियम के बाद एक उदाहरण दें।"]
    assert drop_repeats(["pause after each law"], tips) == []  # same words
    assert drop_repeats(["Overall, pause after each law."], tips) == []  # tip inside
    assert drop_repeats(["Pause."], tips) == []  # a whole-word part of a tip
    assert drop_repeats(["हर नियम के बाद एक उदाहरण दें"], tips) == []
    kept = ["Ask a question at the end of every topic.", "Use the board."]
    assert drop_repeats(kept, tips) == kept
    # Whole words only: "use" is not inside "pause".
    assert drop_repeats(["use"], tips) == ["use"]


def test_stage_3_drops_an_improvement_that_repeats_a_tip(tmp_path) -> None:
    replies = [
        STRUCTURE,
        judgement(tips=["Pause after each law."]),
        judgement(tips=["Write F = ma on the board."]),
        notes_reply(
            ["clear start", "good pace"],
            [
                "pause after each law",  # stage 2's tip again: dropped
                "Check understanding with one question per topic.",
                "Write F = ma on the board!",  # the other topic's tip: dropped
            ],
        ),
    ]
    report, llm = run_lecture(tmp_path, replies)
    overall = report["educator_feedback"]["overall"]
    assert overall["top_improvements"] == [
        "Check understanding with one question per topic."
    ]
    tips = [t["tip"] for t in report["educator_feedback"]["improvement_tips"]]
    assert tips == ["Pause after each law.", "Write F = ma on the board."]
    # The prompt asks for cross-topic improvements, not the tips again.
    assert "ACROSS topics" in llm.calls[-1][0].content

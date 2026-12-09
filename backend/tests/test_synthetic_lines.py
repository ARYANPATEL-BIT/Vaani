"""The synthetic lecture's rebuilt transcript lines
(tests/fixtures/synthetic_lecture_lines.json, scripts/make_synthetic_lines.py):
the fixture is what the script builds, every segment id the synthetic report
cites is in it, and the lines run in time order without overlapping."""

import importlib.util
import json
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
SCRIPT = BACKEND / "scripts/make_synthetic_lines.py"
FIXTURE = BACKEND / "tests/fixtures/synthetic_lecture_lines.json"


def load_script():
    spec = importlib.util.spec_from_file_location("make_synthetic_lines", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cited_ids(node: object) -> set[int]:
    """Every int under a key ending in segment_ids / segment_id."""
    found: set[int] = set()
    if isinstance(node, dict):
        for key, value in node.items():
            if key.endswith("segment_ids") and isinstance(value, list):
                found |= {i for i in value if isinstance(i, int)}
            elif key == "segment_id" and isinstance(value, int):
                found.add(value)
            else:
                found |= cited_ids(value)
    elif isinstance(node, list):
        for item in node:
            found |= cited_ids(item)
    return found


def test_the_fixture_is_what_the_script_builds() -> None:
    lines = json.loads(FIXTURE.read_text(encoding="utf-8"))["lines"]
    assert lines == load_script().build()


def test_every_id_the_report_cites_has_a_line() -> None:
    script = load_script()
    report = json.loads(script.REPORT.read_text(encoding="utf-8"))
    ids = {line["id"] for line in script.build()}
    assert cited_ids(report) <= ids
    assert len(ids) == 18  # the 18 segments of the report's timeline


def test_lines_run_in_time_order_without_overlap() -> None:
    lines = load_script().build()
    for before, after in zip(lines, lines[1:], strict=False):
        assert before["start_ms"] < before["end_ms"] <= after["start_ms"]
    assert all(line["text"].strip() for line in lines)

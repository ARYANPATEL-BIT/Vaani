"""Would [lecture].min_speech_fraction drop real speech? The gate for it.

    uv run python scripts/speech_check.py <lecture id>

For a lecture recorded with [lecture].keep_audio = true (its chunk files
stay in [lecture].audio_dir/<id>/<seq>.audio), every chunk is transcribed
AGAIN with the configured recogniser, this time WITHOUT the hallucination
check, and each segment's speech fraction is measured: the share of its
length Silero VAD hears as speech (lectures/speech.py, the same rule the
worker applies). The worker itself dropped the low ones already; this run
sees them all.

Prints numbers only (the console stays ASCII). The text of every segment
goes to data/speech_check_<id>.tsv (UTF-8, under the gitignored data/),
so a person can listen to the recording at each low-fraction segment's
time and say whether it was real speech.

With [asr].engine = "groq" this sends one request per chunk (paced by
[lecture].groq_min_interval_s, counted by its own lecture cap); with
faster-whisper it runs locally on whatever [asr.whisper] says.
"""

import asyncio
import json
import sqlite3
import sys

import numpy as np

from vaani import vad
from vaani.asr import build_lecture_recognizer, build_recognizer
from vaani.config import Settings
from vaani.db import resolve
from vaani.lectures import audio, speech

# The thresholds to compare: the committed one and two lower candidates.
CANDIDATES = (0.15, 0.10, 0.05)
# Histogram edges for the speech fractions.
EDGES = (0.0, 0.05, 0.10, 0.15, 0.20, 0.30, 1.01)


def fraction(start_ms: int, end_ms: int, runs: list[list[int]]) -> float:
    """Share of [start_ms, end_ms] that Silero heard as speech."""
    if end_ms <= start_ms:
        return 0.0
    heard = sum(
        min(b, end_ms) - max(a, start_ms)
        for a, b in runs
        if a < end_ms and b > start_ms  # the run overlaps the segment
    )
    return heard / (end_ms - start_ms)


async def main(lecture_id: str) -> None:
    settings = Settings()
    cfg = settings.lecture
    db = sqlite3.connect(f"{resolve(settings.db.path).as_uri()}?mode=ro", uri=True)
    chunks = db.execute(
        "SELECT seq, offset_ms FROM lecture_chunks WHERE lecture_id = ? ORDER BY seq",
        (lecture_id,),
    ).fetchall()
    report = db.execute(
        "SELECT report_json FROM lectures WHERE id = ?", (lecture_id,)
    ).fetchone()
    db.close()
    folder = resolve(cfg.audio_dir) / lecture_id
    if not chunks or not (folder / "0.audio").exists():
        sys.exit("no such lecture, or its audio was not kept (keep_audio = true?)")

    live = build_recognizer(
        settings.asr, settings.audio.sample_rate, settings.groq_api_key
    )
    recognizer = build_lecture_recognizer(
        settings.asr, cfg, settings.audio.sample_rate, settings.groq_api_key, live
    )
    model = vad.load_model(settings.vad.model_path, settings.vad.model_sha256)
    print(f"engine {settings.asr.engine}, {len(chunks)} chunks")
    print("seq start_ms end_ms dur_ms words fraction dropped_at")
    rows = []
    for seq, offset in chunks:
        pcm = audio.decode_pcm(folder / f"{seq}.audio")
        duration = len(pcm) // 2 * 1000 // audio.SAMPLE_RATE
        found = await recognizer.transcribe_segments(
            pcm, asyncio.Event(), cfg.pick_language
        )
        probabilities = vad.speech_probabilities(model, np.frombuffer(pcm, "<i2"))
        runs = speech.runs(probabilities, settings.vad.threshold)
        for s in found or []:
            start = min(s.start_ms, duration)
            end = min(max(s.end_ms, start), duration)
            share = fraction(start, end, runs)
            dropped = [t for t in CANDIDATES if share < t]
            rows.append((seq, offset + start, offset + end, share, s.text))
            print(
                f"{seq:>3} {offset + start:>8} {offset + end:>8} {end - start:>6} "
                f"{len(s.text.split()):>5} {share:8.2f} "
                f"{','.join(f'{t:.2f}' for t in dropped) or '-'}"
            )

    shares = [r[3] for r in rows]
    print(f"\n{len(rows)} segments; speech fraction histogram:")
    for lo, hi in zip(EDGES, EDGES[1:], strict=False):
        print(f"  {lo:.2f}-{min(hi, 1.0):.2f}: {sum(lo <= x < hi for x in shares)}")
    for t in CANDIDATES:
        print(f"dropped at {t:.2f}: {sum(x < t for x in shares)}")
    if report and report[0]:
        p = json.loads(report[0])["measured"]["pauses"]
        items = [(i["start_ms"], i["end_ms"], i["duration_s"]) for i in p["items"]]
        print(f"report pauses >= {p['min_s']} s: {p['count']} {items}")

    out = resolve("data") / f"speech_check_{lecture_id}.tsv"
    with out.open("w", encoding="utf-8", newline="\n") as f:
        f.write("seq\tstart_ms\tend_ms\tfraction\ttext\n")
        for seq, a, b, share, text in rows:
            f.write(f"{seq}\t{a}\t{b}\t{share:.2f}\t{text}\n")
    print(f"segment text (UTF-8): {out}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    asyncio.run(main(sys.argv[1]))

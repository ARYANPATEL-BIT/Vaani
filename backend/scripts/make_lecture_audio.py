"""Render a ~3 minute test lecture with the Windows speech synthesiser (SAPI).

Lecture mode's first real run (learning doc 27) needs a recording whose
contents are KNOWN: which topic each sentence is about, where the questions
and the deferral are, and how long each part lasts. This script writes:

  <out>.wav   16 kHz mono 16-bit: the teacher in one voice (David), the
              students in another (Zira), with pauses between lines;
  <out>.json  the ground truth: every line's section, start and end in ms.

The plan it is scored against: topics "Newton's first law", "Newton's
second law", "Newton's third law", 1 planned minute each. The audio covers
the first two; the third is only named in the deferral, never taught.

Windows only (System.Speech). Run from backend/:
    uv run python scripts/make_lecture_audio.py <out-without-extension>
"""

import json
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

RATE = 16000
PAUSE_MS = 600  # between lines
SECTION_PAUSE_MS = 1500  # between sections
LEAD_MS = 2000  # silence before the teacher starts

# (section, voice, text). Sections: off_topic, first_law, second_law,
# question (a student's question), answer, deferral.
SCRIPT = [
    ("off_topic", "David", "Good morning everyone. Please settle down."),
    (
        "off_topic",
        "David",
        "Let me take attendance quickly. Okay, everyone is here except two students.",
    ),
    ("off_topic", "David", "Today we will talk about Newton's laws of motion."),
    (
        "first_law",
        "David",
        "Let us start with Newton's first law of motion, also called the law of "
        "inertia.",
    ),
    (
        "first_law",
        "David",
        "It says that an object at rest stays at rest, and an object in motion keeps "
        "moving in a straight line at the same speed, unless an external force acts "
        "on it.",
    ),
    (
        "first_law",
        "David",
        "Think about a book lying on a table. It does not move by itself. It stays "
        "there until you push it.",
    ),
    (
        "first_law",
        "David",
        "Now think about a ball rolling on a very smooth floor. It keeps rolling for "
        "a long time, and it only slows down because of friction with the floor and "
        "the air.",
    ),
    (
        "first_law",
        "David",
        "This tendency of an object to resist any change in its state of motion is "
        "called inertia. A heavier object has more inertia than a lighter one.",
    ),
    (
        "first_law",
        "David",
        "When a bus stops suddenly, your body keeps moving forward. That is the first"
        " law in action, and that is why we wear seat belts.",
    ),
    ("question", "Zira", "Sir, is friction also an external force?"),
    (
        "answer",
        "David",
        "Yes, very good question. Friction is an external force. It acts on the ball "
        "from the floor, and that is exactly why the ball slows down and stops.",
    ),
    (
        "second_law",
        "David",
        "Now let us move to Newton's second law. It tells us how much an object "
        "accelerates when a force acts on it.",
    ),
    ("second_law", "David", "Force equals mass times acceleration. F equals m a."),
    (
        "second_law",
        "David",
        "If you push an empty shopping cart and a full shopping cart with the same "
        "force, the empty one speeds up much faster, because it has less mass.",
    ),
    (
        "second_law",
        "David",
        "If you double the force on the same object, the acceleration also doubles. "
        "If you double the mass and keep the force the same, the acceleration becomes"
        " half.",
    ),
    (
        "second_law",
        "David",
        "Force is measured in newtons. One newton gives a mass of one kilogram an "
        "acceleration of one metre per second squared.",
    ),
    (
        "second_law",
        "David",
        "For example, to accelerate a two kilogram ball at three metres per second "
        "squared, you need a force of six newtons.",
    ),
    (
        "question",
        "Zira",
        "Sir, how do rockets move in space if there is no air to push against?",
    ),
    (
        "deferral",
        "David",
        "That is an interesting question, but it needs the third law. I'll tell you "
        "tomorrow.",
    ),
    (
        "off_topic",
        "David",
        "That is all for today. Please finish the exercise at the end of chapter nine"
        " for homework. See you tomorrow.",
    ),
]


def render(lines: list[tuple[str, str, str]], folder: Path) -> list[Path]:
    """One PowerShell process renders every line to its own WAV file."""
    ps = [
        "Add-Type -AssemblyName System.Speech",
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer",
        "$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo("
        f"{RATE}, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, "
        "[System.Speech.AudioFormat.AudioChannel]::Mono)",
    ]
    paths = []
    for i, (_, voice, text) in enumerate(lines):
        path = folder / f"{i:02d}.wav"
        paths.append(path)
        safe = text.replace("'", "''")  # PowerShell single-quote escaping
        ps += [
            f"$s.SelectVoice('Microsoft {voice} Desktop')",
            f"$s.SetOutputToWaveFile('{path}', $f)",
            f"$s.Speak('{safe}')",
            "$s.SetOutputToNull()",
        ]
    ps.append("$s.Dispose()")
    script = folder / "render.ps1"
    script.write_text("\n".join(ps), encoding="utf-8-sig")  # PS 5.1 needs the BOM
    subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
        ],
        check=True,
    )
    return paths


def main(out: str) -> int:
    with tempfile.TemporaryDirectory() as tmp:
        paths = render(SCRIPT, Path(tmp))
        frames = b"\x00\x00" * (RATE * LEAD_MS // 1000)
        truth = []
        for i, ((section, voice, text), path) in enumerate(
            zip(SCRIPT, paths, strict=True)
        ):
            if i:
                pause = SECTION_PAUSE_MS if section != SCRIPT[i - 1][0] else PAUSE_MS
                frames += b"\x00\x00" * (RATE * pause // 1000)
            with wave.open(str(path), "rb") as w:
                audio = w.readframes(w.getnframes())
            start = len(frames) // 2 * 1000 // RATE
            frames += audio
            end = len(frames) // 2 * 1000 // RATE
            truth.append(
                {
                    "section": section,
                    "voice": voice,
                    "start_ms": start,
                    "end_ms": end,
                    "text": text,
                }
            )
    with wave.open(f"{out}.wav", "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(frames)
    Path(f"{out}.json").write_text(
        json.dumps(truth, indent=2), encoding="utf-8", newline="\n"
    )
    print(f"wrote {out}.wav ({len(frames) / 2 / RATE:.1f} s) and {out}.json")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

"""Validate the pitch tracker (vaani/lectures/pitch.py) before it is used.

Three kinds of input, each with a known answer:

  tones     pure sines and harmonic tones at known frequencies, the same
            in white noise at 10 dB SNR, a 1-octave glide (its semitone
            spread is known exactly: 12 / sqrt(12) = 3.46), noise and
            silence (no pitch at all)
  vowels    a synthetic "a" vowel: glottal pulses at a known, moving f0
            (110 Hz and 210 Hz, +-2 semitones of intonation) through three
            formant resonators, so every frame's true f0 is known
  lecture   the synthetic lecture fixture (tests/fixtures/synthetic_lecture
            .webm, Windows voices "David" and "Zira", truth per line in its
            .json): no frame-level truth, so it checks what can be checked:
            each voice's median pitch sits in its range, the two voices are
            told apart, and octave jumps between neighbouring frames are rare
  real      real recorded speech, no truth: voiced share and semitone spread,
            the numbers the monotone threshold has to be read against

Run from backend/:  uv run python scripts/validate_pitch.py
Prints the numbers; exits 1 if a pass rule fails.
"""

import json
import math
import sys
from pathlib import Path

import numpy as np

from vaani.config import get_settings
from vaani.lectures import audio, pitch

RATE = audio.SAMPLE_RATE
FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
GROSS = 0.20  # a frame more than 20% off the truth is a gross error


def run(samples: np.ndarray) -> np.ndarray:
    c = get_settings().lecture
    return pitch.track(
        samples,
        RATE,
        c.pitch_min_hz,
        c.pitch_max_hz,
        c.pitch_threshold,
        c.pitch_hop_ms,
        c.pitch_min_db,
        c.pitch_gate_db,
    )


def frame_truth(contour: np.ndarray, count: int) -> np.ndarray:
    """The true f0 at the centre of each tracker frame."""
    c = get_settings().lecture
    hop = int(RATE * c.pitch_hop_ms / 1000)
    span = 2 * math.ceil(RATE / c.pitch_min_hz)
    centres = np.arange(count) * hop + span // 2
    return contour[np.minimum(centres, contour.size - 1)]


def score(name: str, f0: np.ndarray, truth: np.ndarray) -> dict:
    voiced = ~np.isnan(f0)
    err = np.abs(f0[voiced] - truth[voiced]) / truth[voiced]
    row = {
        "name": name,
        "voiced": float(voiced.mean()) if f0.size else 0.0,
        "median_err_pct": float(np.median(err) * 100) if err.size else float("nan"),
        "gross_pct": float((err > GROSS).mean() * 100) if err.size else float("nan"),
    }
    print(
        f"  {name:34s} voiced {row['voiced']:6.1%}  median error "
        f"{row['median_err_pct']:5.2f}%  gross errors {row['gross_pct']:5.2f}%"
    )
    return row


def harmonic(f0: np.ndarray, n: int = 10) -> np.ndarray:
    """A buzzy tone with n harmonics, amplitude 1/k: like a voice's source."""
    phase = 2 * np.pi * np.cumsum(f0) / RATE
    return sum(np.sin(k * phase) / k for k in range(1, n + 1))


def vowel(contour: np.ndarray) -> np.ndarray:
    """Glottal pulses at `contour` Hz through formants at 700, 1220 and
    2600 Hz (the vowel in "father"): a crude but real-shaped voice."""
    phase = np.cumsum(contour) / RATE
    pulses = np.diff(np.floor(phase), prepend=0.0)  # 1 at each new period
    out = pulses
    for freq, bw in ((700, 130), (1220, 70), (2600, 160)):
        r = math.exp(-math.pi * bw / RATE)
        a1, a2 = 2 * r * math.cos(2 * math.pi * freq / RATE), -r * r
        y = np.zeros_like(out)
        for i in range(out.size):  # a two-pole resonator, sample by sample
            y[i] = (
                out[i] + a1 * (y[i - 1] if i else 0) + a2 * (y[i - 2] if i > 1 else 0)
            )
        out = y
    return out


def scaled(x: np.ndarray, db: float = -20.0) -> np.ndarray:
    return x / np.sqrt(np.mean(x**2)) * 10 ** (db / 20)


def main() -> int:
    rng = np.random.default_rng(7)
    c = get_settings().lecture
    rows, failures = [], []
    t = np.arange(RATE * 2) / RATE

    print("tones (2 s each, -20 dBFS)")
    for hz in (80, 100, 150, 220, 300):
        flat = np.full(t.size, float(hz))
        for kind, sig in (
            ("sine", np.sin(2 * np.pi * hz * t)),
            ("harmonic", harmonic(flat)),
        ):
            f0 = run(scaled(sig))
            rows.append(score(f"{kind} {hz} Hz", f0, frame_truth(flat, f0.size)))
            noisy = scaled(sig) + scaled(rng.standard_normal(t.size), -30.0)
            f0 = run(noisy)
            rows.append(
                score(
                    f"{kind} {hz} Hz + noise (10 dB SNR)",
                    f0,
                    frame_truth(flat, f0.size),
                )
            )

    glide = 100 * 2 ** (t / t[-1])  # 100 -> 200 Hz, even in semitones
    f0 = run(scaled(harmonic(glide)))
    rows.append(score("glide 100 -> 200 Hz", f0, frame_truth(glide, f0.size)))
    spread = pitch.variability_st(f0, c.pitch_min_voiced_frames)
    print(f"  glide semitone spread {spread:.2f} (exact 3.46)")
    if spread is None or abs(spread - 12 / math.sqrt(12)) > 0.25:
        failures.append("glide spread")
    steady = run(scaled(harmonic(np.full(t.size, 150.0))))
    flat_spread = pitch.variability_st(steady, c.pitch_min_voiced_frames)
    print(f"  steady 150 Hz semitone spread {flat_spread:.3f} (exact 0)")
    if flat_spread is None or flat_spread > 0.1:
        failures.append("steady spread")

    for name, sig in (
        ("white noise", scaled(rng.standard_normal(t.size))),
        ("silence", np.zeros(t.size)),
    ):
        f0 = run(sig)
        frac = float((~np.isnan(f0)).mean())
        print(f"  {name:34s} voiced {frac:6.1%} (should be about 0)")
        if frac > 0.05:
            failures.append(name)

    print("synthetic vowels (glottal pulses + formants, 3 s, moving f0)")
    tv = np.arange(RATE * 3) / RATE
    for base in (110.0, 210.0):
        contour = base * 2 ** (2 * np.sin(2 * np.pi * 0.5 * tv) / 12)
        sig = scaled(vowel(contour))
        f0 = run(sig)
        rows.append(
            score(f"vowel around {base:.0f} Hz", f0, frame_truth(contour, f0.size))
        )
        f0 = run(sig + scaled(rng.standard_normal(sig.size), -35.0))
        rows.append(
            score(
                f"vowel around {base:.0f} Hz + noise (15 dB)",
                f0,
                frame_truth(contour, f0.size),
            )
        )

    for row in rows:
        if not (
            row["voiced"] > 0.9
            and row["median_err_pct"] < 1.0
            and row["gross_pct"] < 2.0
        ):
            failures.append(row["name"])

    print("synthetic lecture fixture (no frame truth; per voice)")
    pcm = audio.decode_pcm(FIXTURES / "synthetic_lecture.webm")
    samples = np.frombuffer(pcm, dtype="<i2").astype(np.float64) / 32768
    lines = json.loads(
        (FIXTURES / "synthetic_lecture.json").read_text(encoding="utf-8")
    )
    per_voice: dict[str, list] = {}
    jumps = pairs = 0
    for line in lines:
        a, b = line["start_ms"] * RATE // 1000, line["end_ms"] * RATE // 1000
        f0 = run(samples[a:b])
        both = ~np.isnan(f0[1:]) & ~np.isnan(f0[:-1])
        steps = np.abs(12 * np.log2(f0[1:][both] / f0[:-1][both]))
        jumps += int((steps > 9).sum())  # 9+ semitones in 10 ms: an octave slip
        pairs += int(both.sum())
        per_voice.setdefault(line["voice"], []).append(
            (
                np.nanmedian(f0),
                float((~np.isnan(f0)).mean()),
                pitch.variability_st(f0, c.pitch_min_voiced_frames),
            )
        )
    for voice, vals in per_voice.items():
        med = np.median([v[0] for v in vals])
        lo, hi = np.min([v[0] for v in vals]), np.max([v[0] for v in vals])
        voiced = np.mean([v[1] for v in vals])
        spreads = [v[2] for v in vals if v[2] is not None]
        print(
            f"  {voice:6s} {len(vals):2d} lines: median f0 {med:6.1f} Hz "
            f"(lines {lo:.0f} to {hi:.0f}), voiced {voiced:5.1%}, semitone "
            f"spread per line {np.min(spreads):.2f} to {np.max(spreads):.2f}"
        )
    jump_rate = jumps / max(pairs, 1)
    print(f"  octave slips between neighbouring frames: {jumps} of {pairs}", end="")
    print(f" ({jump_rate:.2%})")
    david = np.median([v[0] for v in per_voice["David"]])
    zira = np.median([v[0] for v in per_voice["Zira"]])
    if not (85 <= david <= 160):
        failures.append("David's range")
    if not (160 <= zira <= 280):
        failures.append("Zira's range")
    if jump_rate > 0.01:
        failures.append("octave slips")

    # Real people, no truth at all: printed so the monotone threshold can be
    # read against real speech (config.toml, monotone_max_st). Two of these
    # clips are local recordings that may be absent.
    print("real speech clips (no truth; for the monotone threshold)")
    for name in (
        "speech_16k_mono.wav",
        "hinglish_real_16k.wav",
        "short_answers_16k.wav",
    ):
        path = FIXTURES / name
        if not path.exists():
            print(f"  {name}: not present")
            continue
        x = (
            np.frombuffer(path.read_bytes()[44:], dtype="<i2").astype(np.float64)
            / 32768
        )
        f0 = run(x)
        v = f0[~np.isnan(f0)]
        spread = pitch.variability_st(f0, c.pitch_min_voiced_frames)
        print(
            f"  {name:24s} {x.size / RATE:5.1f} s, voiced {v.size / f0.size:5.1%}, "
            f"median {np.median(v):5.1f} Hz, semitone spread {spread:.2f}"
        )

    print("FAIL: " + ", ".join(failures) if failures else "all pass rules met")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

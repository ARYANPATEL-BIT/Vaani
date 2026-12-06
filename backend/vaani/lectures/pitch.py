"""A small pitch tracker (YIN), numpy only, for report v3's delivery facts.

PITCH is how high or low a voice sounds. Physically it is the fundamental
frequency, f0: how many times a second the vocal folds open and close, about
85 to 180 Hz for most men and 165 to 255 Hz for most women. Only VOICED
sounds have one (vowels, m, n, l); "s", "f" and silence do not.

How YIN finds it, on one short frame of audio (Cheveigne and Kawahara, 2002):
  1. A voiced sound repeats itself every period T. Compare the frame with a
     copy of itself shifted by `tau` samples: the DIFFERENCE function
     d(tau) = sum of (x[j] - x[j + tau])^2. At tau = T the two copies line up
     and d(tau) dips towards 0.
  2. d(tau) is also small for tiny tau (a shifted copy of anything looks like
     itself), so YIN divides each value by the mean of all values before it:
     the CUMULATIVE MEAN NORMALISED difference, d'(tau). Now only a real
     period dips well below 1.
  3. The FIRST dip under a threshold (0.15 here) is taken, at its lowest
     point. The first dip, not the deepest one overall, is what avoids the
     classic mistake of reporting half the pitch (2T also lines up, a
     period later).
  4. A parabola through the dip's three points finds the bottom between two
     samples, so the period is not rounded to a whole sample.
  f0 = sample rate / tau. No dip under the threshold: the frame is unvoiced.

The cross term of d(tau), sum x[j] * x[j + tau], is computed for every tau
at once with an FFT (the "correlation theorem"), so a whole chunk's frames
are one numpy call, not a Python loop over lags.

Validated before use (learning doc 34): pure and harmonic tones at known
frequencies, a glide, noise, and the synthetic lecture fixture.
"""

import numpy as np


def track(
    samples: np.ndarray,
    sample_rate: int,
    min_hz: float,
    max_hz: float,
    threshold: float,
    hop_ms: float,
    min_db: float,
    gate_db: float,
) -> np.ndarray:
    """f0 in Hz for each frame of `samples` (floats, full scale = 1.0), one
    frame every `hop_ms`; NaN where the frame is unvoiced, quieter than
    `min_db` dBFS, or more than `gate_db` dB below the loudest frame."""
    tau_min = int(sample_rate / max_hz)
    tau_max = int(np.ceil(sample_rate / min_hz))
    width = tau_max  # the compared window: one period of the lowest pitch
    span = width + tau_max  # samples one frame needs: the window plus the shift
    hop = max(1, int(sample_rate * hop_ms / 1000))
    if samples.size < span:
        return np.full(0, np.nan)
    count = 1 + (samples.size - span) // hop
    starts = np.arange(count) * hop
    frames = samples[starts[:, None] + np.arange(span)]  # (count, span)

    # The loudness gate. Relative: a frame far below this stretch's loudest
    # is a breath or the room, whatever the recording's volume (classroom
    # recordings can peak at -40 dBFS, so a fixed level would drop the
    # voice). Absolute, min_db: near-digital silence is never measured (all
    # zeros would make every lag "match" and look voiced).
    rms = np.sqrt(np.mean(frames**2, axis=1))
    level = 20 * np.log10(np.maximum(rms, 1e-12))
    loud = (level >= min_db) & (level >= level.max() - gate_db)

    # d(tau) = e0 + e_tau - 2 r(tau), for tau = 0 .. tau_max.
    n = 1 << int(np.ceil(np.log2(span + width)))  # FFT size: no wrap-around
    head = frames[:, :width]
    r = np.fft.irfft(np.conj(np.fft.rfft(head, n)) * np.fft.rfft(frames, n), n)[
        :, : tau_max + 1
    ]
    power = np.concatenate([np.zeros((count, 1)), np.cumsum(frames**2, axis=1)], axis=1)
    lags = np.arange(tau_max + 1)
    e_tau = power[:, lags + width] - power[:, lags]
    diff = r[:, :1] + e_tau - 2 * r
    diff[:, 0] = 0.0

    # d'(tau) = d(tau) / (mean of d(1) .. d(tau)); d'(0) = 1 by definition.
    running = np.cumsum(diff[:, 1:], axis=1)
    norm = np.ones_like(diff)
    norm[:, 1:] = diff[:, 1:] * lags[1:] / np.maximum(running, 1e-12)

    f0 = np.full(count, np.nan)
    for i in np.flatnonzero(loud):
        row = norm[i]
        below = np.flatnonzero(row[tau_min : tau_max + 1] < threshold)
        if below.size == 0:
            continue  # no clear period: unvoiced
        # The dip: the run of lags under the threshold that starts there.
        # Its lowest point, not the first local minimum: noise puts small
        # wiggles on the way down, and stopping at one is a 2-5% error.
        breaks = np.flatnonzero(np.diff(below) > 1)  # where the run ends
        run = below[: breaks[0] + 1] if breaks.size else below
        tau = tau_min + run[np.argmin(row[tau_min + run])]
        f0[i] = sample_rate / _refine(row, tau, tau_max)
    return f0


def _refine(row: np.ndarray, tau: int, tau_max: int) -> float:
    """The bottom of the parabola through (tau - 1, tau, tau + 1)."""
    if tau <= 0 or tau >= tau_max:
        return float(tau)
    a, b, c = row[tau - 1], row[tau], row[tau + 1]
    bend = a - 2 * b + c
    return float(tau) if bend <= 0 else tau + 0.5 * (a - c) / bend


def variability_st(f0: np.ndarray, min_voiced: int) -> float | None:
    """How much the pitch moves: the standard deviation of the voiced
    frames' pitch in SEMITONES (12 to an octave, the musical scale, so a
    deep and a high voice that move equally get the same number). None with
    fewer than `min_voiced` voiced frames: too little voice to say."""
    voiced = f0[~np.isnan(f0)]
    if voiced.size < min_voiced:
        return None
    semitones = 12 * np.log2(voiced / np.median(voiced))
    return float(np.std(semitones))

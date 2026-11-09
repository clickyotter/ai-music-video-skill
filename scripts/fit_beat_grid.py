#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# /// script
# requires-python = ">=3.9"
# dependencies = [
#   "numpy>=1.22",
#   "scipy>=1.10",
#   "soundfile>=0.12",
#   "librosa>=0.10",
#   "matplotlib>=3.5",
# ]
# ///
"""Fit a beat grid (audio.json) to a song: constant tempo or a smooth tempo curve.

Grid fitting is adapted from mexicat/pdoom-video (MIT), analysis/analyze.py:

constant  brute-force period x phase search on a spectral-flux onset envelope
          (drum stem + mix, each divided by its 99th percentile), scoring each
          grid by the envelope on the grid minus the envelope half-way between
          grid points (this contrast term breaks the half/double tempo tie),
          coarse then fine; then the phase (and period) is corrected on kick
          attack times (robust linear fit of the kick residuals). Per-window
          (15 s) phase deviations are reported; > ~10 ms means the song does
          not keep a constant tempo -> use --tempo-model curve.
curve     beats tracked by dynamic programming (librosa) on the same envelope,
          seeded with the constant fit, indexed, then a robust least-squares
          cubic B-spline beat index -> time (knot every --knot-beats beats) and
          the same kick-based phase correction. For songs that speed up (a real
          case went from 131.5 to 133.9 BPM) or drift.

Downbeats: guessed from where kicks and snares fall in the bar (snare on 2 and
4). Kick-on-1-vs-3 decides the remaining half-bar ambiguity, which is weak
evidence: verify by ear (chord changes, lyric phrasing) and override with
--downbeat-offset.

All times are seconds on the gapless decode of the mix. If a drum stem is given
its offset against the mix is measured and removed first (see check_timebase.py).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import numpy as np

from check_timebase import AudioError, decode_audio, ensure_utf8_stdout, estimate_offset

ENV_SR = 22050
ENV_HOP = 64                      # 2.9 ms onset-envelope frames
ENV_N_FFT = 1024
ENV_N_MELS = 64
ENV_LOG_GAIN = 10.0              # magnitude compression before the flux
ENV_CHUNK_FRAMES = 4096
NORM_PERCENTILE = 99.0
COARSE_TOL_S = 0.025              # coarse grid tolerance (max-filter half width)
FINE_PERIOD_STEPS = 41
FINE_SPAN_FACTOR = 2.0            # fine search spans +-2 coarse period steps
EVENT_HOP_S = 0.001
EVENT_WIN_S = 0.010
EVENT_RISE_WIN_S = 0.020
EVENT_RISE_DB = 10.0
EVENT_MIN_GAP_S = 0.10
EVENT_FLOOR_WIN_S = 1.0
EVENT_ABOVE_FLOOR_DB = 3.0
EVENT_PEAK_WIN_S = 0.030
EVENT_REL_LEVEL_DB = 20.0         # band events this far below the loud ones are bleed
LOUD_PERCENTILE = 95.0
KICK_BAND_HZ = (None, 120.0)
SNARE_BAND_HZ = (1500.0, 5000.0)
SNARE_NOT_NEAR_KICK_S = 0.03
MIN_FIT_EVENTS = 8
INLIER_MAX_S = 0.060
OUTLIER_FLOOR_S = 0.010
MAD_TO_SIGMA = 1.4826
OUTLIER_SIGMAS = 3.0
DRIFT_WINDOW_S = 15.0
MIN_WINDOW_EVENTS = 4
DRIFT_WARN_MS = 10.0
ON_BEAT_FRACTION = 1.0 / 6.0      # event within P/6 of a beat counts as on the beat
DP_TIGHTNESS = 100.0
DEFAULT_KNOT_BEATS = 32
SPLINE_ITERATIONS = 3
MIN_BEATS = 8
OCTAVE_FACTORS = (0.5, 2.0)
OCTAVE_WARN_RATIO = 0.9
LOCAL_WINDOW_S = 15.0             # windowed tempo estimates (curve seed, variation check)
OCTAVE_BAND = (0.75, 1.33)        # windowed estimates outside this ratio = other metrical level
TEMPO_SPREAD_WARN = 0.01          # 1 % spread of windowed tempo -> suggest the curve model
WEAK_STEM_CORR = 0.15             # below this the auto stem offset is not applied
DEFAULT_BPM_RANGE = (70.0, 180.0)
MS_PER_S = 1000.0
SECONDS_PER_MINUTE = 60.0
ROUND_T = 4
EPS = 1e-9


class FitError(RuntimeError):
    """Raised when a grid cannot be fitted (too short, silent, bad range)."""


@dataclass
class Grid:
    """A fitted beat grid plus its diagnostics."""

    model: str
    beats: np.ndarray
    period: float
    score: float
    diagnostics: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


# ----------------------------------------------------------------- envelopes
def onset_envelope(y: np.ndarray, sr: int = ENV_SR) -> np.ndarray:
    """Log-compressed mel spectral flux, one value per ENV_HOP, computed in chunks.

    Value i measures the rise between frames i-1 and i (centred on i*hop).
    """
    import librosa

    n_frames = 1 + len(y) // ENV_HOP
    pad = ENV_N_FFT // 2
    yp = np.pad(y.astype(np.float32), (pad, pad + ENV_HOP))
    fb = librosa.filters.mel(sr=sr, n_fft=ENV_N_FFT, n_mels=ENV_N_MELS)
    parts = []
    for f0 in range(0, n_frames, ENV_CHUNK_FRAMES):
        f1 = min(n_frames, f0 + ENV_CHUNK_FRAMES)
        seg = yp[f0 * ENV_HOP:(f1 - 1) * ENV_HOP + ENV_N_FFT]
        spec = np.abs(librosa.stft(seg, n_fft=ENV_N_FFT, hop_length=ENV_HOP, center=False)) ** 2
        parts.append(fb @ spec)
    mel = np.concatenate(parts, axis=1)[:, :n_frames]
    # log(1 + g*magnitude) keeps quiet bands (vocal vibrato, reverb) from
    # dominating the flux the way a dB scale with an 80 dB range does
    compressed = np.log1p(ENV_LOG_GAIN * np.sqrt(mel / (mel.max() + EPS)))
    flux = np.maximum(0.0, np.diff(compressed, axis=1)).mean(axis=0)
    return np.concatenate([[0.0], flux])


def normalized(x: np.ndarray) -> np.ndarray:
    """Divide by the 99th percentile (so drums and mix weigh the same)."""
    return x / (np.percentile(x, NORM_PERCENTILE) + EPS)


def combined_envelope(mix: np.ndarray, drums: np.ndarray | None) -> np.ndarray:
    """Normalized mix envelope, plus the normalized drum envelope if given."""
    env = normalized(onset_envelope(mix))
    if drums is not None:
        d = normalized(onset_envelope(drums))
        n = min(len(env), len(d))
        env = env[:n] + d[:n]
    return env


# -------------------------------------------------------------------- events
def band_sos(lo: float | None, hi: float | None, sr: int) -> np.ndarray | None:
    """4th-order Butterworth band/low/high pass, or None for full band."""
    from scipy.signal import butter

    if lo and hi:
        return butter(4, [lo, hi], btype="band", fs=sr, output="sos")
    if hi:
        return butter(4, hi, btype="low", fs=sr, output="sos")
    if lo:
        return butter(4, lo, btype="high", fs=sr, output="sos")
    return None


def moving_energy(x: np.ndarray, win: int, hop: int) -> np.ndarray:
    """Centred moving-average energy sampled every `hop` samples."""
    c = np.concatenate([[0.0], np.cumsum(x.astype(np.float64) ** 2)])
    centers = np.arange(0, len(x), hop)
    lo = np.clip(centers - win // 2, 0, len(x))
    hi = np.clip(centers + win // 2, 0, len(x))
    return (c[hi] - c[lo]) / max(1, win)


def attack_time(energy: np.ndarray, peak: int, start: int) -> int:
    """Frame where energy first reaches half its local peak (step onset = centre)."""
    half = 0.5 * energy[peak]
    j = peak
    while j > start and energy[j - 1] >= half:
        j -= 1
    return j


def band_onsets(x: np.ndarray, sr: int, band: tuple[float | None, float | None]) -> tuple[np.ndarray, np.ndarray]:
    """Attack times and peak levels (dB) of onsets in a frequency band.

    Adapted from mexicat/pdoom-video (MIT): peaks of the 20 ms rise of the
    band's log energy; the attack is where energy crosses half the peak.
    """
    from scipy.ndimage import median_filter
    from scipy.signal import find_peaks, sosfiltfilt

    sos = band_sos(band[0], band[1], sr)
    xb = sosfiltfilt(sos, x) if sos is not None else x
    hop = max(1, int(EVENT_HOP_S * sr))
    fps = sr / hop
    energy = moving_energy(xb, int(EVENT_WIN_S * sr), hop)
    db = 10.0 * np.log10(energy + 1e-10)
    lag = max(1, int(EVENT_RISE_WIN_S * fps))
    rise = db - np.concatenate([np.full(lag, db[0]), db[:-lag]])
    floor = median_filter(db, int(EVENT_FLOOR_WIN_S * fps) | 1)
    peaks, _ = find_peaks(rise, height=EVENT_RISE_DB, distance=max(1, int(EVENT_MIN_GAP_S * fps)))
    times, levels = [], []
    top = int(EVENT_PEAK_WIN_S * fps)
    for p in peaks:
        q = p + int(np.argmax(energy[p:p + top]))
        if db[q] < floor[p] + EVENT_ABOVE_FLOOR_DB:
            continue
        times.append(attack_time(energy, q, max(0, p - 2 * lag)) / fps)
        levels.append(float(db[q]))
    return np.array(times), np.array(levels)


def loud_only(times: np.ndarray, levels: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Drop onsets far below the loud ones (bleed of other instruments into the band)."""
    if len(levels) == 0:
        return times, levels
    keep = levels >= np.percentile(levels, LOUD_PERCENTILE) - EVENT_REL_LEVEL_DB
    return times[keep], levels[keep]


def detect_events(y: np.ndarray, sr: int) -> dict[str, np.ndarray]:
    """Kick attacks, snare-band attacks (not on kicks), and full-band attacks."""
    kick_t, kick_db = loud_only(*band_onsets(y, sr, KICK_BAND_HZ))
    sn_t, sn_db = loud_only(*band_onsets(y, sr, SNARE_BAND_HZ))
    if len(kick_t) and len(sn_t):
        keep = np.min(np.abs(sn_t[:, None] - kick_t[None, :]), axis=1) > SNARE_NOT_NEAR_KICK_S
        sn_t, sn_db = sn_t[keep], sn_db[keep]
    all_t, all_db = band_onsets(y, sr, (None, None))
    return {"kick": kick_t, "kick_db": kick_db, "snare": sn_t, "snare_db": sn_db,
            "any": all_t, "any_db": all_db}


def fit_events(events: dict[str, np.ndarray]) -> tuple[str, np.ndarray]:
    """Events used for phase correction: kicks if there are enough, else all onsets."""
    if len(events["kick"]) >= MIN_FIT_EVENTS:
        return "kick", events["kick"]
    return "onset", events["any"]


# ----------------------------------------------------------- constant search
def contrast_scores(env: np.ndarray, period: float, phases: np.ndarray) -> np.ndarray:
    """Mean envelope on the grid minus mean envelope half-way between grid points."""
    n_beats = int((len(env) - 1 - phases.max() - period / 2) / period) + 1
    if n_beats < 2:
        return np.full(len(phases), -np.inf)
    grid = phases[:, None] + period * np.arange(n_beats)[None, :]
    on = env[np.rint(grid).astype(np.int64)].mean(axis=1)
    off = env[np.rint(grid + period / 2).astype(np.int64)].mean(axis=1)
    return on - off


def best_phase(env: np.ndarray, period: float, step: float) -> tuple[float, float]:
    """Best (phase, score) for one period (all in envelope frames)."""
    phases = np.arange(0.0, period, max(step, 1.0))
    scores = contrast_scores(env, period, phases)
    k = int(np.argmax(scores))
    return float(phases[k]), float(scores[k])


def coarse_search(env: np.ndarray, fps: float, bpm_range: tuple[float, float]) -> tuple[float, float]:
    """Brute-force period x phase on a tolerance-widened envelope (frames)."""
    from scipy.ndimage import maximum_filter1d

    duration = len(env) / fps
    tol = max(1, int(round(COARSE_TOL_S * fps)))
    wide = maximum_filter1d(env, 2 * tol + 1)
    ratio = 1.0 + COARSE_TOL_S / duration
    p_lo, p_hi = SECONDS_PER_MINUTE / bpm_range[1], SECONDS_PER_MINUTE / bpm_range[0]
    n = int(math.ceil(math.log(p_hi / p_lo) / math.log(ratio))) + 1
    best = (-np.inf, 0.0, 0.0)
    for period_s in p_lo * ratio ** np.arange(n):
        phase, score = best_phase(wide, period_s * fps, tol)
        if score > best[0]:
            best = (score, period_s * fps, phase)
    if not np.isfinite(best[0]):
        raise FitError("audio too short for the requested BPM range")
    return best[1], best[2]


def fine_search(env: np.ndarray, fps: float, period: float, phase: float) -> tuple[float, float, float]:
    """Refine period and phase (frames) on the sharp envelope."""
    from scipy.ndimage import maximum_filter1d

    sharp = maximum_filter1d(env, 3)
    span = FINE_SPAN_FACTOR * COARSE_TOL_S / (len(env) / fps)
    tol = int(round(COARSE_TOL_S * fps))
    best = (-np.inf, period, phase)
    for p in period * (1.0 + np.linspace(-span, span, FINE_PERIOD_STEPS)):
        phases = np.mod(phase + np.arange(-tol, tol + 1, dtype=float), p)
        scores = contrast_scores(sharp, p, phases)
        k = int(np.argmax(scores))
        if scores[k] > best[0]:
            best = (float(scores[k]), float(p), float(phases[k]))
    return best[1], best[2], best[0]


# ------------------------------------------------------ residual corrections
def residuals(events: np.ndarray, beats: np.ndarray, period: float) -> tuple[np.ndarray, np.ndarray]:
    """(beat index, event - nearest beat) for events within the inlier gate."""
    if len(events) == 0 or len(beats) == 0:
        return np.array([], int), np.array([])
    j = np.clip(np.searchsorted(beats, events), 1, len(beats) - 1)
    j = np.where(np.abs(events - beats[j - 1]) < np.abs(events - beats[j]), j - 1, j)
    res = events - beats[j]
    keep = np.abs(res) < min(INLIER_MAX_S, period / 4)
    return j[keep], res[keep]


def robust_line(n: np.ndarray, res: np.ndarray) -> tuple[float, float, np.ndarray]:
    """Least-squares line res = a + b*n with MAD-based outlier rejection."""
    keep = np.ones(len(n), bool)
    a, b = float(np.median(res)), 0.0
    for _ in range(SPLINE_ITERATIONS):
        if keep.sum() < MIN_FIT_EVENTS or np.ptp(n[keep]) == 0:
            break
        b, a = np.polyfit(n[keep].astype(float), res[keep], 1)
        err = res - (a + b * n)
        sigma = MAD_TO_SIGMA * np.median(np.abs(err[keep] - np.median(err[keep])))
        keep = np.abs(err) < max(OUTLIER_FLOOR_S, OUTLIER_SIGMAS * sigma)
    return float(a), float(b), keep


def grid_times(first: float, period: float, duration: float) -> np.ndarray:
    """Constant grid covering [0, duration] that passes through `first`."""
    start = first - period * math.floor(first / period)
    return start + period * np.arange(int((duration - start) / period) + 1)


def correct_constant(beats: np.ndarray, period: float, events: np.ndarray,
                     duration: float) -> tuple[np.ndarray, float, dict[str, Any]]:
    """Shift phase and adjust period to the event (kick) residuals."""
    n, res = residuals(events, beats, period)
    if len(res) < MIN_FIT_EVENTS:
        return beats, period, {"events_used": int(len(res))}
    a, b, keep = robust_line(n, res)
    new_period = period + b
    new_beats = grid_times(beats[0] + a, new_period, duration)
    sd = float(np.std(res[keep] - (a + b * n[keep]))) * MS_PER_S
    return new_beats, new_period, {"events_used": int(keep.sum()), "event_residual_sd_ms": round(sd, 2)}


def window_drift(events: np.ndarray, beats: np.ndarray, period: float,
                 duration: float) -> list[dict[str, float]]:
    """Median event residual per DRIFT_WINDOW_S window (ms)."""
    out = []
    for t0 in np.arange(0.0, max(duration, EPS), DRIFT_WINDOW_S):
        sel = events[(events >= t0) & (events < t0 + DRIFT_WINDOW_S)]
        _, res = residuals(sel, beats, period)
        if len(res) >= MIN_WINDOW_EVENTS:
            out.append({"t": round(float(t0), 2), "phase_ms": round(float(np.median(res)) * MS_PER_S, 2),
                        "events": int(len(res))})
    return out


# --------------------------------------------------------------- the models
def octave_alternatives(env: np.ndarray, fps: float, period: float, best_score: float,
                        bpm_range: tuple[float, float]) -> list[dict[str, Any]]:
    """Scores of the half- and double-tempo grids relative to the chosen one."""
    from scipy.ndimage import maximum_filter1d

    sharp = maximum_filter1d(env, 3)
    alts = []
    for factor in OCTAVE_FACTORS:
        p = period / factor
        if p * 2 >= len(env):
            continue
        _, score = best_phase(sharp, p, 1.0)
        bpm = SECONDS_PER_MINUTE * fps / p
        alts.append({"bpm": round(bpm, 3), "relative_score": round(score / (best_score + EPS), 3),
                     "in_range": bool(bpm_range[0] <= bpm <= bpm_range[1])})
    return alts


def fit_constant(env: np.ndarray, fps: float, events: np.ndarray, duration: float,
                 bpm_range: tuple[float, float]) -> Grid:
    """Constant-tempo grid (adapted from pdoom-video analyze.py fit_grid)."""
    period_f, phase_f = coarse_search(env, fps, bpm_range)
    period_f, phase_f, score = fine_search(env, fps, period_f, phase_f)
    period = period_f / fps
    beats = grid_times(phase_f / fps, period, duration)
    beats, period, corr = correct_constant(beats, period, events, duration)
    diag: dict[str, Any] = {"method": "period x phase search + event phase fit", **corr,
                            "alternatives": octave_alternatives(env, fps, period_f, score, bpm_range)}
    return Grid("constant", beats, period, score, diag)


def local_tempos(env: np.ndarray, fps: float, bpm_range: tuple[float, float]) -> list[dict[str, float]]:
    """Coarse constant-tempo fit inside each LOCAL_WINDOW_S window."""
    n_windows = max(1, int(round(len(env) / (LOCAL_WINDOW_S * fps))))
    bounds = np.linspace(0, len(env), n_windows + 1).astype(int)
    out = []
    for start, stop in zip(bounds[:-1], bounds[1:]):
        seg = env[start:stop]
        if seg.max() <= EPS:
            continue
        try:
            period_f, _ = coarse_search(seg, fps, bpm_range)
        except FitError:
            continue
        out.append({"t": round(float(start) / fps, 2), "bpm": round(float(SECONDS_PER_MINUTE * fps / period_f), 3)})
    return out


def tempo_variation_warning(grid: Grid, local: list[dict[str, float]]) -> None:
    """Warn if windowed tempo estimates disagree (ignoring octave flips)."""
    bpm = SECONDS_PER_MINUTE / grid.period
    same_octave = [w["bpm"] for w in local if OCTAVE_BAND[0] < w["bpm"] / bpm < OCTAVE_BAND[1]]
    if len(same_octave) < len(local) or not same_octave:
        grid.warnings.append("windowed tempo estimates disagree with the global fit "
                             f"({[w['bpm'] for w in local]}): check the tempo by ear")
        return
    spread = (max(same_octave) - min(same_octave)) / bpm
    if grid.model == "constant" and spread > TEMPO_SPREAD_WARN:
        grid.warnings.append(f"windowed tempo ranges {min(same_octave):.2f}-{max(same_octave):.2f} BPM: "
                             "the song speeds up or drifts, try --tempo-model curve")


def index_beats(times: np.ndarray, period: float) -> np.ndarray:
    """Integer beat numbers for tracked beats (tolerates skipped beats)."""
    steps = np.maximum(1, np.rint(np.diff(times) / period)).astype(int)
    return np.concatenate([[0], np.cumsum(steps)])


def smooth_curve(n: np.ndarray, t: np.ndarray, knot_beats: int) -> Callable[[np.ndarray], np.ndarray]:
    """Robust LSQ cubic spline (or quadratic polynomial when short) n -> t."""
    from scipy.interpolate import make_lsq_spline

    keep = np.ones(len(n), bool)
    fn: Callable[[np.ndarray], np.ndarray] = np.poly1d(np.polyfit(n, t, 1))
    for _ in range(SPLINE_ITERATIONS):
        x, y = n[keep].astype(float), t[keep]
        interior = np.arange(x[0] + knot_beats, x[-1] - knot_beats / 2, knot_beats)
        if len(interior) == 0:
            fn = np.poly1d(np.polyfit(x, y, 2))
        else:
            knots = np.concatenate([[x[0]] * 4, interior, [x[-1]] * 4])
            try:
                fn = make_lsq_spline(x, y, knots, k=3)
            except (ValueError, np.linalg.LinAlgError):
                fn = np.poly1d(np.polyfit(x, y, 3))
        err = t - fn(n.astype(float))
        sigma = MAD_TO_SIGMA * np.median(np.abs(err[keep] - np.median(err[keep])))
        keep = np.abs(err) < max(OUTLIER_FLOOR_S, OUTLIER_SIGMAS * sigma)
    return fn


def extend_curve(fn: Callable[[np.ndarray], np.ndarray], n0: int, n1: int, duration: float) -> np.ndarray:
    """Evaluate the curve on n0..n1 and extend linearly to cover [0, duration]."""
    core = fn(np.arange(n0, n1 + 1, dtype=float))
    p_start, p_end = core[1] - core[0], core[-1] - core[-2]
    head = core[0] - p_start * np.arange(int(core[0] / p_start), 0, -1)
    tail = core[-1] + p_end * np.arange(1, int((duration - core[-1]) / p_end) + 1)
    beats = np.concatenate([head, core, tail])
    return beats[(beats >= 0) & (beats <= duration)]


def fit_curve(env: np.ndarray, fps: float, events: np.ndarray, duration: float,
              seed: Grid, knot_beats: int) -> Grid:
    """Smooth tempo curve from DP beat tracking, seeded with the median windowed tempo."""
    import librosa

    local = seed.diagnostics.get("local_bpm") or [{"bpm": SECONDS_PER_MINUTE / seed.period}]
    bpm = float(np.median([w["bpm"] for w in local]))
    seed = Grid(seed.model, seed.beats, SECONDS_PER_MINUTE / bpm, seed.score, seed.diagnostics)
    _, tracked = librosa.beat.beat_track(onset_envelope=env, sr=ENV_SR, hop_length=ENV_HOP, bpm=bpm,
                                         tightness=DP_TIGHTNESS, trim=False, units="time")
    tracked = np.asarray(tracked, float)
    if len(tracked) < MIN_BEATS:
        raise FitError("beat tracker found too few beats for a tempo curve")
    n = index_beats(tracked, seed.period)
    fn = smooth_curve(n, tracked, knot_beats)
    beats = extend_curve(fn, int(n[0]), int(n[-1]), duration)
    _, res = residuals(events, beats, seed.period)
    shift = float(np.median(res)) if len(res) >= MIN_FIT_EVENTS else 0.0
    beats = beats + shift
    beats = beats[(beats >= 0) & (beats <= duration)]
    period = float(np.mean(np.diff(beats)))
    diag = {"method": "DP beat tracking + robust cubic spline + event phase shift",
            "tracked_beats": int(len(tracked)), "knot_beats": knot_beats,
            "event_phase_shift_ms": round(shift * MS_PER_S, 2), "events_used": int(len(res)),
            "seed_bpm": round(bpm, 3), "local_bpm": local,
            "alternatives": seed.diagnostics.get("alternatives", [])}
    return Grid("curve", beats, period, seed.score, diag)


# ---------------------------------------------------------------- downbeats
def position_histogram(times: np.ndarray, beats: np.ndarray, period: float, meter: int) -> np.ndarray:
    """How many events land on each beat position (index mod meter)."""
    hist = np.zeros(meter, int)
    if len(times) == 0:
        return hist
    j = np.clip(np.searchsorted(beats, times), 1, len(beats) - 1)
    j = np.where(np.abs(times - beats[j - 1]) < np.abs(times - beats[j]), j - 1, j)
    on_beat = np.abs(times - beats[j]) < period * ON_BEAT_FRACTION
    np.add.at(hist, j[on_beat] % meter, 1)
    return hist


def guess_downbeat(beats: np.ndarray, period: float, events: dict[str, np.ndarray],
                   meter: int) -> dict[str, Any]:
    """Bar phase from kick/snare placement: snare on 2 and 4, kick on 1 (and 3)."""
    kick = position_histogram(events["kick"], beats, period, meter)
    snare = position_histogram(events["snare"], beats, period, meter)
    info: dict[str, Any] = {"kick_hist": kick.tolist(), "snare_hist": snare.tolist()}
    if meter != 4 or kick.sum() + snare.sum() == 0:
        return {**info, "offset": 0, "confidence": "none",
                "note": "no kick/snare evidence (or meter != 4): first beat assumed to be a downbeat"}
    kn, sn = kick / max(1, kick.sum()), snare / max(1, snare.sum())
    scores = [kn[d] + kn[(d + 2) % 4] + sn[(d + 1) % 4] + sn[(d + 3) % 4] for d in range(4)]
    pair = int(np.argmax(scores[:2]))            # backbeat fixes the phase up to half a bar
    offset = pair if kick[pair] >= kick[pair + 2] else pair + 2
    half_bar = abs(int(kick[pair]) - int(kick[pair + 2])) / max(1, int(kick[pair] + kick[pair + 2]))
    backbeat = abs(scores[0] - scores[1])
    confidence = "low" if backbeat < 0.5 else ("medium" if half_bar < 0.2 else "high")
    return {**info, "offset": offset, "confidence": confidence,
            "backbeat_margin": round(float(backbeat), 3), "half_bar_margin": round(float(half_bar), 3),
            "note": "guessed from snare-on-2-and-4 and kick-on-1 counts; the half-bar choice is weak "
                    "evidence - verify by ear against chord changes / phrasing, "
                    "override with --downbeat-offset"}


# ---------------------------------------------------------- assembling output
def strengths01(levels_db: np.ndarray) -> np.ndarray:
    """Map dB levels to 0.2..1 by their 5th..95th percentiles."""
    if len(levels_db) == 0:
        return levels_db
    lo, hi = np.percentile(levels_db, 5), np.percentile(levels_db, 95)
    return np.clip(0.2 + 0.8 * (levels_db - lo) / (hi - lo + EPS), 0.0, 1.0)


def onset_pairs(times: np.ndarray, levels: np.ndarray) -> list[list[float]]:
    """[[time, strength], ...] for audio.json onsets."""
    return [[round(float(t), 3), round(float(s), 3)] for t, s in zip(times, strengths01(levels))]


def tempo_curve(beats: np.ndarray, every: int) -> list[list[float]]:
    """[[time, bpm], ...] sampled every `every` beats."""
    d = np.diff(beats)
    return [[round(float(beats[i]), 3), round(SECONDS_PER_MINUTE / float(d[i]), 3)]
            for i in range(0, len(d), max(1, every))]


def build_doc(grid: Grid, duration: float, meter: int, down: dict[str, Any],
              events: dict[str, np.ndarray], fit_extra: dict[str, Any]) -> dict[str, Any]:
    """audio.json document (schema: assets/schemas/audio.schema.json)."""
    beats = grid.beats
    doc: dict[str, Any] = {
        "schema_version": 1, "duration": round(duration, 6), "tempo_model": grid.model,
        "bpm": round(SECONDS_PER_MINUTE / grid.period, 4), "beat_period": round(grid.period, 6),
        "time_signature": meter, "beats": [round(float(b), ROUND_T) for b in beats],
        "downbeats": [round(float(b), ROUND_T) for b in beats[down["offset"]::meter]],
        "onsets": {"kick": onset_pairs(events["kick"], events["kick_db"]),
                   "snare": onset_pairs(events["snare"], events["snare_db"])},
        "fit": {"score": round(grid.score, 4), **fit_extra, **grid.diagnostics,
                "downbeat": down, "warnings": grid.warnings},
    }
    if grid.model == "curve":
        doc["tempo_curve"] = tempo_curve(beats, meter)
    doc["notes"] = (f"Beat grid fitted by fit_beat_grid.py ({grid.model} tempo model) on the gapless "
                    f"decode of the mix. Downbeat offset {down['offset']} ({down['confidence']} "
                    f"confidence): {down['note']}.")
    return doc


def assess_drift(grid: Grid, events: np.ndarray, duration: float) -> float:
    """Attach per-window drift to the grid; return the largest |phase| in ms."""
    windows = window_drift(events, grid.beats, grid.period, duration)
    grid.diagnostics["windows"] = windows
    drift = max((abs(w["phase_ms"]) for w in windows), default=0.0)
    if grid.model == "constant" and drift > DRIFT_WARN_MS:
        grid.warnings.append(f"phase drifts up to {drift:.1f} ms across {DRIFT_WINDOW_S:g} s windows: "
                             "the tempo is not constant, try --tempo-model curve")
    if not windows:
        grid.warnings.append("too few onsets per window to measure drift")
    return drift


def octave_warnings(grid: Grid) -> None:
    """Warn when a half/double tempo reading scores almost as well."""
    for alt in grid.diagnostics.get("alternatives", []):
        if alt["in_range"] and alt["relative_score"] > OCTAVE_WARN_RATIO:
            grid.warnings.append(f"{alt['bpm']} BPM (also inside --bpm-range) scores {alt['relative_score']:.2f} "
                                 "of the chosen tempo: check half/double tempo by ear")


# ---------------------------------------------------------------- plotting
def plot_grid(path: Path, env: np.ndarray, fps: float, doc: dict[str, Any]) -> None:
    """Envelope with beats (first 20 s) and per-window phase drift."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("warning: matplotlib not installed, skipping --plot", file=sys.stderr)
        return
    fig, ax = plt.subplots(2, 1, figsize=(16, 7))
    span = min(len(env) / fps, 20.0)
    t = np.arange(int(span * fps)) / fps
    ax[0].plot(t, env[:len(t)], color="0.3", lw=0.7)
    for b in doc["beats"]:
        if b <= span:
            ax[0].axvline(b, color="tab:blue", lw=0.6, alpha=0.6)
    for b in doc["downbeats"]:
        if b <= span:
            ax[0].axvline(b, color="tab:red", lw=1.6)
    ax[0].set_title(f"{doc['tempo_model']} grid, {doc['bpm']:.3f} BPM (red = guessed downbeats)")
    wins = doc["fit"].get("windows", [])
    ax[1].plot([w["t"] for w in wins], [w["phase_ms"] for w in wins], "o-")
    ax[1].axhline(0, color="k", lw=0.5)
    ax[1].set_ylabel("event phase vs grid (ms)")
    ax[1].set_xlabel(f"window start (s), {DRIFT_WINDOW_S:g} s windows")
    fig.tight_layout()
    fig.savefig(str(path), dpi=80)
    plt.close(fig)


# ---------------------------------------------------------------------- CLI
def load_sections(path: str) -> list[dict[str, Any]]:
    """The ``sections`` list of a JSON file (e.g. audio.approx.json from make_approx.py)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise FitError(f"cannot read sections from {path}: {exc}") from exc
    sections = data.get("sections") if isinstance(data, dict) else None
    if not isinstance(sections, list) or not all(
            isinstance(sec, dict) and isinstance(sec.get("name"), str)
            and all(isinstance(sec.get(k), (int, float)) for k in ("start", "end")) for sec in sections):
        raise FitError(f"{path} has no valid 'sections' list ([{{name, start, end}}, ...])")
    return sections


def load_inputs(args: argparse.Namespace) -> tuple[np.ndarray, np.ndarray | None, dict[str, Any]]:
    """Decode mix (+ drums, offset-corrected against the mix)."""
    mix, _ = decode_audio(args.song, sr=ENV_SR, mono=True)
    if not args.drums:
        return mix, None, {}
    drums, _ = decode_audio(args.drums, sr=ENV_SR, mono=True)
    if args.drums_offset_ms == "auto":
        res = estimate_offset(drums, mix, ENV_SR)
        offset_ms = float(res["offset_ms"]) if res["corr"] >= WEAK_STEM_CORR else 0.0
    else:
        offset_ms = float(args.drums_offset_ms)
    shift = int(round(offset_ms / MS_PER_S * ENV_SR))
    drums = drums[shift:] if shift >= 0 else np.concatenate([np.zeros(-shift, drums.dtype), drums])
    drums = np.pad(drums, (0, max(0, len(mix) - len(drums))))[:len(mix)]
    return mix, drums, {"stem_offset_ms": round(offset_ms, 3)}


def run(args: argparse.Namespace) -> dict[str, Any]:
    """Fit the grid and return the audio.json document."""
    sections = load_sections(args.sections) if args.sections else None
    mix, drums, fit_extra = load_inputs(args)
    duration = len(mix) / ENV_SR
    fps = ENV_SR / ENV_HOP
    env = combined_envelope(mix, drums)
    events = detect_events(drums if drums is not None else mix, ENV_SR)
    source, fit_ev = fit_events(events)
    bpm_range = (args.bpm_range[0], args.bpm_range[1])
    grid = fit_constant(env, fps, fit_ev, duration, bpm_range)
    grid.diagnostics["local_bpm"] = local_tempos(env, fps, bpm_range)
    if args.tempo_model == "curve":
        grid = fit_curve(env, fps, fit_ev, duration, grid, args.knot_beats)
    tempo_variation_warning(grid, grid.diagnostics["local_bpm"])
    fit_extra.update({"phase_drift_ms": round(assess_drift(grid, fit_ev, duration), 2), "event_source": source})
    octave_warnings(grid)
    if len(grid.beats) < 2:
        raise FitError("fitted grid has fewer than 2 beats")
    down = guess_downbeat(grid.beats, grid.period, events, args.time_signature)
    if args.downbeat_offset is not None:
        down.update(offset=args.downbeat_offset % args.time_signature, confidence="manual",
                    note="set with --downbeat-offset")
    doc = build_doc(grid, duration, args.time_signature, down, events, fit_extra)
    if sections is not None:
        doc["sections"] = sections
    if args.plot:
        plot_grid(Path(args.plot), env, fps, doc)
    return doc


def build_parser() -> argparse.ArgumentParser:
    """Command-line interface."""
    p = argparse.ArgumentParser(
        prog="fit_beat_grid.py",
        description="Fit a beat grid (constant tempo or tempo curve) and write audio.json.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""examples:
  fit_beat_grid.py song.mp3 --out audio.json
  fit_beat_grid.py song.mp3 --drums stems/drums.wav --bpm-range 120 140 --out audio.json --plot grid.png
  fit_beat_grid.py song.mp3 --drums drums.wav --tempo-model curve --out audio.json
  fit_beat_grid.py song.mp3 --out audio.json --downbeat-offset 1
  fit_beat_grid.py song.mp3 --drums drums.wav --sections audio.approx.json --out audio.json

Check fit.phase_drift_ms and fit.warnings: > 10 ms drift with the constant
model means the song speeds up or drifts (use --tempo-model curve). Always
verify the downbeat by ear; fit.downbeat explains the evidence.""")
    p.add_argument("song", help="final mix (defines the timebase)")
    p.add_argument("--drums", help="drum stem (strongly recommended)")
    p.add_argument("--drums-offset-ms", default="auto",
                   help="drum stem delay vs mix in ms, or 'auto' to measure it (default)")
    p.add_argument("--bpm-range", nargs=2, type=float, default=list(DEFAULT_BPM_RANGE), metavar=("LO", "HI"),
                   help="tempo search range (default 70 180); narrow it to settle half/double tempo")
    p.add_argument("--tempo-model", choices=("constant", "curve"), default="constant")
    p.add_argument("--knot-beats", type=int, default=DEFAULT_KNOT_BEATS,
                   help=f"curve model: beats between spline knots (default {DEFAULT_KNOT_BEATS})")
    p.add_argument("--time-signature", type=int, default=4, help="beats per bar (default 4)")
    p.add_argument("--downbeat-offset", type=int, help="index of the first downbeat in the beat list")
    p.add_argument("--sections", metavar="JSON",
                   help="copy 'sections' from this file (e.g. audio.approx.json) into the output")
    p.add_argument("--out", default="audio.json", help="output path (default audio.json)")
    p.add_argument("--plot", help="write a diagnostic PNG (needs matplotlib)")
    return p


def validate_args(args: argparse.Namespace) -> str | None:
    """Return an error message for inconsistent arguments."""
    lo, hi = args.bpm_range
    if not 0 < lo < hi:
        return "--bpm-range needs 0 < LO < HI"
    if args.time_signature < 1 or args.knot_beats < 4:
        return "--time-signature must be >= 1 and --knot-beats >= 4"
    if args.drums_offset_ms != "auto":
        try:
            float(args.drums_offset_ms)
        except ValueError:
            return "--drums-offset-ms must be a number or 'auto'"
    return None


def main(argv: list[str] | None = None) -> int:
    ensure_utf8_stdout()
    args = build_parser().parse_args(argv)
    error = validate_args(args)
    if error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    try:
        doc = run(args)
    except (AudioError, FitError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    Path(args.out).write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    fit = doc["fit"]
    print(f"{doc['tempo_model']}: {doc['bpm']:.3f} BPM, {len(doc['beats'])} beats, first beat "
          f"{doc['beats'][0]:.3f} s, drift {fit['phase_drift_ms']} ms, downbeat offset "
          f"{fit['downbeat']['offset']} ({fit['downbeat']['confidence']}) -> {args.out}")
    for w in fit["warnings"]:
        print(f"warning: {w}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())

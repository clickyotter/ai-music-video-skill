# /// script
# requires-python = ">=3.9"
# dependencies = [
#     "numpy>=1.22",
#     "librosa>=0.10",
#     "soundfile>=0.12",
# ]
# ///
# SPDX-License-Identifier: MIT
"""Lip-sync divergence checker for audio-conditioned video generation.

IMPORTANT - WHEN THIS TOOL WORKS
    Only for video models that GENERATE the clip's own audio track from a
    reference audio (e.g. Seedance in reference-audio mode). Such models copy
    the reference vocal into the clip's soundtrack and the mouth follows that
    generated track. For post-hoc lip-sync tools whose output track IS your
    input audio (the audio is passed through unchanged), the two tracks are
    identical by construction and this tool will ALWAYS report IN_SYNC - it
    cannot see the picture and says nothing about the mouth in that case.

Principle
    While the clip's own track still matches the reference vocal, the mouth is
    in sync; the moment the two tracks diverge is the moment lip-sync starts
    to drift. The script finds that moment (spectral similarity with a
    per-take null threshold and hysteresis) and snaps it back to the last
    eighth note at or before the divergence point, which is the suggested cut.

Usage
    python avsync_check.py --clip take.mp4 --song vocals.wav --t0 80.44 --beatmap beatmap.json
    python avsync_check.py --clip take.mp4 --ref window.wav --t0 80.44 --bpm 132 --beat0 0.12
    uv run --with matplotlib avsync_check.py --clip take.mp4 --ref window.wav --plot diag.png

    Prefer an isolated vocal stem as the reference: word-gap detection relies
    on silence between words. beatmap.json must contain {"beats": [song seconds, ...]}.
    Output is one ASCII JSON object on stdout; see --help for fields and exit codes.

Limitations
    - Only the first audio stream of each input is used; stereo is downmixed
      to mono (a phase-inverted stereo pair cancels to silence).
    - Thresholds were calibrated on synthetic signals only, not on a corpus
      of real generated clips; eyeball a few results before trusting it.
    - A full-mix reference defeats word-gap detection (a warning is emitted).
    - The global lag search covers +/-1 s; a wrong --t0 beyond that fails.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from collections.abc import Sequence
from typing import Any

try:
    import librosa  # type: ignore[import-untyped,unused-ignore]
    import numpy as np
    import soundfile as sf  # type: ignore[import-untyped,unused-ignore]
except ImportError as _exc:  # pragma: no cover - depends on the environment
    raise SystemExit(
        f"avsync_check: missing dependency '{_exc.name}'. Install with "
        "`pip install numpy librosa soundfile`, or run via `uv run avsync_check.py ...`."
    ) from _exc

__version__ = "1.0.0"
SCHEMA_VERSION = 1

# --- analysis frame rate -----------------------------------------------------
SR = 16000
HOP = 160              # 10 ms frames
FPS = SR / HOP
N_FFT = 1024
# --- features ------------------------------------------------------------------
N_MELS = 64
MEL_FMIN_HZ = 80.0
MEL_FMAX_HZ = 7600.0
N_MFCC = 20            # coefficient 0 (loudness) is dropped
LOGMEL_SCALE_DB = 10.0  # divides mean-removed log-mel (dB) before concatenation
MFCC_SCALE = 20.0       # divides MFCCs so both halves have comparable weight
POWER_EPS = 1e-10
EPS = 1e-8
# --- alignment -----------------------------------------------------------------
SMOOTH_S = 0.25        # similarity smoothing window
LOCAL_SEARCH_S = 0.06  # local offset search +/-60 ms
MAX_LAG_S = 1.0        # global lag search range
INNER_LAG_S = 0.4      # prefer a peak within this range ...
OUTER_LAG_GAIN = 1.1   # ... unless the outer peak is >= 10% higher ...
OUTER_LAG_MARGIN = 0.02  # ... plus this absolute margin
LAG_MIN_OVERLAP_FRAMES = 20
# --- divergence decision -------------------------------------------------------
MIN_RUN_S = 0.25       # accumulated voiced low-similarity time that counts as divergence
RESET_S = 0.10         # consecutive voiced good time needed to reset the count (hysteresis)
NULL_SHIFT_MIN_S = 1.0
NULL_TRIALS = 12
NULL_SEED = 0
THR_MARGIN = 0.12      # threshold = null p90 + margin, clamped to [FLOOR, CAP]
THR_FLOOR = 0.55
THR_CAP = 0.85
VOICED_DB = -35.0      # relative to reference p99 loudness; below = word gap
SILENT_DBFS = -60.0
# --- warnings --------------------------------------------------------------------
MIX_WARN_VOICED = 0.95
LAG_WEAK_PEAK = 0.15
DRIFT_WARN_MS = 45.0
MIN_DRIFT_FRAMES = 10
GRID_EPS = 1e-6
MIN_BEATS = 2
FFMPEG_TIMEOUT_S = 600

IN_SYNC, DIVERGES, UNVERIFIED_TAIL = "IN_SYNC", "DIVERGES", "UNVERIFIED_TAIL"
EXIT_ERROR = 1  # 2 is argparse's usage error
EXIT_CODES = {IN_SYNC: 0, DIVERGES: 3, UNVERIFIED_TAIL: 4}


class CheckError(RuntimeError):
    """Invalid input or undecodable audio; reported as exit code 1."""


def _normalise_beats(values: Any) -> tuple[float, ...]:
    try:
        beats = np.asarray(values, dtype=float)
    except (ValueError, TypeError) as exc:
        raise CheckError(f"beatmap 'beats' must be a list of numbers: {exc}") from exc
    if beats.ndim != 1:
        raise CheckError("beatmap 'beats' must be a flat (1-D) list of song seconds")
    if len(beats) < MIN_BEATS:
        raise CheckError(f"beatmap needs at least {MIN_BEATS} beats")
    if not np.all(np.isfinite(beats)):
        raise CheckError("beatmap 'beats' contains non-finite values")
    return tuple(float(b) for b in np.sort(beats))


@dataclass(frozen=True)
class Options:
    """Analysis options. song_t0 is where the reference window starts in the song
    (seconds); it is required when a grid (beats or bpm) is given."""

    song_t0: float | None = None
    beats: tuple[float, ...] | None = None
    bpm: float | None = None
    beat0: float = 0.0
    thr: float | None = None

    def __post_init__(self) -> None:
        if self.song_t0 is not None and not (np.isfinite(self.song_t0) and self.song_t0 >= 0):
            raise CheckError(f"--t0 must be >= 0 (got {self.song_t0})")
        if self.bpm is not None and not (np.isfinite(self.bpm) and self.bpm > 0):
            raise CheckError(f"--bpm must be > 0 (got {self.bpm})")
        if not np.isfinite(self.beat0):
            raise CheckError(f"--beat0 must be finite (got {self.beat0})")
        if self.thr is not None and not (0.0 < self.thr < 1.0):
            raise CheckError(f"--thr must be in (0, 1) (got {self.thr})")
        if self.beats is not None:
            object.__setattr__(self, "beats", _normalise_beats(self.beats))
        if self.has_grid and self.song_t0 is None:
            raise CheckError("a beat grid (--beatmap/--bpm) needs --t0 (window start in song "
                             "seconds), otherwise the cut lands on the wrong timeline")

    @property
    def has_grid(self) -> bool:
        return self.beats is not None or self.bpm is not None


@dataclass(frozen=True, eq=False)
class Analysis:
    """Result of analyse_arrays(): summary values plus per-frame curves for plotting."""

    verdict: str
    clip_len_s: float
    song_t0: float | None
    lag_s: float
    lag_peak: float
    null_p90: float
    threshold: float
    in_sync_until_s: float
    verified_until_s: float
    diverge_s: float | None
    voiced_fraction: float
    sync_ratio: float
    drift: dict[str, float] | None
    cut_clip_s: float | None
    cut_song_s: float | None
    warnings: tuple[dict[str, str], ...]
    sim: np.ndarray = field(repr=False)
    offset_ms: np.ndarray = field(repr=False)
    checked: np.ndarray = field(repr=False)   # voiced & covered frames
    covered: np.ndarray = field(repr=False)
    grid_clip: np.ndarray | None = field(repr=False)  # eighth grid in clip seconds

    def report(self) -> dict[str, Any]:
        """JSON-ready summary (schema_version 1 fields, minus schema/tool/clip)."""
        def r3(x: float | None) -> float | None:
            return None if x is None else round(x, 3)
        return {
            "clip_len_s": round(self.clip_len_s, 3),
            "song_t0": self.song_t0,
            "lag_ms": round(self.lag_s * 1000, 1),
            "lag_peak": round(self.lag_peak, 3),
            "null_p90": round(self.null_p90, 3),
            "threshold": round(self.threshold, 3),
            "verdict": self.verdict,
            "in_sync_until_s": round(self.in_sync_until_s, 3),
            "verified_until_s": round(min(self.verified_until_s, self.clip_len_s), 3),
            "voiced_fraction": round(self.voiced_fraction, 3),
            "sync_ratio_of_voiced": round(self.sync_ratio, 3),
            "drift": self.drift,
            "cut_clip_s": r3(self.cut_clip_s),
            "cut_song_s": r3(self.cut_song_s),
            "warnings": [dict(w) for w in self.warnings],
        }


def _warn(code: str, message: str) -> dict[str, str]:
    return {"code": code, "message": message}


# --- I/O -------------------------------------------------------------------------

def load_audio(path: str, t0: float | None = None, dur: float | None = None) -> np.ndarray:
    """Decode the first audio stream of any audio/video file to 16 kHz mono float32."""
    if not os.path.isfile(path):
        raise CheckError(f"file not found: {path}")
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "a.wav")
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y"]
        if t0 is not None:
            cmd += ["-ss", f"{t0:.3f}"]
        if dur is not None:
            cmd += ["-t", f"{dur:.3f}"]
        cmd += ["-i", path, "-map", "0:a:0", "-vn", "-ac", "1", "-ar", str(SR), out]
        try:
            res = subprocess.run(cmd, check=False, capture_output=True, text=True, encoding="utf-8",
                                 errors="replace", timeout=FFMPEG_TIMEOUT_S)
        except FileNotFoundError as exc:
            raise CheckError("ffmpeg not found; install it and put it on PATH") from exc
        except subprocess.TimeoutExpired as exc:
            raise CheckError(f"ffmpeg timed out after {FFMPEG_TIMEOUT_S}s decoding {path}") from exc
        if res.returncode != 0:
            if "matches no streams" in res.stderr:
                raise CheckError(f"{path} has no audio stream (was the clip generated with audio on?)")
            raise CheckError(f"ffmpeg could not decode {path}: {res.stderr.strip()}")
        y, _ = sf.read(out, dtype="float32")
    if y.size == 0:
        raise CheckError(f"{path} has no audio in the selected range (is --t0 past the end?)")
    return np.asarray(y)


def load_beatmap(path: str) -> tuple[float, ...]:
    try:
        with open(path, encoding="utf-8") as fh:
            values = json.load(fh)["beats"]
    except (OSError, KeyError, ValueError, TypeError) as exc:
        raise CheckError(f"cannot read beatmap {path} (need JSON with a 'beats' array): {exc!r}") from exc
    return _normalise_beats(values)


# --- signal processing -----------------------------------------------------------

def features(y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per-frame log-mel + MFCC features (L2-normalised) and RMS in dBFS."""
    mel = librosa.feature.melspectrogram(y=y, sr=SR, n_fft=N_FFT, hop_length=HOP,
                                         n_mels=N_MELS, fmin=MEL_FMIN_HZ, fmax=MEL_FMAX_HZ)
    logmel = librosa.power_to_db(mel + POWER_EPS)
    mfcc = librosa.feature.mfcc(S=logmel, n_mfcc=N_MFCC)[1:]
    f = np.vstack([(logmel - logmel.mean(axis=1, keepdims=True)) / LOGMEL_SCALE_DB,
                   mfcc / MFCC_SCALE]).T
    f /= np.linalg.norm(f, axis=1, keepdims=True) + EPS
    rms = librosa.feature.rms(y=y, frame_length=N_FFT, hop_length=HOP)[0]
    return f, 20 * np.log10(rms + EPS)


def global_lag(a: np.ndarray, b: np.ndarray) -> tuple[int, float]:
    """Global lag (frames) and peak correlation from onset-envelope cross-correlation.

    Positive lag = clip ``a`` is later than reference ``b``.
    """
    ea = librosa.onset.onset_strength(y=a, sr=SR, hop_length=HOP)
    eb = librosa.onset.onset_strength(y=b, sr=SR, hop_length=HOP)
    ea = (ea - ea.mean()) / (ea.std() + EPS)
    eb = (eb - eb.mean()) / (eb.std() + EPS)
    max_lag = int(MAX_LAG_S * FPS)
    inner = int(INNER_LAG_S * FPS)
    scores: dict[int, float] = {}
    for lag in range(-max_lag, max_lag + 1):
        x, y = (ea[lag:], eb) if lag >= 0 else (ea, eb[-lag:])
        n = min(len(x), len(y))
        if n >= LAG_MIN_OVERLAP_FRAMES:
            scores[lag] = float(np.dot(x[:n], y[:n]) / n)
    if not scores:
        return 0, 0.0
    best_all = max(scores, key=scores.__getitem__)
    near = {k: v for k, v in scores.items() if abs(k) <= inner}
    best_near = max(near, key=near.__getitem__) if near else best_all
    # A far peak wins only if clearly higher: a full-mix clip vs a vocal reference
    # often shows near-equal spurious peaks far away.
    if scores[best_all] > scores[best_near] * OUTER_LAG_GAIN + OUTER_LAG_MARGIN:
        return best_all, scores[best_all]
    return best_near, scores[best_near]


def smooth_masked(x: np.ndarray, valid: np.ndarray, n: int) -> np.ndarray:
    """Masked moving average: edges and invalid frames do not count as zeros."""
    k = np.ones(max(n, 1))
    num = np.convolve(np.where(valid, x, 0.0), k, mode="same")
    den = np.convolve(valid.astype(float), k, mode="same")
    out = np.full(len(x), np.nan)
    ok = den > 0
    out[ok] = num[ok] / den[ok]
    return out


def local_similarity(fc: np.ndarray, fr: np.ndarray, lag: int
                     ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Smoothed per-frame similarity of clip vs reference after the global lag,
    taking the best local offset within +/-LOCAL_SEARCH_S.

    Returns (sim, local offset ms, offset pinned at the search bound (untrusted),
    reference-coverage mask).
    """
    w = int(LOCAL_SEARCH_S * FPS)
    win = int(SMOOTH_S * FPS)
    idx = np.arange(len(fc))
    per_off = []
    for d in range(-w, w + 1):
        j = idx - lag + d
        valid = (j >= 0) & (j < len(fr))
        s = np.zeros(len(fc))
        s[valid] = np.einsum("ij,ij->i", fc[valid], fr[j[valid]])
        per_off.append(smooth_masked(s, valid, win))
    stack = np.nan_to_num(np.vstack(per_off), nan=-1.0)
    best = stack.argmax(axis=0)
    sim = stack[best, idx]
    offset_ms = (best - w) / FPS * 1000
    pinned = np.abs(best - w) == w
    j0 = idx - lag
    covered = (j0 >= 0) & (j0 < len(fr))
    return sim, offset_ms, pinned, covered


def voiced_mask(ref_db: np.ndarray, n_clip: int, lag: int) -> np.ndarray:
    ref_voiced = ref_db > np.percentile(ref_db, 99) + VOICED_DB
    j = np.arange(n_clip) - lag
    out = np.zeros(n_clip, dtype=bool)
    ok = (j >= 0) & (j < len(ref_voiced))
    out[ok] = ref_voiced[j[ok]]
    return out


def null_p90(fc: np.ndarray, fr: np.ndarray, ref_db: np.ndarray, lag: int,
             rng: np.random.Generator) -> float:
    """Null hypothesis: compare the clip with a reference circularly shifted by
    >= NULL_SHIFT_MIN_S (same algorithm as the real curve); p90 over voiced frames."""
    min_shift = int(NULL_SHIFT_MIN_S * FPS)
    n = len(fr)
    vals = []
    for _ in range(NULL_TRIALS):
        if n > 2 * min_shift:
            shift = int(rng.integers(min_shift, n - min_shift))
            frs, dbs = np.roll(fr, shift, axis=0), np.roll(ref_db, shift)
        else:  # reference too short to shift: use it reversed, once
            frs, dbs = fr[::-1], ref_db[::-1]
        sim, _, _, covered = local_similarity(fc, frs, lag)
        v = voiced_mask(dbs, len(fc), lag) & covered
        if v.any():
            vals.append(sim[v])
        if n <= 2 * min_shift:
            break
    return float(np.percentile(np.concatenate(vals), 90)) if vals else THR_FLOOR - THR_MARGIN


def find_divergence(sim: np.ndarray, bad: np.ndarray, voiced: np.ndarray, thr: float) -> int | None:
    """Hysteresis counter over voiced frames.

    Voiced bad frames accumulate; MIN_RUN_S worth of them means divergence. Only
    RESET_S of *consecutive* voiced good frames resets the count. Unvoiced frames
    are skipped. On divergence the start is backtracked while sim[k-1] < thr.
    The backtrack is deliberately unbounded and ignores the voiced mask, so it can
    walk back across a low-similarity word gap; this errs toward an earlier
    (conservative) cut.
    """
    need, reset = int(MIN_RUN_S * FPS), int(RESET_S * FPS)
    count, good = 0, 0
    start: int | None = None
    for i in range(len(bad)):
        if not voiced[i]:
            continue
        if bad[i]:
            start = i if count == 0 else start
            count += 1
            good = 0
        else:
            good += 1
            if good >= reset:
                count, start = 0, None
        if count >= need:
            assert start is not None
            k = start
            while k > 0 and sim[k - 1] < thr:
                k -= 1
            return k
    return None


# --- beat grid and cut ----------------------------------------------------------

def eighth_grid(opts: Options, lo: float, hi: float) -> np.ndarray | None:
    """Eighth-note grid (song seconds) within [lo, hi], or None if no grid given."""
    if opts.beats is not None:
        beats = np.asarray(opts.beats)
        grid = np.sort(np.concatenate([beats, (beats[:-1] + beats[1:]) / 2]))
    elif opts.bpm is not None:
        step = 60.0 / opts.bpm / 2
        k0 = np.floor((lo - opts.beat0) / step) - 1
        grid = opts.beat0 + step * np.arange(k0, k0 + (hi - lo) / step + 3)
    else:
        return None
    return grid[(grid >= lo - GRID_EPS) & (grid <= hi)]


def clip_grid(opts: Options, lag_s: float, clip_len: float) -> np.ndarray | None:
    """Grid points (song seconds) that fall at clip time >= 0.

    One window, [t0 - MAX_LAG_S, t0 + clip_len + MAX_LAG_S], covers the whole clip
    for any lag in range; clip time = song time - t0 + lag_s.
    """
    if opts.song_t0 is None:
        return None
    t0 = opts.song_t0
    grid = eighth_grid(opts, t0 - MAX_LAG_S, t0 + clip_len + MAX_LAG_S)
    if grid is None:
        return None
    return grid[grid - t0 + lag_s >= -GRID_EPS]


def snap_cut(opts: Options, cut_end: float, lag_s: float, clip_len: float
             ) -> tuple[float, float | None, list[dict[str, str]]]:
    """Snap the cut to the last eighth note at or before the divergence (song time).

    Returns (cut_clip_s, cut_song_s, warnings); cut_clip_s <= cut_end always.
    """
    t0 = opts.song_t0 if opts.song_t0 is not None else 0.0
    target_song = t0 + cut_end - lag_s
    warnings: list[dict[str, str]] = []
    cut_song: float | None = None
    grid = clip_grid(opts, lag_s, clip_len)
    if grid is not None:
        before = grid[grid <= target_song]
        if len(before):
            cut_song = float(before[-1])
        else:
            warnings.append(_warn("NO_GRID_BEFORE_CUT",
                                  "no eighth-note grid point before the divergence; "
                                  "using the divergence point itself"))
            cut_song = target_song
    elif opts.song_t0 is not None:
        cut_song = target_song
    if cut_song is None:
        return cut_end, None, warnings
    return min(cut_end, max(0.0, cut_song - t0 + lag_s)), cut_song, warnings


# --- analysis -------------------------------------------------------------------

def _as_mono(y: np.ndarray, name: str) -> np.ndarray:
    arr = np.asarray(y, dtype=np.float32)
    if arr.ndim != 1:
        raise CheckError(f"{name} audio must be a 1-D mono array (got shape {arr.shape})")
    if arr.size < N_FFT:
        raise CheckError(f"{name} audio is too short ({arr.size} samples at {SR} Hz)")
    if not np.all(np.isfinite(arr)):
        raise CheckError(f"{name} audio contains NaN/inf samples")
    return arr


def _check_not_silent(ref_db: np.ndarray, clip_db: np.ndarray) -> None:
    if ref_db.max() < SILENT_DBFS:
        raise CheckError("reference audio is silent; is the window (--t0) right?")
    if clip_db.max() < SILENT_DBFS:
        raise CheckError("clip audio is silent. If the clip is stereo, its channels may be "
                         "phase-inverted and cancel when downmixed to mono; check it in an editor")


def _lag_warnings(lag: int, peak: float) -> list[dict[str, str]]:
    out = []
    if abs(lag) >= int(MAX_LAG_S * FPS) - 1:
        out.append(_warn("LAG_AT_BOUND", f"global lag hit the +/-{MAX_LAG_S}s search bound; "
                                          "is the window start (--t0) wrong?"))
    if peak < LAG_WEAK_PEAK:
        out.append(_warn("WEAK_LAG_PEAK", f"weak global alignment peak ({peak:.2f}); "
                                           "the lag estimate may be unreliable"))
    return out


def decide_verdict(div_idx: int | None, verified_until: float, clip_len: float
                   ) -> tuple[str, float, float | None]:
    """Returns (verdict, in_sync_until_s, diverge_s)."""
    if div_idx is not None:
        diverge_s = max(0.0, div_idx / FPS - SMOOTH_S / 2)
        return DIVERGES, diverge_s, diverge_s
    if verified_until < clip_len - SMOOTH_S:
        return UNVERIFIED_TAIL, verified_until, None
    return IN_SYNC, clip_len, None


def drift_stats(offset_ms: np.ndarray, ok_frames: np.ndarray) -> dict[str, float] | None:
    """Local-offset statistics over in-sync voiced frames (None if too few)."""
    if ok_frames.sum() <= MIN_DRIFT_FRAMES:
        return None
    off = offset_ms[ok_frames]
    t = np.flatnonzero(ok_frames) / FPS
    slope = float(np.polyfit(t, off, 1)[0])
    return {"median_abs_ms": round(float(np.median(np.abs(off))), 1),
            "p95_abs_ms": round(float(np.percentile(np.abs(off), 95)), 1),
            "slope_ms_per_s": round(slope, 1)}


def _align(clip: np.ndarray, ref: np.ndarray) -> dict[str, Any]:
    """Features, global lag and the per-frame similarity/voicing curves."""
    fc, clip_db = features(clip)
    fr, ref_db = features(ref)
    _check_not_silent(ref_db, clip_db)
    lag, peak = global_lag(clip, ref)
    sim, offset_ms, pinned, covered = local_similarity(fc, fr, lag)
    voiced = voiced_mask(ref_db, len(fc), lag)
    p90 = null_p90(fc, fr, ref_db, lag, np.random.default_rng(NULL_SEED))
    return {"lag": lag, "peak": peak, "sim": sim, "offset_ms": offset_ms, "pinned": pinned,
            "covered": covered, "voiced": voiced, "p90": p90}


def analyse_arrays(clip: np.ndarray, ref: np.ndarray, opts: Options | None = None) -> Analysis:
    """Pure analysis of 16 kHz mono arrays (no file or process I/O)."""
    opts = opts if opts is not None else Options()
    clip, ref = _as_mono(clip, "clip"), _as_mono(ref, "reference")
    a = _align(clip, ref)
    sim, covered, voiced = a["sim"], a["covered"], a["voiced"]
    lag_s = a["lag"] / FPS
    warnings = _lag_warnings(a["lag"], a["peak"])
    voiced_frac = float(voiced[covered].mean()) if covered.any() else 0.0
    if voiced_frac > MIX_WARN_VOICED:
        warnings.append(_warn("REF_LOOKS_LIKE_MIX", "reference is voiced almost throughout "
                              "(full mix?); word-gap detection is ineffective, use a vocal stem"))
    thr = opts.thr if opts.thr is not None else min(THR_CAP, max(THR_FLOOR, a["p90"] + THR_MARGIN))
    checked = voiced & covered
    bad = checked & ((sim < thr) | a["pinned"])
    clip_len = len(clip) / SR
    covered_idx = np.flatnonzero(covered)
    verified_until = (covered_idx[-1] + 1) / FPS if len(covered_idx) else 0.0
    verdict, in_sync_until, diverge_s = decide_verdict(
        find_divergence(sim, bad, checked, thr), verified_until, clip_len)
    if verdict == UNVERIFIED_TAIL:
        warnings.append(_warn("UNVERIFIED_TAIL", f"reference only covers the clip up to "
                              f"{verified_until:.2f}s; the rest is not checked"))
    upto = int(in_sync_until * FPS)
    ok_frames = checked[:upto] & ~bad[:upto]
    drift = drift_stats(a["offset_ms"][:upto], ok_frames)
    if drift is not None and drift["p95_abs_ms"] > DRIFT_WARN_MS:
        warnings.append(_warn("DRIFT_HIGH", f"local offset p95 is {drift['p95_abs_ms']} ms inside "
                              "the in-sync part; the mouth may visibly lag"))
    cut_clip = cut_song = None
    if verdict != IN_SYNC:
        cut_clip, cut_song, cut_warnings = snap_cut(opts, in_sync_until, lag_s, clip_len)
        warnings += cut_warnings
    grid = clip_grid(opts, lag_s, clip_len)
    return Analysis(
        verdict=verdict, clip_len_s=clip_len, song_t0=opts.song_t0, lag_s=lag_s,
        lag_peak=a["peak"], null_p90=a["p90"], threshold=thr, in_sync_until_s=in_sync_until,
        verified_until_s=verified_until, diverge_s=diverge_s, voiced_fraction=voiced_frac,
        sync_ratio=float(ok_frames.sum() / max(int(checked.sum()), 1)), drift=drift,
        cut_clip_s=cut_clip, cut_song_s=cut_song, warnings=tuple(warnings),
        sim=sim, offset_ms=a["offset_ms"], checked=checked, covered=covered,
        grid_clip=None if grid is None or opts.song_t0 is None else grid - opts.song_t0 + lag_s)


# --- plot -----------------------------------------------------------------------

def render_plot(path: str, an: Analysis, title: str) -> None:
    """Write a diagnostic PNG. Uses an explicit Agg canvas; pyplot and the global
    matplotlib backend are left untouched."""
    # optional dependency: imported lazily so the check itself never needs it
    from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: PLC0415
    from matplotlib.figure import Figure  # noqa: PLC0415

    t = np.arange(len(an.sim)) / FPS
    sim = np.where(an.covered, an.sim, np.nan)
    offset = np.where(an.covered, an.offset_ms, np.nan)
    fig = Figure(figsize=(12, 5))
    FigureCanvasAgg(fig)
    a1, a2 = fig.subplots(2, 1, sharex=True, gridspec_kw={"height_ratios": [2, 1]})
    a1.plot(t, sim, "k", lw=1.5, label="spectral match")
    a1.fill_between(t, -0.1, 1.05, where=~an.checked, color="0.9", step="mid",
                    label="word gap / unverified (ignored)")
    a1.axhline(an.threshold, ls="--", c="k", lw=0.8)
    a1.text(t[-1], an.threshold, f" thr {an.threshold:.2f} (null p90 {an.null_p90:.2f})",
            va="bottom", ha="right", fontsize=8)
    if an.diverge_s is not None:
        a1.axvline(an.diverge_s, c="tab:red", lw=1, label="divergence")
    if an.cut_clip_s is not None:
        a1.axvline(an.cut_clip_s, c="tab:orange", lw=1.5, label="cut (last 8th before)")
    if an.grid_clip is not None:
        g = an.grid_clip[(an.grid_clip >= 0) & (an.grid_clip <= t[-1])]
        for ax in (a1, a2):
            ax.vlines(g, 0, 1, transform=ax.get_xaxis_transform(),
                      colors="0.75", lw=0.5, ls=":", zorder=0)
    a1.set_ylim(-0.1, 1.05)
    a1.legend(loc="lower left", fontsize=8)
    a1.set_title(title, loc="left")
    a2.plot(t, offset, "k", lw=1)
    a2.set_ylabel("local offset ms")
    a2.set_xlabel("clip time (s)")
    fig.tight_layout()
    fig.savefig(path, dpi=110)


# --- CLI ------------------------------------------------------------------------

EPILOG = f"""\
WORKS ONLY FOR MODELS THAT GENERATE THE CLIP'S AUDIO (e.g. Seedance with a
reference audio). For post-hoc lip-sync tools whose output track is your own
audio, the tracks are identical and the verdict is always IN_SYNC.

output (stdout, one ASCII JSON object, schema_version {SCHEMA_VERSION}):
  schema_version, tool_version  int / str
  clip                   --clip path as given
  clip_len_s             clip duration
  song_t0                --t0 or null
  lag_ms                 global lag; positive = clip later than reference
  lag_peak               onset cross-correlation peak (< {LAG_WEAK_PEAK} = weak)
  null_p90, threshold    null-hypothesis p90 similarity and threshold used
  verdict                IN_SYNC | DIVERGES | UNVERIFIED_TAIL (ref ends early)
  in_sync_until_s        clip seconds known to be in sync
  verified_until_s       clip seconds covered by the reference
  voiced_fraction        share of covered frames the reference is voiced
  sync_ratio_of_voiced   in-sync voiced frames / all checked voiced frames
  drift                  null or {{median_abs_ms, p95_abs_ms, slope_ms_per_s}}
  cut_clip_s, cut_song_s suggested cut (clip / song seconds) or null; snapped
                         to the last eighth note <= the divergence point
  warnings               list of {{"code", "message"}}; codes: LAG_AT_BOUND,
                         WEAK_LAG_PEAK, REF_LOOKS_LIKE_MIX, UNVERIFIED_TAIL,
                         DRIFT_HIGH, NO_GRID_BEFORE_CUT

exit codes: 0 success (any verdict) unless --exit-code is given, then
  0 IN_SYNC, 3 DIVERGES, 4 UNVERIFIED_TAIL; 1 error; 2 usage error.

thresholds were calibrated on synthetic signals only; verify a few results by eye.
"""


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="avsync_check.py", epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Lip-sync divergence check: a generated clip's own audio track vs the "
                    "reference vocal it was conditioned on. ONLY meaningful for models that "
                    "generate the clip's audio (e.g. Seedance with reference audio); post-hoc "
                    "lip-sync tools that pass your audio through always give IN_SYNC.")
    ap.add_argument("--clip", required=True, help="generated video (with its audio track) or its audio")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--ref", help="reference window exactly as submitted to the model")
    src.add_argument("--song", help="whole vocal stem (recommended) or mix; cut with --t0")
    ap.add_argument("--t0", type=float, help="start of the reference window in the song (s)")
    grid = ap.add_mutually_exclusive_group()
    grid.add_argument("--beatmap", help='JSON with {"beats": [song seconds, ...]} for eighth-note snapping')
    grid.add_argument("--bpm", type=float, help="constant tempo when no beatmap is available")
    ap.add_argument("--beat0", type=float, default=0.0, help="first beat of the --bpm grid (song s)")
    ap.add_argument("--thr", type=float, help=f"manual similarity threshold in (0,1) (default: null "
                    f"p90 + {THR_MARGIN}, clamped to {THR_FLOOR}-{THR_CAP})")
    ap.add_argument("--plot", help="write a diagnostic PNG (needs matplotlib)")
    ap.add_argument("--exit-code", action="store_true", help="exit 0/3/4 by verdict (see below)")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return ap


def options_from_args(args: argparse.Namespace) -> Options:
    if args.song and args.t0 is None:
        raise CheckError("--song needs --t0 (window start in song seconds)")
    beats = load_beatmap(args.beatmap) if args.beatmap else None
    return Options(song_t0=args.t0, beats=beats, bpm=args.bpm, beat0=args.beat0, thr=args.thr)


def preflight(args: argparse.Namespace) -> None:
    if shutil.which("ffmpeg") is None:
        raise CheckError("ffmpeg not found on PATH; install it (https://ffmpeg.org/download.html)")
    if args.plot:
        try:
            import matplotlib  # noqa: F401, PLC0415
        except ImportError as exc:
            raise CheckError("--plot needs matplotlib: `pip install matplotlib` or "
                             "`uv run --with matplotlib avsync_check.py ...`") from exc


def load_inputs(args: argparse.Namespace) -> tuple[np.ndarray, np.ndarray]:
    clip = load_audio(args.clip)
    if args.ref:
        return clip, load_audio(args.ref)
    return clip, load_audio(args.song, t0=args.t0, dur=len(clip) / SR + MAX_LAG_S)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        opts = options_from_args(args)
        preflight(args)
        clip, ref = load_inputs(args)
        an = analyse_arrays(clip, ref, opts)
        if args.plot:
            title = (f"{os.path.basename(args.clip)} - lag {round(an.lag_s * 1000, 1)} ms - "
                     f"{an.verdict}")
            render_plot(args.plot, an, title)
    except CheckError as exc:
        print(f"avsync_check: error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    report = {"schema_version": SCHEMA_VERSION, "tool_version": __version__, "clip": args.clip,
              **an.report()}
    print(json.dumps(report, ensure_ascii=True, indent=1))
    return EXIT_CODES[an.verdict] if args.exit_code else 0


def _utf8_stdio() -> None:
    """Keep stderr readable on non-UTF-8 consoles (stdout JSON is ASCII anyway)."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="backslashreplace")


if __name__ == "__main__":
    _utf8_stdio()
    sys.exit(main())

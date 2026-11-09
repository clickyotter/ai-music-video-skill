#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# /// script
# requires-python = ">=3.9"
# dependencies = [
#   "numpy>=1.22",
#   "scipy>=1.8",
#   "soundfile>=0.12",
#   "librosa>=0.10",
# ]
# ///
"""Measure (and optionally remove) the time offset of stems against the final mix.

Every timing file of the ai-music-video skill (audio.json, lyrics.json) is in
seconds on the *gapless decode of the final mix*. Stems that were separated from
a decode that kept the MP3 encoder delay (e.g. Demucs run on a LAME mp3) are
late by ~23 ms; stems exported from a DAW or a generator can be off by other
amounts. This tool cross-correlates each stem with the mix and reports the
offset in samples and milliseconds.

Sign convention: offset > 0 means the stem is LATE (its events happen after the
mix's), so the fix is to drop that many samples from the start of the stem.

Method: windowed cross-correlation (default 20 s windows, summed), either on
the raw waveform (default; best for separated stems, which are additive parts
of the mix) or on a spectral-flux onset envelope (``--method envelope``; robust
when the stem is a different render and not sample-identical). The peak is
refined with parabolic interpolation, so the resolution is well below one
sample for the waveform method. Per-window offsets are reported too: a spread
of more than ~1 ms indicates drift (sample-rate mismatch), not a constant delay.

Decoding uses ffmpeg (``-nostdin``), which honours the LAME/iTunes gapless
headers, i.e. it produces the reference timebase.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

WINDOW_S = 20.0
DEFAULT_MAX_OFFSET_MS = 250.0
ENVELOPE_HOP = 64                 # samples per envelope frame (method=envelope)
ENVELOPE_N_FFT = 1024
SILENT_WINDOW_DB = -40.0          # windows this far below the loudest are skipped
WEAK_CORR = 0.15                  # normalized correlation below this = unreliable
ALIGNED_TOL_MS = 0.5              # |offset| below this counts as aligned
DRIFT_WARN_MS = 1.0               # per-window spread above this = drift, not delay
MIN_WINDOWS_FOR_SPREAD = 2
MS_PER_S = 1000.0
EPS = 1e-12


class AudioError(RuntimeError):
    """Raised for missing files, missing ffmpeg or undecodable audio."""


@dataclass
class LagEstimate:
    """Result of a lag search between a stem and the mix."""

    lag_units: float                # in samples (waveform) or frames (envelope)
    corr: float
    window_lags: list[tuple[float, float, float]] = field(default_factory=list)


def ensure_utf8_stdout() -> None:
    """Make stdout/stderr UTF-8 so non-ASCII paths print on every platform."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def decode_audio(path: str | os.PathLike[str], sr: int | None = None,
                 mono: bool = True) -> tuple[np.ndarray, int]:
    """Decode the first audio stream of any file with ffmpeg to float32.

    Returns (samples, sample_rate). Mono gives shape (n,), otherwise (n, ch).
    ffmpeg's decode is gapless (encoder delay/padding removed), which is the
    timebase every output of this skill uses.
    """
    src = Path(path)
    if not src.is_file():
        raise AudioError(f"file not found: {src}")
    import soundfile as sf

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "decoded.wav"
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(src),
               "-map", "0:a:0", "-vn", "-c:a", "pcm_f32le"]
        if mono:
            cmd += ["-ac", "1"]
        if sr is not None:
            cmd += ["-ar", str(sr)]
        cmd.append(str(out))
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        except FileNotFoundError as exc:
            raise AudioError("ffmpeg not found on PATH; install it first "
                             "(https://ffmpeg.org/download.html)") from exc
        if res.returncode != 0:
            raise AudioError(f"ffmpeg could not decode {src}: {res.stderr.strip()}")
        y, rate = sf.read(str(out), dtype="float32", always_2d=not mono)
    if len(y) == 0:
        raise AudioError(f"{src} decoded to zero samples")
    return np.ascontiguousarray(y), int(rate)


def parabolic_peak(curve: np.ndarray, idx: int) -> float:
    """Sub-bin position of a peak by fitting a parabola through 3 points."""
    if idx <= 0 or idx >= len(curve) - 1:
        return float(idx)
    a, b, c = curve[idx - 1], curve[idx], curve[idx + 1]
    denom = a - 2.0 * b + c
    if abs(denom) < EPS:
        return float(idx)
    return idx + 0.5 * float(a - c) / float(denom)


def window_starts(n: int, win: int) -> list[int]:
    """Start indices of non-overlapping windows covering [0, n)."""
    if n <= win:
        return [0]
    return list(range(0, n - win + 1, win))


def windowed_lag(stem: np.ndarray, mix: np.ndarray, max_lag: int, win: int) -> LagEstimate:
    """Cross-correlate stem against mix in windows; positive lag = stem late."""
    from scipy.signal import correlate

    n = min(len(stem), len(mix))
    stem_p = np.pad(stem[:n].astype(np.float64), (max_lag, max_lag))
    mix64 = mix[:n].astype(np.float64)
    starts = window_starts(n, win)
    energies = [float(np.sum(stem_p[s + max_lag:s + max_lag + win] ** 2)) for s in starts]
    floor = max(energies) * 10 ** (SILENT_WINDOW_DB / 10) if energies else 0.0
    total = np.zeros(2 * max_lag + 1)
    norm_m = norm_s = 0.0
    per_window: list[tuple[float, float, float]] = []
    for s, e_s in zip(starts, energies):
        if e_s <= floor or e_s <= EPS:
            continue
        seg_m = mix64[s:s + win]
        curve = correlate(stem_p[s:s + len(seg_m) + 2 * max_lag], seg_m, mode="valid", method="fft")
        e_m = float(np.sum(seg_m ** 2))
        total += curve
        norm_m, norm_s = norm_m + e_m, norm_s + e_s
        k = int(np.argmax(curve))
        local_corr = float(curve[k]) / (np.sqrt(e_m * e_s) + EPS)
        per_window.append((s + len(seg_m) / 2, parabolic_peak(curve, k) - max_lag, local_corr))
    if not per_window:
        raise AudioError("stem is silent (or shorter than one analysis window)")
    k = int(np.argmax(total))
    corr = float(total[k]) / (np.sqrt(norm_m * norm_s) + EPS)
    return LagEstimate(parabolic_peak(total, k) - max_lag, corr, per_window)


def onset_envelope(y: np.ndarray, sr: int) -> np.ndarray:
    """Spectral-flux onset envelope, zero-mean, one value per ENVELOPE_HOP."""
    import librosa

    env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=ENVELOPE_HOP,
                                       n_fft=ENVELOPE_N_FFT, lag=1, max_size=1)
    return (env - env.mean()).astype(np.float64)


def estimate_offset(stem: np.ndarray, mix: np.ndarray, sr: int, method: str = "waveform",
                    max_offset_ms: float = DEFAULT_MAX_OFFSET_MS,
                    window_s: float = WINDOW_S) -> dict[str, Any]:
    """Offset of `stem` relative to `mix` (both mono, same sample rate)."""
    if method == "envelope":
        unit = ENVELOPE_HOP
        a, b = onset_envelope(stem, sr), onset_envelope(mix, sr)
    elif method == "waveform":
        unit = 1
        a, b = stem, mix
    else:
        raise ValueError(f"unknown method {method!r}")
    max_lag = max(1, int(round(max_offset_ms / MS_PER_S * sr / unit)))
    win = max(4 * max_lag, int(round(window_s * sr / unit)))
    est = windowed_lag(a, b, max_lag, win)
    samples = est.lag_units * unit
    window_ms = [w[1] * unit / sr * MS_PER_S for w in est.window_lags if w[2] >= WEAK_CORR]
    spread = (max(window_ms) - min(window_ms)) if len(window_ms) >= MIN_WINDOWS_FOR_SPREAD else 0.0
    return {
        "offset_samples": int(round(samples)),
        "offset_samples_exact": round(samples, 2),
        "offset_ms": round(samples / sr * MS_PER_S, 3),
        "corr": round(est.corr, 4),
        "windows_used": len(est.window_lags),
        "window_spread_ms": round(spread, 3),
        "windows": [{"t": round(w[0] * unit / sr, 2), "offset_ms": round(w[1] * unit / sr * MS_PER_S, 3),
                     "corr": round(w[2], 3)} for w in est.window_lags],
    }


def verdict(result: dict[str, Any], max_offset_ms: float) -> tuple[str, list[str]]:
    """Classify an offset estimate and collect warnings."""
    warnings: list[str] = []
    if result["corr"] < WEAK_CORR:
        warnings.append(f"weak correlation ({result['corr']}); the offset is unreliable "
                        "- try --method envelope or check that the stem belongs to this mix")
        return "weak", warnings
    if abs(result["offset_ms"]) >= max_offset_ms * 0.98:
        warnings.append("peak at the edge of the search range; increase --max-offset-ms")
    if result["window_spread_ms"] > DRIFT_WARN_MS:
        warnings.append(f"per-window offsets spread {result['window_spread_ms']} ms: the stem "
                        "drifts (sample-rate mismatch?), a constant shift will not fix it")
    return ("aligned" if abs(result["offset_ms"]) < ALIGNED_TOL_MS else "offset"), warnings


def shift_to_mix(y: np.ndarray, shift: int, target_len: int) -> np.ndarray:
    """Remove `shift` samples of delay (pad if negative), then fit to target_len."""
    if shift > 0:
        y = y[shift:]
    elif shift < 0:
        y = np.concatenate([np.zeros((-shift,) + y.shape[1:], y.dtype), y])
    if len(y) >= target_len:
        return y[:target_len]
    return np.concatenate([y, np.zeros((target_len - len(y),) + y.shape[1:], y.dtype)])


def write_fixed(stem_path: Path, offset_ms: float, mix_duration: float, out_dir: Path) -> Path:
    """Write an offset-corrected copy of a stem (native rate and channels, float wav)."""
    import soundfile as sf

    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / (stem_path.stem + ".wav")
    if out.resolve() == stem_path.resolve():
        raise AudioError(f"refusing to overwrite the input stem {stem_path}; choose another --write-fixed DIR")
    y, sr = decode_audio(stem_path, sr=None, mono=False)
    shift = int(round(offset_ms / MS_PER_S * sr))
    fixed = shift_to_mix(y, shift, int(round(mix_duration * sr)))
    sf.write(str(out), fixed, sr, subtype="FLOAT")
    return out


def analyse_stem(label: str, stem: np.ndarray, mix: np.ndarray, sr: int,
                 args: argparse.Namespace) -> dict[str, Any]:
    """Estimate, classify and package the offset of one stem."""
    res = estimate_offset(stem, mix, sr, args.method, args.max_offset_ms, args.window)
    res["verdict"], res["warnings"] = verdict(res, args.max_offset_ms)
    return {"stem": label, **res}


def run(args: argparse.Namespace) -> dict[str, Any]:
    """Analyse all stems (and their sum) against the mix."""
    mix, sr = decode_audio(args.mix, sr=None, mono=True)
    stems = [(p, decode_audio(p, sr=sr, mono=True)[0]) for p in args.stem]
    report: dict[str, Any] = {"mix": str(args.mix), "sr": sr, "duration": round(len(mix) / sr, 6),
                              "method": args.method,
                              "convention": "offset > 0: stem is late; drop offset_samples from its start",
                              "stems": [analyse_stem(str(p), y, mix, sr, args) for p, y in stems]}
    if len(stems) > 1:
        n = max(len(y) for _, y in stems)
        total = np.zeros(n, np.float32)
        for _, y in stems:
            total[:len(y)] += y
        report["sum"] = analyse_stem("sum of stems", total, mix, sr, args)
    if args.write_fixed:
        report["written"] = write_all_fixed(args, report)
    return report


def write_all_fixed(args: argparse.Namespace, report: dict[str, Any]) -> list[str]:
    """Write corrected stems using per-stem offsets or the common (sum) offset."""
    common = report.get("sum") if args.common_offset else None
    if args.common_offset and common is None:
        common = report["stems"][0]
    written = []
    for entry in report["stems"]:
        use = common if common is not None else entry
        if use["verdict"] == "weak":
            print(f"skip {entry['stem']}: correlation too weak to correct", file=sys.stderr)
            continue
        out = write_fixed(Path(entry["stem"]), float(use["offset_ms"]), report["duration"],
                          Path(args.write_fixed))
        written.append(str(out))
    return written


def summary_lines(report: dict[str, Any]) -> list[str]:
    """Human-readable one-liners for stderr."""
    rows = report["stems"] + ([report["sum"]] if "sum" in report else [])
    lines = []
    for r in rows:
        lines.append(f"{r['stem']}: {r['offset_ms']:+.2f} ms ({r['offset_samples']:+d} samples "
                     f"@ {report['sr']} Hz), corr {r['corr']:.3f} -> {r['verdict']}")
        lines += [f"  warning: {w}" for w in r["warnings"]]
    return lines


def build_parser() -> argparse.ArgumentParser:
    """Command-line interface."""
    p = argparse.ArgumentParser(
        prog="check_timebase.py",
        description="Measure the offset of stems against the gapless decode of the final mix.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""examples:
  check_timebase.py --mix song.mp3 --stem stems/vocals.wav
  check_timebase.py --mix song.mp3 --stem vocals.wav --stem drums.wav --stem bass.wav --stem other.wav
  check_timebase.py --mix song.mp3 --stem vocals.wav --write-fixed stems_fixed/ --json timebase.json
  check_timebase.py --mix song.wav --stem suno_vocals.mp3 --method envelope

offset > 0 means the stem is late (Demucs on an mp3 decoded without gapless
trimming is typically +23 ms). The JSON report goes to stdout.""")
    p.add_argument("--mix", required=True, help="final mix (any format ffmpeg reads); defines the timebase")
    p.add_argument("--stem", action="append", required=True, help="stem to check (repeatable)")
    p.add_argument("--method", choices=("waveform", "envelope"), default="waveform",
                   help="correlate raw waveforms (default, separated stems) or onset envelopes")
    p.add_argument("--max-offset-ms", type=float, default=DEFAULT_MAX_OFFSET_MS,
                   help=f"search range +- ms (default {DEFAULT_MAX_OFFSET_MS:g})")
    p.add_argument("--window", type=float, default=WINDOW_S, help=f"analysis window seconds (default {WINDOW_S:g})")
    p.add_argument("--write-fixed", metavar="DIR", help="write offset-corrected stems (float wav) into DIR")
    p.add_argument("--common-offset", action="store_true",
                   help="with --write-fixed: apply one offset (from the sum of stems) to every stem")
    p.add_argument("--json", metavar="PATH", help="also write the JSON report to PATH")
    return p


def main(argv: list[str] | None = None) -> int:
    ensure_utf8_stdout()
    args = build_parser().parse_args(argv)
    if args.max_offset_ms <= 0 or args.window <= 0:
        print("error: --max-offset-ms and --window must be positive", file=sys.stderr)
        return 1
    try:
        report = run(args)
    except AudioError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for line in summary_lines(report):
        print(line, file=sys.stderr)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.json:
        Path(args.json).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())

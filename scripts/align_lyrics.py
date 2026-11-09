#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# /// script
# requires-python = ">=3.9"
# dependencies = [
#   "numpy>=1.22",
#   "scipy>=1.8",
#   "soundfile>=0.12",
#   "librosa>=0.10",
#   "torch>=2.1",
#   "torchaudio>=2.1",
#   "pypinyin>=0.49",
#   "matplotlib>=3.5",
# ]
# ///
"""Lightweight word-level lyric alignment -> lyrics.json (CTC forced alignment).

Adapted from mexicat/pdoom-video (MIT), analysis/ctcalign.py + pron.py +
ctc_emissions.py, trimmed to one acoustic model and no hand-tuned anchors:

1. Frame-wise log-probabilities (20 ms frames) of the vocal stem from the
   torchaudio MMS_FA character model, computed in overlapping chunks.
2. Lyrics -> spoken units: pronunciation map entries (display word -> spoken
   sub-words, e.g. "AGI": ["ay", "gee", "i"]), Chinese via pypinyin (tone-less,
   one unit per character), everything else lower-cased a-z and apostrophes.
   Every unit becomes one `syl` entry of its word when a word has several.
3. One constrained CTC Viterbi pass over the whole song. A garbage ("star")
   token sits between lines whose per-frame score is the best token score
   minus --star-margin, so ad-libs / backing vocals / instrumental passages
   are absorbed instead of stretching lyric words. With --approx, every line
   is additionally confined to its approximate window +- --window-margin.
4. Optional end refinement: CTC marks where characters are *recognised*, so
   held notes end too early; each word end is extended while the vocal stays
   within 15 dB of the word's level, up to the next word.
5. Per-word conf = mean frame posterior of its characters; low-confidence words
   are listed under "review". --qa writes one PNG per line for checking by eye.

Heavy dependencies (torch, torchaudio, pypinyin, matplotlib) are imported only
when needed. Without them, --dry-run still prints the tokenization.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

import numpy as np

from check_timebase import AudioError, decode_audio, ensure_utf8_stdout, estimate_offset
from make_approx import ApproxError, LyricLine, is_cjk, load_lyrics

MODEL_SR = 16000
HOP = 320                         # MMS_FA frame stride (samples @ 16 kHz)
FRAME_S = HOP / MODEL_SR          # 20 ms
DEFAULT_CHUNK_S = 30.0
DEFAULT_CONTEXT_S = 3.0
DEFAULT_STAR_MARGIN = 1.5
STAR_VOICED_EPS = 0.01          # tie-breaker, see with_star_column()
DEFAULT_WINDOW_MARGIN_S = 2.0
BLANK = 0
NEG_INF = -1e30
LATIN_CHARS = set("abcdefghijklmnopqrstuvwxyz'")
TRIM_PUNCT = ".,!?;:\"'“”‘’、。，！？—-"   # not brackets: "P(doom)"
KANA_HANGUL = ((0x3040, 0x30FF), (0xAC00, 0xD7AF), (0x1100, 0x11FF))
RMS_HOP_S = 0.01
RMS_WIN_S = 0.03
END_DROP_DB = 15.0
LEVEL_PERCENTILE = 90
MIN_WORD_S = 0.04
EXTRA_MIN_S = 0.5
EXTRA_REL_DB = 25.0
EXTRA_MERGE_S = 0.3
LOW_CONF = 0.3
MAX_LISTED = 12
TIMEBASE_TOL_MS = 0.5
MIN_TIMEBASE_CORR = 0.15
QA_PAD_S = 0.5
QA_N_FFT = 512
QA_HOP = 80
QA_FMAX = 5000
ROUND_T = 3
INSTALL_HINT = ("the default backend needs torch and torchaudio, e.g.\n"
                "  uv run --with torch --with torchaudio --with librosa --with soundfile "
                "python align_lyrics.py ...")
PINYIN_HINT = "Chinese lyrics need pypinyin: add --with pypinyin (or pip install pypinyin)"
CJK_FONTS = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "PingFang SC", "DejaVu Sans"]


class AlignError(RuntimeError):
    """Raised for unsupported text, missing backends or impossible constraints."""


@dataclass(frozen=True)
class WordPlan:
    """A display word and the spoken units it is aligned as."""

    line: int
    word: int
    display: str
    units: tuple[str, ...]


@dataclass(frozen=True)
class UnitSpan:
    """Aligned time span of one spoken unit."""

    start: float
    end: float
    conf: float
    frames: int


# -------------------------------------------------------------- text -> units
def has_kana_or_hangul(text: str) -> bool:
    """True if the text contains Japanese kana or Korean Hangul."""
    return any(lo <= ord(ch) <= hi for ch in text for lo, hi in KANA_HANGUL)


def latin_units(text: str) -> list[str]:
    """Lower-case a-z/apostrophe sub-words; accents stripped, other chars split."""
    decomposed = unicodedata.normalize("NFKD", text.replace("’", "'"))
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()
    plain = re.sub(r"[^a-z']+", " ", plain)
    return [p.strip("'") for p in plain.split() if p.strip("'")]


def pron_units(units: Sequence[str]) -> list[str]:
    """Normalize pronunciation-map units; each list entry stays one unit."""
    return [u for u in ("".join(latin_units(x)) for x in units) if u]


def load_pron_map(path: Optional[str]) -> dict[str, list[str]]:
    """Read a JSON pronunciation map {display word: [units] | "u1 u2"}."""
    if not path:
        return {}
    p = Path(path)
    if not p.is_file():
        raise AlignError(f"pronunciation map not found: {p}")
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise AlignError(f"pronunciation map is not valid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise AlignError("pronunciation map must be a JSON object {word: [units]}")
    out = {}
    for key, value in raw.items():
        units = value.split() if isinstance(value, str) else value
        if not isinstance(units, list) or not all(isinstance(u, str) for u in units):
            raise AlignError(f"pronunciation map entry {key!r} must be a list of strings")
        out[str(key)] = units
    return out


def pron_lookup(word: str, pron: dict[str, list[str]]) -> Optional[list[str]]:
    """Pronunciation-map units for a display word (exact, trimmed, lower-case)."""
    trimmed = word.strip(TRIM_PUNCT)
    lowered = {k.lower(): v for k, v in pron.items()}
    for key in (word, trimmed):
        if key in pron:
            return pron[key]
    return lowered.get(trimmed.lower())


def make_pinyin_fn() -> Callable[[str], list[str]]:
    """pypinyin-backed function: CJK string -> one tone-less syllable per character."""
    try:
        from pypinyin import Style, lazy_pinyin
    except ImportError as exc:
        raise AlignError(PINYIN_HINT) from exc

    def fn(text: str) -> list[str]:
        return [s.replace("ü", "u").replace("v", "u") for s in lazy_pinyin(text, style=Style.NORMAL)]

    return fn


def cjk_syllables(chars: str, pinyin_fn: Callable[[str], list[str]]) -> list[str]:
    """Pinyin per character using phrase context, per-character fallback."""
    syl = pinyin_fn(chars)
    if len(syl) == len(chars):
        return syl
    return [pinyin_fn(ch)[0] if pinyin_fn(ch) else "" for ch in chars]


def word_units(word: str, pinyin_iter: Optional[list[str]]) -> list[str]:
    """Spoken units of a word: one per CJK character (from pinyin_iter), latin runs split."""
    units: list[str] = []
    run = ""
    for ch in word:
        if is_cjk(ch):
            units += latin_units(run)
            run = ""
            if pinyin_iter is None:
                raise AlignError(PINYIN_HINT)
            units += latin_units(pinyin_iter.pop(0))
        else:
            run += ch
    return units + latin_units(run)


def line_pinyin(line: LyricLine, pron: dict[str, list[str]],
                pinyin_fn: Optional[Callable[[str], list[str]]]) -> Optional[list[str]]:
    """Pinyin for the CJK characters of the line's unmapped words (phrase context)."""
    chars = "".join(ch for w in line.words if pron_lookup(w, pron) is None for ch in w if is_cjk(ch))
    if not chars:
        return []
    return None if pinyin_fn is None else cjk_syllables(chars, pinyin_fn)


def needs_pinyin(lines: Sequence[LyricLine], pron: dict[str, list[str]]) -> bool:
    """True if some unmapped word contains Chinese characters."""
    return any(is_cjk(ch) for ln in lines for w in ln.words if pron_lookup(w, pron) is None for ch in w)


def unpronounceable_message(problems: list[tuple[int, str]]) -> str:
    """Actionable error text for words the aligner cannot spell."""
    listed = ", ".join(f"{w!r} (line {i})" for i, w in problems[:MAX_LISTED])
    more = f" and {len(problems) - MAX_LISTED} more" if len(problems) > MAX_LISTED else ""
    example = json.dumps({"2": ["two"], "AGI": ["ay", "gee", "i"]})
    return (f"cannot turn these words into model characters: {listed}{more}. Add them to a "
            f"pronunciation map (--pron pron.json), e.g. {example}. Japanese and Korean lyrics are "
            "not romanized automatically: map every word to romaji / revised romanization.")


def plan_words(lines: Sequence[LyricLine], pron: dict[str, list[str]],
               pinyin_fn: Optional[Callable[[str], list[str]]] = None) -> list[WordPlan]:
    """Spoken units for every display word; raises AlignError listing unsupported words."""
    jk = any(has_kana_or_hangul(ln.text) for ln in lines)
    if pinyin_fn is None and not jk and needs_pinyin(lines, pron):
        pinyin_fn = make_pinyin_fn()
    plans, problems = [], []
    for li, line in enumerate(lines):
        queue = line_pinyin(line, pron, None if jk else pinyin_fn)
        for wi, word in enumerate(line.words):
            mapped = pron_lookup(word, pron)
            if mapped is not None:
                units = pron_units(mapped)
            elif any(is_cjk(ch) for ch in word) and queue is None:
                units = []
            else:
                units = word_units(word, queue)
            if not units:
                problems.append((li, word))
            plans.append(WordPlan(li, wi, word, tuple(units)))
    if problems:
        raise AlignError(unpronounceable_message(problems))
    return plans


# ------------------------------------------------------------------ emissions
def plan_chunks(n_samples: int, chunk: int, context: int) -> list[tuple[int, int, int, int]]:
    """(segment start, segment end, first kept frame, end kept frame) per chunk.

    chunk and context must be multiples of HOP so segment frames line up with
    global frames.
    """
    if chunk <= 0 or chunk % HOP or context % HOP:
        raise ValueError("chunk and context must be positive multiples of HOP")
    n_frames = max(1, n_samples // HOP)
    out = []
    for start in range(0, n_samples, chunk):
        a, b = max(0, start - context), min(n_samples, start + chunk + context)
        out.append((a, b, start // HOP, min(n_frames, (start + chunk) // HOP)))
    return out


def compute_emissions(y: np.ndarray, model_fn: Callable[[np.ndarray], np.ndarray],
                      chunk_s: float = DEFAULT_CHUNK_S, context_s: float = DEFAULT_CONTEXT_S) -> np.ndarray:
    """Stitched [frames, vocab] log-probabilities of the whole signal."""
    chunk = max(1, int(round(chunk_s * MODEL_SR / HOP))) * HOP
    context = int(round(context_s * MODEL_SR / HOP)) * HOP
    n_frames = max(1, len(y) // HOP)
    out: Optional[np.ndarray] = None
    filled = np.zeros(n_frames, bool)
    for a, b, lo, hi in plan_chunks(len(y), chunk, context):
        em = model_fn(y[a:b])
        if out is None:
            out = np.zeros((n_frames, em.shape[1]), np.float32)
        seg = em[lo - a // HOP:hi - a // HOP]
        out[lo:lo + len(seg)] = seg
        filled[lo:lo + len(seg)] = True
    if out is None or not filled.any():
        raise AlignError("audio too short for the acoustic model")
    last = int(np.flatnonzero(filled).max())
    out[last + 1:] = out[last]
    return out


def resolve_device(name: str) -> str:
    """'auto' -> cuda / mps / cpu, whatever torch can use."""
    import torch

    if name != "auto":
        return name
    if torch.cuda.is_available():
        return "cuda"
    mps = getattr(torch.backends, "mps", None)
    return "mps" if mps is not None and mps.is_available() else "cpu"


def mms_backend(device: str) -> tuple[Callable[[np.ndarray], np.ndarray], tuple[str, ...]]:
    """torchaudio MMS_FA model as a numpy function segment -> log-probs, plus labels."""
    try:
        import torch
        import torchaudio
    except ImportError as exc:
        raise AlignError(INSTALL_HINT) from exc
    bundle = torchaudio.pipelines.MMS_FA
    dev = resolve_device(device)
    model = bundle.get_model(with_star=False).to(dev).eval()
    labels = tuple(bundle.get_labels(star=None))

    def fn(segment: np.ndarray) -> np.ndarray:
        x = torch.from_numpy(np.ascontiguousarray(segment, dtype=np.float32))[None].to(dev)
        with torch.inference_mode():
            em, _ = model(x)
            return torch.log_softmax(em, dim=-1)[0].float().cpu().numpy()

    return fn, labels


# ------------------------------------------------------------ CTC alignment
def build_targets(plans: Sequence[WordPlan], n_lines: int, char_index: dict[str, int],
                  star: int) -> tuple[np.ndarray, list[list[tuple[int, int]]], np.ndarray]:
    """Target token ids with a star token around every line.

    Returns (targets, per-plan list of (first, end) token positions per unit,
    line index per token (-1 for star)).
    """
    by_line: dict[int, list[int]] = {}
    for k, plan in enumerate(plans):
        by_line.setdefault(plan.line, []).append(k)
    tgt, lines_of = [star], [-1]
    ranges: list[list[tuple[int, int]]] = [[] for _ in plans]
    for li in range(n_lines):
        for k in by_line.get(li, []):
            for unit in plans[k].units:
                a = len(tgt)
                tgt += [char_index[c] for c in unit]
                lines_of += [li] * len(unit)
                ranges[k].append((a, len(tgt)))
        tgt.append(star)
        lines_of.append(-1)
    return np.array(tgt, np.int64), ranges, np.array(lines_of, np.int64)


def token_bounds(lines_of: np.ndarray, windows: Optional[dict[int, tuple[float, float]]],
                 n_frames: int) -> tuple[np.ndarray, np.ndarray]:
    """Earliest / latest frame each token may occupy (line windows, else anywhere)."""
    lo = np.zeros(len(lines_of), np.int64)
    hi = np.full(len(lines_of), n_frames - 1, np.int64)
    for li, (t0, t1) in (windows or {}).items():
        sel = lines_of == li
        lo[sel] = max(0, int(t0 / FRAME_S))
        hi[sel] = min(n_frames - 1, int(t1 / FRAME_S))
    return lo, hi


def with_star_column(em: np.ndarray, margin: float) -> np.ndarray:
    """Append the garbage column: best token log-prob minus margin (pdoom-video).

    The mandatory star costs exactly `margin` on whatever frame it takes, so on
    its own it would as happily steal the last frame of a word as a silent
    frame; a tiny extra cost on frames where a character (not blank) wins
    breaks that tie in favour of the lyrics.
    """
    voiced = (em.argmax(axis=1) != BLANK)[:, None]
    star = em.max(axis=1, keepdims=True) - margin - STAR_VOICED_EPS * voiced
    return np.concatenate([em, star], axis=1)


def state_tables(tgt: np.ndarray, lo: np.ndarray, hi: np.ndarray,
                 n_frames: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Per CTC state: emitted class, allowed frame range, and skip permission."""
    n_states = 2 * len(tgt) + 1
    idx = np.maximum(0, (np.arange(n_states) - 1) // 2)
    is_tok = np.arange(n_states) % 2 == 1
    cls = np.where(is_tok, tgt[idx], BLANK)
    lo_s = np.where(is_tok, lo[idx], 0)
    hi_s = np.where(is_tok, hi[idx], n_frames - 1)
    skip = np.zeros(n_states, bool)
    skip[3::2] = tgt[1:] != tgt[:-1]
    return cls, lo_s, hi_s, skip


def ctc_viterbi(E: np.ndarray, tgt: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> tuple[np.ndarray, float]:
    """Best CTC state path (state 2j+1 = token j, even = blank) under frame bounds."""
    n_frames = E.shape[0]
    cls, lo_s, hi_s, skip = state_tables(tgt, lo, hi, n_frames)
    n_states = len(cls)
    bp = np.zeros((n_frames, n_states), np.int8)
    prev = np.full(n_states, NEG_INF)
    prev[0] = E[0, BLANK]
    if lo_s[1] <= 0:
        prev[1] = E[0, cls[1]]
    for t in range(1, n_frames):
        c1 = np.concatenate([[NEG_INF], prev[:-1]])
        c2 = np.where(skip, np.concatenate([[NEG_INF, NEG_INF], prev[:-2]]), NEG_INF)
        arg = (c1 > prev).astype(np.int8)
        best = np.maximum(prev, c1)
        arg[c2 > best] = 2
        best = np.maximum(best, c2)
        prev = best + E[t, cls]
        prev[(t < lo_s) | (t > hi_s)] = NEG_INF
        bp[t] = arg
    s = n_states - 1 if prev[n_states - 1] >= prev[n_states - 2] else n_states - 2
    if prev[s] <= NEG_INF / 2:
        raise AlignError("no alignment satisfies the line windows; increase --window-margin "
                         "or check that --approx belongs to these lyrics")
    score = float(prev[s])
    path = np.zeros(n_frames, np.int64)
    for t in range(n_frames - 1, -1, -1):
        path[t] = s
        s -= int(bp[t, s])
    return path, score


def unit_spans(path: np.ndarray, E: np.ndarray, tgt: np.ndarray,
               ranges: list[list[tuple[int, int]]]) -> list[list[UnitSpan]]:
    """Time span and mean posterior of every unit from the state path."""
    tokpos = np.where(path % 2 == 1, (path - 1) // 2, -1)
    frames = np.arange(len(path))
    post = np.exp(E[frames, np.where(tokpos >= 0, tgt[np.maximum(tokpos, 0)], BLANK)])
    out = []
    for plan_ranges in ranges:
        spans = []
        for a, b in plan_ranges:
            fr = frames[(tokpos >= a) & (tokpos < b)]
            spans.append(UnitSpan(float(fr.min()) * FRAME_S, float(fr.max() + 1) * FRAME_S,
                                  float(post[fr].mean()), int(len(fr))))
        out.append(spans)
    return out


def star_mask(path: np.ndarray, tgt: np.ndarray, star: int) -> np.ndarray:
    """Frames the path spends on the star (garbage) token."""
    tokpos = np.where(path % 2 == 1, (path - 1) // 2, -1)
    return (tokpos >= 0) & (tgt[np.maximum(tokpos, 0)] == star)


# ------------------------------------------------------- signal refinements
def vocal_rms_db(y: np.ndarray, sr: int = MODEL_SR) -> np.ndarray:
    """RMS level in dBFS every RMS_HOP_S."""
    hop, win = int(RMS_HOP_S * sr), int(RMS_WIN_S * sr)
    c = np.concatenate([[0.0], np.cumsum(y.astype(np.float64) ** 2)])
    centers = np.arange(0, len(y), hop)
    lo, hi = np.clip(centers - win // 2, 0, len(y)), np.clip(centers + win // 2, 0, len(y))
    return 10.0 * np.log10((c[hi] - c[lo]) / max(1, win) + 1e-12)


def extended_ends(starts: np.ndarray, ends: np.ndarray, rms_db: np.ndarray) -> np.ndarray:
    """Extend each end while the voice stays within END_DROP_DB of the word level."""
    new = ends.copy()
    total = len(rms_db) * RMS_HOP_S
    for k in range(len(starts)):
        limit = starts[k + 1] if k + 1 < len(starts) else total
        j0, j1 = int(starts[k] / RMS_HOP_S), int(ends[k] / RMS_HOP_S)
        level = np.percentile(rms_db[j0:max(j1, j0 + 1)], LEVEL_PERCENTILE)
        j, stop = j1, min(len(rms_db), int(limit / RMS_HOP_S))
        while j < stop and rms_db[j] > level - END_DROP_DB:
            j += 1
        new[k] = max(ends[k], min(j * RMS_HOP_S, limit))
    return np.maximum(new, starts + MIN_WORD_S)


def runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """(start, end) index pairs of True runs."""
    m = np.concatenate([[False], mask, [False]]).astype(np.int8)
    d = np.diff(m)
    return list(zip(np.flatnonzero(d == 1).tolist(), np.flatnonzero(d == -1).tolist()))


def star_extras(star: np.ndarray, rms_db: np.ndarray) -> list[dict[str, Any]]:
    """Loud vocal passages the path assigned to the star token (not in the lyrics)."""
    t = np.arange(len(rms_db)) * RMS_HOP_S
    on_star = star[np.minimum((t / FRAME_S).astype(int), len(star) - 1)]
    loud = rms_db > np.percentile(rms_db, 99) - EXTRA_REL_DB
    merged: list[list[float]] = []
    for a, b in runs(on_star & loud):
        if merged and a * RMS_HOP_S - merged[-1][1] < EXTRA_MERGE_S:
            merged[-1][1] = b * RMS_HOP_S
        else:
            merged.append([a * RMS_HOP_S, b * RMS_HOP_S])
    return [{"start": round(a, ROUND_T), "end": round(b, ROUND_T),
             "desc": "vocal not in the lyrics (absorbed by the star token)"}
            for a, b in merged if b - a >= EXTRA_MIN_S]


# ------------------------------------------------------------------ output
def word_entry(plan: WordPlan, spans: Sequence[UnitSpan], end: float) -> dict[str, Any]:
    """One lyrics.json word; syl only when the word has several units."""
    frames = sum(s.frames for s in spans)
    conf = sum(s.conf * s.frames for s in spans) / max(1, frames)
    entry: dict[str, Any] = {"w": plan.display, "start": round(spans[0].start, ROUND_T),
                             "end": round(end, ROUND_T), "conf": round(conf, 3)}
    if len(spans) > 1:
        bounds = [s.start for s in spans[1:]] + [end]
        entry["syl"] = [[round(s.start, ROUND_T), round(e, ROUND_T)] for s, e in zip(spans, bounds)]
    return entry


def assemble(lines: Sequence[LyricLine], plans: Sequence[WordPlan], spans: list[list[UnitSpan]],
             ends: np.ndarray) -> list[dict[str, Any]]:
    """lyrics.json lines from aligned units and (possibly refined) word ends."""
    out: list[dict[str, Any]] = []
    for li, line in enumerate(lines):
        idx = [k for k, p in enumerate(plans) if p.line == li]
        words = [word_entry(plans[k], spans[k], float(ends[k])) for k in idx]
        entry: dict[str, Any] = {"i": li, "text": line.text, "start": words[0]["start"],
                                 "end": words[-1]["end"], "words": words,
                                 "conf": round(float(np.mean([w["conf"] for w in words])), 3)}
        if line.section:
            entry["section"] = line.section
        out.append(entry)
    return out


def review_list(out_lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Words below LOW_CONF, for checking in the QA plots first."""
    return [{"line": ln["i"], "word": k, "w": w["w"], "start": w["start"], "conf": w["conf"]}
            for ln in out_lines for k, w in enumerate(ln["words"]) if w["conf"] < LOW_CONF]


def build_doc(out_lines: list[dict[str, Any]], extras: list[dict[str, Any]],
              meta: dict[str, Any]) -> dict[str, Any]:
    """lyrics.json document (schema: assets/schemas/lyrics.schema.json)."""
    has_syl = any("syl" in w for ln in out_lines for w in ln["words"])
    notes = ("Word timings from CTC forced alignment (torchaudio MMS_FA, 20 ms frames) of "
             f"{meta['audio']} on the gapless-mix timebase, one Viterbi pass with a star token "
             f"between lines{meta['windows_note']}. Starts are typically within +-40 ms on clean "
             "vocals but can be late on held vowels / legato and wrong under backing vocals; "
             f"ends {meta['refine_note']}. Check the words under 'review' first.")
    return {"schema_version": 1, "precision": "syllable" if has_syl else "word",
            "lines": out_lines, "extras": extras, "review": review_list(out_lines),
            "aligner": {k: v for k, v in meta.items() if not k.endswith("_note")}, "notes": notes}


# --------------------------------------------------------------------- QA
def eighth_grid(audio_json: Optional[str]) -> tuple[np.ndarray, np.ndarray]:
    """(beats, off-beat eighths) from audio.json, or empty arrays."""
    if not audio_json:
        return np.array([]), np.array([])
    beats = np.asarray(json.loads(Path(audio_json).read_text(encoding="utf-8"))["beats"], float)
    return beats, 0.5 * (beats[1:] + beats[:-1])


def plot_line(plt: Any, y: np.ndarray, line: dict[str, Any], grid: tuple[np.ndarray, np.ndarray],
              out: Path) -> None:
    """Spectrogram of one line with word / syllable boundaries and the eighth grid."""
    import librosa

    t0, t1 = max(0.0, line["start"] - QA_PAD_S), line["end"] + QA_PAD_S
    seg = y[int(t0 * MODEL_SR):int(t1 * MODEL_SR)]
    spec = librosa.amplitude_to_db(np.abs(librosa.stft(seg, n_fft=QA_N_FFT, hop_length=QA_HOP)), ref=np.max)
    fig, ax = plt.subplots(figsize=(max(8.0, 2.5 * (t1 - t0)), 4.5))
    ax.imshow(spec, origin="lower", aspect="auto", cmap="magma", vmin=-70, vmax=0,
              extent=[t0, t0 + spec.shape[1] * QA_HOP / MODEL_SR, 0, MODEL_SR / 2])
    ax.set_ylim(0, QA_FMAX)
    for times, style in ((grid[0], "-"), (grid[1], ":")):
        for b in times[(times >= t0) & (times <= t1)]:
            ax.axvline(b, color="0.8", lw=0.8, ls=style, alpha=0.7)
    for w in line["words"]:
        ax.axvline(w["start"], color="cyan", lw=1.4)
        ax.axvspan(w["start"], w["end"], ymin=0.93, ymax=0.97, color="cyan", alpha=0.6)
        ax.text(w["start"], QA_FMAX * 0.985, f"{w['w']} {w['conf']:.2f}", color="w", fontsize=9, va="top")
        for s, _ in w.get("syl", [])[1:]:
            ax.axvline(s, color="cyan", lw=0.8, ls="--")
    ax.set_title(f"line {line['i']}: {line['text']}")
    ax.set_xlabel("song time (s)   grey: beats (solid) / eighths (dotted)")
    fig.tight_layout()
    fig.savefig(str(out), dpi=80)
    plt.close(fig)


def write_qa(qa_dir: str, y: np.ndarray, doc: dict[str, Any], audio_json: Optional[str]) -> int:
    """One PNG per line; returns the number written (0 without matplotlib)."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("warning: matplotlib not installed, skipping --qa", file=sys.stderr)
        return 0
    plt.rcParams["font.sans-serif"] = CJK_FONTS
    grid = eighth_grid(audio_json)
    out_dir = Path(qa_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for line in doc["lines"]:
        plot_line(plt, y, line, grid, out_dir / f"line_{line['i']:03d}.png")
    return len(doc["lines"])


# --------------------------------------------------------------------- CLI
def load_vocals(args: argparse.Namespace) -> tuple[np.ndarray, str]:
    """16 kHz mono audio to align, on the mix timebase when --mix is given."""
    from check_timebase import shift_to_mix

    if not args.vocals:
        print("warning: aligning on the full mix; a vocal stem (--vocals) is far more reliable",
              file=sys.stderr)
        return decode_audio(args.mix, sr=MODEL_SR)[0], "the full mix"
    y, _ = decode_audio(args.vocals, sr=MODEL_SR)
    if not args.mix:
        return y, "the vocal stem (timebase not checked: pass --mix)"
    mix, _ = decode_audio(args.mix, sr=MODEL_SR)
    res = estimate_offset(y, mix, MODEL_SR)
    if res["corr"] < MIN_TIMEBASE_CORR or abs(res["offset_ms"]) < TIMEBASE_TOL_MS:
        return shift_to_mix(y, 0, len(mix)), "the vocal stem"
    print(f"vocal stem offset {res['offset_ms']:+.2f} ms vs mix removed", file=sys.stderr)
    return shift_to_mix(y, int(res["offset_samples"]), len(mix)), \
        f"the vocal stem (offset {res['offset_ms']:+.2f} ms removed)"


def approx_windows(path: Optional[str], lines: Sequence[LyricLine],
                   margin: float) -> Optional[dict[int, tuple[float, float]]]:
    """Line windows from lyrics.approx.json (same line count as the lyrics)."""
    if not path:
        return None
    if not Path(path).is_file():
        raise AlignError(f"approx file not found: {path}")
    approx = json.loads(Path(path).read_text(encoding="utf-8"))["lines"]
    if len(approx) != len(lines):
        raise AlignError(f"--approx has {len(approx)} lines but the lyrics have {len(lines)}")
    return {i: (max(0.0, float(a["start"]) - margin), float(a["end"]) + margin) for i, a in enumerate(approx)}


def align(lines: Sequence[LyricLine], plans: Sequence[WordPlan], em: np.ndarray, labels: Sequence[str],
          windows: Optional[dict[int, tuple[float, float]]],
          star_margin: float) -> tuple[list[list[UnitSpan]], np.ndarray]:
    """Run the constrained Viterbi; return unit spans and the star-frame mask."""
    char_index = {c: i for i, c in enumerate(labels) if c in LATIN_CHARS}
    missing = sorted({c for p in plans for u in p.units for c in u} - set(char_index))
    if missing:
        raise AlignError(f"acoustic model has no labels for {missing}")
    star = em.shape[1]
    E = with_star_column(em, star_margin)
    tgt, ranges, lines_of = build_targets(plans, len(lines), char_index, star)
    if len(tgt) > 2 * E.shape[0]:
        raise AlignError("lyrics are too long for this audio (more characters than frames)")
    lo, hi = token_bounds(lines_of, windows, E.shape[0])
    path, _ = ctc_viterbi(E, tgt, lo, hi)
    return unit_spans(path, E, tgt, ranges), star_mask(path, tgt, star)


def run(args: argparse.Namespace) -> dict[str, Any]:
    """Full pipeline: decode, emissions, alignment, refinement, output."""
    lines = load_lyrics(Path(args.lyrics))
    plans = plan_words(lines, load_pron_map(args.pron))
    windows = approx_windows(args.approx, lines, args.window_margin)
    y, audio_note = load_vocals(args)
    y = y / (np.abs(y).max() + 1e-9)
    model_fn, labels = mms_backend(args.device)
    em = compute_emissions(y, model_fn, args.chunk, args.context)
    spans, star = align(lines, plans, em, labels, windows, args.star_margin)
    starts = np.array([s[0].start for s in spans])
    ends = np.array([s[-1].end for s in spans])
    rms = vocal_rms_db(y)
    if args.refine == "ends":
        ends = extended_ends(starts, ends, rms)
    meta = {"model": "torchaudio MMS_FA", "frame_s": FRAME_S, "star_margin": args.star_margin,
            "audio": audio_note, "refine": args.refine,
            "windows_note": f", lines confined to --approx +- {args.window_margin:g} s" if windows else "",
            "refine_note": "extended while the voice holds (energy rule)" if args.refine == "ends"
            else "are CTC character ends (often early on held notes)"}
    doc = build_doc(assemble(lines, plans, spans, ends), star_extras(star, rms), meta)
    if args.qa:
        write_qa(args.qa, y, doc, args.audio_json)
    return doc


def dry_run(args: argparse.Namespace) -> None:
    """Print the display word -> spoken units plan."""
    lines = load_lyrics(Path(args.lyrics))
    plans = plan_words(lines, load_pron_map(args.pron))
    for li, line in enumerate(lines):
        units = ["|".join(p.units) if len(p.units) > 1 else p.units[0] for p in plans if p.line == li]
        words = [p.display for p in plans if p.line == li]
        print(f"L{li:03d} " + "  ".join(f"{w}->{u}" for w, u in zip(words, units)))


def build_parser() -> argparse.ArgumentParser:
    """Command-line interface."""
    p = argparse.ArgumentParser(
        prog="align_lyrics.py",
        description="Word-level lyric alignment (CTC forced alignment, torchaudio MMS_FA) -> lyrics.json.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""examples:
  uv run --with torch --with torchaudio --with librosa --with soundfile python align_lyrics.py \\
      --lyrics lyrics.txt --vocals stems/vocals.wav --mix song.mp3 --out lyrics.json
  align_lyrics.py --lyrics lyrics.txt --vocals vocals.wav --mix song.mp3 --approx lyrics.approx.json \\
      --pron pron.json --audio-json audio.json --qa qa/ --out lyrics.json
  align_lyrics.py --lyrics lyrics.txt --pron pron.json --dry-run     # check the tokenization only

pron.json maps display words to spoken sub-words, one syl unit each:
  {"AGI": ["ay", "gee", "i"], "P(doom)": ["pee", "doom"], "2": ["two"]}
Chinese needs --with pypinyin; Japanese / Korean need every word in pron.json.""")
    p.add_argument("--lyrics", required=True, help="lyrics text (same format as make_approx.py)")
    p.add_argument("--vocals", help="vocal stem (recommended)")
    p.add_argument("--mix", help="final mix: timebase reference for --vocals, or the audio to align")
    p.add_argument("--approx", help="lyrics.approx.json: confine each line to its window")
    p.add_argument("--window-margin", type=float, default=DEFAULT_WINDOW_MARGIN_S,
                   help=f"seconds added around approx windows (default {DEFAULT_WINDOW_MARGIN_S:g})")
    p.add_argument("--pron", help="pronunciation map JSON {display word: [spoken units]}")
    p.add_argument("--star-margin", type=float, default=DEFAULT_STAR_MARGIN,
                   help="garbage-token penalty in log-prob (higher = lyrics absorb more)")
    p.add_argument("--refine", choices=("ends", "none"), default="ends", help="word-end refinement")
    p.add_argument("--chunk", type=float, default=DEFAULT_CHUNK_S, help="model chunk seconds")
    p.add_argument("--context", type=float, default=DEFAULT_CONTEXT_S, help="context seconds per chunk side")
    p.add_argument("--device", default="auto", help="torch device: auto, cpu, cuda, mps")
    p.add_argument("--audio-json", help="audio.json for the eighth-note grid in QA plots")
    p.add_argument("--qa", metavar="DIR", help="write per-line QA PNGs into DIR (needs matplotlib)")
    p.add_argument("--out", default="lyrics.json", help="output path (default lyrics.json)")
    p.add_argument("--dry-run", action="store_true", help="print the tokenization and exit")
    return p


def validate_args(args: argparse.Namespace) -> Optional[str]:
    """Return an error message for inconsistent arguments."""
    if not args.dry_run and not (args.vocals or args.mix):
        return "pass --vocals (recommended) and/or --mix"
    if args.chunk <= 0 or args.context < 0 or args.window_margin <= 0 or args.star_margin <= 0:
        return "--chunk, --window-margin and --star-margin must be positive, --context >= 0"
    return None


def main(argv: Optional[list[str]] = None) -> int:
    ensure_utf8_stdout()
    args = build_parser().parse_args(argv)
    error = validate_args(args)
    if error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    try:
        if args.dry_run:
            dry_run(args)
            return 0
        doc = run(args)
    except (AlignError, ApproxError, AudioError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    Path(args.out).write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    n_words = sum(len(ln["words"]) for ln in doc["lines"])
    print(f"{len(doc['lines'])} lines, {n_words} words ({doc['precision']}), "
          f"{len(doc['review'])} to review, {len(doc['extras'])} extras -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""Resolve rule-based shot anchors in shots.json against lyrics.json and audio.json.

The edit is written as rules ("cut on the last beat before the first word of
line 12"), not as frozen seconds. Re-run this script after every new lyric
alignment or beat-grid fit and the whole video re-times itself.

For every shot with an ``anchor`` the script computes ``t0`` from the rule,
then sets each shot's ``t1`` to the next shot's ``t0`` (the last shot ends at
``duration``). Shots without an anchor keep their ``t0``. ``reads`` of a moved
shot are shifted by the same amount. The script is idempotent: resolving an
already resolved file gives the same file.

Anchor fields:
  rule    beat_before_first_word | downbeat_after_line_end | word_start |
          beat | downbeat
  line    lyric line index (the ``i`` field in lyrics.json)
  lyric   text query instead of ``line`` (case-insensitive substring)
  nth     1-based match number when ``lyric`` matches several lines
  word    word_start only: word index in the line (negative counts from the
          end) or word text (case-insensitive, punctuation ignored)
  word_nth  1-based match number when ``word`` text occurs several times
  beat    beat rule: beat index into audio.beats (fractions interpolate)
  bar     downbeat rule: index into audio.downbeats
  grid    beat_before_first_word only: beat (default) | eighth | downbeat
  tol     beat_before_first_word only: tolerance in seconds (default --tol)
  offset  seconds added after the rule (may be negative)
"""
from __future__ import annotations

import argparse
import bisect
import copy
import json
import math
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

DEFAULT_WORD_TOL_S = 0.02
TIME_DECIMALS = 6
EPS = 1e-9
DURATION_MISMATCH_S = 1e-3
GRIDS = ("beat", "eighth", "downbeat")

Json = dict[str, Any]


class ResolveError(ValueError):
    """Raised for any user-facing input or resolution problem."""


@dataclass(frozen=True)
class Timeline:
    """Lyrics and beat grid needed to evaluate anchor rules."""

    lines: tuple[Json, ...]
    beats: tuple[float, ...]
    downbeats: tuple[float, ...]


# ---------------------------------------------------------------- loading


def load_json(path: str, label: str) -> Json:
    """Read a JSON object from ``path`` or raise ResolveError."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise ResolveError(f"cannot read {label} file '{path}': {exc.strerror}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ResolveError(f"{label} file '{path}' is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ResolveError(f"{label} file '{path}' must contain a JSON object")
    return data


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def as_number(value: Any) -> float | None:
    """``value`` as a float when it is a finite JSON number, else None."""
    return float(value) if is_number(value) else None


def number_list(values: Any, label: str) -> tuple[float, ...]:
    """Validate a strictly increasing list of numbers."""
    if not isinstance(values, list) or not all(is_number(v) for v in values):
        raise ResolveError(f"{label} must be a list of numbers")
    for prev, cur in zip(values, values[1:]):
        if cur <= prev:
            raise ResolveError(f"{label} must be strictly increasing (found {prev} then {cur})")
    return tuple(float(v) for v in values)


def build_timeline(lyrics: Json | None, audio: Json | None) -> Timeline:
    """Validate the parts of lyrics.json and audio.json the rules need."""
    lines: tuple[Json, ...] = ()
    if lyrics is not None:
        raw = lyrics.get("lines")
        if not isinstance(raw, list):
            raise ResolveError("lyrics.json: 'lines' must be a list")
        for pos, line in enumerate(raw):
            if not isinstance(line, dict) or not isinstance(line.get("i"), int):
                raise ResolveError(f"lyrics.json: line #{pos} needs an integer 'i'")
            if not is_number(line.get("start")) or not is_number(line.get("end")):
                raise ResolveError(f"lyrics.json: line i={line['i']} needs numeric 'start' and 'end'")
        lines = tuple(raw)
    beats: tuple[float, ...] = ()
    downbeats: tuple[float, ...] = ()
    if audio is not None:
        beats = number_list(audio.get("beats", []), "audio.json 'beats'")
        downbeats = number_list(audio.get("downbeats", []), "audio.json 'downbeats'")
    return Timeline(lines=lines, beats=beats, downbeats=downbeats)


# ---------------------------------------------------------------- lookups


def normalize_word(text: str) -> str:
    return re.sub(r"[^\w']+", "", text.casefold())


def pick_match(matches: Sequence[Any], nth: Any, what: str, describe: Callable[[Any], str]) -> Any:
    """Return the single match, or the ``nth`` (1-based) one; error otherwise."""
    if not matches:
        raise ResolveError(f"no {what} found")
    if nth is None:
        if len(matches) > 1:
            listing = "; ".join(describe(m) for m in matches)
            raise ResolveError(f"{what} is ambiguous ({len(matches)} matches: {listing}); add 'nth'")
        return matches[0]
    if not isinstance(nth, int) or isinstance(nth, bool) or not 1 <= nth <= len(matches):
        raise ResolveError(f"nth={nth!r} is out of range for {what} ({len(matches)} matches)")
    return matches[nth - 1]


def find_line(tl: Timeline, anchor: Json) -> Json:
    """Find a lyric line by ``line`` index or ``lyric`` text query."""
    if not tl.lines:
        raise ResolveError("this rule needs lyrics; pass --lyrics")
    index, query = anchor.get("line"), anchor.get("lyric")
    if index is not None:
        if not isinstance(index, int) or isinstance(index, bool):
            raise ResolveError(f"anchor 'line' must be an integer, got {index!r} (use 'lyric' for text)")
        found = [ln for ln in tl.lines if ln["i"] == index]
        if not found:
            known = f"{tl.lines[0]['i']}..{tl.lines[-1]['i']}"
            raise ResolveError(f"lyric line {index} not found (lyrics.json has i={known})")
        line: Json = found[0]
        return line
    if isinstance(query, str) and query.strip():
        needle = query.casefold()
        matches = [ln for ln in tl.lines if needle in str(ln.get("text", "")).casefold()]
        picked: Json = pick_match(matches, anchor.get("nth"), f"lyric line matching {query!r}",
                                  lambda ln: f"i={ln['i']} {ln.get('text', '')!r}")
        return picked
    raise ResolveError("anchor needs 'line' (index) or 'lyric' (text query)")


def line_words(line: Json) -> list[Json]:
    words = line.get("words") or []
    for word in words:
        if not isinstance(word, dict) or not is_number(word.get("start")):
            raise ResolveError(f"lyric line {line['i']}: every word needs a numeric 'start'")
    return list(words)


def first_word_start(line: Json) -> float:
    """Start of the first sung word; the line start when no words are aligned."""
    words = line_words(line)
    return float(words[0]["start"]) if words else float(line["start"])


def find_word(line: Json, anchor: Json) -> Json:
    """Find a word in ``line`` by index or text."""
    words = line_words(line)
    if not words:
        raise ResolveError(f"lyric line {line['i']} has no word timings")
    sel = anchor.get("word")
    if isinstance(sel, int) and not isinstance(sel, bool):
        if not -len(words) <= sel < len(words):
            raise ResolveError(f"word index {sel} out of range (line {line['i']} has {len(words)} words)")
        word: Json = words[sel]
        return word
    if isinstance(sel, str) and normalize_word(sel):
        key = normalize_word(sel)
        matches = [w for w in words if normalize_word(str(w.get("w", ""))) == key]
        picked: Json = pick_match(matches, anchor.get("word_nth"), f"word {sel!r} in line {line['i']}",
                                  lambda w: f"{w.get('w')!r}@{w['start']}")
        return picked
    raise ResolveError("word_start needs 'word' (index or text)")


# ---------------------------------------------------------------- grids


def eighth_grid(beats: Sequence[float]) -> tuple[float, ...]:
    """Beats plus the midpoints between consecutive beats."""
    mids = [(a + b) / 2.0 for a, b in zip(beats, beats[1:])]
    return tuple(sorted([*beats, *mids]))


def select_grid(tl: Timeline, name: Any) -> tuple[float, ...]:
    if name not in GRIDS:
        raise ResolveError(f"unknown grid {name!r}; use one of {', '.join(GRIDS)}")
    if name == "downbeat":
        return require_downbeats(tl)
    beats = require_beats(tl)
    return eighth_grid(beats) if name == "eighth" else beats


def require_beats(tl: Timeline) -> tuple[float, ...]:
    if len(tl.beats) < 2:
        raise ResolveError("this rule needs audio.json with at least two 'beats'; pass --audio")
    return tl.beats


def require_downbeats(tl: Timeline) -> tuple[float, ...]:
    if not tl.downbeats:
        raise ResolveError("this rule needs 'downbeats' in audio.json")
    return tl.downbeats


def last_at_or_before(grid: Sequence[float], t: float) -> float:
    idx = bisect.bisect_right(grid, t + EPS) - 1
    if idx < 0:
        raise ResolveError(f"no grid point at or before {t:.3f} s (first is {grid[0]:.3f} s)")
    return grid[idx]


def nearest(grid: Sequence[float], t: float) -> float:
    idx = bisect.bisect_left(grid, t)
    candidates = grid[max(0, idx - 1): idx + 1]
    return min(candidates, key=lambda g: (abs(g - t), g))


def beat_at(beats: Sequence[float], index: Any) -> float:
    """Time of beat ``index``; fractional indices interpolate linearly."""
    position = as_number(index)
    if position is None:
        raise ResolveError("beat rule needs a numeric 'beat' index")
    if position < 0 or position > len(beats) - 1:
        raise ResolveError(f"beat index {index} out of range (0..{len(beats) - 1})")
    lo = int(math.floor(position))
    frac = position - lo
    if frac == 0:
        return beats[lo]
    return beats[lo] + frac * (beats[lo + 1] - beats[lo])


# ---------------------------------------------------------------- rules


def rule_beat_before_first_word(anchor: Json, tl: Timeline, tol: float) -> float:
    """Last grid point at/before the first word start + tol (never after the word)."""
    grid = select_grid(tl, anchor.get("grid", "beat"))
    local_tol = anchor.get("tol", tol)
    if not is_number(local_tol) or local_tol < 0:
        raise ResolveError(f"anchor 'tol' must be a non-negative number, got {local_tol!r}")
    return last_at_or_before(grid, first_word_start(find_line(tl, anchor)) + local_tol)


def rule_downbeat_after_line_end(anchor: Json, tl: Timeline, tol: float) -> float:
    """Downbeat nearest to the end of the line."""
    line = find_line(tl, anchor)
    return nearest(require_downbeats(tl), float(line["end"]))


def rule_word_start(anchor: Json, tl: Timeline, tol: float) -> float:
    return float(find_word(find_line(tl, anchor), anchor)["start"])


def rule_beat(anchor: Json, tl: Timeline, tol: float) -> float:
    return beat_at(require_beats(tl), anchor.get("beat"))


def rule_downbeat(anchor: Json, tl: Timeline, tol: float) -> float:
    downbeats = require_downbeats(tl)
    bar = anchor.get("bar")
    if not isinstance(bar, int) or isinstance(bar, bool):
        raise ResolveError("downbeat rule needs an integer 'bar' (index into audio.downbeats)")
    if not 0 <= bar < len(downbeats):
        raise ResolveError(f"bar {bar} out of range (0..{len(downbeats) - 1})")
    return downbeats[bar]


RULES: dict[str, Callable[[Json, Timeline, float], float]] = {
    "beat_before_first_word": rule_beat_before_first_word,
    "downbeat_after_line_end": rule_downbeat_after_line_end,
    "word_start": rule_word_start,
    "beat": rule_beat,
    "downbeat": rule_downbeat,
}


def resolve_anchor(anchor: Any, tl: Timeline, tol: float) -> float:
    """Evaluate one anchor to a time in seconds."""
    if not isinstance(anchor, dict):
        raise ResolveError("'anchor' must be an object")
    rule = anchor.get("rule")
    if rule not in RULES:
        raise ResolveError(f"unknown or missing rule {rule!r}; known rules: {', '.join(RULES)}")
    offset = as_number(anchor.get("offset", 0.0))
    if offset is None:
        raise ResolveError(f"anchor 'offset' must be a number, got {anchor.get('offset')!r}")
    return round(RULES[rule](anchor, tl, tol) + offset, TIME_DECIMALS)


# ---------------------------------------------------------------- shots


def shift_reads(reads: Any, delta: float) -> Any:
    if not isinstance(reads, list) or delta == 0:
        return reads
    shifted = []
    for read in reads:
        if isinstance(read, dict) and is_number(read.get("t0")) and is_number(read.get("t1")):
            read = {**read, "t0": round(read["t0"] + delta, TIME_DECIMALS),
                    "t1": round(read["t1"] + delta, TIME_DECIMALS)}
        shifted.append(read)
    return shifted


def resolve_start(shot: Json, tl: Timeline, tol: float) -> Json:
    """Return a copy of ``shot`` with t0 resolved (and reads shifted)."""
    sid = shot.get("id", "?")
    try:
        if "anchor" not in shot:
            if not is_number(shot.get("t0")):
                raise ResolveError("has neither 'anchor' nor a numeric 't0'")
            return dict(shot)
        t0 = resolve_anchor(shot["anchor"], tl, tol)
    except ResolveError as exc:
        raise ResolveError(f"shot {sid}: {exc}") from None
    old = as_number(shot.get("t0"))
    resolved = {**shot, "t0": t0}
    if "reads" in shot and old is not None:
        resolved["reads"] = shift_reads(shot["reads"], t0 - old)
    return resolved


def chain_ends(shots: list[Json], duration: float) -> list[Json]:
    """Check order and set t1 = next t0 (last shot ends at duration)."""
    for prev, cur in zip(shots, shots[1:]):
        if cur["t0"] <= prev["t0"]:
            raise ResolveError(
                f"shot {cur.get('id')} (t0={cur['t0']:.3f}) does not start after shot "
                f"{prev.get('id')} (t0={prev['t0']:.3f}); check anchors or shot order")
    if shots[0]["t0"] < 0:
        raise ResolveError(f"shot {shots[0].get('id')} resolves to negative t0={shots[0]['t0']:.3f}")
    if shots[-1]["t0"] >= duration:
        raise ResolveError(f"shot {shots[-1].get('id')} starts at/after the end ({duration:.3f} s)")
    ends = [s["t0"] for s in shots[1:]] + [duration]
    return [{**shot, "t1": round(end, TIME_DECIMALS)} for shot, end in zip(shots, ends)]


def pick_duration(doc: Json, audio: Json | None, warnings: list[str]) -> float:
    own, other = as_number(doc.get("duration")), as_number((audio or {}).get("duration"))
    if own is not None and own > 0:
        if other is not None and abs(own - other) > DURATION_MISMATCH_S:
            warnings.append(f"shots duration {own:g} differs from audio duration {other:g}; using {own:g}")
        return own
    if other is not None and other > 0:
        warnings.append(f"shots.json has no 'duration'; using audio duration {other:g}")
        return other
    raise ResolveError("no positive 'duration' in shots.json or audio.json")


def resolve_shots(doc: Json, lyrics: Json | None, audio: Json | None,
                  tol: float = DEFAULT_WORD_TOL_S) -> tuple[Json, list[str]]:
    """Resolve every anchor; return (new document, warnings). Input is not mutated."""
    shots = doc.get("shots")
    if not isinstance(shots, list) or not shots or not all(isinstance(s, dict) for s in shots):
        raise ResolveError("shots.json: 'shots' must be a non-empty list of objects")
    warnings: list[str] = []
    duration = pick_duration(doc, audio, warnings)
    tl = build_timeline(lyrics, audio)
    started = [resolve_start(copy.deepcopy(s), tl, tol) for s in shots]
    return {**copy.deepcopy(doc), "duration": duration, "shots": chain_ends(started, duration)}, warnings


def fmt_time(value: Any) -> str:
    number = as_number(value)
    return "-" if number is None else f"{number:.3f}"


def describe_changes(before: Json, after: Json) -> list[str]:
    """One line per shot whose t0 or t1 changed."""
    lines = []
    for old, new in zip(before["shots"], after["shots"]):
        if old.get("t0") != new["t0"] or old.get("t1") != new["t1"]:
            lines.append(f"  {new.get('id', '?')}: t0 {fmt_time(old.get('t0'))} -> {new['t0']:.3f}, "
                         f"t1 {fmt_time(old.get('t1'))} -> {new['t1']:.3f}")
    return lines


# ---------------------------------------------------------------- CLI


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="resolve_shots.py",
        description="Resolve rule-based shot anchors to times (t0/t1) on the song timebase.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  python resolve_shots.py --shots shots.json --lyrics lyrics.json "
            "--audio audio.json --out shots.resolved.json\n"
            "  python resolve_shots.py --shots shots.json --audio audio.json   # beat/downbeat rules only\n\n"
            'anchor example: {"rule": "beat_before_first_word", "lyric": "falling", "nth": 2, "offset": 0}\n'
            "rules: " + ", ".join(RULES)
        ),
    )
    parser.add_argument("--shots", required=True, help="shots.json with anchors")
    parser.add_argument("--lyrics", help="lyrics.json (needed for line/word rules)")
    parser.add_argument("--audio", help="audio.json (needed for beat/downbeat rules)")
    parser.add_argument("--out", help="output path (default: stdout)")
    parser.add_argument("--tol", type=float, default=DEFAULT_WORD_TOL_S,
                        help="beat_before_first_word tolerance in seconds (default: %(default)s)")
    parser.add_argument("-q", "--quiet", action="store_true", help="do not print the change summary")
    return parser


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def write_json(doc: Json, out: str | None) -> None:
    text = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
    if out:
        Path(out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def main(argv: Sequence[str] | None = None) -> int:
    configure_stdio()
    args = build_parser().parse_args(argv)
    try:
        doc = load_json(args.shots, "shots")
        lyrics = load_json(args.lyrics, "lyrics") if args.lyrics else None
        audio = load_json(args.audio, "audio") if args.audio else None
        resolved, warnings = resolve_shots(doc, lyrics, audio, args.tol)
        write_json(resolved, args.out)
    except (ResolveError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if not args.quiet:
        changes = describe_changes(doc, resolved)
        anchored = sum(1 for s in resolved["shots"] if "anchor" in s)
        print(f"resolved {anchored} anchored of {len(resolved['shots'])} shots; "
              f"{len(changes)} changed", file=sys.stderr)
        for line in changes:
            print(line, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())

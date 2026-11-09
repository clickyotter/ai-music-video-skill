#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""Recompute edit statistics from data instead of trusting what the docs claim.

A project's notes said "cuts land on downbeats"; measured, 7 of 20 did. This
tool measures, from shots.json (or a plain list of cut times) and audio.json:

* the share of cuts within +-1 frame of a beat, an eighth-note grid point and
  a downbeat, plus each cut's signed offset to the nearest grid point;
* shot lengths in seconds and in beats (overall and per section);
* with lyrics: how far each cut leads the first word of the line after it;
* with shots: a summary of transition techniques taken from ``out``.

Output: a human-readable table on stdout, and a JSON report with --json.
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import re
import statistics
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

DEFAULT_FPS = 24.0
DEFAULT_LEAD_WINDOW_S = 1.0
LATE_TOLERANCE_S = 0.25
EPS = 1e-9
MS = 1000.0
ROUND = 4
HARD_CUT_NAMES = frozenset({"cut", "hard cut", "hard-cut", "straight cut", "hardcut"})
TECHNIQUE_SPLIT = re.compile(r"\s+(?:on|to|into|onto|of|with|at|from|as|by|for)\s+|[(:,;—–→]|\s-\s")

Json = dict[str, Any]


class StatsError(ValueError):
    """Raised for user-facing input problems."""


# ---------------------------------------------------------------- pure helpers


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def as_number(value: Any) -> float | None:
    """``value`` as a float when it is a finite JSON number, else None."""
    return float(value) if is_number(value) else None


def eighth_grid(beats: Sequence[float]) -> list[float]:
    """Beats plus the midpoints between consecutive beats, sorted."""
    mids = [(a + b) / 2.0 for a, b in zip(beats, beats[1:])]
    return sorted([*beats, *mids])


def nearest_offset(grid: Sequence[float], t: float) -> float:
    """Signed distance from ``t`` to the nearest grid point (t - grid)."""
    if not grid:
        raise StatsError("empty grid")
    idx = bisect.bisect_left(grid, t)
    candidates = grid[max(0, idx - 1): idx + 1]
    best = min(candidates, key=lambda g: (abs(t - g), g))
    return t - best


def grid_hits(cuts: Sequence[float], grid: Sequence[float], tol: float) -> Json:
    """Count cuts within ``tol`` seconds of a grid point."""
    hits = sum(1 for c in cuts if abs(nearest_offset(grid, c)) <= tol + EPS)
    total = len(cuts)
    pct = round(100.0 * hits / total, 1) if total else None
    return {"hits": hits, "total": total, "pct": pct}


def beat_position(beats: Sequence[float], t: float) -> float:
    """Fractional beat index of ``t``; extrapolates with the edge beat period."""
    if len(beats) < 2:
        raise StatsError("need at least two beats")
    if t <= beats[0]:
        return (t - beats[0]) / (beats[1] - beats[0])
    if t >= beats[-1]:
        return len(beats) - 1 + (t - beats[-1]) / (beats[-1] - beats[-2])
    idx = bisect.bisect_right(beats, t) - 1
    return idx + (t - beats[idx]) / (beats[idx + 1] - beats[idx])


def distribution(values: Sequence[float]) -> Json | None:
    """min / median / mean / max of a list of numbers (None when empty)."""
    if not values:
        return None
    return {
        "n": len(values),
        "min": round(min(values), ROUND),
        "median": round(statistics.median(values), ROUND),
        "mean": round(statistics.fmean(values), ROUND),
        "max": round(max(values), ROUND),
    }


def transition_technique(out: Any) -> str:
    """Reduce an ``out`` description to its technique ('match cut on X' -> 'match cut')."""
    text = str(out or "").strip().casefold()
    head = TECHNIQUE_SPLIT.split(text, maxsplit=1)[0]
    return re.sub(r"\s+", " ", head).strip() or text


def is_hard_cut(out: Any) -> bool:
    return transition_technique(out) in HARD_CUT_NAMES


# ---------------------------------------------------------------- inputs


def load_json(path: str, label: str) -> Json:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise StatsError(f"cannot read {label} file '{path}': {exc.strerror}") from exc
    except json.JSONDecodeError as exc:
        raise StatsError(f"{label} file '{path}' is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise StatsError(f"{label} file '{path}' must contain a JSON object")
    return data


def parse_time(token: str) -> float:
    """Parse '12.5', '1:02.25' or '1:02:03.5' into seconds."""
    try:
        parts = [float(p) for p in token.split(":")]
    except ValueError as exc:
        raise StatsError(f"cannot parse time {token!r}") from exc
    seconds = 0.0
    for part in parts:
        seconds = seconds * 60.0 + part
    if not math.isfinite(seconds) or seconds < 0:
        raise StatsError(f"invalid time {token!r}")
    return seconds


def parse_cut_list(text: str) -> list[float]:
    """Times separated by whitespace or commas; '#' starts a comment."""
    tokens: list[str] = []
    for line in text.splitlines():
        tokens.extend(t for t in re.split(r"[\s,]+", line.split("#", 1)[0]) if t)
    return sorted(set(parse_time(t) for t in tokens))


def number_list(values: Any, label: str) -> list[float]:
    if not isinstance(values, list) or not all(is_number(v) for v in values):
        raise StatsError(f"audio.json '{label}' must be a list of numbers")
    return sorted(float(v) for v in values)


def audio_grid(audio: Json) -> tuple[list[float], list[float]]:
    beats = number_list(audio.get("beats"), "beats")
    if len(beats) < 2:
        raise StatsError("audio.json needs at least two 'beats'")
    return beats, number_list(audio.get("downbeats") or [], "downbeats")


def shots_intervals(doc: Json) -> list[tuple[float, float]]:
    shots = doc.get("shots")
    if not isinstance(shots, list) or not shots:
        raise StatsError("shots.json: 'shots' must be a non-empty list")
    spans = []
    for shot in shots:
        if not isinstance(shot, dict) or not is_number(shot.get("t0")) or not is_number(shot.get("t1")):
            raise StatsError(f"shot {shot.get('id') if isinstance(shot, dict) else shot!r} "
                             "needs numeric t0/t1 (run resolve_shots.py first)")
        spans.append((float(shot["t0"]), float(shot["t1"])))
    return spans


def intervals_from_cuts(cuts: Sequence[float], duration: float) -> list[tuple[float, float]]:
    edges = [0.0, *[c for c in cuts if 0.0 < c < duration], duration]
    return list(zip(edges, edges[1:]))


# ---------------------------------------------------------------- statistics


def cut_details(cuts: Sequence[float], beats: Sequence[float], downbeats: Sequence[float],
                tol: float) -> list[Json]:
    """Per-cut signed offsets (ms) to the nearest beat / eighth / downbeat."""
    eighths = eighth_grid(beats)
    rows = []
    for cut in cuts:
        row: Json = {"t": round(cut, ROUND)}
        for name, grid in (("beat", beats), ("eighth", eighths), ("downbeat", downbeats)):
            if grid:
                off = nearest_offset(grid, cut)
                row[f"{name}_off_ms"] = round(off * MS, 1)
                row[f"on_{name}"] = abs(off) <= tol + EPS
        rows.append(row)
    return rows


def on_grid_summary(cuts: Sequence[float], beats: Sequence[float], downbeats: Sequence[float],
                    tol: float) -> Json:
    summary: dict[str, Json | None] = {
        "beat": grid_hits(cuts, beats, tol), "eighth": grid_hits(cuts, eighth_grid(beats), tol)}
    summary["downbeat"] = grid_hits(cuts, downbeats, tol) if downbeats else None
    return summary


def length_summary(spans: Sequence[tuple[float, float]], beats: Sequence[float]) -> Json:
    seconds = [t1 - t0 for t0, t1 in spans]
    in_beats = [beat_position(beats, t1) - beat_position(beats, t0) for t0, t1 in spans]
    return {"seconds": distribution(seconds), "beats": distribution(in_beats)}


def by_section(spans: Sequence[tuple[float, float]], beats: Sequence[float],
               sections: Any) -> Json | None:
    """Shot-length summary per audio section (a shot belongs to the section of its midpoint)."""
    if not isinstance(sections, list) or not sections:
        return None
    result: Json = {}
    for idx, sec in enumerate(sections):
        if not isinstance(sec, dict) or not is_number(sec.get("start")) or not is_number(sec.get("end")):
            continue
        name = str(sec.get("name", f"section{idx}"))
        key = name if name not in result else f"{name}#{idx}"
        inside = [s for s in spans if sec["start"] <= (s[0] + s[1]) / 2.0 < sec["end"]]
        if inside:
            result[key] = length_summary(inside, beats)
    return result


def first_word_starts(lyrics: Json) -> list[tuple[int, float]]:
    """(line index, first word start) for every lyric line, sorted by time."""
    starts: list[tuple[int, float]] = []
    for line in lyrics.get("lines") or []:
        if not isinstance(line, dict):
            continue
        words = [w for w in line.get("words") or [] if isinstance(w, dict) and is_number(w.get("start"))]
        start = as_number(words[0]["start"] if words else line.get("start"))
        if start is not None:
            starts.append((int(line.get("i", len(starts))), start))
    return sorted(starts, key=lambda item: item[1])


def line_leads(cuts: Sequence[float], lyrics: Json, window: float) -> Json:
    """Lead of each cut before the first word of the next line starting after it."""
    starts = first_word_starts(lyrics)
    items = []
    for cut in cuts:
        following = [(i, s) for i, s in starts if s > cut - LATE_TOLERANCE_S]
        if not following:
            continue
        line_i, start = following[0]
        lead = start - cut
        if lead <= window:
            items.append({"cut": round(cut, ROUND), "line": line_i, "word_start": round(start, ROUND),
                          "lead_ms": round(lead * MS, 1)})
    leads = [item["lead_ms"] for item in items]
    return {"window_s": window, "n": len(items), "late": sum(1 for v in leads if v < 0),
            "lead_ms": distribution(leads), "items": items}


def transitions_summary(doc: Json) -> list[Json]:
    counts = Counter(transition_technique(s.get("out")) for s in doc.get("shots", []) if isinstance(s, dict))
    return [{"technique": k, "count": v} for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


def compute_stats(cuts: Sequence[float], spans: Sequence[tuple[float, float]], audio: Json,
                  fps: float, lyrics: Json | None = None, shots_doc: Json | None = None,
                  lead_window: float = DEFAULT_LEAD_WINDOW_S) -> Json:
    """Assemble the full statistics report."""
    beats, downbeats = audio_grid(audio)
    tol = 1.0 / fps
    report: Json = {
        "fps": fps, "tolerance_s": round(tol, 6), "n_cuts": len(cuts),
        "on_grid": on_grid_summary(cuts, beats, downbeats, tol),
        "shot_length": length_summary(spans, beats),
        "by_section": by_section(spans, beats, audio.get("sections")),
        "cuts": cut_details(cuts, beats, downbeats, tol),
    }
    report["line_leads"] = line_leads(cuts, lyrics, lead_window) if lyrics else None
    report["transitions"] = transitions_summary(shots_doc) if shots_doc else None
    return report


# ---------------------------------------------------------------- output


def fmt_hits(entry: Json | None) -> str:
    if not entry:
        return "n/a (no downbeats)"
    pct = "-" if entry["pct"] is None else f"{entry['pct']:.1f}%"
    return f"{entry['hits']}/{entry['total']}  ({pct})"


def fmt_dist(dist: Json | None, unit: str) -> str:
    if not dist:
        return "-"
    return (f"median {dist['median']:.2f}{unit}  min {dist['min']:.2f}  "
            f"mean {dist['mean']:.2f}  max {dist['max']:.2f}  (n={dist['n']})")


def render_table(report: Json) -> str:
    frame_ms = report["tolerance_s"] * MS
    lines = [f"cuts: {report['n_cuts']}   tolerance: +-1 frame ({frame_ms:.1f} ms @ {report['fps']:g} fps)",
             "on grid:"]
    for name in ("beat", "eighth", "downbeat"):
        lines.append(f"  {name:<9} {fmt_hits(report['on_grid'][name])}")
    lines.append("shot length:")
    lines.append(f"  seconds   {fmt_dist(report['shot_length']['seconds'], 's')}")
    lines.append(f"  beats     {fmt_dist(report['shot_length']['beats'], 'b')}")
    for name, summary in (report.get("by_section") or {}).items():
        lines.append(f"  [{name}] {fmt_dist(summary['seconds'], 's')}")
    leads = report.get("line_leads")
    if leads:
        lines.append(f"line leads (cuts within {leads['window_s']:g}s before a line): {leads['n']}, "
                     f"late: {leads['late']}")
        lines.append(f"  lead      {fmt_dist(leads['lead_ms'], 'ms')}")
    if report.get("transitions"):
        lines.append("transitions (from 'out'):")
    for item in report.get("transitions") or []:
        lines.append(f"  {item['count']:>3} x {item['technique']}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cut_stats.py",
        description="Measure how an edit actually sits on the beat grid and against the lyrics.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  python cut_stats.py --shots shots.resolved.json --audio audio.json --lyrics lyrics.json\n"
            "  python cut_stats.py --cuts cuts.txt --audio audio.json --fps 30 --json stats.json\n\n"
            "cuts.txt: cut times in seconds (or m:ss.fff), separated by spaces, commas or\n"
            "newlines; '#' starts a comment."
        ),
    )
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--shots", help="resolved shots.json (cuts = every shot t0 after the first)")
    src.add_argument("--cuts", help="text file with cut times")
    parser.add_argument("--audio", required=True, help="audio.json with beats (and downbeats/sections)")
    parser.add_argument("--lyrics", help="lyrics.json for cut-to-line lead statistics")
    parser.add_argument("--fps", type=float, default=DEFAULT_FPS, help="frame rate for the +-1 frame tolerance "
                        "(default: %(default)s)")
    parser.add_argument("--lead-window", type=float, default=DEFAULT_LEAD_WINDOW_S,
                        help="max seconds a cut may precede a line to count as line-motivated "
                        "(default: %(default)s)")
    parser.add_argument("--json", metavar="PATH", help="write the JSON report here ('-' = stdout, table to stderr)")
    return parser


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def gather(args: argparse.Namespace) -> Json:
    audio = load_json(args.audio, "audio")
    lyrics = load_json(args.lyrics, "lyrics") if args.lyrics else None
    if args.fps <= 0:
        raise StatsError("--fps must be positive")
    if args.shots:
        doc = load_json(args.shots, "shots")
        spans = shots_intervals(doc)
        cuts = [t0 for t0, _ in spans[1:]]
        return compute_stats(cuts, spans, audio, args.fps, lyrics, doc, args.lead_window)
    try:
        text = Path(args.cuts).read_text(encoding="utf-8")
    except OSError as exc:
        raise StatsError(f"cannot read cuts file '{args.cuts}': {exc.strerror}") from exc
    duration = as_number(audio.get("duration"))
    if duration is None or duration <= 0:
        raise StatsError("audio.json needs a positive 'duration' when using --cuts")
    cuts = [c for c in parse_cut_list(text) if 0.0 < c < duration]
    return compute_stats(cuts, intervals_from_cuts(cuts, duration), audio, args.fps, lyrics, None,
                         args.lead_window)


def main(argv: Sequence[str] | None = None) -> int:
    configure_stdio()
    args = build_parser().parse_args(argv)
    try:
        report = gather(args)
        text = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
        if args.json and args.json != "-":
            Path(args.json).write_text(text, encoding="utf-8")
    except (StatsError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(render_table(report), file=sys.stderr if args.json == "-" else sys.stdout)
    if args.json == "-":
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())

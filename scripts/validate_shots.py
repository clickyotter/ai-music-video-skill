#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""Validate a resolved shots.json: timeline integrity, reads, cuts vs words, budgets.

Every check is a small pure function returning findings
``{"code", "level", "shot", "message"}`` (level: error | warning | info).
Errors make the exit status 1; with --strict, warnings do too.

Needs cut_stats.py from the same directory (shared grid helpers).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cut_stats import as_number, eighth_grid, grid_hits, is_hard_cut, is_number, transition_technique  # noqa: E402

DEFAULT_FPS = 24.0
DEFAULT_MIN_READ_S = 0.5
DEFAULT_READ_FILL_MAX = 0.9
DEFAULT_REPEAT_N = 3
DEFAULT_WORD_START_TOL_S = 0.02
DEFAULT_WORD_END_TOL_S = 0.08
LEVELS = ("error", "warning", "info")

Json = dict[str, Any]
Finding = dict[str, Any]


class ValidateError(ValueError):
    """Raised for unreadable inputs."""


@dataclass(frozen=True)
class Options:
    fps: float = DEFAULT_FPS
    min_read: float = DEFAULT_MIN_READ_S
    read_fill_max: float = DEFAULT_READ_FILL_MAX
    grid_min: float | None = None
    repeat_n: int = DEFAULT_REPEAT_N
    word_start_tol: float = DEFAULT_WORD_START_TOL_S
    word_end_tol: float = DEFAULT_WORD_END_TOL_S

    @property
    def tol(self) -> float:
        return 1.0 / self.fps


def finding(code: str, level: str, message: str, shot: str | None = None, **data: Any) -> Finding:
    item: Finding = {"code": code, "level": level, "shot": shot, "message": message}
    if data:
        item["data"] = data
    return item


def sid(shot: Json) -> str:
    return str(shot.get("id", "?"))


# ---------------------------------------------------------------- structure


def check_schema(doc: Json) -> list[Finding]:
    """Structural basics; any error here stops the timing checks."""
    out: list[Finding] = []
    if not is_number(doc.get("duration")) or doc["duration"] <= 0:
        out.append(finding("schema", "error", "'duration' must be a positive number"))
    shots = doc.get("shots")
    if not isinstance(shots, list) or not shots:
        return out + [finding("schema", "error", "'shots' must be a non-empty list")]
    seen: Counter[Any] = Counter()
    for pos, shot in enumerate(shots):
        if not isinstance(shot, dict):
            out.append(finding("schema", "error", f"shot #{pos} is not an object"))
            continue
        if not isinstance(shot.get("id"), str) or not shot["id"]:
            out.append(finding("schema", "error", f"shot #{pos} needs a string 'id'"))
        seen[shot.get("id")] += 1
        for key in ("t0", "t1"):
            if not is_number(shot.get(key)):
                out.append(finding("schema", "error", f"'{key}' must be a number (run resolve_shots.py)",
                                   sid(shot)))
    out += [finding("duplicate_id", "error", f"id used by {n} shots", str(k))
            for k, n in seen.items() if n > 1 and isinstance(k, str)]
    return out


def check_out(shots: Sequence[Json]) -> list[Finding]:
    return [finding("out_missing", "error", "'out' (how this shot hands over) is missing or empty", sid(s))
            for s in shots if not isinstance(s.get("out"), str) or not s["out"].strip()]


def check_timeline(shots: Sequence[Json], duration: float, tol: float) -> list[Finding]:
    """Shots sorted, contiguous, and covering 0..duration within tol."""
    out: list[Finding] = []
    if abs(shots[0]["t0"]) > tol:
        out.append(finding("gap_start", "error", f"first shot starts at {shots[0]['t0']:.3f}, not 0", sid(shots[0])))
    for shot in shots:
        if shot["t1"] <= shot["t0"]:
            out.append(finding("empty_shot", "error", f"t1 {shot['t1']:.3f} <= t0 {shot['t0']:.3f}", sid(shot)))
    for prev, cur in zip(shots, shots[1:]):
        if cur["t0"] < prev["t0"]:
            out.append(finding("unsorted", "error", f"starts before previous shot {sid(prev)}", sid(cur)))
        gap = cur["t0"] - prev["t1"]
        if gap > tol:
            out.append(finding("gap", "error", f"{gap:.3f} s gap after {sid(prev)}", sid(cur)))
        elif gap < -tol:
            out.append(finding("overlap", "error", f"overlaps {sid(prev)} by {-gap:.3f} s", sid(cur)))
    end = shots[-1]["t1"]
    if abs(end - duration) > tol:
        what = "ends early" if end < duration else "runs past duration"
        out.append(finding("coverage_end", "error", f"last shot {what}: t1 {end:.3f} vs duration {duration:.3f}",
                           sid(shots[-1])))
    return out


# ---------------------------------------------------------------- reads


def check_reads(shots: Sequence[Json], opts: Options) -> list[Finding]:
    out: list[Finding] = []
    for shot in shots:
        reads = shot.get("reads") or []
        valid = [r for r in reads if isinstance(r, dict) and is_number(r.get("t0")) and is_number(r.get("t1"))]
        if len(valid) != len(reads):
            out.append(finding("read_schema", "error", "every read needs numeric t0/t1", sid(shot)))
        out += check_shot_reads(shot, valid, opts)
    return out


def check_shot_reads(shot: Json, reads: Sequence[Json], opts: Options) -> list[Finding]:
    out: list[Finding] = []
    tol, name = opts.tol, sid(shot)
    for idx, read in enumerate(reads):
        label = f"read {idx} ({read.get('what', '')!r})"
        if read["t0"] < shot["t0"] - tol or read["t1"] > shot["t1"] + tol or read["t1"] <= read["t0"]:
            out.append(finding("read_outside", "error",
                               f"{label} [{read['t0']:.3f}, {read['t1']:.3f}] is not inside the shot", name))
        elif read["t1"] - read["t0"] < opts.min_read:
            out.append(finding("read_short", "warning",
                               f"{label} lasts {read['t1'] - read['t0']:.2f} s (< {opts.min_read:g} s)", name))
        if idx and read["t0"] < reads[idx - 1]["t1"] - tol:
            out.append(finding("read_overlap", "error", f"{label} overlaps the previous read", name))
    length = shot["t1"] - shot["t0"]
    filled = sum(max(0.0, r["t1"] - r["t0"]) for r in reads)
    if reads and length > 0 and filled / length > opts.read_fill_max:
        out.append(finding("reads_full", "warning",
                           f"reads fill {100 * filled / length:.0f}% of the shot (> {100 * opts.read_fill_max:.0f}%)",
                           name))
    return out


# ---------------------------------------------------------------- audio / lyrics


def cut_times(shots: Sequence[Json]) -> list[float]:
    return [float(s["t0"]) for s in shots[1:]]


def check_grid(shots: Sequence[Json], audio: Json, opts: Options) -> list[Finding]:
    beats = sorted(b for b in audio.get("beats") or [] if is_number(b))
    cuts = cut_times(shots)
    if len(beats) < 2 or not cuts:
        return []
    hits = grid_hits(cuts, eighth_grid(beats), opts.tol)
    msg = f"{hits['hits']}/{hits['total']} cuts within +-1 frame of the eighth-note grid ({hits['pct']}%)"
    out = [finding("grid", "info", msg, **hits)]
    if opts.grid_min is not None and hits["pct"] < 100.0 * opts.grid_min:
        out.append(finding("grid_low", "warning", f"{msg}; below {100 * opts.grid_min:.0f}%"))
    return out


def lyric_words(lyrics: Json) -> list[Json]:
    words = []
    for line in lyrics.get("lines") or []:
        for word in (line.get("words") or []) if isinstance(line, dict) else []:
            if isinstance(word, dict) and is_number(word.get("start")) and is_number(word.get("end")):
                words.append({**word, "line": line.get("i")})
    return words


def check_cuts_in_words(shots: Sequence[Json], lyrics: Json, opts: Options) -> list[Finding]:
    """A cut strictly inside a sung word is an error (the viewer sees the mouth jump).

    With ``precision: approx`` lyrics (make_approx.py: words spread evenly) it is only a warning.
    """
    out: list[Finding] = []
    words = lyric_words(lyrics)
    approx = lyrics.get("precision") == "approx"
    level, note = ("warning", " (approximate word times)") if approx else ("error", "")
    for shot in shots[1:]:
        cut = shot["t0"]
        for w in words:
            if w["start"] + opts.word_start_tol < cut < w["end"] - opts.word_end_tol:
                out.append(finding("cut_in_word", level,
                                   f"cut at {cut:.3f} falls inside {w.get('w', '')!r} (line {w['line']}, "
                                   f"{w['start']:.3f}-{w['end']:.3f}){note}", sid(shot)))
    return out


def check_line_coverage(shots: Sequence[Json], lyrics: Json) -> list[Finding]:
    covered: set[Any] = set()
    for shot in shots:
        covered.update(i for i in shot.get("lines") or [] if isinstance(i, int))
        covered.update(t.get("line") for t in shot.get("type") or [] if isinstance(t, dict))
    return [finding("line_uncovered", "warning",
                    f"lyric line {line.get('i')} ({str(line.get('text', ''))[:40]!r}) is in no shot's "
                    "'lines' or 'type'")
            for line in lyrics.get("lines") or []
            if isinstance(line, dict) and line.get("i") not in covered]


def check_duration_match(doc: Json, audio: Json, opts: Options) -> list[Finding]:
    other = as_number(audio.get("duration"))
    if other is not None and abs(other - doc["duration"]) > opts.tol:
        return [finding("duration_mismatch", "warning",
                        f"shots duration {doc['duration']:.3f} != audio duration {other:.3f}")]
    return []


# ---------------------------------------------------------------- budgets & reuse


def check_lead_budget(shots: Sequence[Json], duration: float, budget: Json) -> list[Finding]:
    lead = sum(s["t1"] - s["t0"] for s in shots if s.get("lead_on_screen") is True)
    ratio = lead / duration if duration > 0 else 0.0
    out = [finding("lead_on_screen", "info", f"lead on screen {100 * ratio:.1f}% of the song",
                   ratio=round(ratio, 4))]
    target = as_number(budget.get("lead_on_screen_min"))
    if target is not None and ratio < target:
        out.append(finding("lead_budget", "warning",
                           f"lead on screen {100 * ratio:.1f}% < budget minimum {100 * target:.0f}%"))
    return out


def generated_video(doc: Json, shots: Sequence[Json]) -> Json:
    """Total generated video seconds and clip count (clips list, else video shots)."""
    clips = [c for c in doc.get("clips") or [] if isinstance(c, dict)]
    if clips:
        secs = sum(c["duration"] for c in clips if is_number(c.get("duration")))
        return {"seconds": round(secs, 3), "clips": len(clips)}
    video = [s for s in shots if s.get("source") == "video"]
    ids = {s.get("clip") or sid(s) for s in video}
    return {"seconds": round(sum(s["t1"] - s["t0"] for s in video), 3), "clips": len(ids)}


def check_video_budget(doc: Json, shots: Sequence[Json], budget: Json) -> list[Finding]:
    used = generated_video(doc, shots)
    out = [finding("video", "info", f"generated video: {used['seconds']:.1f} s in {used['clips']} clips", **used)]
    max_s, max_n = as_number(budget.get("video_seconds_max")), as_number(budget.get("video_clips_max"))
    if max_s is not None and used["seconds"] > max_s + 1e-9:
        out.append(finding("video_seconds_budget", "error",
                           f"generated video {used['seconds']:.1f} s exceeds budget {max_s:g} s"))
    if max_n is not None and used["clips"] > max_n:
        out.append(finding("video_clips_budget", "error", f"{used['clips']} clips exceed budget {max_n:g}"))
    return out


def check_plate_reuse(shots: Sequence[Json], budget: Json) -> list[Finding]:
    limit = as_number(budget.get("max_shots_per_plate"))
    if limit is None:
        return []
    uses = Counter(s["plate"] for s in shots if isinstance(s.get("plate"), str))
    return [finding("plate_reuse", "warning", f"plate {plate!r} used by {n} shots (max {limit:g})")
            for plate, n in sorted(uses.items()) if n > limit]


def check_first_frames(doc: Json) -> list[Finding]:
    by_frame: dict[str, list[str]] = defaultdict(list)
    for clip in doc.get("clips") or []:
        if isinstance(clip, dict) and isinstance(clip.get("first_frame"), str):
            by_frame[clip["first_frame"]].append(str(clip.get("clip")))
    return [finding("shared_first_frame", "warning", f"clips {', '.join(ids)} share first frame {frame!r}")
            for frame, ids in sorted(by_frame.items()) if len(ids) > 1]


def check_references(doc: Json, shots: Sequence[Json]) -> list[Finding]:
    out: list[Finding] = []
    for key, table in (("clip", "clips"), ("plate", "plates")):
        entries = doc.get(table)
        if not isinstance(entries, list):
            continue
        known = {e.get(key) for e in entries if isinstance(e, dict)}
        out += [finding(f"unknown_{key}", "warning", f"{key} {s[key]!r} is not listed in '{table}'", sid(s))
                for s in shots if isinstance(s.get(key), str) and s[key] not in known]
    return out


def check_repeated_transitions(shots: Sequence[Json], repeat_n: int) -> list[Finding]:
    """Warn when the same non-hard-cut transition is used on N consecutive shots."""
    out: list[Finding] = []
    for tech, group in groupby(shots, key=lambda s: transition_technique(s.get("out"))):
        run = list(group)
        if tech and len(run) >= repeat_n and not is_hard_cut(tech):
            ids = ", ".join(sid(s) for s in run)
            out.append(finding("same_transition_repeated", "warning",
                               f"same transition {tech!r} on {len(run)} consecutive shots ({ids})", sid(run[0])))
    return out


# ---------------------------------------------------------------- driver


def validate(doc: Json, lyrics: Json | None = None, audio: Json | None = None,
             opts: Options | None = None) -> list[Finding]:
    """Run every applicable check and return all findings."""
    opts = opts or Options()
    findings = check_schema(doc)
    if any(f["level"] == "error" for f in findings):
        return findings
    shots: list[Json] = doc["shots"]
    raw_budget = doc.get("budget")
    budget: Json = raw_budget if isinstance(raw_budget, dict) else {}
    checks: list[Callable[[], list[Finding]]] = [
        lambda: check_out(shots),
        lambda: check_timeline(shots, doc["duration"], opts.tol),
        lambda: check_reads(shots, opts),
        lambda: check_lead_budget(shots, doc["duration"], budget),
        lambda: check_video_budget(doc, shots, budget),
        lambda: check_plate_reuse(shots, budget),
        lambda: check_first_frames(doc),
        lambda: check_references(doc, shots),
        lambda: check_repeated_transitions(shots, opts.repeat_n),
    ]
    if audio is not None:
        checks += [lambda: check_grid(shots, audio, opts), lambda: check_duration_match(doc, audio, opts)]
    if lyrics is not None:
        checks += [lambda: check_cuts_in_words(shots, lyrics, opts), lambda: check_line_coverage(shots, lyrics)]
    for check in checks:
        findings += check()
    return findings


def summarize(findings: Sequence[Finding], strict: bool) -> Json:
    counts = {level: sum(1 for f in findings if f["level"] == level) for level in LEVELS}
    failed = counts["error"] > 0 or (strict and counts["warning"] > 0)
    return {"ok": not failed, "strict": strict, "counts": counts, "findings": list(findings)}


def render_text(report: Json) -> str:
    order = {level: i for i, level in enumerate(LEVELS)}
    rows = sorted(report["findings"], key=lambda f: order[f["level"]])
    lines = [f"{f['level'].upper():<7} {'[' + f['shot'] + '] ' if f['shot'] else ''}{f['code']}: {f['message']}"
             for f in rows]
    c = report["counts"]
    verdict = "OK" if report["ok"] else "FAIL"
    lines.append(f"{verdict}: {c['error']} errors, {c['warning']} warnings{' (strict)' if report['strict'] else ''}")
    return "\n".join(lines)


def load_json(path: str, label: str) -> Json:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValidateError(f"cannot read {label} file '{path}': {exc.strerror}") from exc
    except json.JSONDecodeError as exc:
        raise ValidateError(f"{label} file '{path}' is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValidateError(f"{label} file '{path}' must contain a JSON object")
    return data


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="validate_shots.py",
        description="Check a resolved shots.json for timeline, lyric, grid and budget problems.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  python validate_shots.py --shots shots.resolved.json --lyrics lyrics.json --audio audio.json\n"
            "  python validate_shots.py --shots shots.resolved.json --fps 30 --strict --json report.json\n"
            "  python validate_shots.py --shots s.json --audio audio.json --grid-min 0.6   # style: mostly on grid\n\n"
            "exit status: 0 ok, 1 errors (or warnings with --strict) or unreadable input"
        ),
    )
    parser.add_argument("--shots", required=True, help="resolved shots.json")
    parser.add_argument("--lyrics", help="lyrics.json (enables cut-in-word and line coverage checks)")
    parser.add_argument("--audio", help="audio.json (enables grid and duration checks)")
    parser.add_argument("--fps", type=float, default=DEFAULT_FPS, help="frame rate; tolerance is 1 frame "
                        "(default: %(default)s)")
    parser.add_argument("--strict", action="store_true", help="treat warnings as failures")
    parser.add_argument("--min-read", type=float, default=DEFAULT_MIN_READ_S,
                        help="warn when a read is shorter (seconds, default: %(default)s)")
    parser.add_argument("--read-fill-max", type=float, default=DEFAULT_READ_FILL_MAX,
                        help="warn when reads fill more of a shot than this fraction (default: %(default)s)")
    parser.add_argument("--grid-min", type=float, default=None,
                        help="warn when fewer than this fraction of cuts sit on the eighth grid (default: off)")
    parser.add_argument("--repeat", type=int, default=DEFAULT_REPEAT_N,
                        help="warn when the same non-cut transition repeats this many times (default: %(default)s)")
    parser.add_argument("--word-start-tol", type=float, default=DEFAULT_WORD_START_TOL_S,
                        help="a cut up to this long after a word starts is allowed (default: %(default)s)")
    parser.add_argument("--word-end-tol", type=float, default=DEFAULT_WORD_END_TOL_S,
                        help="a cut this close to a word's end is allowed (default: %(default)s)")
    parser.add_argument("--json", metavar="PATH", help="write the JSON report ('-' = stdout, summary to stderr)")
    return parser


def options_from(args: argparse.Namespace) -> Options:
    if args.fps <= 0 or args.repeat < 2 or args.min_read < 0:
        raise ValidateError("--fps must be > 0, --repeat >= 2 and --min-read >= 0")
    return Options(fps=args.fps, min_read=args.min_read, read_fill_max=args.read_fill_max,
                   grid_min=args.grid_min, repeat_n=args.repeat, word_start_tol=args.word_start_tol,
                   word_end_tol=args.word_end_tol)


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def main(argv: Sequence[str] | None = None) -> int:
    configure_stdio()
    args = build_parser().parse_args(argv)
    try:
        opts = options_from(args)
        doc = load_json(args.shots, "shots")
        lyrics = load_json(args.lyrics, "lyrics") if args.lyrics else None
        audio = load_json(args.audio, "audio") if args.audio else None
        report = summarize(validate(doc, lyrics, audio, opts), args.strict)
        if args.json and args.json != "-":
            Path(args.json).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except (ValidateError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(render_text(report), file=sys.stderr if args.json == "-" else sys.stdout)
    if args.json == "-":
        sys.stdout.write(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

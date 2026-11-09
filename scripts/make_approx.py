#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# /// script
# requires-python = ">=3.9"
# dependencies = [
#   "numpy>=1.22",
#   "soundfile>=0.12",
# ]
# ///
"""Write lyrics.approx.json and audio.approx.json so animation can start before alignment.

Input lyrics: a UTF-8 text file, one lyric line per line. Blank lines separate
sections; an optional ``[Section name]`` line names the section that follows.
Words are split on whitespace; a CJK line written without spaces is split into
one word per character (write spaces between CJK words to keep them grouped).

Line times come from one of:
  --lrc FILE          LRC file ([mm:ss.xx] per line; lines matched in order)
  --line-times FILE   one "start" or "start end" per lyric line (seconds or m:ss.xx)
  --duration/--audio + --bpm   no times at all: lines are spread evenly over the
                      song on whole bars (flagged as such in the output)

Words are spread evenly inside each line with conf 0 and precision "approx".
With --bpm, audio.approx.json gets a constant placeholder grid (tempo_model
"approx"); replace both files with fit_beat_grid.py / align_lyrics.py output.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, Sequence

MIN_LINE_S = 1.0
MAX_WORD_S = 0.8                  # cap on a line's length when only its start is known
LINE_GAP_S = 0.05
EVEN_FILL = 0.9                   # an evenly spread line fills 90 % of its slot
TAIL_S = 2.0                      # song end after the last line when no duration is known
SECONDS_PER_MINUTE = 60.0
DEFAULT_METER = 4
ROUND_T = 3
MIN_CJK_SPLIT = 2
DURATION_SR = 8000              # decode rate when only the duration is needed

TIME_RE = re.compile(r"^(?:(\d+):)?(\d+(?:\.\d+)?)$")
LRC_TAG_RE = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")
LRC_OFFSET_RE = re.compile(r"\[offset:\s*([+-]?\d+)\s*\]", re.IGNORECASE)
LRC_WORD_TAG_RE = re.compile(r"<\d+:\d+(?:\.\d+)?>")
HEADER_RE = re.compile(r"^\[([^\]]+)\]$")
CJK_RANGES = ((0x3040, 0x30FF), (0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xAC00, 0xD7AF), (0xF900, 0xFAFF))


class ApproxError(ValueError):
    """Raised for malformed inputs (counts that do not match, bad times)."""


@dataclass(frozen=True)
class LyricLine:
    """One lyric line as displayed, with its section and display words."""

    text: str
    section: Optional[str]
    words: tuple[str, ...]
    break_before: bool


def ensure_utf8_stdout() -> None:
    """Make stdout/stderr UTF-8 so lyrics print on every platform."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


# ------------------------------------------------------------------ lyrics
def is_cjk(ch: str) -> bool:
    """True for CJK ideographs, kana and Hangul syllables."""
    cp = ord(ch)
    return any(lo <= cp <= hi for lo, hi in CJK_RANGES)


def is_wordish(token: str) -> bool:
    """True if the token has at least one letter, digit or CJK character."""
    return any(ch.isalnum() or is_cjk(ch) for ch in token)


def split_cjk(token: str) -> list[str]:
    """One word per CJK character; punctuation sticks to the preceding character."""
    out: list[str] = []
    for ch in token:
        if is_cjk(ch) or not out:
            out.append(ch)
        else:
            out[-1] += ch
    return out


def split_words(line: str) -> list[str]:
    """Display words of a lyric line (see module docstring for the rules)."""
    tokens: list[str] = []
    pending = ""
    for tok in line.split():
        if not is_wordish(tok):
            if tokens:
                tokens[-1] += tok
            else:
                pending += tok
            continue
        tokens.append(pending + tok)
        pending = ""
    if len(tokens) == 1 and sum(is_cjk(c) for c in tokens[0]) >= MIN_CJK_SPLIT:
        return split_cjk(tokens[0])
    return tokens


def is_time_tag(inner: str) -> bool:
    """True for [mm:ss.xx]-style content (so it is not a section header)."""
    return re.match(r"^\d+:\d", inner) is not None


def parse_lyrics_text(text: str) -> list[LyricLine]:
    """Parse lyrics.txt content into lines with sections and words."""
    lines: list[LyricLine] = []
    section, block = "part 1", 1
    blank, header_seen, header_pending = False, False, False
    for raw in text.lstrip("﻿").splitlines():
        s = unicodedata.normalize("NFC", raw.strip())
        header = HEADER_RE.match(s)
        if header and not is_time_tag(header.group(1)):
            section, header_seen, header_pending = header.group(1).strip(), True, True
            continue
        words = split_words(s) if s else []
        if not words:
            blank = blank or not s
            continue
        if blank and lines and not header_pending and not header_seen:
            block += 1
            section = f"part {block}"
        lines.append(LyricLine(s, section, tuple(words), bool(lines) and (blank or header_pending)))
        blank, header_pending = False, False
    if not lines:
        raise ApproxError("no lyric lines found")
    return lines


def load_lyrics(path: Path) -> list[LyricLine]:
    """Read and parse a lyrics text file."""
    if not path.is_file():
        raise ApproxError(f"lyrics file not found: {path}")
    return parse_lyrics_text(path.read_text(encoding="utf-8"))


# ------------------------------------------------------------------- times
def parse_time(value: str) -> float:
    """Seconds from '12.5', '1:02.25' or '01:02'."""
    m = TIME_RE.match(value.strip())
    if not m:
        raise ApproxError(f"bad time {value!r} (use seconds or m:ss.xx)")
    return int(m.group(1) or 0) * SECONDS_PER_MINUTE + float(m.group(2))


def parse_lrc(text: str) -> list[tuple[float, str]]:
    """(time, text) entries of an LRC file, sorted, with [offset:] applied."""
    offset = LRC_OFFSET_RE.search(text)
    shift = -int(offset.group(1)) / 1000.0 if offset else 0.0
    entries = []
    for raw in text.lstrip("﻿").splitlines():
        tags = LRC_TAG_RE.findall(raw)
        if not tags:
            continue
        body = LRC_WORD_TAG_RE.sub("", LRC_TAG_RE.sub("", raw)).strip()
        for mm, ss in tags:
            entries.append((max(0.0, int(mm) * SECONDS_PER_MINUTE + float(ss) + shift), body))
    entries.sort(key=lambda e: e[0])
    return entries


def lrc_line_times(entries: list[tuple[float, str]], n_lines: int) -> list[tuple[float, Optional[float]]]:
    """Map LRC entries to lyric lines in order; empty entries end the previous line."""
    times: list[tuple[float, Optional[float]]] = []
    for t, body in entries:
        if body:
            times.append((t, None))
        elif times and times[-1][1] is None:
            times[-1] = (times[-1][0], t)
    if len(times) != n_lines:
        raise ApproxError(f"LRC has {len(times)} timed lines but the lyrics have {n_lines}; "
                          "make them match (one LRC line per lyric line)")
    return times


def parse_line_times(text: str, n_lines: int) -> list[tuple[float, Optional[float]]]:
    """'start' or 'start end' per non-empty line (# starts a comment)."""
    times: list[tuple[float, Optional[float]]] = []
    for raw in text.splitlines():
        parts = raw.split("#", 1)[0].split()
        if not parts:
            continue
        if len(parts) > 2:
            raise ApproxError(f"bad line-times row {raw!r}: expected 'start' or 'start end'")
        start = parse_time(parts[0])
        end = parse_time(parts[1]) if len(parts) == 2 else None
        if end is not None and end <= start:
            raise ApproxError(f"end before start in row {raw!r}")
        times.append((start, end))
    if len(times) != n_lines:
        raise ApproxError(f"line-times has {len(times)} rows but the lyrics have {n_lines} lines")
    return times


def close_line_ends(lines: Sequence[LyricLine], times: Sequence[tuple[float, Optional[float]]],
                    duration: Optional[float]) -> list[tuple[float, float]]:
    """Fill missing line ends: next start minus a gap, capped by the word count."""
    starts = [t[0] for t in times]
    if any(b <= a for a, b in zip(starts, starts[1:])):
        raise ApproxError("line start times must be strictly increasing")
    out = []
    for i, (line, (start, end)) in enumerate(zip(lines, times)):
        if end is None:
            cap = start + max(MIN_LINE_S, MAX_WORD_S * len(line.words))
            nxt = starts[i + 1] - LINE_GAP_S if i + 1 < len(starts) else (duration or cap)
            end = max(start + LINE_GAP_S, min(cap, nxt))
        out.append((start, end))
    return out


def even_line_times(lines: Sequence[LyricLine], duration: float, bpm: float,
                    start: Optional[float], meter: int) -> list[tuple[float, float]]:
    """Spread lines over [start, duration - 1 bar] on whole bars (breaks take a slot)."""
    bar = meter * SECONDS_PER_MINUTE / bpm
    first = bar if start is None else start
    slots = len(lines) + sum(1 for ln in lines if ln.break_before)
    span = duration - bar - first
    if span <= 0:
        raise ApproxError("duration too short for even spreading; pass --start or a longer --duration")
    slot = span / slots
    if slot < MIN_LINE_S:
        raise ApproxError(f"{len(lines)} lines do not fit in {duration:g} s (under {MIN_LINE_S:g} s each)")
    if slot >= bar:
        slot = bar * int(slot // bar)
    out, t = [], first
    for line in lines:
        if line.break_before:
            t += slot
        out.append((t, t + slot * EVEN_FILL))
        t += slot
    return out


# ----------------------------------------------------------------- outputs
def spread_words(words: Sequence[str], start: float, end: float) -> list[dict[str, Any]]:
    """Evenly spaced words inside [start, end] with conf 0."""
    step = (end - start) / len(words)
    return [{"w": w, "start": round(start + k * step, ROUND_T), "end": round(start + (k + 1) * step, ROUND_T),
             "conf": 0.0} for k, w in enumerate(words)]


def lyrics_doc(lines: Sequence[LyricLine], spans: Sequence[tuple[float, float]], source: str) -> dict[str, Any]:
    """lyrics.approx.json (schema: assets/schemas/lyrics.schema.json)."""
    out_lines = []
    for i, (line, (start, end)) in enumerate(zip(lines, spans)):
        entry: dict[str, Any] = {"i": i, "text": line.text, "start": round(start, ROUND_T),
                                 "end": round(end, ROUND_T), "words": spread_words(line.words, start, end)}
        if line.section:
            entry["section"] = line.section
        out_lines.append(entry)
    return {"schema_version": 1, "precision": "approx", "approx_source": source, "lines": out_lines,
            "notes": f"APPROXIMATE: line times from {source}; words spread evenly inside each line, "
                     "conf 0. Replace with align_lyrics.py output before final render."}


def section_spans(lines: Sequence[LyricLine], spans: Sequence[tuple[float, float]]) -> list[dict[str, Any]]:
    """Consecutive lines with the same section name -> one section span."""
    out: list[dict[str, Any]] = []
    for line, (start, end) in zip(lines, spans):
        if out and out[-1]["name"] == line.section and not line.break_before:
            out[-1]["end"] = round(end, ROUND_T)
        else:
            out.append({"name": line.section or "", "start": round(start, ROUND_T), "end": round(end, ROUND_T)})
    return out


def audio_doc(duration: float, bpm: float, beat_offset: float, meter: int,
              sections: list[dict[str, Any]], duration_note: str) -> dict[str, Any]:
    """audio.approx.json: constant placeholder grid from --bpm."""
    period = SECONDS_PER_MINUTE / bpm
    first = beat_offset % period
    beats = [round(first + k * period, 4) for k in range(int((duration - first) / period) + 1)]
    if len(beats) < 2:
        raise ApproxError("duration shorter than two beats")
    return {"schema_version": 1, "duration": round(duration, ROUND_T), "tempo_model": "approx",
            "bpm": bpm, "beat_period": round(period, 6), "time_signature": meter, "beats": beats,
            "downbeats": beats[::meter], "sections": sections,
            "notes": f"APPROXIMATE placeholder grid from --bpm {bpm:g} (first beat {first:.3f} s); "
                     f"{duration_note} Replace with fit_beat_grid.py output."}


def write_json(path: Path, doc: dict[str, Any]) -> None:
    """UTF-8 JSON, non-ASCII kept readable."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# --------------------------------------------------------------------- CLI
def song_duration(args: argparse.Namespace) -> tuple[Optional[float], str]:
    """Duration from --duration or by decoding --audio (gapless)."""
    if args.duration is not None:
        return args.duration, "duration from --duration."
    if args.audio:
        from check_timebase import AudioError, decode_audio

        try:
            y, sr = decode_audio(args.audio, sr=DURATION_SR, mono=True)
        except AudioError as exc:
            raise ApproxError(str(exc)) from exc
        return len(y) / sr, "duration from the decoded audio."
    return None, ""


def line_spans(args: argparse.Namespace, lines: Sequence[LyricLine],
               duration: Optional[float]) -> tuple[list[tuple[float, float]], str]:
    """Line (start, end) pairs and a description of where they came from."""
    if args.lrc:
        entries = parse_lrc(read_text(Path(args.lrc)))
        return close_line_ends(lines, lrc_line_times(entries, len(lines)), duration), "LRC file"
    if args.line_times:
        times = parse_line_times(read_text(Path(args.line_times)), len(lines))
        return close_line_ends(lines, times, duration), "line-times file"
    if duration is None or args.bpm is None:
        raise ApproxError("without --lrc or --line-times, pass --bpm and --duration (or --audio)")
    return even_line_times(lines, duration, args.bpm, args.start, args.time_signature),         "EVEN SPREAD over the song (no line timing given)"


def read_text(path: Path) -> str:
    """Read a UTF-8 text input or raise a clear error."""
    if not path.is_file():
        raise ApproxError(f"file not found: {path}")
    return path.read_text(encoding="utf-8")


def run(args: argparse.Namespace) -> list[str]:
    """Build and write the approx files; return messages for the user."""
    lines = load_lyrics(Path(args.lyrics))
    duration, duration_note = song_duration(args)
    spans, source = line_spans(args, lines, duration)
    write_json(Path(args.out_lyrics), lyrics_doc(lines, spans, source))
    msgs = [f"{len(lines)} lines ({source}) -> {args.out_lyrics}"]
    if args.bpm is None:
        msgs.append("no --bpm: audio.approx.json not written")
        return msgs
    if duration is None:
        duration = spans[-1][1] + TAIL_S
        duration_note = f"duration guessed as last lyric end + {TAIL_S:g} s."
    doc = audio_doc(duration, args.bpm, args.beat_offset, args.time_signature,
                    section_spans(lines, spans), duration_note)
    write_json(Path(args.out_audio), doc)
    msgs.append(f"{len(doc['beats'])} placeholder beats at {args.bpm:g} BPM -> {args.out_audio}")
    return msgs


def build_parser() -> argparse.ArgumentParser:
    """Command-line interface."""
    p = argparse.ArgumentParser(
        prog="make_approx.py",
        description="Write lyrics.approx.json / audio.approx.json from lyrics plus rough line times.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""examples:
  make_approx.py --lyrics lyrics.txt --lrc song.lrc --audio song.mp3 --bpm 132
  make_approx.py --lyrics lyrics.txt --line-times times.txt --duration 185.2 --bpm 88 --beat-offset 0.42
  make_approx.py --lyrics lyrics.txt --duration 185.2 --bpm 132        # even spread, flagged

lyrics.txt: one line per lyric line, blank line = section break, optional
[Section] header lines. times.txt: one 'start' or 'start end' per lyric line
(seconds or m:ss.xx, '#' comments allowed).""")
    p.add_argument("--lyrics", required=True, help="lyrics text file (UTF-8)")
    src = p.add_mutually_exclusive_group()
    src.add_argument("--lrc", help="LRC file with one timed line per lyric line")
    src.add_argument("--line-times", help="text file with one start (or start end) per lyric line")
    p.add_argument("--duration", type=float, help="song duration in seconds")
    p.add_argument("--audio", help="final mix; its gapless decode gives the duration")
    p.add_argument("--bpm", type=float, help="tempo for the placeholder beat grid / even spreading")
    p.add_argument("--beat-offset", type=float, default=0.0, help="time of any beat (default 0)")
    p.add_argument("--start", type=float, help="even spread: first line start (default one bar)")
    p.add_argument("--time-signature", type=int, default=DEFAULT_METER, help="beats per bar (default 4)")
    p.add_argument("--out-lyrics", default="lyrics.approx.json", help="default lyrics.approx.json")
    p.add_argument("--out-audio", default="audio.approx.json", help="default audio.approx.json")
    return p


def validate_args(args: argparse.Namespace) -> Optional[str]:
    """Return an error message for inconsistent arguments."""
    if args.bpm is not None and args.bpm <= 0:
        return "--bpm must be positive"
    if args.duration is not None and args.duration <= 0:
        return "--duration must be positive"
    if args.duration is not None and args.audio:
        return "pass either --duration or --audio, not both"
    if args.time_signature < 1:
        return "--time-signature must be >= 1"
    return None


def main(argv: Optional[list[str]] = None) -> int:
    ensure_utf8_stdout()
    args = build_parser().parse_args(argv)
    error = validate_args(args)
    if error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    try:
        messages = run(args)
    except ApproxError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for m in messages:
        print(m)
    return 0


if __name__ == "__main__":
    sys.exit(main())

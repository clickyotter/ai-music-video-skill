#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# /// script
# requires-python = ">=3.9"
# dependencies = ["pillow"]  # optional: without Pillow, tiling falls back to ffmpeg drawtext + tile
# ///
"""Build labelled contact sheets from a rendered video with ffmpeg.

Frame selection modes (pick one):
  --times 1.2,3.4      the frames shown at these times
  --every 2.5          one frame every N seconds
  --cuts shots.json    handoff sheet: for each cut t, the frames at t-0.1 s,
                       the last frame before the cut, the first frame of the
                       new shot and t+0.1 s
  --strip 12.0:13.0    every frame in a time range

The frame shown at time t is frame floor(t * fps) of a constant-frame-rate
video. Frames are decoded frame-accurately: nearby frames are grouped into
runs, and each run is one ffmpeg call that seeks to half a frame before the
run's first frame and decodes forward (ffmpeg drops frames earlier than the
seek point). Runs are extracted in parallel. Requires ffmpeg and ffprobe on
PATH; Pillow is used for tiling when installed.
"""
from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

HANDOFF_OFFSET_S = 0.1
DEFAULT_COLS = 4
DEFAULT_WIDTH = 1920
DEFAULT_MAX_CELLS = 300
CELL_GAP = 4
LABEL_PAD = 3
MIN_FONT = 11
FONT_DIVISOR = 22
CLUSTER_GAP_S = 2.0
MAX_WORKERS = 4
FRAME_EPS = 1e-6
JPEG_QUALITY = 92
BACKGROUND = (17, 17, 17)
LABEL_COLOR = (235, 235, 235)
OUTPUT_SUFFIXES = (".png", ".jpg", ".jpeg")
FONT_CANDIDATES = (
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
)

try:  # Pillow is optional
    from PIL import Image, ImageDraw, ImageFont

    HAVE_PIL = True
except ImportError:  # pragma: no cover - exercised by forcing HAVE_PIL=False in tests
    HAVE_PIL = False


class SheetError(RuntimeError):
    """Raised for user-facing problems (bad input, ffmpeg failure)."""


@dataclass(frozen=True)
class VideoInfo:
    path: Path
    fps: Fraction
    n_frames: int
    width: int
    height: int


@dataclass(frozen=True)
class Cell:
    frame: int
    label: str


# ---------------------------------------------------------------- ffmpeg


def run_tool(cmd: Sequence[str], cwd: Path | None = None) -> str:
    """Run ffmpeg/ffprobe, return stdout, raise SheetError on failure."""
    try:
        res = subprocess.run(list(cmd), capture_output=True, text=True, cwd=cwd,
                             encoding="utf-8", errors="replace")
    except FileNotFoundError as exc:
        raise SheetError(f"{cmd[0]} not found; install ffmpeg and put it on PATH") from exc
    if res.returncode != 0:
        raise SheetError(f"{cmd[0]} failed: {res.stderr.strip() or f'exit {res.returncode}'}")
    return res.stdout


def ffmpeg(*args: str, cwd: Path | None = None) -> None:
    run_tool(["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-y", *args], cwd=cwd)


def probe(path: Path) -> VideoInfo:
    """Frame rate, frame count and size of the first video stream."""
    if not path.is_file():
        raise SheetError(f"video not found: {path}")
    out = run_tool(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                    "stream=r_frame_rate,avg_frame_rate,nb_frames,width,height,duration:format=duration",
                    "-of", "json", str(path)])
    data = json.loads(out)
    streams = data.get("streams") or []
    if not streams:
        raise SheetError(f"{path} has no video stream")
    stream = streams[0]
    fps = parse_rate(stream.get("r_frame_rate")) or parse_rate(stream.get("avg_frame_rate"))
    if not fps:
        raise SheetError(f"cannot determine the frame rate of {path}")
    n_frames = frame_count(stream, data.get("format") or {}, fps)
    return VideoInfo(path=path, fps=fps, n_frames=n_frames,
                     width=int(stream.get("width", 0)), height=int(stream.get("height", 0)))


def parse_rate(text: Any) -> Fraction | None:
    try:
        rate = Fraction(str(text))
    except (ValueError, ZeroDivisionError):
        return None
    return rate if rate > 0 else None


def frame_count(stream: dict[str, Any], fmt: dict[str, Any], fps: Fraction) -> int:
    if str(stream.get("nb_frames", "")).isdigit() and int(stream["nb_frames"]) > 0:
        return int(stream["nb_frames"])
    for source in (stream, fmt):
        try:
            duration = float(source.get("duration", "nan"))
        except (TypeError, ValueError):
            continue
        if math.isfinite(duration) and duration > 0:
            return max(1, int(round(duration * fps)))
    raise SheetError("cannot determine the number of frames (no nb_frames or duration)")


# ---------------------------------------------------------------- planning


def frame_at(t: float, info: VideoInfo) -> int:
    """Index of the frame on screen at time ``t`` (clamped to the video)."""
    if t < 0:
        raise SheetError(f"negative time {t}")
    return min(int(math.floor(t * info.fps + FRAME_EPS)), info.n_frames - 1)


def frame_time(frame: int, info: VideoInfo) -> float:
    return float(frame / info.fps)


def make_cell(frame: int, info: VideoInfo, tag: str = "") -> Cell:
    label = f"{frame_time(frame, info):.3f}s f{frame}"
    return Cell(frame=frame, label=f"{label} {tag}" if tag else label)


def plan_times(times: Sequence[float], info: VideoInfo) -> list[Cell]:
    return [make_cell(frame_at(t, info), info) for t in times]


def plan_every(step: float, info: VideoInfo) -> list[Cell]:
    if step <= 0:
        raise SheetError("--every must be positive")
    duration = float(info.n_frames / info.fps)
    count = int(math.floor(duration / step - FRAME_EPS)) + 1
    return plan_times([i * step for i in range(count)], info)


def plan_handoff(cuts: Sequence[float], info: VideoInfo) -> list[Cell]:
    """Four cells per cut: t-0.1 s, last frame out, first frame in, t+0.1 s."""
    cells: list[Cell] = []
    last = info.n_frames - 1
    for idx, cut in enumerate(cuts, start=1):
        first_in = min(int(math.ceil(cut * info.fps - FRAME_EPS)), last)
        cells += [
            make_cell(frame_at(max(0.0, cut - HANDOFF_OFFSET_S), info), info, f"c{idx} -0.1s"),
            make_cell(max(0, first_in - 1), info, f"c{idx} out"),
            make_cell(first_in, info, f"c{idx} in"),
            make_cell(frame_at(cut + HANDOFF_OFFSET_S, info), info, f"c{idx} +0.1s"),
        ]
    return cells


def plan_strip(start: float, end: float, info: VideoInfo) -> list[Cell]:
    """Every frame shown in [start, end)."""
    if end <= start:
        raise SheetError("--strip needs start < end")
    first = frame_at(start, info)
    stop = min(int(math.ceil(end * info.fps - FRAME_EPS)), info.n_frames)
    return [make_cell(n, info) for n in range(first, max(stop, first + 1))]


def frame_runs(frames: Sequence[int], max_gap: int) -> list[tuple[int, int]]:
    """Group sorted unique frames into inclusive runs whose gaps are <= max_gap."""
    ordered = sorted(set(frames))
    runs: list[tuple[int, int]] = []
    for frame in ordered:
        if runs and frame - runs[-1][1] <= max_gap:
            runs[-1] = (runs[-1][0], frame)
        else:
            runs.append((frame, frame))
    return runs


# ---------------------------------------------------------------- extraction


def build_filter(crop: tuple[int, int, int, int] | None, cell_width: int) -> str | None:
    parts = []
    if crop:
        x, y, w, h = crop
        parts.append(f"crop={w}:{h}:{x}:{y}")
    if cell_width > 0:
        parts.append(f"scale={cell_width}:-2:flags=lanczos")
    return ",".join(parts) or None


def extract_run(info: VideoInfo, run: tuple[int, int], vf: str | None, outdir: Path) -> None:
    """Decode frames run[0]..run[1] into outdir/f_<frame>.png with one ffmpeg call."""
    start, end = run
    seek = max(0.0, (start - 0.5) / float(info.fps))
    args = ["-ss", f"{seek:.6f}"] if start > 0 else []
    # passthrough: the default constant-rate output duplicates or drops frames when the
    # seek lands between frame times (seen with an audio stream in the file)
    args += ["-i", str(info.path), "-map", "0:v:0", "-fps_mode", "passthrough",
             "-frames:v", str(end - start + 1)]
    if vf:
        args += ["-vf", vf]
    args += ["-start_number", str(start), str(outdir / "f_%08d.png")]
    ffmpeg(*args)


def extract_frames(info: VideoInfo, frames: Sequence[int], vf: str | None, workdir: Path) -> dict[int, Path]:
    """Extract the requested frames; returns frame index -> PNG path."""
    max_gap = max(1, int(round(CLUSTER_GAP_S * info.fps)))
    runs = frame_runs(frames, max_gap)
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        list(pool.map(lambda r: extract_run(info, r, vf, workdir), runs))
    paths = {n: workdir / f"f_{n:08d}.png" for n in set(frames)}
    missing = sorted(n for n, p in paths.items() if not p.is_file())
    if missing:
        raise SheetError(f"ffmpeg returned no image for frames {missing[:10]} "
                         f"(video shorter than its {info.n_frames} probed frames?)")
    return paths


# ---------------------------------------------------------------- tiling


def grid_shape(count: int, cols: int) -> tuple[int, int]:
    cols = max(1, min(cols, count))
    return cols, int(math.ceil(count / cols))


def font_size_for(cell_width: int) -> int:
    return max(MIN_FONT, cell_width // FONT_DIVISOR)


def load_pil_font(size: int, font_path: str | None) -> Any:
    if font_path:
        return ImageFont.truetype(font_path, size)
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


def compose_pillow(cells: Sequence[Cell], paths: dict[int, Path], cols: int, out: Path,
                   font_path: str | None) -> tuple[int, int]:
    """Tile cells with a label strip under each; returns the sheet size."""
    images = {n: Image.open(p).convert("RGB") for n, p in paths.items()}
    cw = max(im.width for im in images.values())
    ch = max(im.height for im in images.values())
    size = font_size_for(cw)
    font = load_pil_font(size, font_path)
    label_h = size + 2 * LABEL_PAD
    cols, rows = grid_shape(len(cells), cols)
    sheet = Image.new("RGB", (cols * (cw + CELL_GAP) + CELL_GAP, rows * (ch + label_h + CELL_GAP) + CELL_GAP),
                      BACKGROUND)
    draw = ImageDraw.Draw(sheet)
    for idx, cell in enumerate(cells):
        x = CELL_GAP + (idx % cols) * (cw + CELL_GAP)
        y = CELL_GAP + (idx // cols) * (ch + label_h + CELL_GAP)
        sheet.paste(images[cell.frame], (x, y))
        draw.text((x + LABEL_PAD, y + ch + LABEL_PAD), cell.label, fill=LABEL_COLOR, font=font)
    if out.suffix.lower() in (".jpg", ".jpeg"):
        sheet.save(out, quality=JPEG_QUALITY)
    else:
        sheet.save(out)
    return sheet.size


def find_font(user_font: str | None) -> Path | None:
    if user_font:
        path = Path(user_font)
        if not path.is_file():
            raise SheetError(f"font not found: {user_font}")
        return path
    return next((Path(p) for p in FONT_CANDIDATES if Path(p).is_file()), None)


def png_width(path: Path) -> int:
    """Width of a PNG read from its IHDR chunk (no Pillow needed)."""
    with path.open("rb") as handle:
        header = handle.read(24)
    return int.from_bytes(header[16:20], "big")


def label_cell(workdir: Path, font_name: str, idx: int, cell: Cell, src: Path, size: int) -> None:
    """ffmpeg fallback: add a label strip under one frame.

    Runs with cwd=workdir and relative file names so no filtergraph escaping is needed.
    """
    (workdir / f"label_{idx:05d}.txt").write_text(cell.label, encoding="utf-8")
    strip = size + 2 * LABEL_PAD
    vf = (f"pad=iw:ih+{strip}:0:0:color=0x111111,"
          f"drawtext=fontfile={font_name}:textfile=label_{idx:05d}.txt:expansion=none:"
          f"x={LABEL_PAD}:y=h-{strip - LABEL_PAD}:fontsize={size}:fontcolor=0xebebeb")
    ffmpeg("-i", str(src.resolve()), "-vf", vf, f"cell_{idx:05d}.png", cwd=workdir)


def compose_ffmpeg(cells: Sequence[Cell], paths: dict[int, Path], cols: int, out: Path,
                   font_path: str | None, workdir: Path) -> None:
    """Fallback tiling without Pillow: drawtext labels + tile filter."""
    font = find_font(font_path)
    if font is None:
        raise SheetError("no font found for ffmpeg drawtext; install Pillow or pass --font")
    font_name = f"font{font.suffix.lower()}"
    shutil.copyfile(font, workdir / font_name)
    size = font_size_for(png_width(next(iter(paths.values()))))
    jobs = list(enumerate(cells))
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        list(pool.map(lambda job: label_cell(workdir, font_name, job[0], job[1], paths[job[1].frame], size),
                      jobs))
    cols, rows = grid_shape(len(cells), cols)
    quality = ["-q:v", "2"] if out.suffix.lower() in (".jpg", ".jpeg") else []
    ffmpeg("-framerate", "1", "-i", "cell_%05d.png",
           "-vf", f"tile={cols}x{rows}:margin={CELL_GAP}:padding={CELL_GAP}:color=0x111111",
           "-frames:v", "1", *quality, str(out.resolve()), cwd=workdir)


# ---------------------------------------------------------------- inputs


def parse_seconds(token: str) -> float:
    try:
        value = float(token)
    except ValueError as exc:
        raise SheetError(f"not a time in seconds: {token!r}") from exc
    if not math.isfinite(value) or value < 0:
        raise SheetError(f"invalid time: {token!r}")
    return value


def parse_times(text: str) -> list[float]:
    times = [parse_seconds(t) for t in text.replace(" ", ",").split(",") if t]
    if not times:
        raise SheetError("--times is empty")
    return times


def parse_strip(text: str) -> tuple[float, float]:
    parts = text.split(":")
    if len(parts) != 2:
        raise SheetError("--strip must look like START:END in seconds, e.g. 12.0:13.5")
    return parse_seconds(parts[0]), parse_seconds(parts[1])


def parse_crop(text: str, info: VideoInfo) -> tuple[int, int, int, int]:
    try:
        x, y, w, h = (int(v) for v in text.split(","))
    except ValueError as exc:
        raise SheetError("--crop must be four integers x,y,w,h") from exc
    if min(x, y) < 0 or w <= 0 or h <= 0 or x + w > info.width or y + h > info.height:
        raise SheetError(f"--crop {text} does not fit the {info.width}x{info.height} video")
    return x, y, w, h


def load_cuts(path: str) -> list[float]:
    """Cut times (every shot t0 after the first) from a resolved shots.json."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise SheetError(f"cannot read '{path}': {exc.strerror}") from exc
    except json.JSONDecodeError as exc:
        raise SheetError(f"'{path}' is not valid JSON: {exc}") from exc
    shots = doc.get("shots") if isinstance(doc, dict) else None
    if not isinstance(shots, list) or len(shots) < 2:
        raise SheetError(f"'{path}' needs a 'shots' list with at least two shots")
    cuts: list[float] = []
    for shot in shots[1:]:
        t0 = shot.get("t0") if isinstance(shot, dict) else None
        if not isinstance(t0, (int, float)) or isinstance(t0, bool) or not math.isfinite(t0):
            raise SheetError(f"'{path}': every shot needs a numeric t0 (run resolve_shots.py first)")
        cuts.append(float(t0))
    return cuts


def within_video(times: Sequence[float], info: VideoInfo, what: str) -> list[float]:
    """Drop times past the end of the video, with a warning on stderr."""
    end = float(info.n_frames / info.fps)
    kept = [t for t in times if t < end]
    if len(kept) < len(times):
        dropped = ", ".join(f"{t:g}" for t in times if t >= end)
        print(f"warning: skipping {what} past the video end ({end:.3f} s): {dropped}", file=sys.stderr)
    if not kept:
        raise SheetError(f"no {what} inside the video")
    return kept


def plan_cells(args: argparse.Namespace, info: VideoInfo) -> list[Cell]:
    if args.times:
        return plan_times(within_video(parse_times(args.times), info, "times"), info)
    if args.every is not None:
        return plan_every(args.every, info)
    if args.cuts:
        return plan_handoff(within_video(load_cuts(args.cuts), info, "cuts"), info)
    start, end = parse_strip(args.strip)
    return plan_strip(start, end, info)


# ---------------------------------------------------------------- CLI


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="contact_sheet.py",
        description="Tile frames of a rendered video into a labelled contact sheet (ffmpeg + optional Pillow).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  python contact_sheet.py render.mp4 --every 2.5 -o overview.jpg\n"
            "  python contact_sheet.py render.mp4 --times 12.4,31.0,47.25 --cols 3 -o picks.png\n"
            "  python contact_sheet.py render.mp4 --cuts shots.resolved.json -o handoff.png   # 4 cells per cut\n"
            "  python contact_sheet.py render.mp4 --strip 80.2:80.8 --crop 640,200,640,360 --width 0 -o lips.png\n\n"
            "labels read '<frame time>s f<frame index> [tag]'; handoff tags: cN -0.1s | cN out | cN in | cN +0.1s"
        ),
    )
    parser.add_argument("video", help="rendered video file")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--times", help="comma-separated times in seconds")
    mode.add_argument("--every", type=float, help="one frame every N seconds")
    mode.add_argument("--cuts", help="resolved shots.json; builds a handoff sheet around every cut")
    mode.add_argument("--strip", help="every frame in START:END (seconds)")
    parser.add_argument("-o", "--out", default="contact_sheet.png", help="output .png/.jpg (default: %(default)s)")
    parser.add_argument("--cols", type=int, default=DEFAULT_COLS, help="columns (default: %(default)s)")
    parser.add_argument("--width", type=int, default=DEFAULT_WIDTH,
                        help="approximate sheet width in px; 0 keeps native cell size (default: %(default)s)")
    parser.add_argument("--crop", help="x,y,w,h crop in source pixels (full-res detail)")
    parser.add_argument("--max-cells", type=int, default=DEFAULT_MAX_CELLS,
                        help="safety limit on the number of cells (default: %(default)s)")
    parser.add_argument("--font", help="TTF/OTF font for labels (default: Pillow's font, or a system font)")
    parser.add_argument("--no-pillow", action="store_true", help="force the ffmpeg drawtext + tile fallback")
    parser.add_argument("-v", "--verbose", action="store_true", help="list every cell")
    return parser


def cell_width_for(width: int, cols: int) -> int:
    if width <= 0:
        return 0
    cell = (width - CELL_GAP * (cols + 1)) // cols
    if cell < 2 * MIN_FONT:
        raise SheetError(f"--width {width} is too small for {cols} columns")
    return cell - cell % 2


def make_sheet(args: argparse.Namespace) -> tuple[Path, list[Cell], int]:
    """Plan, extract and tile; returns (output path, cells, columns)."""
    out = Path(args.out)
    if out.suffix.lower() not in OUTPUT_SUFFIXES:
        raise SheetError(f"output must end in one of {', '.join(OUTPUT_SUFFIXES)}")
    if args.cols < 1:
        raise SheetError("--cols must be >= 1")
    info = probe(Path(args.video))
    cells = plan_cells(args, info)
    if len(cells) > args.max_cells:
        raise SheetError(f"{len(cells)} cells exceed --max-cells {args.max_cells}")
    crop = parse_crop(args.crop, info) if args.crop else None
    cols, _ = grid_shape(len(cells), args.cols)
    vf = build_filter(crop, cell_width_for(args.width, cols))
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="contact_sheet_") as tmp:
        workdir = Path(tmp)
        paths = extract_frames(info, [c.frame for c in cells], vf, workdir)
        if HAVE_PIL and not args.no_pillow:
            compose_pillow(cells, paths, cols, out, args.font)
        else:
            compose_ffmpeg(cells, paths, cols, out, args.font, workdir)
    return out, cells, cols


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def main(argv: Sequence[str] | None = None) -> int:
    configure_stdio()
    args = build_parser().parse_args(argv)
    try:
        out, cells, cols = make_sheet(args)
    except (SheetError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    rows = grid_shape(len(cells), cols)[1]
    print(f"wrote {out}: {len(cells)} cells ({cols}x{rows})")
    if args.verbose:
        for cell in cells:
            print(f"  {cell.label}")
    return 0


if __name__ == "__main__":
    sys.exit(main())



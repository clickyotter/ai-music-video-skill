# Scripts

<!-- Modified for the model-neutral code-only adaptation; see ../LOCAL-ADAPTATION.md. -->

The default workflow uses local code and provided song/lyric data, without a Claude API or media-generation service.
`align_lyrics.py` is OPTIONAL neural inference, not a pure signal-processing prerequisite.
With trusted word timings, use them directly. With LRC only, display whole lines; `make_approx.py`
still spreads words evenly with `precision: approx` and `conf: 0`.
Missing precise timings must not silently trigger a model download.

Python >= 3.9 and ffmpeg >= 5.1 (with ffprobe) on PATH. Install everything with `pip install -r requirements.txt`, or run one script with its inline (PEP 723) dependencies: `uv run <script>.py --help`. Scripts import helpers from each other, so keep them in one folder. All times are seconds on the gapless decode of the final mix.

| Stage | Script |
|---|---|
| Timing | `make_approx.py`, `check_timebase.py`, `fit_beat_grid.py`, `align_lyrics.py` |
| Edit | `resolve_shots.py`, `validate_shots.py`, `cut_stats.py`, `contact_sheet.py` |
| Lip-sync | `avsync_check.py` |

Contents: [Timing tools](#timing-tools-timebase-beat-grid-lyric-alignment) · [Edit tools](#edit-tools-resolve-validate-measure-look) · [avsync_check.py](#avsync_checkpy-lip-sync-divergence-checker)

## Timing tools: timebase, beat grid, lyric alignment

Four CLI tools that produce the timing data contracts of this skill
(`assets/schemas/audio.schema.json`, `assets/schemas/lyrics.schema.json`).

**Timebase rule.** Every time in `audio.json` / `lyrics.json` is seconds on the
*gapless decode of the final mix*. All tools decode with `ffmpeg -nostdin`, which
removes MP3/AAC encoder delay and padding. Stems must be on the same timebase:
check them first with `check_timebase.py`.

Recommended order:

```text
check_timebase.py   -> are the stems aligned with the mix? (fix them if not)
make_approx.py      -> lyrics.approx.json + audio.approx.json (animation can start)
fit_beat_grid.py    -> audio.json (beat grid, downbeats, kick/snare onsets)
provided timings   -> lyrics.json (retain the actual precision; use line display for LRC)
# OPTIONAL, explicitly requested only:
align_lyrics.py     -> lyrics.json (MMS_FA neural inference; may download weights)
```

All scripts carry PEP 723 metadata, so `uv run scripts/<tool>.py ...` installs
their dependencies. They need `ffmpeg` on `PATH`, print English messages, exit
with status 1 on bad input, and write UTF-8 JSON.

| Script | Required packages | Optional |
|---|---|---|
| `check_timebase.py` | numpy, scipy, soundfile, librosa | - |
| `fit_beat_grid.py` | numpy, scipy, soundfile, librosa | matplotlib (`--plot`) |
| `make_approx.py` | numpy, soundfile (only for `--audio`) | - |
| `align_lyrics.py` | numpy, scipy, soundfile, librosa, **torch, torchaudio** | pypinyin (Chinese), matplotlib (`--qa`) |

`fit_beat_grid.py`, `make_approx.py` and `align_lyrics.py` import helpers from
`check_timebase.py` / `make_approx.py`, so keep the scripts in one folder.

---

### check_timebase.py

Cross-correlates each stem (and the sum of all stems) with the mix and reports the
offset. **Offset > 0 means the stem is late**; the fix is to drop that many samples
from its start. Motivation: in pdoom-video the Demucs stems were separated from an
MP3 decode that kept the LAME encoder delay and were 23 ms (1015 samples at
44.1 kHz) late.

```bash
check_timebase.py --mix song.mp3 --stem stems/vocals.wav --stem stems/drums.wav
check_timebase.py --mix song.mp3 --stem vocals.wav --write-fixed stems_fixed/ --json timebase.json
check_timebase.py --mix song.wav --stem suno_vocals.mp3 --method envelope
```

- `--method waveform` (default): windowed (20 s) FFT cross-correlation of the raw
  waveforms, peak refined by parabolic interpolation (sub-sample). Right for
  separated stems, which are additive parts of the mix.
- `--method envelope`: the same on a spectral-flux onset envelope (1.45 ms frames).
  Use it when the stem is a different render and not sample-identical.
- The JSON report (stdout, and `--json PATH`) has `offset_samples`, `offset_ms`,
  `corr` (normalized correlation), per-window offsets and a verdict
  (`aligned` / `offset` / `weak`). A per-window spread > 1 ms means drift
  (sample-rate mismatch), which a constant shift cannot fix.
- `--write-fixed DIR` writes corrected float WAVs (native rate and channels,
  trimmed/padded to the mix length); `--common-offset` applies the sum-of-stems
  offset to every stem (Demucs stems share one offset).

### fit_beat_grid.py

```bash
fit_beat_grid.py song.mp3 --drums stems/drums.wav --out audio.json --plot grid.png
fit_beat_grid.py song.mp3 --drums drums.wav --bpm-range 120 140 --tempo-model curve --out audio.json
fit_beat_grid.py song.mp3 --out audio.json --downbeat-offset 1
fit_beat_grid.py song.mp3 --drums drums.wav --sections audio.approx.json --out audio.json
```

**constant** (default; adapted from pdoom-video `analyze.py`): brute-force period x
phase search on a log-compressed mel spectral-flux onset envelope (mix and drum
stem, each divided by its 99th percentile, 2.9 ms frames). A grid is scored by the
envelope on the grid minus the envelope half-way between grid points; the second
term settles the half/double-tempo tie that a plain "mean on the grid" score has.
Coarse search (tolerance 25 ms, period steps small enough for the whole song), fine
search, then a robust linear fit of kick-attack residuals corrects phase and period
(kick = < 120 Hz band, attack = half-energy crossing of a 10 ms energy envelope).
The drum stem's offset against the mix is measured and removed first
(`--drums-offset-ms auto`, recorded as `fit.stem_offset_ms`).

**curve**: for songs that speed up or drift (a real case went from 131.5 to
133.9 BPM). Windowed (15 s) tempo estimates seed librosa's dynamic-programming beat
tracker on the same envelope; tracked beats are numbered (skips tolerated), a
robust least-squares cubic B-spline beat index -> time is fitted (knot every
`--knot-beats`, default 32), and the kick residuals fix the phase. Beyond the
tracked range the grid is extended with the end periods. `tempo_curve` lists
`[time, bpm]` per bar.

Diagnostics in `fit`:

- `phase_drift_ms`: largest per-15 s-window median kick residual. With the constant
  model > 10 ms produces a warning to try `--tempo-model curve`; so does a > 1 %
  spread of the windowed tempo estimates (`local_bpm`).
- `alternatives`: half and double tempo with their score relative to the chosen
  one and whether they are inside `--bpm-range`. The search only picks tempos
  inside the range; narrow it when the octave is wrong. An in-range alternative
  scoring > 0.9 triggers a warning.
- `downbeat`: guessed bar phase. Snare-on-2-and-4 fixes it up to half a bar; the
  half-bar choice uses kick-on-1 counts and is weak evidence (`confidence`
  none / low / medium / high). **Verify by ear** against chord changes and lyric
  phrasing, then pass `--downbeat-offset N` (index of the first downbeat in
  `beats`).
- `onsets.kick` / `onsets.snare`: `[time, strength]` events for animation.
- `sections`: the grid fit does not detect sections. `--sections FILE` copies the
  `sections` list of another JSON file (normally `audio.approx.json` from
  `make_approx.py`, one span per lyric section) into the output; without it
  `audio.json` has no sections and `cut_stats.py` skips its per-section table.

### make_approx.py

Lets animation start before alignment. Lyrics format (shared with
`align_lyrics.py`): one lyric line per line, blank line = section break, optional
`[Section]` header lines. Words split on whitespace; a CJK line without spaces is
one word per character (write spaces between CJK words to keep them grouped, each
character then becomes a `syl` unit when aligned).

```bash
make_approx.py --lyrics lyrics.txt --lrc song.lrc --audio song.mp3 --bpm 132
make_approx.py --lyrics lyrics.txt --line-times times.txt --duration 185.2 --bpm 88 --beat-offset 0.42
make_approx.py --lyrics lyrics.txt --duration 185.2 --bpm 132      # even spread, flagged
```

- `--lrc`: `[mm:ss.xx]` lines matched to lyric lines in order (counts must match);
  `[offset:]` is applied, an empty timed line ends the previous line, enhanced
  `<mm:ss.xx>` word tags are ignored.
- `--line-times`: one `start` or `start end` per lyric line (seconds or `m:ss.xx`).
- Neither: lines are spread evenly over the song on whole bars, a section break
  takes one slot; `approx_source` and `notes` say `EVEN SPREAD`.
- Open line ends become `min(next start - 50 ms, start + 0.8 s x words)`.
- Words are spread evenly inside each line, `conf` 0, `precision` "approx".
- With `--bpm`, `audio.approx.json` gets a constant placeholder grid
  (`tempo_model` "approx") and one section span per lyric section.

### align_lyrics.py

A lightweight word-level forced aligner (adapted from pdoom-video
`ctcalign.py` / `pron.py` / `ctc_emissions.py`).

```bash
uv run --with torch --with torchaudio --with librosa --with soundfile python align_lyrics.py \
    --lyrics lyrics.txt --vocals stems/vocals.wav --mix song.mp3 \
    --approx lyrics.approx.json --pron pron.json --audio-json audio.json --qa qa/ --out lyrics.json
align_lyrics.py --lyrics lyrics.txt --pron pron.json --dry-run     # tokenization only, no torch
```

1. **Emissions**: torchaudio `MMS_FA` (multilingual character CTC model trained for
   forced alignment, ~1.2 GB download on first use), 20 ms frames, computed in
   30 s chunks with 3 s context per side and stitched. `--vocals` (a vocal stem)
   is strongly recommended; with `--mix` as well, the stem's offset against the mix
   is measured and removed.
2. **Text -> spoken units**: a pronunciation map (`--pron`, JSON
   `{"AGI": ["ay", "gee", "i"], "P(doom)": ["pee", "doom"], "2": ["two"]}`) gives
   one unit per list entry; Chinese uses pypinyin (tone-less, one unit per
   character, phrase context kept); everything else becomes lower-case a-z and
   apostrophes (accents stripped, hyphenated words split). Every unit is one `syl`
   pair when a word has several. Japanese / Korean are **not** romanized
   automatically: the tool stops and asks for a pronunciation map covering every
   word. Digits and symbols also need map entries.
3. **Alignment**: one constrained CTC Viterbi pass over the whole song (numpy). A
   garbage "star" token sits between lines; its score is the best class
   log-probability minus `--star-margin` (default 1.5), so ad-libs, backing vocals
   and solos are absorbed instead of stretching lyric words (torchaudio's
   `MMS_FA.get_model(with_star=True)` has a learned star output, but this tool
   uses the explicit garbage column from pdoom-video, which is tunable and works
   with any emission source). `--approx lyrics.approx.json` confines every line to
   its window +- `--window-margin` (default 2 s).
4. **Refinement** (`--refine ends`, default): CTC marks where characters are
   recognised, so held notes end early; each word end is extended while the vocal
   stays within 15 dB of the word's level, up to the next word. Starts are not
   moved.
5. **Output**: `lyrics.json` with `conf` = mean frame posterior of the word's
   characters, `precision` "syllable" when any word has `syl`, `extras` = loud
   vocal passages the path gave to the star token, `review` = words with
   conf < 0.3, `aligner` settings and `notes`. `--qa DIR` writes one PNG per line:
   vocal spectrogram, word / syllable boundaries with conf, and the beat / eighth
   grid from `--audio-json`.

#### The heavier pipeline (documented, not implemented)

pdoom-video reached hand-checked quality with more machinery; add these when the
QA plots show systematic errors:

- Two acoustic models (MMS_FA + wav2vec2 LV60K) on several vocal sources (stem mono,
  left, right, karaoke-lead stem), fused as a probability mixture; the
  disagreement between them becomes part of the confidence.
- Whisper word timestamps as an independent cross-check (fuzzy sequence match to
  the lyric tokens).
- Signal rules for word starts on a 5 ms vocal-feature grid (RMS, pitch, spectral
  flux, sibilance): *rest-onset* (voice re-enters after >= 50 ms of silence, CTC is
  late on held vowels), *onset-snap* (legato starts snap to the strongest flux
  peak just before the CTC start), *fricative* (s/sh/ch/f/z starts move back to
  where the 4-10.5 kHz vs 90-1500 Hz sibilance ratio starts to rise).
- Manual anchors (per-sub-word time windows in the Viterbi) and a final table of
  hand fixes with a reason (`fixed` in the schema) for the few spots nothing
  automatic gets right (lead buried under a backing pad, one long note carrying
  two words).

### What was tested (and what was not)

Tests: `tests/test_check_timebase.py`, `test_fit_beat_grid.py`,
`test_make_approx.py`, `test_align_lyrics.py` (synthetic audio only, helpers in
`tests/_timing_helpers.py`; about 10 s without the optional model, about 25 s with it).

- `check_timebase.py`: a synthetic 1015-sample (23.0 ms) late stem is measured
  within +-1 ms (waveform method; envelope method within +-2 ms on a 10 ms
  shift); `--write-fixed` output re-checks as aligned (< 0.2 ms); an MP3 of the
  mix encoded with ffmpeg/LAME decodes gaplessly (offset < 1 ms vs its WAV source).
- `fit_beat_grid.py`: synthetic kick/snare/hat tracks at 88 and 132.007 BPM with
  arbitrary first-beat offsets: period error < 0.05 %, every beat within 3 ms
  (observed ~1.5 ms systematic bias from the kick-attack definition); a 23 ms
  late drum stem is detected and corrected; mix-only input; a 126 -> 134 BPM ramp:
  the constant model warns, the curve model keeps every beat within 10 ms
  (observed ~2 ms); an unaccented click track at 88 BPM with range 70-180 picks
  88 (176 reported as an alternative), with range 150-200 picks 176 (88 reported,
  out of range); downbeat parity from the backbeat, exact downbeat when the kick
  is only on beat 1, `--downbeat-offset` override; schema validation.
- `make_approx.py`: lyrics parsing (sections, breaks, CJK splitting), LRC with
  `[offset:]` and end markers, line-times files, even spreading on bars,
  duration from audio, error exits, schema validation.
- `align_lyrics.py`: text normalization, pronunciation maps, Chinese units (fake
  pinyin function; real pypinyin when installed), Japanese / digits error paths,
  chunk planning and stitching (bit-exact against a single pass), Viterbi with
  the star token and line windows (synthetic emissions), unit spans -> words /
  `syl`, end refinement, extras, the full CLI with a fake model, schema validation.
- **Real model**: with torch 2.14 / torchaudio 2.11 (CPU) the MMS_FA path was run
  on Windows SAPI text-to-speech (this is `test_real_mms_fa_on_sapi_speech`, which
  skips without torch or off Windows). English, 13 words: median start error
  30 ms against SAPI's word-boundary events (max 135 ms, on "I" after a sentence
  pause, where the SAPI mark itself sits early). Chinese (Huihui voice, 12
  characters via pypinyin): every character start within 45 ms of the SAPI marks.

Not tested: **sung vocals** (the aligner has only seen synthetic speech here;
expect late starts on held vowels and trouble under backing vocals, which is what
the QA plots and `review` list are for), real Demucs stems, real songs for the
beat grid (live drummers, swing, tempo changes inside a bar, songs without
drums), meters other than 4/4 for the downbeat guess, Japanese / Korean with a
real pronunciation map, GPU / MPS devices.

### Attribution

Grid fitting, the CTC garbage-token alignment and the pronunciation-map idea are
adapted from [mexicat/pdoom-video](https://github.com/mexicat/pdoom-video)
`analysis/` (MIT License).

## Edit tools: resolve, validate, measure, look

Four CLI tools for the edit (`shots.json`). All times are seconds on the song timebase. Python >= 3.9. The three data tools use only the standard library. `contact_sheet.py` needs ffmpeg/ffprobe on PATH and uses Pillow when it is installed.

`validate_shots.py` imports helpers from `cut_stats.py`, so keep the two files in the same folder.

| Script | Input | Output | Deps |
|---|---|---|---|
| `resolve_shots.py` | shots.json (with anchors), lyrics.json, audio.json | resolved shots.json | stdlib |
| `validate_shots.py` | resolved shots.json [+ lyrics, audio] | findings (text + JSON), exit 1 on errors | stdlib |
| `cut_stats.py` | resolved shots.json or cuts.txt, audio.json [+ lyrics] | statistics (table + JSON) | stdlib |
| `contact_sheet.py` | rendered video [+ resolved shots.json] | PNG/JPG sheet | ffmpeg; Pillow optional |

Typical loop after every new alignment or beat-grid fit:

```bash
python resolve_shots.py  --shots shots.json --lyrics lyrics.json --audio audio.json --out shots.resolved.json
python validate_shots.py --shots shots.resolved.json --lyrics lyrics.json --audio audio.json
python cut_stats.py      --shots shots.resolved.json --audio audio.json --lyrics lyrics.json
python contact_sheet.py  render.mp4 --cuts shots.resolved.json -o handoff.png
```

### resolve_shots.py: write the edit as rules

The edit is written as rules, not frozen seconds, so a new alignment re-times the whole video. For every shot with an `anchor`, the script computes `t0`. Every shot then gets `t1` = the next shot's `t0`, and the last shot ends at `duration`. Shots without an anchor keep their `t0`. The `reads` of a moved shot shift with it. Re-running the script on its own output gives the same file.

| `rule` | t0 | Needs |
|---|---|---|
| `beat_before_first_word` | last grid point at or before the first word's start + `tol` (default 0.02 s). The cut never lands after the word starts (this is how `cut()` in timeline.ts of mexicat/pdoom-video works) | `line`/`lyric`; optional `grid`: `beat` (default), `eighth`, `downbeat` |
| `downbeat_after_line_end` | the downbeat nearest to the line's end | `line`/`lyric`; audio `downbeats` |
| `word_start` | start of one word in the line | `line`/`lyric` + `word` (index, negative from end, or text) |
| `beat` | `audio.beats[beat]`; a fractional index interpolates (12.5 = the off-beat eighth) | `beat` |
| `downbeat` | `audio.downbeats[bar]` | `bar` |

Every rule also takes `offset` (seconds, may be negative).

`downbeat_after_line_end` takes the *nearest* downbeat, as PV's `after()` does, so it can land before the line's end, even before its last word. Check `validate_shots.py` and the hand-off sheet, or use `offset`.

The first shot must start at 0 (`validate_shots.py` reports `gap_start` otherwise). Give it a plain `t0: 0` and no anchor: an anchor such as `{"rule": "beat", "beat": 0}` puts it on the first beat, which is rarely at 0 s.

A line is found by `line` (the lyric `i`) or by `lyric`, a case-insensitive substring. An ambiguous `lyric` is an error unless `nth` (1-based) picks one match. The same goes for `word` text, with `word_nth`. Missing data (no lyrics, no downbeats, index out of range, anchors that put shots out of order) is an error that names the shot.

```json
{"id": "s07", "anchor": {"rule": "beat_before_first_word", "lyric": "falling", "nth": 2}, "out": "hard cut"}
```

`shots.schema.json` lists every anchor key above; `word` may be a string or an integer index.

The inputs are the other tools' outputs as they are: `lyrics.json` from `align_lyrics.py` or `lyrics.approx.json` from `make_approx.py`, and `audio.json` from `fit_beat_grid.py` or `audio.approx.json`.

### validate_shots.py: hard checks and warnings

```bash
python validate_shots.py --shots s.json [--lyrics l.json] [--audio a.json] [--fps 24] [--strict] [--json report.json]
```

Each check is a pure function that returns findings `{code, level, shot, message[, data]}`. Tolerance is 1 frame (`--fps`). Exit status is 1 on errors, or on warnings with `--strict`. `--json -` prints the JSON report to stdout and the summary to stderr.

| Code | Level | Check |
|---|---|---|
| `schema`, `duplicate_id` | error | duration, shots, id, numeric t0/t1 (timing checks are skipped if these fail) |
| `gap_start`, `gap`, `overlap`, `unsorted`, `empty_shot`, `coverage_end` | error | shots are sorted and contiguous and cover 0..duration |
| `out_missing` | error | every shot has a non-empty `out` |
| `read_outside`, `read_overlap`, `read_schema` | error | reads lie inside [t0, t1] and do not overlap |
| `read_short`, `reads_full` | warning | a read is shorter than `--min-read` (0.5 s), or reads fill more than `--read-fill-max` (90%) of the shot |
| `cut_in_word` | error (warning when the lyrics have `precision: approx`) | word.start + `--word-start-tol` (0.02) < cut < word.end − `--word-end-tol` (0.08) |
| `line_uncovered` | warning | a lyric line appears in no shot's `lines` or `type[].line` |
| `grid` / `grid_low` | info / warning | share of cuts within ±1 frame of the eighth-note grid; the warning is opt-in with `--grid-min 0.6` (style-dependent) |
| `lead_on_screen` / `lead_budget` | info / warning | time with `lead_on_screen: true`, compared with `budget.lead_on_screen_min` |
| `video` / `video_seconds_budget`, `video_clips_budget` | info / error | generated seconds and clip count (from `clips`, or from `source: video` shots) compared with the budget |
| `plate_reuse` | warning | shots per plate > `budget.max_shots_per_plate` |
| `shared_first_frame` | warning | two clips share a `first_frame` |
| `same_transition_repeated` | warning | the same `out` technique on `--repeat` (3) consecutive shots; plain hard cuts are exempt |
| `unknown_clip`, `unknown_plate`, `duration_mismatch` | warning | broken references; the shots duration differs from the audio duration |

The "technique" of an `out` is its head: "match cut on the ring" → `match cut`, "whip pan to chorus" → `whip pan`.

### cut_stats.py: measure, do not trust the notes

One project's notes said "cuts on downbeats". Measured, 7 of 21 were. This tool recomputes the facts from data:

```bash
python cut_stats.py --shots shots.resolved.json --audio audio.json [--lyrics lyrics.json] [--fps 24] [--json stats.json]
python cut_stats.py --cuts cuts.txt --audio audio.json        # times in s or m:ss.fff; '#' comments
```

It reports:

* The share of cuts within ±1 frame of a beat, an eighth and a downbeat, plus each cut's signed offset in ms.
* Shot length in seconds and in beats (min / median / mean / max), overall and per `audio.sections`. A shot belongs to the section that contains its midpoint.
* With lyrics, the lead of each cut before the first word of the next line. Only cuts within `--lead-window` (1 s) before a line count. Negative values are late cuts.
* With shots, a count of each transition technique.

### contact_sheet.py: look at the render

```bash
python contact_sheet.py render.mp4 --every 2.5 -o overview.jpg
python contact_sheet.py render.mp4 --times 12.4,31.0 --cols 2 -o picks.png
python contact_sheet.py render.mp4 --cuts shots.resolved.json -o handoff.png
python contact_sheet.py render.mp4 --strip 80.2:80.8 --crop 640,200,640,360 --width 0 -o lips.png
```

* The frame shown at time t is `floor(t * fps)`.
* The handoff sheet (`--cuts`) shows 4 cells per cut: t − 0.1 s, the last frame of the outgoing shot, the first frame of the incoming shot, and t + 0.1 s.
* Labels read `<frame time>s f<frame index> [tag]`.
* `--width` is the approximate sheet width (cells are scaled to fit). `--width 0` keeps native size, which suits `--crop` detail work. `--max-cells` (300) guards `--strip`.
* Extraction is frame-accurate and batched. Nearby frames are grouped into runs. Each run is one `ffmpeg -nostdin -ss <half a frame before> -i video -fps_mode passthrough -frames:v N` call, and ffmpeg drops the frames before the seek point. `-fps_mode passthrough` (ffmpeg 5.1 or newer) matters: with the default constant-rate output, a file with an audio track got a duplicated first frame per run, so every later cell was one frame early. Runs are extracted in parallel.
* Tiling uses Pillow when it is installed. Otherwise, or with `--no-pillow`, it uses ffmpeg `pad` + `drawtext` + `tile`. That path needs a font file (a system font is found automatically, or pass `--font`).
* Times or cuts past the end of the video are skipped with a warning.

Limitations: assumes a constant frame rate (`r_frame_rate`). Variable-frame-rate files should be re-encoded to CFR first. Only the first video stream is used.

## `avsync_check.py`: lip-sync divergence checker

> **Works only for video models that generate the clip's own audio track** from a
> reference audio (for example Seedance in reference-audio mode). Post-hoc lip-sync
> tools output a track that *is* your input audio, so the two tracks always match.
> For those tools the checker always reports `IN_SYNC` and tells you nothing about
> the mouth.

An audio-conditioned video model copies the reference vocal into the clip's own
soundtrack, and the mouth follows that generated track. While the track still
matches the reference vocal, the mouth is in sync. The point where the two
diverge is where lip-sync starts to drift. The script finds that point and snaps
it back to the last eighth note at or before it. The snapped time is the
suggested cut.

### Install / run

```bash
# with uv (reads the PEP 723 header: numpy>=1.22, librosa>=0.10, soundfile>=0.12)
uv run scripts/avsync_check.py --clip take.mp4 --ref window.wav --t0 80.44 --bpm 132 --beat0 0.12
# diagnostic plot needs matplotlib as well
uv run --with matplotlib scripts/avsync_check.py --clip take.mp4 --ref window.wav --plot diag.png
# or plain pip
pip install numpy librosa soundfile matplotlib
python scripts/avsync_check.py --clip take.mp4 --song stems_fixed/vocals.wav --t0 80.44 --beatmap audio.json
```

The script needs Python 3.9 or newer and `ffmpeg` on `PATH`.

### Options

| flag | meaning |
|---|---|
| `--clip` | the generated video (with its audio track), or that audio |
| `--ref` | the reference window exactly as submitted to the model, *or* |
| `--song` | the whole vocal stem (recommended) or mix; the script cuts the window at `--t0`. Use a stem on the mix timebase (`check_timebase.py --write-fixed`): a 23 ms late stem shifts `lag_ms` and `cut_clip_s` by about 23 ms |
| `--t0` | start of the reference window in the song, in seconds. Required with `--song` and with any grid |
| `--beatmap` | JSON file `{"beats": [song seconds, ...]}`, for example `audio.json` from `fit_beat_grid.py` as it is; beats are sorted, at least 2 required |
| `--bpm`, `--beat0` | a constant-tempo grid instead of a beatmap. `--beat0` is the first beat in song seconds. Cannot be combined with `--beatmap` |
| `--thr` | manual similarity threshold in (0, 1). The default is the null p90 + 0.12, clamped to 0.55–0.85 |
| `--plot` | write a diagnostic PNG |
| `--exit-code` | return an exit code that reflects the verdict (see below) |

Use an isolated vocal stem as the reference whenever you can. Word-gap detection
relies on the silence between words.

### Output (stdout, one ASCII-only JSON object, `schema_version` 1)

| field | type | meaning |
|---|---|---|
| `schema_version` | int | `1` |
| `tool_version` | str | script version |
| `clip` | str | `--clip` as given (non-ASCII is `\u` escaped) |
| `clip_len_s` | float | clip duration |
| `song_t0` | float \| null | `--t0` |
| `lag_ms` | float | global lag; positive means the clip is later than the reference |
| `lag_peak` | float | onset cross-correlation peak; below 0.15 is weak |
| `null_p90`, `threshold` | float | null-hypothesis p90 similarity, and the threshold actually used |
| `verdict` | str | `IN_SYNC`, `DIVERGES`, or `UNVERIFIED_TAIL` (the reference ends before the clip does) |
| `in_sync_until_s` | float | clip seconds known to be in sync |
| `verified_until_s` | float | clip seconds covered by the reference |
| `voiced_fraction` | float | share of covered frames where the reference is voiced |
| `sync_ratio_of_voiced` | float | in-sync voiced frames divided by all checked voiced frames |
| `drift` | object \| null | `{median_abs_ms, p95_abs_ms, slope_ms_per_s}` of the local offset inside the in-sync part |
| `cut_clip_s`, `cut_song_s` | float \| null | suggested cut in clip and song seconds, snapped to the last eighth note at or before the divergence point. `cut_clip_s <= in_sync_until_s` always holds. `cut_song_s` is null without `--t0` |
| `warnings` | list | `{"code", "message"}` objects; see the codes below |

Warning codes:

- `LAG_AT_BOUND`: the lag hit ±1 s, so `--t0` is probably wrong.
- `WEAK_LAG_PEAK`: the alignment is unreliable.
- `REF_LOOKS_LIKE_MIX`: the reference is voiced almost throughout, which usually means a full mix. Use a stem.
- `UNVERIFIED_TAIL`: the end of the clip is not covered by the reference.
- `DRIFT_HIGH`: the local offset p95 is above 45 ms.
- `NO_GRID_BEFORE_CUT`: there is no grid point inside the clip before the divergence.

Errors go to stderr as `avsync_check: error: ...`, UTF-8 encoded.

### Exit codes

| code | meaning |
|---|---|
| 0 | success, whatever the verdict (default, so `cmd && next` chains keep working) |
| 0 / 3 / 4 | with `--exit-code`: `IN_SYNC` / `DIVERGES` / `UNVERIFIED_TAIL` |
| 1 | error: missing file, no audio stream, silent audio, bad beatmap, invalid value, ffmpeg missing or failing |
| 2 | usage error from argparse |

### Library use

`analyse_arrays(clip, ref, Options(...))` takes 16 kHz mono float arrays and does no
file or process I/O. It returns an `Analysis`: call `.report()` for the JSON
fields, or pass the whole `Analysis` to `render_plot(path, analysis, title)`.

### Limitations

- The script uses only the first audio stream and downmixes stereo to mono. A
  phase-inverted stereo pair cancels to silence and is reported as an error.
- The thresholds were calibrated on synthetic signals only, not on a corpus of
  real generated clips. Check a few results by eye before relying on it.
- A full-mix reference defeats word-gap detection. A warning is emitted, but
  divergence inside continuous backing may still be missed or come late.
- The global lag search covers ±1 s. A window start more than 1 s off fails.
- When a divergence is detected, its start is backtracked over every preceding
  frame below the threshold. This includes unvoiced word gaps and has no bound,
  so the cut errs early (conservative) rather than late.
- It compares audio tracks only. It never looks at the picture.

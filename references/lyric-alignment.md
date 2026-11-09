# Lyric alignment and audio analysis

Everything downstream — karaoke, cuts, hits, lip-sync checks — stands on this data. The heavy pipeline below is distilled from a reference analysis pipeline (156.6 s song, 46 lines, 227 words, 17 hand fixes). Parameters were tuned on that one song: treat them as starting points.

Contents: 0. Pick a precision tier · 1. Approx data first · 2. Timebase · 3. Stems · 4. Word alignment (light / heavy) · 5. Non-English and CJK lyrics · 6. QA and hand fixes · 7. Beat grid, downbeats, sections, events · 8. What to compute · 9. Schemas and runtime API · 10. Acceptance

<!-- Modified: no mandatory acoustic-model dependency; see ../LOCAL-ADAPTATION.md. -->

Read `runtime-compatibility.md` first. Default to provided timings or line-level display.
The MMS_FA, Whisper and stem-separation methods below are optional model-based techniques, not prerequisites.
Do not download weights or install inference packages without an explicit request for that capability.

## 0. Pick a precision tier

| Tier | Good for | How |
|---|---|---|
| Line | line-level lyric display | provided/checked LRC or manual line times; do not use spread words as measured word timing |
| Word | precise word captions and cuts | trusted provided word timestamps; optionally explicit MMS_FA alignment + QA |
| Syllable | karaoke wipes, per-letter hits on acronyms, held-note effects | trusted supplied syllable times; optionally requested acoustic alignment and manual QA; a pronunciation map alone supplies no timings |

Line-level times are not word times: ROUTE-C measured its line-level approximation (words placed by character count inside each line) against the final alignment — median error 245 ms, p90 603 ms, max 1.55 s.

## 1. Approx data first

Write `lyrics.approx.json` and `audio.approx.json` with the same schema (line times, words placed inside lines, `conf: 0`, a guessed tempo) using `make_approx.py`. These are preview data. In the project's own renderer, prefer checked timing files when available and explicitly label any fallback to estimates. No loader or the helper APIs below are bundled with this skill. **Scene code looks times up by lyric content** (a project may implement `ly.get('sudden drop').words[3].start` or `findWords('P(doom)')`) and reports missing data; exact timings can then retime the scene without editing each cut. ROUTE-C's guessed tempo was 129.2 vs a measured 132.007 BPM (2.1%): about 3 s of drift by 150 s.

## 2. Timebase

- One timebase for the whole project: the gapless decode of the final mix (ffmpeg, libsndfile and browsers agree on it).
- Stem separators may decode without removing the encoder delay. ROUTE-C's Demucs stems were 1015 samples (23 ms) **late** against the mix; aligning on them makes every word time late, so highlights trail the voice by 1–2 frames at 60 fps. Cross-correlate every stem against the mix before use and trim the offset (`check_timebase.py`). A karaoke lead-vocal model run directly on the mix file needed no offset.
- The same applies to lip-sync checks: `--t0` and the beat map must share the vocal stem's timebase.

## 3. Stems

- A 4-stem separator (Demucs `htdemucs_ft`) for vocals, drums, bass, other.
- A karaoke/lead-vocal model (e.g. audio-separator's mel-band-roformer karaoke) for passages where backing pads bury the lead.
- Double-tracked choruses: use left and right channels as separate sources; each is closer to a single voice.

## 4. Word alignment

### Light tier (default)

`scripts/align_lyrics.py`: torchaudio MMS_FA emissions in overlapping chunks, a CTC Viterbi with a star token between lines (optionally inside `--approx` line windows), a pronunciation map for acronyms and odd words, word ends extended while the voice holds, per-word confidence and a review list of low-confidence words, QA plots (`--qa`; pass `--audio-json` to draw the eighth-note grid). Tested on synthetic speech only (see `scripts/README.md`), not yet on sung vocals. Its performance on real singing is not established by those tests; consider the heavy tier only if explicitly requested for dense double-tracking, heavy backing vocals or when QA shows systematic late starts.

Pronunciation map: display word → spoken sub-words, e.g. `AGI → ay gee i`, `P(doom) → pee doom`, `RLHF → are el aitch eff`; split hyphenated compounds. **Each sub-word is a timing unit**, so alignment also yields `syl` (letters of an acronym, parts of a compound) to drive per-letter animation. Keep the same spelling as in the song-generation lyrics.

### Heavy tier (ROUTE-C)

- **Emissions**: two character-level CTC models — torchaudio `MMS_FA` (trained for alignment) and `WAV2VEC2_ASR_LARGE_LV60K_960H` — mapped to a shared alphabet (blank + a–z + ') and renormalised; 16 kHz, 20 ms frames; 20 s chunks with 3 s context on each side.
- **Fusion**: 2 models × 3 sources (vocal mono, left, right) mixed in the log domain (`logaddexp`, minus log 6). Other combinations (single model, single channel, lead-vocal stem) are kept as independent checks for confidence.
- **One global Viterbi** over the whole song, not line by line. Between lines (and at both ends) a "garbage" star token scores each frame as the best character log-probability − 1.5; it absorbs ad-libs, backing vocals and instrumental tails, and loses whenever the lyric really matches. Optional constraints: time windows for a sub-word or a whole line.
- **Signal refinements** on 5 ms vocal features (RMS dB, pYIN f0 70–1000 Hz, log-mel spectral flux, > 2.5 kHz energy, a 4–10.5 kHz vs 90–1500 Hz "sibilance ratio"), per unit:
  1. *Rest onset*: ≥ 50 ms of silence before the unit and the voice re-enters > 40 ms before CTC's first character → move the start to the re-entry (CTC starts late on long vowels). Voiced = median-filtered RMS above −48 dB and within 27 dB of the ±0.75 s local maximum.
  2. *Onset snap*: otherwise take the strongest flux peak in a window before the CTC start (0.25 s for vowel-initial, 0.12 s for consonant-initial; not before the previous unit's end − 60 ms), distance-weighted (linear decay to 0.4 beyond 60 ms), skipping peaks followed by sibilance (the previous word's tail consonant); apply only if it moves > 20 ms; land 10 ms before the peak.
  3. *Fricative*: for s, sh, ch, z, f, th (not voiced th), j, h, soft c and x, CTC places the consonant at the end of the hiss → move back to where the sibilance ratio rises (peak ≥ 8 dB over baseline; start = where it crosses the baseline–peak midpoint; search [CTC − 0.15, + 0.06] s).
  Then enforce monotonic starts (≥ 30 ms apart). Word ends: legato → the next word's start; otherwise when the voice falls 15 dB below the word's 90th-percentile level for ≥ 60 ms. Keep held notes at full length.
- **Cross-check with Whisper** word timestamps (`word_timestamps=True`, `condition_on_previous_text=False`, `temperature=0`, `initial_prompt` listing the song's proper nouns; run with and without the prompt). Map Whisper words to lyric words with `SequenceMatcher` on normalised pronunciations; drop mappings > 1.5 s off. ROUTE-C used mlx-whisper (Apple Silicon only); elsewhere use faster-whisper or whisperX.
- **Confidence**: `conf = 0.35 + 0.30·(share of independent alignments within 60 ms of the main one) + 0.20·min(1, mean CTC posterior / 0.5) + 0.15·(Whisper start within 150 ms ? 1 : 0; no mapping → 0.5)`. ROUTE-C: 116 words ≥ 0.85, 4 words < 0.5 (all in a final chorus buried under backing pads).
- **Extras**: voiced passages covered by no lyric (RMS > −36 dB, gaps < 0.4 s merged, ≥ 0.5 s long) are listed with a human description, so motion can answer wordless vocals too.

## 5. Non-English and CJK lyrics

- MMS_FA aligns romanised text. Chinese: romanise each character with pypinyin (tones dropped) and treat **each character as a `syl` unit**; karaoke advances per character, not per word. Japanese and Korean: supply romanisation through the pronunciation map (kana/hangul → romaji/RR), since automatic romanisation of lyrics is unreliable.
- Keep the displayed text in its own script; only the aligner sees the romanisation.
- Sung CJK stretches characters across melismas: expect long `syl` spans and check them in QA.
- Typesetting: use a font that covers every glyph (no fallback), keep punctuation compression consistent, and decide vertical vs horizontal per shot.

## 6. QA and hand fixes

- One QA plot per line: vocal spectrogram (0–5 kHz) with f0; RMS, high-frequency and sibilance curves; onset curve; comparison strips (final / fused / each model / Whisper); **the eighth-note grid** (solid beats, dashed off-beats). For hard spots, zoom plots with wideband and narrowband spectrograms, a sixteenth-note grid and which refinement rule set each start.
- Put fixes in a table with a reason per row. ROUTE-C had 17 (its notes say "~20"). Typical grounds:
  - word boundaries inside one long vowel run: the vowel change (spectral centroid 1020 → 1180 Hz, /u/ → /a/) decided a case where the two models disagreed by 0.64 s;
  - lead buried under backing pads (CTC finds nothing): place words from the lead-vocal stem and from **the identical rhythm of the previous chorus**, conf 0.35–0.45;
  - the chorus pickup "I'm" always 2.5 beats before the downbeat word: musical repetition as a prior;
  - rest-onset triggered by reverb tails or breaths, held-note ends running into unlisted vocals: revert by hand.
- Keep a `notes` field in the data: method, timebase, error range of uncertain words ("other word starts expected within 30–50 ms"). Downstream agents then know what to double-check.
- Read tempo and phase from audio.json in QA scripts. ROUTE-C's QA scripts hard-coded a first beat of 0.708 s while its fitted grid starts at 0.238 s.

## 7. Beat grid, downbeats, sections, events

- **Constant-tempo grid search** (`fit_beat_grid.py`, adapted from ROUTE-C): sum the spectral-flux onset envelopes of the drum stem and the mix (each normalised by its 99th percentile); score period × phase candidates (ROUTE-C: 125–138 BPM in 0.02 steps × phase in 4 ms steps) by the mean envelope maximum within ±1 envelope frame (≈ 1.5 ms) of each grid point; refine (±0.02 BPM × ±10 ms); correct the phase by the median kick-onset residual. Check: phase deviation per 15 s window (ROUTE-C: ≤ 2 ms), and the grid extrapolates through drumless passages.
- **Drifting songs**: fit a smooth tempo curve (ROUTE-A's song accelerated 131.5 → 133.9 BPM).
- **Octave and ratio errors**: a grid at ½, ⅔, 3⁄2 or 2× the real tempo still looks rhythmic in code. Listen to the grid as a click over the song. ROUTE-B used 88 BPM on a 132 BPM song.
- **Downbeat phase**: histogram kick/snare/hat positions over the 8 eighths of a bar (snare on 2 and 4); resolve the half-bar ambiguity with chord changes; check that each chorus's stressed word lands on a downbeat.
- **Sections** are written by hand, by bar number: a section starts at the downbeat of the bar holding its first line; a pickup shorter than 2 beats stays in the previous section. (`make_approx.py` takes sections from `[Section]` headers at line times, unsnapped; `fit_beat_grid.py --sections` carries them into audio.json — snap them by hand if cuts depend on them.)
- **Drum events**: band-pass (kick < 120 Hz; snare 1.5–5 kHz plus noise tail; hat > 7 kHz minus hits near kicks/snares) → energy envelope → rising peaks; strength = 5–95 percentile mapped to 0.2–1.
- **Vocal onsets**: log-mel flux peaks plus pitch jumps > 0.8 semitone inside legato (note changes without a flux peak).

## 8. What to compute

What ROUTE-C's scenes actually used: grid and beat calls on about 165 lines of scene code, syllable timings on about 60, drum events a handful of times, **continuous envelopes (8 bands at 100 fps) on zero**. Sync reads from structural events; envelope-driven motion looks like a screensaver. Priority:

1. beat grid (beats, downbeats, sections)
2. word and syllable times
3. discrete drum events, pre-generated as event lists when a scene initialises (a card per kick)
4. continuous envelopes — optional

## 9. Schemas and runtime API

`assets/schemas/lyrics.schema.json` and `audio.schema.json`. Minimal example (invented lyrics):

```jsonc
// lyrics.json
{ "schema_version": 1, "precision": "syllable",
  "lines": [ { "i": 0, "text": "Count the stars in the machine", "start": 1.41, "end": 5.88,
    "words": [ {"w": "stars", "start": 2.10, "end": 2.71, "conf": 0.91} ] } ],
  "extras": [ {"start": 122.4, "end": 125.9, "desc": "backing pad; lead buried"} ],
  "notes": "method, timebase, error ranges" }
// audio.json
{ "schema_version": 1, "duration": 156.651, "tempo_model": "constant", "bpm": 132.007,
  "beat_period": 0.45452, "beats": [0.238, 0.693], "downbeats": [0.238],
  "sections": [{"name": "chorus1", "start": 22.055, "end": 36.6}],
  "onsets": {"kick": [[0.238, 0.9]]} }
```

Runtime helpers a renderer needs: `beatAt(t)` (continuous beat number), `timeOfBeat(i)`, `barAt(t)`, `nearestBeat(t)`, `events(kind, t0, t1)`, `hit(kind, t, halfLife)` (max of exponentially decaying pulses from recent events).

## 10. Acceptance

- Recompute after alignment: each line's first word against the grid, the low-confidence word list, descriptions for every extra.
- Check QA plots for every chorus and every low-confidence word; watch the karaoke preview line by line with sound.
- Any rhythm statistic written in a doc gets recomputed from data before delivery (`cut_stats.py`).

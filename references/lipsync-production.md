# Lip-sync production

Data: every Seedance submission of ROUTE-A (47 storyboard clips, 30 covers, early tests). A small sample: numbers show direction. Re-test when the model changes. Versions: [tool-versions.md](tool-versions.md).

Contents: 0. Which mechanism · 1. How audio-reference sync works · 2. Budget · 3. What fails · 4. Prompts · 5. Windows · 6. Check and cover · 7. The script

## 0. Which mechanism does your model use?

| Mechanism | Examples (check your version) | How to check sync |
|---|---|---|
| Audio reference; the model **generates its own soundtrack** from it and the mouth follows that track | Seedance in reference-audio mode | `avsync_check.py`: compare the clip's own track with the reference vocal |
| Lip-sync applied **after** generation; the output track *is* your audio | lip-sync features of many video apps, LatentSync, Hedra-style tools | `avsync_check.py` does not apply (always IN_SYNC). Check visually frame by frame, or score with a lip-sync confidence model (SyncNet-style); correlate mouth opening with vocal energy |
| No audio input | text/image-to-video only | don't plan readable singing; use wide shots, backs, silhouettes, cutaways |

Sections 2–5 were measured on the first mechanism; the shot-design rules (frontal, locked, short windows, retry limit) are likely to transfer, so treat them as defaults.

## 1. How audio-reference sync works

- In reference mode the model copies `@Audio1` into the soundtrack it generates, and **the mouth follows its own soundtrack**.
- Own track matches the reference → lips in sync; own track drifts → lips drift at the same moment.
- So sync can be measured: compare the clip's track with the reference vocal and find the divergence (`scripts/avsync_check.py`). The final edit uses your own master audio; the model's track is only for checking.
- ROUTE-A found this by looking at spectrograms; the prompt syntax came from a community trend.

## 2. Budget: only sung shots need re-takes

| | Clips | Needed covers | Generated / on-screen seconds |
|---|---|---|---|
| Singing | 24 | 15 (1 cover: 7, 2: 4, 3: 3, 4: 1) | ≈ 2.0× |
| Motion (no singing) | 23 | 0 | 1.0× |

**Budget sung shots at 2× their on-screen seconds and motion shots at 1×**, plus a reserve for a lip-sync-model fallback. Failed and rejected submissions cost too (ROUTE-A: 91 submissions, of which its generation log records 82; the rest were failures or rejections).

## 3. What fails

| Feature | ROUTE-A data | Default rule |
|---|---|---|
| Head turns, profile, looking up | 2.0 covers per clip vs 0.89 without; 3 of the 4 clips with ≥ 3 covers turned; both lip-sync-model fallbacks were turn + held note | sung shots frontal, `no head turns`; turns go in motion clips or the edit |
| Framing | medium close-ups: 6 of 7 needed covers (2.0 each); close-ups: 4 of 10 (0.6 each) | prefer frontal close-ups for singing |
| Window length | all 3 windows of 7–8 s needed covers; 7 of 13 at 4 s | 4–5 s windows |
| Word density | < 1.5 words/s (held notes) 78% needed covers; ≥ 2.25 words/s 60% | plan a fallback for held notes |
| Vocal texture | spoken / bridge / chant 7 of 9; sung chorus 8 of 15 | test one clip per texture before batching |
| Describing the mouth ("mouth wide open") | no clear effect | don't describe mouth motion |

Locked frontal close-ups succeeded first time even with a wide-open mouth or tilted head. Walking while singing worked once (full shots barely show the lips anyway).

## 4. Prompts

Sung:

```
@Image1 sings @Audio1. She lip-syncs to @Audio1 exactly, every word in time: "<exact words in the window>". <framing> of the woman from @Image1 <frontal pose and expression>. <light>. Locked camera, no cuts, no head turns.
```

- Start with the reference syntax. Early tests that described singing ("her jaw opens on each vowel…") with the full mix did not lip-sync; this sentence plus the real vocal window did.
- Quote the words exactly; acronyms spelled as in the song lyrics and the aligner (`A G I`). A window may end mid-phrase.
- Physical description only; the style comes from the first frame.

Motion:

```
The scene from @Image1, moving in time with @Audio1. <framing>. The woman from @Image1 <action>. <camera>. No cuts.
```

Give the full mix so motion lands on the beat. "Her mouth stays closed" is optional. Beat landing is done in the edit and code, not in the prompt.

Two images: `The <car> from @Image1 … the woman from @Image2 steps out …` composites an approved character into an approved set.

## 5. Windows

- Start in a gap between words; never mid-word. The words in the window must match the audio exactly.
- Plan sung passages as a chain of 4–5 s windows alternating framing (close-up / medium close-up / side), so cover cuts look designed.
- One first frame, one clip: use the previous clip's last frame or another image from the same generation grid.

## 6. Check and cover

1. Right after generation:

   ```bash
   python scripts/avsync_check.py --clip take.mp4 --song stems_fixed/vocals.wav --t0 <window start> --beatmap audio.json --plot take.png
   ```

   Use the vocal stem as reference, after `check_timebase.py --write-fixed` (a full mix defeats the between-word silence test; the script warns). If the model added music to its own track, separate the clip's vocals first or it will false-alarm. Timebase: `--t0` and the beat map must be on the vocal stem's timebase (check it with `check_timebase.py`); otherwise the verdict still holds but the suggested cut may be 1–2 frames off. On double-tracked passages, try the left channel, right channel or a lead-vocal stem as reference and keep the best.

2. Read the verdict:
   - `IN_SYNC`: usable. If `drift.p95_abs_ms` > ~45 ms the drag may already be visible.
   - `DIVERGES`: `cut_clip_s` is the suggested cut, snapped to the last eighth note before the divergence with half a smoothing window of margin.
   - `UNVERIFIED_TAIL`: the reference was shorter than the clip; the tail is unchecked.

3. Choose the cover mode:

   | Divergence | Do | ROUTE-A |
   |---|---|---|
   | in the second half | cut at the suggestion, generate from that frame, window starting at the cut | 13 of 18 cover setups |
   | from the start | start the window 0.7–3 s earlier (include the previous word or the lead-in) and trim | 4 clips, moved 0.73–2.92 s |
   | < 2 s left | run a lip-sync model on that bit | 2 clips |

   Covers are rarely shorter than 4 s (ROUTE-A: 23 of 28) and often run past the original clip; use what you need.

4. **Retry limit**: at most two identical retries. ROUTE-A's 28 covers used only 18 distinct setups; one clip ran the same settings 4 times and two ran 3 times, and all three still ended in the fallback. No cover ever changed framing, camera or action. From the third try, change one variable (drop the turn or orbit, shorten the window, go to a close-up) or fall back.

5. Acceptance: not every line. About 86% of ROUTE-A's sung seconds measured in sync; the acceptance bar was to sync most lips, not every lip.

## 7. The script

`scripts/avsync_check.py` is an independent implementation modelled on the diagnostic plots ROUTE-A published (spectrogram comparison, similarity curve, local offset, null-hypothesis threshold); it is an independent tool. Thresholds (null p90 + 0.12, clamped to 0.55–0.85; 0.25 s of bad frames to declare divergence; 0.10 s hysteresis) were calibrated on synthetic signals only:

- lag estimated correctly within ±450 ms;
- a splice at 5.00 s is reported at 4.85–4.92 s (early = safe);
- a 3% speed change is flagged near 2.4 s with the offset p95 reported;
- −12 dB and +1 semitone still read as in sync.

On first use with real clips, compare a few verdicts with your eyes and adjust `--thr` if needed. CLI, JSON fields and exit codes: `scripts/README.md`.

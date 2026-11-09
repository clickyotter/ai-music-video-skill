# Case: world.execute(me); — a TUI music video drawn frame-by-frame in code (September 2026)

MisakaZentai's world-execute-me-dsh-pv is an all-code TUI-style PV for Mili's world.execute(me);. The left half is a DeepSeek Harness chat window rebuilt as one static HTML page per frame and screenshotted by headless Chromium; the right half is a terminal-drawn 'model world' (Transformer, convolution, diffusion, RLHF) painted with PIL. No generated images or video, no video editor, no hand keyframes: every frame is a pure function of song time. Song and lyrics belong to Mili / LRCLIB and are not distributed; the whale-maid art is CC BY-NC-SA 4.0; the code is MIT.

Upstream: https://github.com/MisakaZentai/world-execute-me-dsh-pv (code MIT; art licenses in LICENSES/ and NOTICE.md)

## DP — dsh-pv (MisakaZentai)

| | |
|---|---|
| Form | Python + PIL on a 1280×720 canvas at 24 fps; left pane = static HTML + Playwright screenshots at 354×537, right pane = PIL terminal-drawn model world |
| Song | Mili world.execute(me);, 211.9 s, timed against one exact mp3 (sha256 in data/song.json) |
| Lyrics | LRCLIB 36914646 LRC + an external word timeline; the repo stores text-free skeletons and rebuilds both files from your LRC, checked by sha256 |
| Structure | 9 chapter groups A1–G over 0–211.9 s; continuity_full_v2 re-choreographs 96 shots; dancer timetable in mmd_motion_eval_20260927/pv_full.py |
| Cuts | direction.py CHOREO table per shot pair: reflow / zoom / pan / spin / crt / glide, hard cut = None |
| Render | dsh_her.py swaps the right engine's her pane for the screenshots in memory, renders chunks in parallel into one ffmpeg, concat, mux song + chime; 4K = 3× nearest-neighbour |

## Pipeline

1. check — tools, fonts, song sha256 (`build.py:84`).
2. lyrics — fetch LRCLIB LRC, merge text back into the two text-free timing skeletons; the rebuilt files must match stored sha256 or nothing is written (`tools/lyrics.py:222`).
3. dancer — placeholder_h3.py draws stand-in dancer frames from the in-repo whale-maid art (the real MMD + video-generation frames are not redistributed).
4. pages — 9 batch scripts write one static HTML + a frames JSON per frame; node seg_shot.mjs screenshots every frame to dsh_frames/NNNNN.png, N = round(t × 24).
5. render — dsh_her.py renders a lossless 720p master in parallel chunks, then ffmpeg converts with BT.709 and mixes the chime at 207.873 s.

## Why 'frame = f(t)' holds here

- The repo states the contract itself: every frame is a pure function of song time t at 24 fps on 1280×720 (`docs/HOW_IT_WORKS.md:3`).
- Every RNG is seeded from the frame index or t, never the wall clock: render_body draws with random.Random(index * 7919) (`full/engine.py:403`); transitions seed with index * 31; music sparkles seed with int(t * 48); the reflow particle field uses a fixed random.Random(11).
- CSS animations are pinned to song time: seg_shot.mjs pauses every document.getAnimations() and sets currentTime = (t*1000) % duration (`seg_shot.mjs:37`), so the reasoning-row sweep lands identically on re-render.
- The screenshot loop removes the remaining nondeterminism: it waits for document.fonts.ready (`seg_shot.mjs:22`), decodes every image, settles the first frame, and toggles the same stylesheet set per frame.
- Parallel render is split at shot boundaries so the phosphor trail never crosses a segment (`full/engine.py:512`); each frame still gets index and prev only from the same timeline.

## 8 transferable practices

1. Frame = pure function of t, RNG seeded from the frame index. (`docs/HOW_IT_WORKS.md:3`, `full/engine.py:403`) Pitfall: any Math.random/Date.now leaks into re-renders and sub-frame averaging.
2. Pin CSS/JS animation time to song time, not the wall clock. (`seg_shot.mjs:37`) Pitfall: skipping document.fonts.ready or image decode gives a wrong first frame and font jumps.
3. One static HTML page per frame; the screenshot filename is the timecode (NNNNN.png, N = round(t×24)). Pitfall: define the rounding rule once — 24→60 is not an integer ratio.
4. Replace a layer, not the engine: dsh_her.py monkey-patches kit.her_layer / me_pane in memory so every existing zoom/pan/isolate choreography acts on the new window (`dsh_her.py:27`). Pitfall: patch functions, not production files, or the original engine and the variant drift apart.
5. Transitions are code carrying an object across the cut, not wipes: reflow dissolves A into glyph particles that fly along Hilbert-matched arcs to B's bright points (`transitions.py:64`); zoom is a match-on-action between two rects (`direction.py:223`). Pitfall: a wipe reads as a cut; a carried object reads as continuity.
6. Text-free lyric skeleton + sha256 rebuild for rights-cleared distribution (`tools/lyrics.py:222`). Pitfall: a different lyric version aborts the whole rebuild — that is the feature, not a bug.
7. Timeline continuity asserted in code: finalize() raises on any gap/overlap and shots must cover 0..END_T; the dancer plan asserts adjacency to 1e-9 s (`pv_full.py:35`). Pitfall: a silent gap is a bug that ships; assert it instead.
8. Audio features precomputed once and cached; correct the clock against reality (audio_features is 48.039 rows/s, not 48 — kit.py recomputes music.RATE, `kit.py:50`). Pitfall: trust a nominal sample rate and the whole song drifts 0.19 s by the end.

## How it differs from the other cases

- vs EV (generated route): dsh-pv spends zero budget on plates, clips and lip-sync; the whole 'performer' is a TUI character plus a chat window, so identity drift cannot happen.
- vs PD/CAB (all-code cartoon): dsh-pv has two canvases with two determinism strategies (PIL drawing + browser screenshots), while PD is one p5.js world; dsh-pv's transitions are per-shot-pair choreography in a table, not a brush-wipe vocabulary.
- vs PV (three.js plates): PV aligns words with its own CTC pipeline and drives a WebGL engine at 60 fps; dsh-pv uses a pre-existing LRC + external word timeline and draws with PIL at 24 fps. Both still land on the same floor: the song is the clock, and times are looked up by lyric content, never typed as seconds.

## Asset boundaries

- Code: MIT (LICENSES/). The dsh frontend assets used for the chat window are vendored under film/vendor/ with their own package metadata.
- Art: whale-maid expressions and sprites are CC BY-NC-SA 4.0 fan material (see NOTICE.md and film/third_party_references/).
- Song and lyrics: not in the repo. The mp3 must be supplied by the user and is sha256-checked against the exact file the film was timed on; the LRC is fetched from LRCLIB or supplied by the user (build.py:11).
- Dancer frames: the original MMD + video-generation frames are not redistributed; the build substitutes placeholder frames from the in-repo art.
- Fonts: defaults are Windows fonts (Consolas, msyh.ttc, seguisym.ttf) with environment-variable overrides — check FONTS.md before rendering on another OS.

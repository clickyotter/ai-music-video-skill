# Reference: TUI music video methods

An all-code TUI-style music video. One pane is a chat window rebuilt as one static HTML page per frame and screenshotted by headless Chromium; the other pane is a terminal-drawn "model world" (Transformer, convolution, diffusion, RLHF) painted with PIL. No generated images or video, no video editor, no hand keyframes: every frame is a pure function of song time. No existing song or artwork is distributed with this method.

## Form

| | |
|---|---|
| Form | Python + PIL canvas for the terminal pane; static HTML + Playwright screenshots for the chat pane |
| Song | timed against one exact audio file, identified by hash |
| Lyrics | LRC plus an external word timeline; the repo stores text-free timing skeletons and rebuilds both files from your LRC, checked by hash |
| Structure | chapter groups, a continuity pass that re-choreographs shots, and a dancer timetable |
| Cuts | a per-shot-pair choreography table: reflow / zoom / pan / spin / crt / glide, with hard cut as an explicit option |
| Render | a renderer that swaps one pane for the screenshots in memory, renders chunks in parallel into one ffmpeg, concatenates, and muxes song + chime |

## Pipeline

1. check — tools, fonts, song hash.
2. lyrics — fetch the LRC, merge text back into the text-free timing skeletons; the rebuilt files must match the stored hash or nothing is written.
3. dancer — draw stand-in dancer frames from in-repo art; the real motion-capture and generated frames are not redistributed.
4. pages — batch scripts write one static HTML + a frames JSON per frame; a node script screenshots every frame to a numbered PNG, where the number is the timecode.
5. render — render a lossless master in parallel chunks, then convert with BT.709 and mix the chime at its exact time.

## Why 'frame = f(t)' holds here

- The contract is stated in the repo: every frame is a pure function of song time t.
- Every RNG is seeded from the frame index or t, never the wall clock: body drawing, transitions and sparkles each use their own seeded generator.
- CSS animations are pinned to song time: the screenshot script pauses every `document.getAnimations()` and sets `currentTime` from t, so the reasoning-row sweep lands identically on re-render.
- The screenshot loop removes the remaining nondeterminism: it waits for `document.fonts.ready`, decodes every image, settles the first frame, and toggles the same stylesheet set per frame.
- Parallel render is split at shot boundaries so the phosphor trail never crosses a segment; each frame still gets index and prev only from the same timeline.

## 8 transferable practices

1. Frame = pure function of t, RNG seeded from the frame index. Pitfall: any `Math.random` / `Date.now` leaks into re-renders and sub-frame averaging.
2. Pin CSS/JS animation time to song time, not the wall clock. Pitfall: skipping `document.fonts.ready` or image decode gives a wrong first frame and font jumps.
3. One static HTML page per frame; the screenshot filename is the timecode. Pitfall: define the rounding rule once — 24→60 is not an integer ratio.
4. Replace a layer, not the engine: monkey-patch the pane function in memory so existing zoom/pan/isolate choreography acts on the new window. Pitfall: patch functions, not production files, or the original engine and the variant drift apart.
5. Transitions are code carrying an object across the cut, not wipes: dissolve A into glyph particles that fly along Hilbert-matched arcs to B's bright points; match on action between two rects. Pitfall: a wipe reads as a cut; a carried object reads as continuity.
6. Text-free lyric skeleton + hash rebuild for rights-cleared distribution. Pitfall: a different lyric version aborts the whole rebuild — that is the feature, not a bug.
7. Timeline continuity asserted in code: the finalizer raises on any gap or overlap and shots must cover the whole timeline; the dancer plan asserts adjacency. Pitfall: a silent gap is a bug that ships; assert it instead.
8. Audio features precomputed once and cached; correct the clock against reality. Pitfall: trust a nominal sample rate and the whole song drifts by the end.

## How it differs from the other routes

- vs the generated route: this spends zero budget on plates, clips and lip-sync; the whole 'performer' is a TUI character plus a chat window, so identity drift cannot happen.
- vs the all-code cartoon route: this has two canvases with two determinism strategies (PIL drawing + browser screenshots), while the cartoon route is one p5.js world; transitions are per-shot-pair choreography in a table, not a brush-wipe vocabulary.
- vs the three.js plates route: that aligns words with its own CTC pipeline and drives a WebGL engine at a high frame rate; this uses a pre-existing LRC + external word timeline and draws with PIL. Both still land on the same floor: the song is the clock, and times are looked up by lyric content, never typed as seconds.

## Asset boundaries

- Code: MIT. Vendored frontend assets keep their own package metadata.
- Art: fan material under CC BY-NC-SA 4.0.
- Song and lyrics: not in the repo. The audio must be supplied by the user and is checked against the exact file the film was timed on; the LRC is fetched from a lyric service or supplied by the user.
- Dancer frames: original motion-capture and generated frames are not redistributed; the build substitutes placeholder frames.
- Fonts: check the font list before rendering on another OS.

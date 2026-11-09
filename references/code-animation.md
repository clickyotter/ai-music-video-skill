# Code animation craft

<!-- Modified: default to local code-only production; see ../LOCAL-ADAPTATION.md. -->

Read `runtime-compatibility.md` first. Apply these craft techniques to local code-drawn videos.
The named models, projects and performance numbers below are historical observations, not runtime dependencies or required model choices.
This file describes rendering contracts; it does not ship a complete renderer. Sources: ROUTE-B and BASE-B (p5.brush watercolour cartoon and its general base), ROUTE-C (three.js + GLSL plates), ROUTE-A (JS overlay). Route-specific choices (lyric display, transition density, running device) are in [routes.md](routes.md); storyboard format in [storyboard.md](storyboard.md).

Strength labels: **[rule]** · **[default]** · **[observed]** (see routes.md).

Contents: 1. Code characters · 2. Transitions and motifs · 3. Repeats and hooks · 4. Karaoke and type · 5. Avoiding the code look · 6. Texture and light · 7. Pure functions under motion blur · 8. Motion blur · 9. Review tools · 10. Rendering and delivery · 11. The animation guide · 12. ROUTE-B: first vs second generation

## 1. Code characters

When the style allows (flat, picture-book, pixel, vector), the character is a function and consistency stops being a problem. ROUTE-B's `character(x, y, u, opts)` [observed]:

- `u` is a body unit; (x, y) is the ground point between the feet. Size guide: small 6–10, normal 16–22, close-up 30–60; the lead fills about 40% of frame height in choruses.
- Option groups: pose (squash, rotation, flip, arm angles, walk phase), face (15 eyes × 7 mouths, gaze, blush), colour overrides, hats, prop hooks drawn in the hand's coordinate frame (props follow the hand), emote symbols.
- **Never snap between faces** [rule]: `mood(t, [[t0, 'normal'], [t1, 'scared', 'sweat']])` inserts a 0.16 s squint → squash-and-stretch take → emote at every change.
- Beat-locked dance: `move(style, t, seed)`, 11 styles plus a mix.
- BASE-B extends this to 31 emotions, each with its own beat-locked idle body motion, and 5 hand-drawn key views (front, three-quarter, side, back three-quarter, back) with a smeared turn. **The model sheet is itself a loop scene**; render it first for the human and the agents. [default]
- Decide key views on day one (ROUTE-B's character only had a front view, so turns were flips). A character that "sings" on screen should at least open its mouth with syllable times or vocal energy (ROUTE-B's didn't).

Guest registry: the chapter where a guest first appears exports it to a global `CAST` with one signature `(x, y, s, t, opts)`. ROUTE-B's finale calls every guest with a `bow` option and skips missing ones. When the ending reuses characters or props, list in the animation guide which ones must be exported and which options they must support, and have the consumer draw a fallback. [default]

## 2. Transitions and motifs

- Chapter wipes (ROUTE-B): 5 thick brush strokes cover the frame in 0.3 s, the scene switches under full cover, the strokes pull away in 0.3 s. ROUTE-B used 4 of them in 156 s. [observed]
- Action hand-offs [default]: a biting mouth mask reveals the next scene; a bubble fills the frame and the next shot pops it; a flash leaves the sound effect lingering across the cut; an inserted chart becomes the next set; eyeline matches (stars in a screen → stars in the viewer's glasses); push through an eye; a spotlight → pull back to reveal.
- **Motif as carrier** (ROUTE-C) [default]: one simple graphic (a spark: orange dot + trail) writes the first line → draws a loss curve → becomes a stock chart → bends into a paperclip → is revealed as a fuse → sets off the ending. Its code lives in a shared read-only module and every scene calls the same functions. The style changes every 5–10 s and still reads as one film because the eye follows one point.
- **Hand-off geometry in a registry** [rule]: downstream scenes recompute the upstream first frame, but the constants were copied ("copied, not imported: they are other agents' files"), so a downstream change silently breaks the match. Put hand-off geometry in a shared module exported by the downstream scene.
- Failure to avoid: the same effect on every cut (ROUTE-B's first generation: 0.25 s zoom punch + 0.2 s white flash everywhere) reads as slides.

## 3. Repeats and hooks

One template × N, escalation shaped by the arrangement's energy [default]. ROUTE-C's four "I'm upping my P(doom)" hooks: ① bone on ink, clean ② ink on signal orange, heavier ③ **the quiet chorus inverts it**: hairlines, tiny, lots of black ④ everything: strobe, doubled outlines, jitter, multiplying digits. One word per hit; the number lands on the "DOOM" **syllable**; hard hits get 2 inverted frames (not in the quiet hook).

Counter-example: ROUTE-B's first generation re-skinned one `chorus({palette, dance, hats})` function four times — no build.

## 4. Karaoke and type

Rules (ROUTE-C's treatment) [rule]:
- The highlight **never leads the voice**; a dim preview of the whole line may appear ≤ 0.4 s early.
- A word starts at `start` and completes at `end`; with syllable times, advance per syllable. Don't estimate progress from character counts (ROUTE-B: `0.45 + chars × 0.075` s — visibly off the singing).
- Unsung text at 30–40% of the text colour or as outlines.
- Keep type ≥ 96 px from the frame edge and clear of overlay corners. If there is a lyric band, state where it is (ROUTE-B: about y 975–1070 at 1080p; faces and key action above y 960).
- A rule may be broken once as a joke (ROUTE-C: "disobey" highlights right to left).

Scene-level choices seen in ROUTE-C's code [observed]: sung words cool from the signal colour to the text colour within 0.25–0.3 s, so a held note doesn't leave the whole line orange; a word held across a cut finishes its wipe just before the cut; the pickup "I" fills bottom-up like a bar; "AGI" pops one letter per syllable, +12% on each onset.

Type craft [rule]:
- When drawing sung/unsung parts in two colours, position glyphs from the shaper's per-glyph x; `measure(text.slice(0, i))` drops the kerning between the two runs.
- Typographic punctuation; only glyphs the font contains — draw missing symbols yourself so no machine falls back to a system font.
- Instance variable fonts to static weights/widths first (canvas and opentype.js need static outlines).
- Give each typeface one job (ROUTE-C: width-variable sans = the voice, widened on held notes, narrowed under pressure; mono = machines; serif italic = prophecy, rare; single-stroke plotter font = words written by the motif).

## 5. Avoiding the code look

BASE-B: "motion written as code comes out mechanical, because code moves every part at once, on the same curve, by the same amount." Check [rule]:
- anticipation; squash and stretch with preserved volume; ease in and out (`lerp` always through an easing); weight; arcs;
- overlap and follow-through: eyes lead, body follows, hat and props settle last (springs);
- **no twinning**: both arms at the same angle, both eyes blinking together, a crowd dancing in lockstep — give each part its own seed and phase;
- no constant speed: strong eases (`outExpo`, `inOutCubic`, springs), hold, then snap;
- key poses first (check them as stills), in-betweens after; secondary action never steals focus;
- one clear focal action per shot with a big silhouette (ROUTE-B shots run 1.4–4 s, so the gag must read instantly).

## 6. Texture and light

- Hand-drawn "boil": reseed line jitter 12 times per second; `onTwos` holds each drawing for 2 frames. [default]
- **Seed jitter per element** (BASE-B's `boilSeed(key)`). ROUTE-B reseeded once per frame globally, so when a moving element consumed a different number of random values, every static element drawn after it jittered too. Review item: are static objects shaking? [rule]
- Light is additive. A pigment-mixing brush (p5.brush) turns yellow light over blue green and thin washes grey — the same family of problem as washed-out generated footage. [rule]
- Only the signal colour may bloom; text never does (ROUTE-C). Flip some sections to a light ground for a brightness rhythm. [default]
- Flat 2D styles: no projected 3D; depth from overlap, size and colour (far = small, bluer, paler). [default]

## 7. Pure functions under motion blur

Base rule: no state, no `Math.random`, no clock. With motion blur each frame averages many sub-frames of varying count, in any order, so also [rule]:

1. Per-frame flicker uses `frameIdx(t) = round(t · fps)` (constant within the shutter), not `floor`, which flips mid-frame and double-exposes.
2. Emitters with time-varying rates: spawn on a fixed clock at the maximum rate and thin by hash, reading the rate at birth time; otherwise particle identities change between sub-frames.
3. Grain you want to keep is seeded by `frameIdx`; time-seeded noise averages away.
4. Post parameters (shake, flash, fades) are read at one point in the shutter; overlays and grain are drawn once per frame.
5. Drop non-finite pixels when accumulating: one NaN in hundreds of sub-frames becomes a disc in the bloom.
6. A scene that truly needs simulation declares itself stateful; the engine pre-rolls it after a seek (ROUTE-C: up to 6 s) and exports it with a fixed sub-frame count.

## 8. Motion blur

ROUTE-C's adaptive sampler [default]:
- Shutter 0.2 (a fifth of the frame). Sub-frames 4 → 12 → 36 → 108 → 324, **nested by thirds**: each step adds one sample on each side of every existing one, so every level covers the shutter evenly and stays centred on the frame time (doubling shifts the new half late and turns any motion into "error").
- After each step compare the new and old means in display space, worst 2×2 block; the remaining error is about half the last change; stop below 3/255. Stills stop at 12, ordinary camera moves at 36, whips and slams go higher.
- ROUTE-C's default cap is 324; the production could not tell 108 from 324 at 4K 1:1, so capping at 108 saves time. Cap noisy scenes separately so the sampler doesn't chase edge shimmer. Drafts: a fixed 4.
- Cost [observed]: the skill author measured (not independently verified) about 2.9 s/frame at 1080p on whip-pan sections and 0.12 s/frame on flat paper sections; Canvas2D layers re-upload their texture on every sub-frame.

## 9. Review tools

- **Three scales** (BASE-B): a sheet for the whole shot; a strip of every frame across a range for motion and transitions; a crop at full resolution for faces, hands and contacts — `crop-at` follows a world point through the camera move. Budget: a sheet per shot, a strip per key action and transition, a crop per story-carrying face. (`scripts/contact_sheet.py`)
- **Hand-off sheet** (ROUTE-C's `sheet --cuts`): t − 0.1 s, t − 1 frame, t + 1 frame, t + 0.1 s at every boundary, one image for all hand-offs. Near-black hand-off frames look empty as stills; judge them with their neighbours.
- **Frames per read**: sheets at 0.1–0.15 s steps; ask frame by frame where the eye is and whether the read has landed.
- Isolate a scene (`--only id`) to render it in seconds; a broken scene renders as a dark placeholder instead of breaking the video; the render script prints scene and browser-console errors and agents must read them.
- Preview for humans: `?t=23` to start at a time; play, ±1 s, frame step, previous/next entry, **loop the current entry**, hide UI; an info bar with `t / beat / bar / entry / current lyric line` so notes can say "the hit on beat 3". Hot-reload only the edited scene; disable hot reload while exporting.

## 10. Rendering and delivery

- The page exposes `renderAt(t)`; a headless browser opens several pages as workers pulling frame indices from a shared queue. **Resume** by scanning for missing or truncated frames; write to a temp file and rename atomically; print ms/frame and ETA. [rule]
- Real GPU: on Windows launch Chrome with `--use-angle=d3d11 --ignore-gpu-blocklist` (ROUTE-C hard-codes `metal`, which the skill author found falls back to software rendering on Windows).
- High resolution = layout in 1920×1080 logical pixels × SCALE: shaders use logical coordinates; hairlines keep 1× ink; bloom radius stays logical; grain amplitude scales with SCALE. A downscaled 4K frame should match the 1080p frame, only sharper. [default]
- Encoding: frames are sRGB, so convert with the BT.709 matrix and tag it (ffmpeg defaults to BT.601; players decode 709 → colour shift). Grainy work: `-tune grain`, `aq-mode=3`. 4K grain is expensive (ROUTE-C: CRF 16 ≈ 670 Mbit/s, 13 GB for the song); set grain strength at the delivery resolution. Render segments in parallel and concatenate losslessly. [rule]
- Any scene can render as a standalone loop (`--loop=name`): promo GIFs and model sheets for free.
- **Rewind ending** (ROUTE-C) [observed]: an in-world trigger (a "↻ Regenerate" button) plays representative frames of every section backwards, accelerating, then a private instance of the opening scene runs backwards and brakes onto frame 1. The only reprise in the video; the end meets the start, so platforms can loop it. Needs offline representative frames and an opening scene that can be instantiated at any t.

## 11. The animation guide

Template: `assets/templates/animation-guide.template.md`. Its skeleton follows ROUTE-B's 117-line guide (project line with the brief's words in bold; chapter file skeleton; own-file-only rule; canvas and safe areas; API tables; style rules; performance budget; self-check). Added from other sources:
- no timeline edits; engine requests go in the final report (ROUTE-C's ENGINE.md);
- a one-line plot per shot at the top of each chapter file and a header comment per shot (ROUTE-B's chapter files);
- a file-size limit (ROUTE-C ended with five scene files over 1000 lines);
- BASE-B's meta-rules: the person prompting decides *what*, the guide decides *how*, and their request wins; no design is final, but new things are drawn with the same tools; examples are examples — never reuse their story, settings or shot structure.

BASE-B observed that higher reasoning effort made scenes richer and ran all its test films at xhigh. [observed]

## 12. ROUTE-B: first vs second generation

| | First (Opus, medium effort) | Second |
|---|---|---|
| Form | one HTML file playing live against the `<audio>` clock | offline, frame by frame, pure functions, parallel |
| Structure | 1 file, 46 scene functions | shared layer + 9 chapter files, one agent per chapter |
| Transitions | the same effect on every cut | an Out column; wipes between chapters, about half the in-chapter seams designed as action hand-offs |
| Chorus | one function re-skinned 4 times | the same stage + a running device that escalates |
| Process | no storyboard | STORYBOARD.md and ANIMATION_GUIDE.md first |

Between generations the human added three sentences: use P5 brushstrokes, make each scene visually interesting, make every scene transition into the next. The model rewrote the storyboard and guide from them. Inference: whole-video notes work best as principles, not per-shot instructions (effort may also have changed between the two runs).

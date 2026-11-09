# Case: two all-code P(doom) videos (September 2026)

Two creators made all-code music videos, with Claude in Claude Code, for the Suno "Claude-Pop" version of *I'm Upping My P(doom)* (156.6 s) posted by @slimer48484. No generated images or video: every frame is a function of song time. EV's director opened their session by pointing at PD's repository. Song, lyrics and the Clawd character belong to their owners; learn the methods, don't reuse the assets (see CREDITS.md).

Upstream: https://github.com/JohnHeibel/PDoomVideo · https://github.com/JohnHeibel/ClaudeAnimationBase (MIT) · https://github.com/mexicat/pdoom-video (MIT, code only). PDoomVideo declares no license; this skill only summarises it and quotes a few lines.

## PD — PDoomVideo (John Heibel)

| | |
|---|---|
| Form | p5.js + p5.brush watercolour cartoon, rendered frame by frame in headless Chrome; 24 fps, 1080p |
| Grid | 88 BPM, beat 0.682 s, offset 0.21 s — **2/3 of the real 132 BPM**, so half the grid points fall on off-beat eighths |
| Structure | 9 chapters + opening, 62 shots, mean 2.53 s |
| Code | chapters 6586 lines (414–926 each), shared layer 851 |
| Docs | ANIMATION_GUIDE 117 lines, STORYBOARD 131 lines, both written by the model |
| Lyrics | 46 lines, line-level times taken from the original video's burned-in subtitles |
| Human input | gen 1: "use the Clawd character design", "give each lyric interesting visuals and transitions"; gen 2 added: P5 brushstrokes, every scene visually interesting, every scene transitions into the next. Gen 1 ran at medium effort |

Learn: the code character and its acting API; the guest registry; the Out column; literal visual puns; the stage thermometer as running device; the curtain that opens and closes the video; 4 brush wipes between chapters with action hand-offs inside; the gen 1 → gen 2 comparison ([code-animation.md](../code-animation.md) §12).

Don't copy: karaoke progress estimated from character counts; cuts taken from subtitle times; a grid at the wrong tempo ratio; one global jitter seed; a front-only character; cross-chapter contracts that live only in comments.

## CAB — ClaudeAnimationBase (John Heibel, MIT)

The author's later general base: a 461-line guide with three goals (Handmade, Alive, One piece) over seven rules; **reads** timing; an animation-principles section (no twinning, no constant speed); 31 emotions and 5 key views; per-element `boilSeed(key)`; additive `glow()`; three review scales (sheet / strip / crop, with `crop-at` following a world point); a common-failures list; "never reuse the examples". Rule 6, "Transitions always", makes every seam a transition. The author observed that higher effort made scenes richer and ran all test films at xhigh.

## PV — pdoom-video (Giacomo Magnanini / mexicat, MIT for code)

| | |
|---|---|
| Form | TypeScript + three.js + GLSL + Canvas2D (bun + Vite); preview = export; 1080p60 / 4K60 |
| Grid | 132.007 BPM constant, first beat 0.238 s; 345 beats, 87 bars, 14 sections |
| Lyrics | 46 lines, 227 words, word-level + 17 words with syllable timings; 116 words conf ≥ 0.85, 4 words < 0.5; 17 hand fixes |
| Timeline | 22 entries (14 plates + 3 prompt interludes + 4 hooks + outro), median entry 6.8 s, hooks 3–4 beats |
| Cuts | 21 boundaries, all on beats, 7 on downbeats; between 0.43 s before and 0.03 s after the line's first word |
| Code | scenes ≈ 19,600 lines (largest 1461), engine ≈ 2400, analysis Python ≈ 1300–1500 |
| Render | the author: 4K song ≈ 2.5 h on an M5 Pro, 13 GB at CRF 16 |
| Process | scenes owned by several agents; the treatment records revisions 2–5 with reasons |

Learn: the alignment and analysis pipeline ([lyric-alignment.md](../lyric-alignment.md)); approx data first and content-addressed times; the timeline as rules; lyrics as graphics; the motif carrying transitions; the running device appearing in place; hooks escalating with the arrangement; motion-blur rules; the hand-off sheet; the rewind-to-frame-1 ending; type craft.

Don't copy: downstream geometry copied into upstream scenes; 1000+-line scene files; QA scripts with a hard-coded tempo and phase (0.708 s vs the fitted 0.238 s); an Apple-only Whisper; a hard-coded `metal` GPU backend.

### A taste file in five parts (distilled from PV's treatment)

1. **Concept in one paragraph**: "presented as plates from an illustrated treatise on the end of the world: each set piece has its own instrument, idiom and dry humour"; visual puns and transformations, never literal illustration of each line.
2. **Voice and motion**: "Dynamic: something is always moving, and big changes land on the beat … strong eases (`outExpo`, `inOutCubic`, springs), holds, then snaps."
3. **Anti-slop list**: "no purple/cyan neon cyberpunk, no glowing brains, no Matrix code rain, no lens-flare soup, no generic particle nebulae, no stock "AI" imagery".
4. **Originality limits**: memes as ideas, not the original images; product names only as lyric text; no imitation of product UI.
5. **Colour and type roles**: one signal colour plus one rare accent owned by one moment (≈ 2 s); only the signal colour glows and body text never blooms; some plates flip to a light ground; one job per typeface.

Revisions are written in place with a reason ("Revision 2 retired the realistic engraved human eye … the client found it uncanny"), so agents know why not to bring it back.

## What the two teach next to EV

- Same song, same model, two very different films: the route decided lyric display, transition density and the running device ([routes.md](../routes.md)).
- All-code removes identity drift, lip-sync and generation budgets; the work moves to storyboarding, reads, review and rendering. It suits abstract, information-design and cartoon subjects, not songs that need a real performer.
- All three treat "a frame is a pure function of time" as the engine floor, give each agent its own files, and review with contact sheets.

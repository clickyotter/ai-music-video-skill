# Reference: all-code music video methods

Three implementation patterns for all-code music videos. No generated images or video: every frame is a function of song time. Learn the methods; do not reuse any existing song, lyrics or character assets.

They are labelled by technique, not by project.

- **FILM-B** — watercolour cartoon, p5.js, one canvas.
- **BASE-B** — a general character-animation base derived from FILM-B.
- **FILM-C** — three.js / WebGL, typed scenes, its own CTC alignment pipeline.

## FILM-B — p5.js watercolour cartoon

| | |
|---|---|
| Form | p5.js + p5.brush watercolour cartoon, rendered frame by frame in headless Chrome |
| Grid | a grid derived from the song, with the tempo ratio checked against the audio rather than trusted from the prompt |
| Structure | chapters plus an opening; one recurring set and guest characters |
| Code | one chapter file per section, plus a shared layer |
| Docs | a short animation guide and a storyboard, both written by the model before coding |
| Lyrics | line-level times taken from burned-in subtitles |
| Human input | the character design, then one revision round that added brushstrokes, per-scene interest and transitions |

Learn: the code character and its acting API; the guest registry; the Out column; literal visual puns; the running device; the curtain that opens and closes the film; brush wipes between chapters with action hand-offs inside; the gen 1 → gen 2 comparison ([code-animation.md](../code-animation.md) §12).

Don't copy: karaoke progress estimated from character counts; cuts taken from subtitle times; a grid at the wrong tempo ratio; one global jitter seed; a front-only character; cross-chapter contracts that live only in comments.

## BASE-B — general character-animation base

A later general base built from FILM-B: a short guide with three goals (Handmade, Alive, One piece) over seven rules; **reads** timing; an animation-principles section (no twinning, no constant speed); a small emotion and view set; per-element `boilSeed(key)`; additive `glow()`; three review scales (sheet / strip / crop, with `crop-at` following a world point); a common-failures list; "never reuse the examples". One rule makes every seam a transition. Higher reasoning effort made scenes richer; all test films ran at the highest effort.

## FILM-C — three.js / WebGL plates

| | |
|---|---|
| Form | TypeScript + three.js + GLSL + Canvas2D (bun + Vite); preview = export |
| Grid | constant tempo fitted to the audio, with the first beat and bar count measured |
| Lyrics | word-level timings, some syllables, confidence per word, a hand-fix table |
| Timeline | a small number of entries (plates, prompt interludes, hooks, outro) with a median entry of a few seconds |
| Cuts | all boundaries on beats, most on downbeats, within a narrow window around the line's first word |
| Code | many scene files, a shared engine, a small Python analysis layer |
| Render | 4K on a desktop GPU, one pass, CRF 16 |
| Process | scenes owned by several agents; the treatment records revisions with reasons |

Learn: the alignment and analysis pipeline ([lyric-alignment.md](../lyric-alignment.md)); approx data first and content-addressed times; the timeline as rules; lyrics as graphics; the motif carrying transitions; the running device appearing in place; hooks escalating with the arrangement; motion-blur rules; the hand-off sheet; the rewind-to-frame-1 ending; type craft.

Don't copy: downstream geometry copied into upstream scenes; very long scene files; QA scripts with a hard-coded tempo and phase; an Apple-only Whisper; a hard-coded `metal` GPU backend.

### A taste file in five parts

1. **Concept in one paragraph**: present the film as plates from an illustrated treatise; each set piece gets its own instrument, idiom and dry humour. Use visual puns and transformations, never a literal illustration of each line.
2. **Voice and motion**: something is always moving, and big changes land on the beat. Use strong eases (`outExpo`, `inOutCubic`, springs), holds, then snaps.
3. **Anti-slop list**: no purple/cyan neon cyberpunk, no glowing brains, no Matrix code rain, no lens-flare soup, no generic particle nebulae, no stock "AI" imagery.
4. **Originality limits**: memes as ideas, not the original images; product names only as lyric text; no imitation of product UI.
5. **Colour and type roles**: one signal colour plus one rare accent owned by one moment; only the signal colour glows and body text never blooms; some plates flip to a light ground; one job per typeface.

Revisions are written in place with a reason, so agents know why not to bring an idea back.

## What the three teach together

- Same song, same model, three very different films: the route decided lyric display, transition density and the running device ([routes.md](../routes.md)).
- All-code removes identity drift, lip-sync and generation budgets; the work moves to storyboarding, reads, review and rendering. It suits abstract, information-design and cartoon subjects, not songs that need a real performer.
- All three treat "a frame is a pure function of time" as the engine floor, give each agent its own files, and review with contact sheets.

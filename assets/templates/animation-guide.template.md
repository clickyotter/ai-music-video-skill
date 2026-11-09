# ANIMATION GUIDE — read this before animating a chapter

<One sentence: what this video is and how it renders (offline, frame by frame; quality first, within the budget below).>

The director's words: **"<verbatim direction>"**

<!-- Modified for model-neutral, local code rendering; see ../../LOCAL-ADAPTATION.md. -->

Use the current client's coding agent; never switch models or require Claude APIs.
Draw the video in local code. Do not call image, video or music generation services.
The user decides the subject and creative direction; host authorization and file-protection rules still apply.

## 1. How a chapter works

```js
// src/ch/<nn>_<name>.js  — skeleton
// Shots in this chapter, one line each:
//   1) <NAME> <t0>–<t1> "<lyric>" — <what happens>
(() => {
  const B = n => OFF + n * BEAT;        // key beats: B(4)=<s> · B(12)=<s> · ...
  function shotName(t, lt, dur) { /* paints the ENTIRE frame */ }
  chapter('<name>', <t0>, <t1>, [[<t0>, shotName] /* , ... */]);
})();
```

Hard rules:
- Run one implementer by default. The own-file rule below applies when chapters are actually delegated.
- Preserve lyric precision: estimated words do not authorize precise karaoke highlighting.
- Document the actual renderer command; this template does not provide an animation engine.
- Every shot is a pure function of song time `t`: no state carried between frames, no `Math.random()` (use `hash(i)`), no `Date`. Frames render in parallel and out of order.
- Only edit your own chapter file. If a shared helper is missing, write it privately. If you find a bug in a shared file, report it; don't edit it. Engine or timeline changes go in your final report.
- Times come from the data: `B(n)`, `word.start + offset`, never bare seconds.
- Keep each file under <N> lines; split helpers into `<name>-*.js`.
- Examples in this guide are examples. Don't reuse their story, settings or shot structure.

## 2. Canvas and safe areas

- <width>×<height> logical pixels, origin top-left.
- Lyric band: <where, when>. Keep faces and key action out of it.
- Added automatically by the timeline: <lyrics layer, chapter wipes, running device>.

## 3. API

| Area | Calls |
|---|---|
| Drawing | |
| Geometry | |
| Lines / brushes | |
| Palette | |
| Timing | `beatAt(t)`, `B(n)`, `pulse(t)`, `seg(t, a, b)`, `kf(t, keys, ease)`, easings |
| Camera | `camBegin(cx, cy, zoom, rot)` / `camEnd()`, `shake(t, amt)` |
| Text | |
| Full-frame effects | |
| Characters | `<char>(x, y, unit, opts)`, `mood(t, keys)`, `move(style, t, seed)` |
| Props / cast registry | |
| Motif and hand-offs | `<motif>(...)`, `HANDOFF.<name>` |

## 4. Style rules

- Look: <from TASTE.md>
- Colour: <palette names; what may glow>
- Motion: important actions land on beats (`OFF + n × BEAT`); ease everything; no twinning (give arms, eyes and dancers different phases and seeds); vary speed; anticipation → action → settle.
- Readability: one clear focal action per shot with a big silhouette; the gag must read instantly.
- Transitions: <route rule: mostly hard cuts on the beat | every seam hands over>. Never the same effect on every cut.
- Performance: ≤ <budget> ms per frame on <hardware>.

## 5. Self-check before you report back

- Lyric check: `<command>` prints N/N words on screen.
- Render contact sheets at: first and last frame of every shot, 0.1 s steps around every hit, every transition in and out of the chapter. Read every image.
- Count frames per read.
- Nothing important under the lyric band.
- ms/frame within budget.

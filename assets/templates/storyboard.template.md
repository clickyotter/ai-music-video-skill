# STORYBOARD — <project title>

<!-- Modified for local code-only production; see ../../LOCAL-ADAPTATION.md. -->

Route: <narrative | plates>. Song: <duration> s, <tempo model and BPM>. Times below are the resolved values; the source of truth is the `anchor` of each shot in shots.json.

Source: code. Generated clips: 0. Song and local asset paths: <inputs>.
Lyric timing: <actual precision and provenance>. Rendering entry: <project command>.

## Rules for every shot

<!-- Short and hard. Example from a narrative cartoon:
**Rule for every shot:** something *happens* on screen. A character does something, something breaks, transforms, chases or falls.
**Keep it text-light.** No labels on things, no captions, no signs that repeat the lyric. -->

## What ties it together (continuity checklist)

- Settings: <one setting per chapter; shots move inside it>
- Repeated sections: <each chorus returns to the same stage and escalates: 1 → 2 → 3 → 4>
- Colour arc: <chapter by chapter>
- Running device: <counter / meter / progress>, driven by <which lyric or beat>, shown as <overlay | prop in the scene>
- Motif that carries transitions: <a dot, a line, a shape>
- Opening hook (first 3 s): <what>
- Ending: <mirror of the opening? rewind? loop back to frame 1?>

## Chapters

## 1 · <Name> (<t0>–<t1>) · <setting>, <palette>

| Time | Lyric | Shot | Meaning on screen | Reads | Out |
|---|---|---|---|---|---|
| 0.00–2.10 | "<line>" | <framing, action, camera> | <explainer graphic / acted pun / lyric-as-graphic> | 0.2–1.0 <first thing understood>; 1.1–2.0 <second> | <how it hands to the next shot> |

<!-- Reads: what the viewer must understand, in order, each with time to find, understand and settle. Two important reads never overlap. If they don't fit in the line, cut a read; don't compress it. -->

## Hand-offs across chapters

| From | To | Geometry / state handed over | Registered in |
|---|---|---|---|
| <shot id> | <shot id> | <e.g. bubble fills frame at x,y r; next shot pops it> | handoff registry |

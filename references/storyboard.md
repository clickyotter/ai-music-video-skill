# Storyboard and shots.json

Contents: 1. Process · 2. Continuity checklist · 3. STORYBOARD.md format · 4. Reads · 5. Anchors instead of seconds · 6. shots.json · 7. Checks

Templates: `assets/templates/storyboard.template.md`, `assets/templates/shots.template.json`; schema: `assets/schemas/shots.schema.json`.

## 1. Process

- Directors draft the whole video independently from different angles (fashion-film purist / meme density / narrative journey). Judges score with different lenses (audience + music-video director; taste + lyric-video rules; producer feasibility). A lead merges from the best draft and grafts the best ideas of the others. The narrative draft won here.
- Every director first reads: TIMELINE.md, the lyrics with their jokes and sources, the plan (concept, style system, budgets), the character canon, TASTE.md, and a few rendered or generated plates.
- Give them a **production reality** section: how material gets made (video clip / 2.5D plate / pure code), what each is good for, video seconds and clip budgets, the edit rhythm target, the cap on shots without the lead (for example, ≤ 2 bars).
- Each director returns: a treatment paragraph, a chapter map (time, palette, accent, texture, setting), the full shot list, the video clip list with prompts and running seconds, and the opening hook.
- After the merge, give the human a contact sheet or PDF.

## 2. Continuity checklist

Write this at the top of STORYBOARD.md:

- One setting per chapter; shots move inside it — scenes, not cards.
- Repeated sections return to the same setting and escalate each time (four choruses: party → fireworks and a basilisk → a flood of paperclips → red alert).
- A colour arc, chapter by chapter.
- A running device that moves with the song (a thermometer that climbs each chorus; the glass cracks near the end and pops in the finale).
- A hook in the first few seconds, including the opening before the first vocal; treat that opening as a hook, not a wait.
- Open and close as a pair (open and close on the same curtain; the last line pulls back to reveal it was all a stage play).
- One or two short, hard rules for every shot. Example rules:

> **Rule for every shot:** something *happens* on screen. A character does something, something breaks, transforms, chases or falls.
> **Keep it text-light.** Tell every joke with pictures and acting. … No labels on things, no captions, and no signs that repeat the lyric (the karaoke already does that).

## 3. STORYBOARD.md format

```
## 5 · Obsolete (73–95.4) · parchment museum, ochre road

| Time | Lyric | Shot | Meaning on screen | Reads | Out |
```

- Chapter heading: number, name, time range, setting and palette.
- **Out is required**: how this shot hands over to the next. Cross-chapter hand-offs go in the Out column and in a shared hand-off registry, not only in code comments (a hand-off noted only in a comment is lost).
- **Meaning on screen**: the explainer graphic, acted pun, or lyric-as-graphic (by route).

## 4. Reads

Timing is the rule models get wrong most often.

- List what the viewer must understand in each shot, in order, each with start and end times.
- Each read needs time for the eye to find it, understand it and settle. Two important reads never overlap. Action can be fast; meaning must hold. Lead the eye before an important read (a look, a camera move, a light).
- **Shot length comes from the reads.** In a music video the lyric line is a hard limit: if the reads don't fit, cut a read; don't compress it.
- Counter-example: a first version packed seven reads (throw, fly back, arrive, fall in love, wave, reply, end) into a single second and nobody could tell what happened; giving the same content several seconds fixed it.

```
Logline: one sentence. <character> wants ___, but ___, so ___.
Shots:
  A  start–end  [transition in: ___]  what's seen · the EVENT · reaction · camera
     reads:  start–end  the first thing the viewer must understand
             start–end  the next one (where is the viewer's eye when it starts?)
```

## 5. Anchors instead of seconds

A shot's time is a rule over the data, so re-alignment re-times the video automatically (`scripts/resolve_shots.py`):

| Rule | Meaning |
|---|---|
| `beat_before_first_word` | last beat at or before the line's first word (+20 ms tolerance); never cuts into the word |
| `downbeat_after_line_end` | downbeat nearest the line's end; can fall before the last word ends — `validate_shots.py` flags that |
| `word_start` | a given word's start |
| `beat`, `downbeat` | absolute beat or bar index |
| `offset` | seconds added after the rule |

The first shot has no anchor: `t0: 0`. When a rule collides with the singing (a word 32 ms before the beat), widen the tolerance for that shot and write why in `notes`.

Inside chapters the same applies: `B = n => OFF + n * BEAT`, with the chapter's key beats listed in a comment; camera keys as `word.start + 0.26`. Zoom interpolates in log space; for zoom changes over ~4%, zoom about the fixed point of the two keys so a push reads as one move.

## 6. shots.json

Required per shot: `id`, `t0`, `t1`, `out`. Common fields: `anchor`, `chapter`, `lines`, `lead_on_screen`, `framing`, `action`, `camera`, `source` (`video` / `plate_2_5d` / `code`), `clip`, `plate`, `type` (how lyric text appears: subtitle, coverline, masthead, mass, karaoke, diegetic, none), `meaning`, `reads`, `device`, `accent`, `notes`. Top level: `duration`, `route`, `chapters`, `clips`, `plates`, `budget`.

Shot counts are a planning aid, not a target: a lyric video typically runs a few shots per ten seconds, and a timeline with few entries can still cut frequently when camera keys do sub-cuts.

## 7. Checks

`scripts/validate_shots.py` (errors fail the run): shots contiguous from 0 to the end; every shot has an `out`; reads inside the shot and not overlapping; no cut inside a sung word; every lyric line covered; lead on-screen share, video seconds, clip count and plate reuse within budget; no two clips sharing a first frame; the same non-cut transition repeated back to back.

`scripts/cut_stats.py`: share of cuts on beats, eighths and downbeats; shot lengths in seconds and beats per section; cut lead relative to the first word. Recompute before you state rhythm claims.

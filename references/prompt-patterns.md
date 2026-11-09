# Prompt patterns

Structures and short excerpts from prompts a reference production ran. Keep the structure, replace the content. Findings marked "measured" were checked on specific model versions ([tool-versions.md](tool-versions.md)); re-test on other models.

Contents: 1. Plates · 2. Character canon · 3. Identity method · 4. Audio-conditioned video · 5. Song generation

## 1. Plates

### Structure

```
[framing] of [canon block for that framing] [action / pose] [position in frame],
[concrete setting: place, objects, one recognisable joke prop],
[empty area reserved for type],
[chapter style words: palette with hex, lighting, grain / texture],
no text, no letters, no logos
```

Parameters: use the image model's "raw" / low-stylisation mode plus the director's style profile, so the profile carries taste rather than the model's default beautification. With SD / Flux: a fixed base model + style LoRA + the same style words.

### Style words: one set per chapter

Reuse one style phrase for every shot in a chapter; change it at chapter boundaries. Store the phrases in a file and read them when batching — typed by hand they drift ("only warm light" / "only warm note", with and without hex).

Prompt structure:

| Chapter | Style words (excerpt) |
|---|---|
| Night | `blue-black #0f1216 and steel blue, one small red lamp as the only warm note, fine silver-gelatin grain` |
| Pre-dawn | `pre-dawn slate grey, soft fog, one small ember-orange #db5c34 lamp` |
| Drop | `high-key white void, pure white paper light, hard clean black shadows` |

- Hex values lock colour well; most prompts in a large batch benefit from explicit hex codes.
- "One small red lamp as the only warm note" is lighting (one warm source in the scene) and is fine.
- **Lesson**: a large share of image prompts that asked for monochrome ("pure monochrome, no colour at all", "X as the only colour"). The model greyed out even the permitted accent, and the video went grey. Prompt full colour; do monochrome, duotone and halftone in post.

### Empty space for type

`the upper third empty fog` · `the right third empty dark` · `the left half of the frame empty black` · `vast calm negative space in the upper third`. Decide in the storyboard where the words go, then write the empty area and the subject's position into the prompt together.

### Blank props for printed words

`a huge blank white billboard` · `a blank white woven garment tag … the tag face empty for printing` · `the plain front panel of a washed black baseball cap` · `split-flap signs with blank black flaps` · `a paper wall calendar with an empty month grid`. Code prints the words in perspective, exactly timed.

### Example (from a reference production)

```
a vast low datacenter on a black plain at night, steam plumes rising from its roof, a row of loading bays lit white, one red aviation lamp, a small white robotaxi turning into the nearest bay, a passenger silhouette in its rear window, the top half empty night sky, blue-black #0f1216 and steel blue, one small red lamp as the only warm note, fine silver-gelatin grain, cinematic stillness, no text, no letters, no logos
```

## 2. Character canon: split by framing, one versioned file

Template: `assets/templates/canon.template.md` (human and non-human examples, self-check).

Pasting the whole outfit into every prompt caused two problems: close-up prompts that still mention boots or a skirt pull the framing wider, and pasting produced splice errors. Later batches cut the description by framing:

| Framing | Describe up to |
|---|---|
| CU | ethnicity and skin, hair, signature colour, hair accessory, headset |
| MCU | + top |
| MS | + bottom and accessories |
| FS / WS | + footwear |

- **Always state ethnicity and skin tone** for humans; for non-human characters, species, anatomy (limb, wing, horn counts) and colour hex. Without it the model drifts shot to shot and plates have to be redone.
- A silhouette readable at thumbnail size plus one small signature colour, ideally the accent colour.
- Version the canon and diff it before each batch; canon drifts silently (one batch loses a hair clip, another writes "knee boots" where the first wrote "knee-high boots").
- Add "upright" to sitting, kneeling and lying poses.

Pre-submit check (common submission errors):
- possessive splices: `black knee-high boots's black knee-high boots` (unnoticed for three batches);
- the same prop twice;
- a close-up that lists boots;
- positive text appended after the negative tail and contradicting the prompt (`… no logos, … eyes on the lens` after `eyes closed`);
- chapter style words not matching the storyboard chapter.

Casting batch (first batch): 3 looks × {turnaround sheet (front, three-quarter, side, back on grey seamless paper), one full-body shot in the target setting, an expression sheet (neutral, faint smile, singing, eyes closed, over the shoulder, laughing)}, plus shared detail shots (label, hem in motion, motion-blurred full body).

## 3. Identity method: test small, then lock

Checked on one image-model version:

| Method | Result |
|---|---|
| Text canon + ethnicity | **adopted** for all later batches |
| Image-model identity swap with another model | drifted from the plate style; a lying pose was refused |
| An omni-reference parameter | not supported by that version; every prompt rejected |
| Whole face sheet as image reference | imported the grid layout: a floating giant head |
| Single face as image reference | over-constrained: medium shots became busts, wide shots got a giant head |
| Image weight per framing (1.0 / 0.5 / 0.3) | no usable image |
| Size ladder in an empty studio ("a third of the frame" / "a tenth") | one batch, abandoned: "a third" came back knee-up, extreme wides failed |

For a tiny figure in a wide shot, let the environment dominate the description (`a vast … hall, … a tiny figure far away`) instead of stating a ratio. Open models can train a character LoRA — the principle "test small, then lock" still holds.

## 4. Audio-conditioned video

Templates and procedure: [lipsync-production.md](lipsync-production.md). General rules: physical description only (subject, action, camera, rhythm, light), no style words; state constraints explicitly (`Locked camera`, `No cuts`, `no head turns`, `whole body from head to boots in frame the entire time`); first frames are ungraded full-colour plates.

## 5. Song generation

Style field: genre + BPM + metre + one adjective per instrument (drums, bass, synths, strings) + verse vocal (gender, delivery, "every word crisp and intelligible") + chorus vocal + structural events (call-and-response, stacked chants in the drop, key change into the last chorus) + mood words + mix. A style field is one line: genre, tempo, metre, one adjective per instrument, vocal quality, mood, and mix.

Exclude field: the directions it is most likely to drift into (e.g. `rap, rock guitar, lo-fi, male lead vocal, mumbled vocals`).

Lyrics field:
- Section tags carry delivery: `[Verse 1 - spoken, deadpan]`, `[Chorus - sung, female vocal]`, `[Drop - chanted, stacked voices]`, `[Final Chorus - key change up]`, `[Outro - spoken, music falls away]`.
- Spell numbers and acronyms as spoken, identical in the aligner and video prompts.
- Density: spoken delivery is dense, roughly one syllable per eighth note; sung choruses are looser; held hooks are sparse.
- A device code can render that advances through the choruses (a countdown), and a changed last chorus.
- Hooks that repeat many times across the song.

Prompted BPM and length are wishes: the produced tempo can drift from the prompt, and a short lyric draft can end up in a much longer song. Measure after generation.

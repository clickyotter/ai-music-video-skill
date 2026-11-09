# Prompt patterns

Structures and short excerpts from prompts a reference production ran. Keep the structure, replace the content. Findings marked "ROUTE-A-measured" were measured on specific model versions ([tool-versions.md](tool-versions.md)); re-test on other models.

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

ROUTE-A excerpts:

| Chapter | Style words (excerpt) |
|---|---|
| Night | `blue-black #0f1216 and steel blue, one small red lamp as the only warm note, fine silver-gelatin grain` |
| Pre-dawn | `pre-dawn slate grey, soft fog, one small ember-orange #db5c34 lamp` |
| Drop | `high-key white void, pure white paper light, hard clean black shadows` |

- Hex values lock colour well (ROUTE-A: 45 of the 49 prompts in its narrative batch had hex).
- "One small red lamp as the only warm note" is lighting (one warm source in the scene) and is fine.
- **Lesson**: 80 of ROUTE-A's 188 image prompts asked for monochrome ("pure monochrome, no colour at all", "X as the only colour"). The model greyed out even the permitted accent, and the video went grey. Prompt full colour; do monochrome, duotone and halftone in post.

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

ROUTE-A first pasted the whole outfit into every prompt. Two problems: close-up prompts that mention a skirt and boots pull the framing wider (19 of 35 close-up prompts still listed boots; one close-up plate came back as a half-body shot), and pasting produced splice errors. Later batches cut the description by framing:

| Framing | Describe up to |
|---|---|
| CU | ethnicity and skin, hair, signature colour, hair accessory, headset |
| MCU | + top |
| MS | + bottom and accessories |
| FS / WS | + footwear |

- **Always state ethnicity and skin tone** for humans; for non-human characters, species, anatomy (limb, wing, horn counts) and colour hex. ROUTE-A-measured: without it the model drifted shot to shot and 12 plates were redone.
- A silhouette readable at thumbnail size plus one small signature colour, ideally the accent colour.
- Version the canon and diff it before each batch; ROUTE-A's canon drifted silently (one batch lost the hair clip; "knee boots" vs "knee-high boots").
- Add "upright" to sitting, kneeling and lying poses.

Pre-submit check (errors that really happened in ROUTE-A):
- possessive splices: `black knee-high boots's black knee-high boots` (unnoticed for three batches);
- the same prop twice;
- a close-up that lists boots;
- positive text appended after the negative tail and contradicting the prompt (`… no logos, … eyes on the lens` after `eyes closed`);
- chapter style words not matching the storyboard chapter.

Casting batch (first batch): 3 looks × {turnaround sheet (front, three-quarter, side, back on grey seamless paper), one full-body shot in the target setting, an expression sheet (neutral, faint smile, singing, eyes closed, over the shoulder, laughing)}, plus shared detail shots (label, hem in motion, motion-blurred full body).

## 3. Identity method: test small, then lock

ROUTE-A-measured on one image-model version:

| Method | Result |
|---|---|
| Text canon + ethnicity | **adopted** for all later batches |
| Image-model identity swap with another model | drifted from the plate style; a lying pose was refused |
| An omni-reference parameter | not supported by that version; all 8 prompts rejected |
| Whole face sheet as image reference | imported the grid layout: a floating giant head |
| Single face as image reference | over-constrained: medium shots became busts, wide shots got a giant head |
| Image weight per framing (1.0 / 0.5 / 0.3) | 20 prompts, no usable image |
| Size ladder in an empty studio ("a third of the frame" / "a tenth") | one batch, abandoned: "a third" came back knee-up, extreme wides failed |

For a tiny figure in a wide shot, let the environment dominate the description (`a vast … hall, … a tiny figure far away`) instead of stating a ratio. Open models can train a character LoRA — the principle "test small, then lock" still holds.

## 4. Audio-conditioned video

Templates and procedure: [lipsync-production.md](lipsync-production.md). General rules: physical description only (subject, action, camera, rhythm, light), no style words; state constraints explicitly (`Locked camera`, `No cuts`, `no head turns`, `whole body from head to boots in frame the entire time`); first frames are ungraded full-colour plates.

## 5. Song generation

Style field: genre + BPM + metre + one adjective per instrument (drums, bass, synths, strings) + verse vocal (gender, delivery, "every word crisp and intelligible") + chorus vocal + structural events (call-and-response, stacked chants in the drop, key change into the last chorus) + mood words + mix. ROUTE-A's style field began `fashion show electroclash techno, 128 BPM, 4/4, dry analog kick, rolling acid bassline, …` and ran about 95 words.

Exclude field: the directions it is most likely to drift into (e.g. `rap, rock guitar, lo-fi, male lead vocal, mumbled vocals`).

Lyrics field:
- Section tags carry delivery: `[Verse 1 - spoken, deadpan]`, `[Chorus - sung, female vocal]`, `[Drop - chanted, stacked voices]`, `[Final Chorus - key change up]`, `[Outro - spoken, music falls away]`.
- Spell numbers and acronyms as spoken, identical in the aligner and video prompts.
- Density, ROUTE-A-measured: spoken ≈ 4 syllables/s (≈ 7 per bar at 132 BPM); sung chorus 2–3.5; held hooks 0.75–1.
- A device code can render that advances through the choruses (a countdown), and a changed last chorus.
- Hooks that repeat (ROUTE-A: the title hook 7 times).

Prompted BPM and length are wishes: ROUTE-A prompted 128 BPM and got 131.5 → 133.9; lyrics written for 2:15 became a 5:06 pick. Measure after generation.

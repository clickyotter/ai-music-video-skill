# Case: ESCAPE VELOCITY (September 2026)

A 5:06 lyric music video: a techwear fashion show where each "Look N" is a Silicon Valley meme, walked by an AI model who is also a fashion model; a split-flap board counts down "18 MONTHS TO ESCAPE THE PERMANENT UNDERCLASS" until it flips to "THERE IS NO UNDERCLASS" and the runway lifts off. Directed by **anabology**; Claude (Claude Code) was the production team. Source: anabology's public write-up *How ESCAPE VELOCITY was made* and its materials (see CREDITS.md). Quotes below are short excerpts from that write-up's direction log; copyright stays with the author.

Contents: 1. Numbers · 2. Lessons from the direction log · 3. Breakdown of the master (edit rhythm, colour, overlay, hook, lyric modes, explainer graphics, blank props) · 4. The one-prompt brief it started from

## 1. Numbers

| | |
|---|---|
| Song | Suno, 5:06.4, 131.5 → 133.9 BPM (prompted 128) |
| Edit | 141 planned shots, 157 measured, 9 chapters; every word on screen at its time |
| Plates | 188 prompts, 15 batches, 636 images, 130 used; 69% new content, 20% regenerations and variants, 11% identity experiments; 159 prompts ran to completion (4 images each) |
| Video | 47 clips + 30 covers, 91 submissions, 421 s at 720p, ≈ $93; ≈ 86% of sung seconds measured in sync |
| Rework | 15 of 24 singing clips needed covers; 0 of 23 motion clips |
| GPU steps | stems, beats, word alignment, depth maps, object tracking, a lip-sync fallback, exemplar-based video colourisation |
| Render | 7354 frames at 1080p, ≈ 63 min on 4 cores, CRF 16 |
| Time | ≈ 19 hours wall clock; ≈ 50 director messages |
| Claude | 1.4 B tokens ≈ $626 at API rates: animation $301 / main session $185 / storyboard $95 / research and lyrics $44; 96% cache re-reads |

## 2. Lessons from the direction log

| When | What the director said (excerpt or paraphrase) | Lesson |
|---|---|---|
| start | "dig into what made it so great" | take the reference apart first |
| +0:26 | listed each tool's quota; "two phases: 1- planning … and then we'll make our entire one" | inventory resources; plan, then execute |
| +0:48 | image edits for new angles; "dont sleep on" editing inside the same image model | edit with a high-fidelity model for angles, with the same model for in-style tweaks |
| +0:48 | the accent "dont need to be restricted to one color the whole time" | the accent can change by chapter |
| +0:55 | "be really rigorous and then do the seedance prompts only when sure they will work" | be confident before paying |
| +2:18 | picked the full 5-minute version | the human picks the song; the length follows it |
| +2:19 | "i want it to be a lyric video too" | requirements arrive late; broadcast them |
| +2:23 | work autonomously; ping only if a paid tool fails | align, then run |
| +2:46 | lyrics on beat, "have everything be quite dense" | density and beat are the floor |
| +3:33 | "show me the short clip w audio before wasting time on the latent sync" | show a result before building a fallback |
| +3:35 | "like grimes vids … just sync most lips" | most lips, not all |
| +3:39 | "you must just be doing it wrong" (pointing to a community trend) | when told a tool can do it, study how the community does it |
| +3:50 | condition every clip on audio, then replace with the master audio | audio in the loop; master audio out |
| +4:05 | "its perfectly synced while in seedance, but the audio changes when it desyncs … create a cut and make another clip" | the divergence-and-cover method |
| +4:24 | a target around $70, "up to $150" acceptable | two-level budget |
| +4:55 / +5:12 | identity swap drifted; a face reference caused giant heads in wide shots | identity by text canon |
| +5:24 | the model changed the lead's ethnicity between shots until it was stated | always state ethnicity |
| +5:50 | "not just animated lyrics but things that fit the words … almost explaining the words with visuals" | explainer graphics |
| +6:31 | no two clips from the same first frame; layered, varied 2.5D; bold transitions "but also not overdone" | variety rules |
| +6:33 | a reversed head; the ending reused plates (one plate in 8 shots, others in 7 and 6) | human review of contact sheets catches what agents miss |
| +15:37 | v1 "way too.. gray … loses the Midjourney magic" | stylisation must not kill saturation |
| +22:06 | write the lessons down, gather the assets | wrap-up |

## 3. Breakdown of the master

1920×1080, 24 fps, 306.4 s. Shot detection + beat grid + per-second colour and density measurements; inferences are marked.

### Edit rhythm

156 detected boundaries (157 shots; more than the 141 planned because of push-ins, cover seams and single-frame shots inside transitions).

| Grid | Cuts within ±1 frame (42 ms) | Random baseline |
|---|---|---|
| beat | 61% | 19% |
| eighth note | **79%** | 38% |
| downbeat | 17% | 5% |

- Cuts sit on the eighth-note grid, not only on bar lines. Beat cuts cluster on **beat 4** (37 vs 27 on beat 1; 14 of 18 in verse 1): verses cut on the pickup of the spoken line. (Downbeats were inferred from chord changes — the least certain number here.)
- The drop switched grids: 12 of 23 cuts on off-beat eighths.
- Median shot 1.83 s ≈ **4 beats**; 10–90% 0.25–3.3 s. Commonest lengths: 4 beats (34), half a beat (22, flash bursts), 5 (18), 3 (17).

| Section | Cuts/min | Median shot (beats) | Note |
|---|---|---|---|
| intro | 41 | 3.8 | |
| verse 1 | 34 | **4.0** | a bar per shot |
| pre-chorus 1 | **59** | **2.0** | fastest; the countdown drives it |
| chorus 1 | **20** | **5.8** | slowest; singing close-ups; cleanest frames |
| verse 2 | 25 | 4.4 | |
| pre-chorus 2 | 48 | 3.0 | |
| chorus 2 | 27 | 5.1 | |
| bridge | 31 | 4.9 | 6.5 without flash cuts |
| drop | 46 | 3.6 | off-beat cuts, half-beat bursts, densest |
| final chorus | 24 | 4.9 | |
| outro | 17 | 4.1 | last shots hold 7–11 s |

Half-beat flash bursts (4–5 shots in about a second) appear 3 times.

Transitions (65 boundaries classified by hand): hard cut 29; geometric wipe 12 (wedge, slit, bands, diagonal, torn shards, iris, blinds, starburst); glitch / data smear / pixel blocks 6; white flash 6; graphic match or push-through 5; halftone / dither / ghost dissolve 4; jump-cut push-in on the same subject 3; split-flap wipe 1; push 1. About 60% of boundaries are single-frame. Multi-frame transitions cluster in the drop (14 of 23), bridge (9) and verse 2 (7); each chorus has 1–2.

### Colour and density

| Section | L\* | Colour | Note |
|---|---|---|---|
| intro, verse 1 | 24–27 | cold; 43% of pixels near-black | night |
| pre-chorus 1 | | accent orange 5.1% (countdown cards) | accent peak |
| chorus 1 | | saturation 0.48 (highest), warmest | |
| verse 2 → chorus 2 | 31 → 53 | colder, pale blue fog | dawn |
| bridge | | saturation 0.16 (greyest) | white fog |
| drop | **63.5** (brightest) | 36% near-white | high-key white |
| outro | 63 | 28% near-white | |

Accent orange stays under 1% of the frame outside pre-chorus 1 and chorus 1. Edge density after descreening and type/graphic coverage move with edit speed: chorus 1 cleanest (3.4% / 4.1%), drop densest (9.2% / 15.9%, UI panels 33% of the frame).

### Overlay (every frame)

| Where | What |
|---|---|
| top left | `LOOK 03 / 11`, advancing per chapter |
| top right | show title + a small audio meter; the countdown module (split-flap digits + tracked-out `MONTHS TO ESCAPE`), ending as `THERE IS NO UNDERCLASS`, `END OF SHOW` |
| bottom | a scrolling ticker turning the lyric's jokes into growing counters |
| bottom right | timecode |
| edges | ruler ticks, crop marks |
| full frame | fine halftone / grain |

Inference: this layer plus shared style words make shots from different sources read as one show.

### Opening hook (0–10 s, before the voice)

Type from frame 0 (a scrambled line decoding into the countdown slogan) as the lead opens her eyes; a CV readout on her face; the title card as a garment tag with care icons and a barcode; the first meme within 6 s; a half-beat flash burst at 7.6–8.3 s lifting the vocal entry.

### Lyric modes

subtitle (small sans, current word in accent) · coverline block (`Look 03. Dad cap:`) · half-screen masthead word · word-by-word stacking on the chorus hook · split-flap / tracked-out type · ghost type behind the subject · vertical repetition fading line by line · printed on blank props · mass (tiny text filling the frame on eighths in the drop). Condensed bold for display, mono for UI, regular sans for subtitles.

### Explainer graphics (one per line)

fake UI (a coding-agent terminal running out of usage, a usage bar, a robotaxi passenger screen, a poll flipping during the chorus) · documents and tags (a payslip, a tag card per look, a wash label) · charts (an equation, a sine of vibes, a countdown staircase, a seismograph, an ECG, a throttle gauge) · measurements (a ramp profile with distance to the edge, a calendar with months crossed out, a map, a thermometer) · CV boxes with labels and confidences · a slider between two moods that snaps on the chorus word.

### Blank props

Plate prompts asked for blank billboards, tags, cap fronts, split-flap boards and notices; on screen those surfaces carry exactly the lyric's words, in perspective. Inference: generated blank, printed by code.

## 4. The one-prompt brief it started from

EV started from a remake of the same P(doom) song by **@donaldjewkes**, made from a single long Claude prompt (itself remaking an earlier Opus video by @other__reality; see CREDITS.md). Paraphrased points of that prompt, useful as a brief checklist:

- Use the song; think hard about visualising each line; any style, abstract motion allowed.
- Research references freely, including how other music videos (e.g. K-pop) steer attention.
- Character sheets first, then dancers, side characters and sets; a video model for base footage.
- Not every line needs lip-sync; cutaways without the character are normal.
- Survey the moment's memes and events; inserting found footage ("internet brutalism") is allowed — mind the rights.
- A strong visual hook; the opening lyrics bigger and bolder.
- Cut the song into segments as audio references for the video model; build a verification loop for sync.
- The video can be a base that JS redraws over (rotoscope idea).
- Hold attention with on-screen text; compose for big type (character right, words left); alternate captions and big words.
- Plan rigorously or it will feel stitched together; watch the whole thing repeatedly, screenshot, go back and fix.
- No Pixar look, no "GPT slop".

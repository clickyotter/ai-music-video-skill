# Tool versions, prices and obsolete methods

The rest of the skill describes capabilities. This file records which versions the findings were measured on. When a tool changes, re-test the findings that depend on it.

## Measured on (as of September 2026)

| Finding | Tool and version | Sample |
|---|---|---|
| Plates, style profile, identity methods | Midjourney v8.2, `--raw --hd` + personal profile | 188 prompts, 15 batches, 636 images |
| Audio-reference lip-sync, cover modes, failure features | Seedance 2.5 via OpenRouter, reference-audio mode (`@Image1 sings @Audio1`) | 47 clips + 30 covers, 91 submissions |
| Song prompt fields, BPM/length drift | Suno v6, custom mode | one song (5:06) |
| Lip-sync fallback | LatentSync | 2 uses |
| Colour rescue for washed-out clips | Deep Exemplar video colourisation, each shot's own plate as exemplar | ROUTE-A v2 |
| Stems / alignment / beats / tracking | htdemucs(_ft), wav2vec2 & MMS_FA CTC alignment, librosa, Grounding DINO | ROUTE-A, ROUTE-C |
| Whisper cross-check | mlx-whisper large-v3-turbo (Apple Silicon only) | ROUTE-C |
| Agents | Claude Opus 5.5 in Claude Code (ROUTE-A with 1 M context; efforts default / high / max; BASE-B test films at xhigh) | ROUTE-A, ROUTE-B, BASE-B, ROUTE-C |
| Renderers | custom JS canvas engine (ROUTE-A); p5.js + p5.brush in headless Chrome (ROUTE-B, BASE-B); three.js + GLSL + Canvas2D, bun + Vite, playwright-core (ROUTE-C) | |

## Prices seen (September 2026; check current pricing)

- Seedance 2.5 via OpenRouter: ≈ $0.22 per generated second, ≈ $1 per submission; ROUTE-A spent ≈ $93 for 421 s of 720p.
- Midjourney and Suno: subscriptions.
- Claude: ROUTE-A's usage priced at API rates ≈ $626 (paid under a subscription).
- Hardware used by the reference productions: ROUTE-A ran GPU steps on a home RTX 3090 Ti; ROUTE-C rendered 4K on an Apple M5 Pro (≈ 2.5 h for the song).

## Obsolete or failed on the measured versions

<details>
<summary>Identity and composition methods that failed on Midjourney v8.2</summary>

- `--oref` (omni reference): not supported by v8.2; all 8 prompts rejected.
- `--iw` per framing (1.0 / 0.5 / 0.3) with a face reference: 20 prompts, no usable image.
- Whole face sheet as image reference: grid layout leaked in (floating giant head).
- Single face reference: medium shots became busts; wide shots gained a giant head.
- Stated size ratios in an empty studio: "a third of the frame" came back knee-up; extreme wides failed.
- GPT image identity swap: drifted from the plate style; a lying pose refused.

</details>

<details>
<summary>Lip-sync prompting that failed on Seedance 2.5</summary>

- Describing mouth motion ("jaw opens on each vowel") with the full mix: no lip-sync. The reference syntax plus the isolated vocal window worked.

</details>

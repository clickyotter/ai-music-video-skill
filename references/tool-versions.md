# Tool versions, prices and obsolete methods

The rest of the skill describes capabilities. This file records which versions the findings were checked on. When a tool changes, re-test the findings that depend on it.

## Checked on (as of September 2026)

| Finding | Tool and version |
|---|---|
| Plates, style profile, identity methods | Midjourney v8.2, `--raw --hd` + personal profile |
| Audio-reference lip-sync, cover modes, failure features | Seedance 2.5 via OpenRouter, reference-audio mode (`@Image1 sings @Audio1`) |
| Song prompt fields, BPM/length drift | Suno v6, custom mode |
| Lip-sync fallback | LatentSync |
| Colour rescue for washed-out clips | Deep Exemplar video colourisation, each shot's own plate as exemplar |
| Stems / alignment / beats / tracking | htdemucs(_ft), wav2vec2 & MMS_FA CTC alignment, librosa, Grounding DINO |
| Whisper cross-check | mlx-whisper large-v3-turbo (Apple Silicon only) |
| Agents | Claude Opus 5.5 in Claude Code; larger context helps on long sessions; higher effort helps on test films |
| Renderers | custom JS canvas engine; p5.js + p5.brush in headless Chrome; three.js + GLSL + Canvas2D, bun + Vite, playwright-core |

## Prices seen (September 2026; check current pricing)

- Seedance 2.5 via OpenRouter: ≈ $0.22 per generated second, ≈ $1 per submission.
- Midjourney and Suno: subscriptions.
- Claude: token pricing at API rates; a subscription can change the effective cost.
- GPU steps can run on a consumer desktop GPU; 4K render fits on a modern Apple Silicon laptop.

## Obsolete or failed on the checked versions

<details>
<summary>Identity and composition methods that failed on Midjourney v8.2</summary>

- `--oref` (omni reference): not supported by v8.2; every prompt rejected.
- `--iw` per framing (1.0 / 0.5 / 0.3) with a face reference: no usable image.
- Whole face sheet as image reference: grid layout leaked in (floating giant head).
- Single face reference: medium shots became busts; wide shots gained a giant head.
- Stated size ratios in an empty studio: "a third of the frame" came back knee-up; extreme wides failed.
- GPT image identity swap: drifted from the plate style; a lying pose refused.

</details>

<details>
<summary>Lip-sync prompting that failed on Seedance 2.5</summary>

- Describing mouth motion ("jaw opens on each vowel") with the full mix: no lip-sync. The reference syntax plus the isolated vocal window worked.

</details>

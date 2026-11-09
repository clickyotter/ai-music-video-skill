# Reference: fashion-show lyric video methods

A production pattern for a generated-plate lyric video: a single runway setting, one "Look N" per Silicon Valley meme, and a split-flap board counting down a slogan that flips at the climax. This document records only transferable methods. It contains no production figures from any specific film.

## Route shape

- One continuous setting carries the whole song. Each verse or chapter advances the show (a new look, a new card on the board).
- A running device (countdown board, thermometer, meter) changes state with the lyric and resolves in the final chorus.
- Every sung line has a matching visual. The picture explains the words instead of only decorating them.
- The opening before the first vocal acts as a hook, not as a wait.

## Decision rules

Each row is a decision that changes the film, stated as a rule.

| Stage | Rule |
|---|---|
| start | Take the reference apart before building. Identify what made it work. |
| first pass | Inventory resources (tool quotas, assets, budget) before planning. Plan, then execute. |
| mid | Use a high-fidelity image model for new angles and the same model for in-style tweaks. |
| mid | The accent colour can change by chapter; it does not have to stay fixed for the whole film. |
| mid | Be rigorous before spending money: only run paid generations when the prompt is certain to work. |
| mid | The human picks the song; the length follows the song, not a target duration. |
| mid | Requirements arrive late. Broadcast them to every agent as soon as they land. |
| mid | Work autonomously. Ping the human only when a paid tool fails. |
| mid | Lyrics on the beat and high visual density are the floor, not a stretch goal. |
| mid | Show a short clip with audio before investing in a clever fallback. |
| mid | Most lips in sync is enough; do not block on every lip. |
| mid | When told a tool can do something, study how the community uses it instead of assuming the tool is broken. |
| mid | Condition every clip on audio, then replace the track with the master audio in the edit. |
| mid | When generated audio desyncs, cut at the divergence and make a new clip rather than stretching. |
| mid | Set two budgets: a target and a hard upper bound. |
| mid | Identity drift returns when a face reference is used in wide shots; identity by text canon is more stable. |
| mid | Always state ethnicity and other identity facts; the model changes them between shots otherwise. |
| late | Do not only animate the lyrics. Make visuals that explain the words. |
| late | No two clips from the same first frame. Layer and vary 2.5D depth. Bold transitions, but not on every cut. |
| late | Review contact sheets by hand; humans catch reversed heads and reused plates that agents miss. |
| late | Stylisation must not kill saturation. A grade that turns everything grey loses the point. |
| end | Write the lessons down and collect the assets before the session ends. |

## Edit and rhythm methods

- Cuts sit on the eighth-note grid, not only on bar lines. Verse cuts land on the pickup of the spoken line (typically beat 4, not beat 1).
- The median shot holds about one bar (four beats). Flash bursts of half a beat appear in the drop.
- Section speed is deliberate: the pre-chorus is the fastest and the chorus the slowest. The drop changes grid and cuts on off-beat eighths.
- Most boundaries are single-frame cuts. Multi-frame transitions cluster in the drop, the bridge and verse 2.
- Transition vocabulary mixes hard cut, geometric wipe, glitch or data smear, white flash, graphic match, halftone dissolve and push-in. A wipe reads as a cut; a carried object reads as continuity.

## Colour and overlay methods

- Colour follows the song's arc: cold and near-black at night, a warm saturated chorus, a pale or grey bridge, a high-key bright drop.
- The accent colour is owned by specific sections. Outside them it stays under a small share of the frame.
- A permanent overlay layer ties shots from different sources into one show: corner labels advancing per chapter, a running device, a ticker, timecode, ruler ticks and grain.
- Generated plates ask for blank surfaces (billboards, tags, cap fronts, boards). Code prints the lyric words onto those surfaces in perspective.

## Lyric display methods

- Use several lyric modes in one film: subtitle with the current word in the accent, a coverline block, a half-screen masthead word, word-by-word stacking on the hook, split-flap or tracked-out type, ghost type behind the subject, printed type on props, and dense small text on fast eighths.
- Display face is condensed bold, UI text is mono, subtitles are regular sans.
- One explainer graphic per line: fake UI, documents and tags, charts, measurements, CV boxes, or a slider that snaps on the hook word.

## One-prompt brief

A useful starting brief for an all-or-mostly-generated lyric video, written as a checklist:

- Use the song; think hard about visualising each line; any style, abstract motion allowed.
- Research references freely, including how other music videos steer attention.
- Character sheets first, then dancers, side characters and sets; a video model for base footage.
- Not every line needs lip-sync; cutaways without the character are normal.
- Survey the moment's memes and events; inserting found footage ("internet brutalism") is allowed — mind the rights.
- A strong visual hook; the opening lyrics bigger and bolder.
- Cut the song into segments as audio references for the video model; build a verification loop for sync.
- The video can be a base that JS redraws over (rotoscope idea).
- Hold attention with on-screen text; compose for big type (character right, words left); alternate captions and big words.
- Plan rigorously or it will feel stitched together; watch the whole thing repeatedly, screenshot, go back and fix.
- No Pixar look, no generic AI imagery.

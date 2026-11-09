# Credits

This skill distils methods from three music videos made with Claude, and from their public materials. It quotes short excerpts for commentary and teaching; those excerpts remain the property of their authors and are not covered by this repository's MIT license.

## Source works

- **ESCAPE VELOCITY**, directed by **anabology** and produced with Claude (Claude Code). The author shared the write-up *How ESCAPE VELOCITY was made* (a PDF plus the full prompt and direction record) at https://drive.google.com/drive/folders/1OKYaR5Kv5lOeIROUtigpPZtCWauUJ01y. This repository quotes short excerpts of its direction log and prompts. Internal tools named in that write-up are not part of this repository; `scripts/avsync_check.py` is an independent implementation modelled on the diagnostic plots the write-up shows.
- **The "one prompt" P(doom) remake** by **@donaldjewkes**, remaking an earlier Opus video of the same song by **@other__reality** (https://x.com/other__reality/status/2102514581684052169). The brief checklist in `references/cases/escape-velocity.md` paraphrases that prompt.
- **PDoomVideo** by John Heibel, https://github.com/JohnHeibel/PDoomVideo. No license declared; this repository only describes its methods and quotes a few lines.
- **ClaudeAnimationBase** by John Heibel, https://github.com/JohnHeibel/ClaudeAnimationBase, MIT.
- **pdoom-video** by Giacomo Magnanini (mexicat), https://github.com/mexicat/pdoom-video, MIT (code only; its song, lyrics and lyric data are excluded). `scripts/fit_beat_grid.py` and parts of `scripts/check_timebase.py` and `scripts/align_lyrics.py` adapt methods from its `analysis/` code.

## The song

*I'm Upping My P(doom)* has lyrics by **osmarks**, built on an opening verse and chorus by **MusicPerson**, with lines suggested on the EleutherAI Discord and help from Claude on the outro and final chorus; the original was generated with Udio (November 2024, https://www.youtube.com/watch?v=uEB5E67vcPA; the lyrics are explained at https://docs.osmarks.net/hypha/p(doom)_song_objectively_correct_interpretation). The "Claude-Pop" version used by the P(doom) videos was made with Suno and posted by **deckard (@slimer48484)**. This repository quotes at most single lines.

## Trademarks

Claude, Clawd and Anthropic; Midjourney; Suno; Udio; Seedance (ByteDance); Kling (Kuaishou); Wan; OpenRouter; and other product names are trademarks of their owners. This project is not affiliated with or endorsed by any of them. Clawd is Anthropic's mascot and is not licensed by this repository.

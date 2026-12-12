<div align="center">

# AI Music Video Skill

**把歌曲变成可检查的时间轴，用代码画出卡点的音乐视频。**

[试听 16 秒样片](https://clickyotter.github.io/ai-music-video-skill/) · [安装](#安装) · [脚本速查](scripts/README.md) · [工作流](SKILL.md) · [报告问题](https://github.com/clickyotter/ai-music-video-skill/issues)

![Python](https://img.shields.io/badge/Python-3.9+-356a96)
![FFmpeg](https://img.shields.io/badge/FFmpeg-5.1+-208746)
[![License](https://img.shields.io/badge/License-MIT-f44e1c)](LICENSE.md)

</div>

给 Codex、Claude Code CLI 或 DeepSeek Harness 一首歌和一份歌词，让编码代理先整理节拍、分镜与字幕，再为作品编写渲染代码。在导出整首歌之前，就能检查切点有没有踩准、歌词有没有留够阅读时间。

适合做歌词 MV、节奏图形、代码绘制的场景和终端动画。你提供音乐和创作方向，Skill 提供制作流程与检查脚本。画面由作品自己的渲染器生成，默认流程不依赖指定的媒体生成服务。

## 先试一条时间轴

[浏览器样片](https://clickyotter.github.io/ai-music-video-skill/) 使用 120 BPM 的合成乐段。每 8 拍换一次画面，四段共 16 秒。拖动播放头，再对照 [节拍数据](docs/audio.json) 和 [分镜数据](docs/shots.json)。

| 时间 | 镜头 | 运动 |
| --- | --- | --- |
| 00–04 s | 频率 | 低音推动圆环扩张 |
| 04–08 s | 共振 | 平行波形随节拍起伏 |
| 08–12 s | 跃迁 | 星点由中心向外发散 |
| 12–16 s | 回声 | 余波沿轨道收拢 |

## 安装

准备 Git、Python 3.9+，本地音视频处理还需要 FFmpeg 5.1+ 和 ffprobe。以下示例用于新安装，目标目录应为空或不存在。

```sh
git clone https://github.com/clickyotter/ai-music-video-skill.git ~/.agents/skills/ai-music-video
cd ~/.agents/skills/ai-music-video
python3 scripts/validate_shots.py --shots docs/shots.json --audio docs/audio.json --strict
python3 scripts/cut_stats.py --shots docs/shots.json --audio docs/audio.json
```

预期严格校验为 `0 errors, 0 warnings`，统计显示 3 个切点全部落在强拍上。Windows 可按本机配置将 `python3` 换成 `python` 或 `py -3`。

**Codex** 可直接发现共享目录。若要让 **Claude Code CLI 和 DSH** 也使用同一份文件，在上述目录运行以下命令。

```sh
python3 scripts/install-shared.py
```

脚本为 `~/.claude/skills` 和 `~/.dsh/skills` 创建目录符号链接，遇到路径冲突会停止。Windows 需具备创建符号链接的权限。完成后开启新的代理会话。

## 第一个作品

在独立的作品目录放好有权使用的音频与歌词，向代理发出这样的请求。

> 用 ai-music-video 为 song.wav 和 lyrics.lrc 做一支 1920×1080、24 fps 的歌词 MV。先按乐段标出强拍与转场，给我一份分镜表。只用本地代码绘图，先输出副歌 8 秒预览和切点检查结果，确认后再导出全片。

| 阶段 | 交付物 | 工具与说明 |
| --- | --- | --- |
| 声音 | 最终混音的节拍、起点和时长 | [时间基准](scripts/check_timebase.py) · [节拍拟合](scripts/fit_beat_grid.py) |
| 歌词 | 逐行或逐词的可读区间 | [歌词对齐](references/lyric-alignment.md) |
| 分镜 | 每个镜头的起止、动作和转场 | [分镜格式](references/storyboard.md) · [解析](scripts/resolve_shots.py) |
| 预览 | 可重现的短片与切点统计 | [代码动画](references/code-animation.md) · [严格校验](scripts/validate_shots.py) |
| 验收 | 成片、接触表与音画核对 | [接触表](scripts/contact_sheet.py) · [音画检查](scripts/avsync_check.py) |

## 常见问题

**只有 LRC 能逐词扫色吗？** 默认按整行显示。可靠的逐词时间需要词级标注或额外对齐。估算时间带有近似标记，声学对齐是可选步骤，不会因为缺少时间戳就自动下载模型。

**为什么没有一键生成 MP4 的命令？** 不同作品的画面逻辑和渲染后端不同。代理需要在作品目录编写或复用渲染器，再调用编码工具。网页样片使用独立的浏览器渲染代码。

**如何补依赖？** 按需使用 `uv run scripts/fit_beat_grid.py --help`，或在独立虚拟环境中安装 [分析依赖](scripts/requirements.txt)。不同渲染后端的要求见 [兼容性说明](references/runtime-compatibility.md)。

**音乐会上传吗？** 本地脚本可以在本机处理素材。代理能看到哪些文件、是否向模型发送内容，取决于所用客户端及权限配置。请把原始素材、凭据、缓存和导出视频留在自己的作品目录。

## 参与开发

提交问题时附上系统、脚本版本、最小时间轴与预期切点。修改校验逻辑请重跑上面的 16 秒样例，并提供覆盖异常输入的例子。请勿在公开 issue 中附上未获授权的完整歌曲或歌词。

[MIT 许可](LICENSE.md) · [个人主页](https://clickyotter.github.io/)

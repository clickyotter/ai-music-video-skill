# 代码音乐视频 Skill

FlashPoint007 维护的本地代码制作能力，支持音乐视频、歌词动画、TUI 动画、分镜和时间轴检查。
Codex、DSH、Claude Code CLI 共享同一份文件，编码时使用当前客户端的模型。
作品由本地代码绘制和编码，不依赖指定模型 API 或图片、视频、音乐生成服务。

## 安装

需要 Git、Python 和本地视频工具 ffmpeg/ffprobe。以下目标目录必须尚不存在；已有安装先检查本地改动。
私有仓库需要相应的 GitHub 访问权限。

```sh
git clone git@github.com:FlashPoint007/ai-music-video-skill.git ~/.agents/skills/ai-music-video
python3 ~/.agents/skills/ai-music-video/scripts/install-shared.py
```

Codex 直接发现共享目录。安装脚本为 Claude Code CLI 和 DSH 创建软链接，遇到冲突先停止，不覆盖已有目录。
需要相应 Python 工具时，用 `uv run <skill>/scripts/<工具>.py --help` 查看参数并解析脚本声明的依赖。
分析依赖见 `scripts/requirements.txt`。渲染依赖由作品项目决定，不要求同时安装所有后端。

## 使用

开启新会话，提供歌曲、歌词或已有时间轴，并说明用途、尺寸和画面风格。例如：

> 用 ai-music-video 为这首歌制作代码绘制的歌词动画，先完成分镜和短预览，不调用媒体生成服务。

作品目录独立于共享 skill。编码代理在作品目录编写或复用渲染器，本地程序完成分析、画面和编码。
skill 提供时间分析、分镜解析与检查脚本，不自带完整动画引擎或固定的一键成片命令。
只有 LRC 时默认行级显示；逐词扫词需要可靠的词级时间。
本地声学对齐模型为可选能力，不默认安装或下载权重。

## 验证与维护

对分镜运行 `resolve_shots.py`、`validate_shots.py` 和 `cut_stats.py`。
从最终视频运行 `contact_sheet.py`，另检查尺寸、帧率、时长、音轨和重复渲染结果。
完整流程和边界见 `SKILL.md`、`references/runtime-compatibility.md`、`LOCAL-ADAPTATION.md`。

本目录是独立 Git 仓库，可以单独提交和推送。依赖、缓存、凭据和作品输出不纳入提交。
第三方许可、引用与素材来源见 `LICENSE.md` 和 `third-party/`。

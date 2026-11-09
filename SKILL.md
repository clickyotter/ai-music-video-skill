---
name: ai-music-video
description: 用本地代码制作音乐视频、歌词视频、卡拉 OK 字幕和音乐驱动动画。适用于 MV 分镜、歌词时间轴、节拍同步、代码角色、TUI 动画及本地渲染检查。由当前客户端的编码代理执行，不绑定 Claude 或其他指定模型，不依赖图片、视频或音乐生成服务。
license: MIT
---

# 代码音乐视频

<!-- Modified for model-neutral, code-only production; see LOCAL-ADAPTATION.md. -->

先读 `references/runtime-compatibility.md`。读取项目已有 brief、代码、素材和约束，再决定实现方式。
用户决定主题和视觉方向；当前客户端的编码代理负责实施，本地程序负责分析、绘制、编码和检查。
不调用 Claude API，不自动切换模型，不要求 Claude Code 专属工具。

## 输入与边界

- 使用用户提供的歌曲、歌词、已有时间轴和可用素材。缺少歌曲时询问文件位置，不自动调用音乐生成服务。
- 默认用代码绘制画面，不调用图片、视频、配音或音乐生成服务，也不自动下载声学模型。
- 当前客户端使用什么模型编写代码，不属于作品运行依赖。完成的项目可直接运行，无需编码模型参与逐帧渲染。
- 项目源代码、依赖版本、时间数据和素材决定可复现范围；相同环境内验证，不承诺未经测试的跨环境像素一致。

## 选择画面路线

| 路线 | 做法 | 参考 |
|---|---|---|
| narrative | 代码角色、场景、动作与连续故事 | `references/routes.md`、`references/code-animation.md` |
| plates | 字体、图形、信息图和歌词成为主体 | `references/routes.md`、`references/code-animation.md` |
| plates + TUI | 终端、聊天窗口和仪表按音乐时间变化 | `references/production-methods.md` |

TUI 是 plates 的视觉表现，继续使用现有 schema 的 `route: plates`，不引入新的 route 枚举。
图像提示词和生成视频案例仅作为历史资料，不进入这份 skill 的默认制作流程。
路线参考：`references/production-methods.md`（三条路线的完整方法）。

## 制作顺序

1. 先读 `references/production-methods.md`，按题材和执行成本选择路线：A 生成素材、B 全代码角色、C TUI 双画布。
2. 从 `assets/templates/taste.template.md` 写 TASTE.md：主题、路线、色彩、字体、尺寸、帧率和时长。
3. 测量最终音频的真实时长。已有分轨时用 `scripts/check_timebase.py` 对齐；没有分轨时直接使用最终混音。
4. 生成或导入 `audio.json`、`lyrics.json`，明确时间精度，按下面的时间轴规则处理。
5. 编写 STORYBOARD.md 和 shots.json，用 `scripts/resolve_shots.py` 解析锚点，再用 `scripts/validate_shots.py` 检查。
6. 在作品目录编写或复用本地渲染器，完成代码动画、字幕、原音轨合成与最终文件检查。

规模较小的作品由主代理完成。独立章节可并行时才按宿主规则分工，见 `references/agent-workflows.md`。
复用已有授权和项目选择，不因历史案例中的审批节点重复询问。

## 时间轴规则

| 已有输入 | 使用方式 | 可以承诺的精度 |
|---|---|---|
| 经确认的词级或音节级 JSON | 校验后直接使用，保留校正记录 | 输入实际提供的词级或音节级 |
| LRC 或人工行级时刻 | 行级歌词显示；可用 `make_approx.py` 生成预览数据 | 行级；行内均分的词仍是估算 |
| 只有音频和歌词文本 | `make_approx.py` 配合节拍与时长制作预览，记录估算 | approx，不能称为逐词对齐 |
| 用户明确要求自动强制对齐 | 可选本地 `align_lyrics.py`，先说明权重下载和推理依赖 | 需检查与修正的模型估计 |

`make_approx.py` 读取 LRC 后仍将行内词均分，并输出 `precision: approx`、`conf: 0`；保留这些字段。
没有可靠词级时刻时只做行级字幕，不伪造精确卡拉 OK 扫词。精确歌词和节拍是两个不同维度。
`fit_beat_grid.py` 用本地信号处理拟合节拍，不使用 Claude；优先检查半速、倍速与首拍相位。
`align_lyrics.py` 使用 torch/torchaudio MMS_FA，属于本地模型，不是默认步骤。详细边界见 `references/lyric-alignment.md`。

## 本地渲染

这份 skill 自带时间分析、分镜和检查脚本，没有完整动画引擎，也没有固定的一键成片命令。
优先使用项目已有的 Pillow/Canvas/SVG/WebGL 或其他本地渲染器；没有时在作品目录建立满足作品需求的最小实现。
帧函数采用 `frame = render(t, data, seed)` 或 `renderAt(t)`：时间由帧号与 fps 计算，随机值由固定种子确定。
不要把画面时间绑定到墙上时钟、浏览器实时播放进度或帧间隐式状态。
输出完整帧后由 ffmpeg 编码并合入用户原音轨。浏览器渲染应等待字体和本地素材加载，导出时禁止外部资源请求。
依赖和项目文件留在作品目录，共享 skill 在普通制作任务中作为只读参考。

## 检查与交付

1. `validate_shots.py` 检查覆盖范围、镜头相邻关系、歌词切点和预算，`cut_stats.py` 输出实际剪辑统计。
2. 从最终影片用 `contact_sheet.py` 提取镜头首尾、切点和关键动作，实际检查文字、构图和连续性。
3. 重复渲染代表帧比较哈希；检查最终文件尺寸、帧率、时长、音轨和颜色标记。
4. 对照数据检查歌词精度：行级不报告逐词通过，估算不报告实测；人工试听和视觉检查分别记录。
5. 交付可运行源代码、依赖说明、时间轴数据、最终文件和检查结果，说明未验证事项。

`avsync_check.py` 比较音轨，不看嘴型，不把 IN_SYNC 当作视觉对口型通过。
字幕无歌词的作品可跳过歌词步骤；纯音乐按节拍和段落组织画面，不要求虚构歌词。
完整制作方法见 `references/production-methods.md`；其中的模型名称不构成依赖。

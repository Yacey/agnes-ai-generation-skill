# Agnes AI Generation Skill

[English](README_EN.md)

通过 Agnes 官方 API 生成文本、图片和视频的 Agent Skills 技能，支持 Codex、Claude Code、OpenClaw、Cursor、Windsurf 等客户端。Python 命令行脚本仅使用标准库。

- [API 平台](https://platform.agnes-ai.com/)
- [当前官方文档](https://wiki.agnes-ai.com/en/docs/overview)
- [当前版本 v0.2.0](https://github.com/Yacey/agnes-ai-generation-skill/releases/tag/v0.2.0)

**v0.2.0 · 2026-12-02**：更新默认模型，适配 Video 2.5 新接口，修复首尾帧、任务查询与错误处理，增加可选 IPv4 连接及 40 项离线回归测试。完整更新和实测范围见 [Release 说明](https://github.com/Yacey/agnes-ai-generation-skill/releases/tag/v0.2.0)。

## 当前模型

| 用途 | 默认模型 | 可选模型 |
| --- | --- | --- |
| 文本、流式文本、工具调用请求 | `agnes-3.0-flash` | `agnes-3.0-pro`、`agnes-2.5-pro`、`agnes-2.5-pro-beta`、`agnes-2.5-pro-theta` |
| 文生图、图生图、多图合成 | `agnes-image-2.5-flash` | `agnes-image-2.1-flash`、`agnes-image-2.0-flash` |
| 文生视频、首尾帧、参考媒体 | `agnes-video-2.5` | `agnes-video-2.5-flash` |

各生成命令均可用 `--model` 指定模型，可用性和限额以账号权限及实际响应为准。官方将 `agnes-2.5-flash` 的退役日期列为 **2026-11-30**，但 Quickstart 仍引用它；不要照搬该旧示例。`agnes-2.0-flash` 也已标记弃用。

查看本地文档模型快照；`--live` 则请求实验性的 OpenAI 兼容模型发现，需要 Key：

```powershell
python scripts/agnes_api.py models
python scripts/agnes_api.py models --live
```

2026-12-02 实测 `GET /v1/models` 返回 13 个模型 ID，其中也包括官方已退役或弃用的 ID；出现在列表中不代表仍能调用。官方未找到该端点的明确契约，`--live` 保留实验性标记，并保留 401/404 等实际错误。本地快照记录官方生命周期，不因发现接口返回某个 ID 而将其恢复为可用。另有 `agnes-sys1-1.0` 决策模型，使用独立的 `/v1/systemone` 契约，当前 CLI 未封装，不能当作聊天模型调用。

## 安装与配置

要求 Python 3.10 或更高版本。

```powershell
npx skills add Yacey/agnes-ai-generation-skill
```

加 `--all` 可安装到所有支持的 Agent。在 [API 平台](https://platform.agnes-ai.com/) 创建 Key，并配置当前 PowerShell 会话：

```powershell
$env:AGNES_API_KEY="YOUR_API_KEY"
```

也支持 `AGNES_API_TOKEN`、`APIHUB_AGNES_API_KEY`。不要把密钥提交到仓库。Windows 用户级持久配置：

```powershell
[Environment]::SetEnvironmentVariable("AGNES_API_KEY", "YOUR_API_KEY", "User")
```

持久配置后需重新打开终端或 Agent，使其继承新环境变量。

若本机 IPv6 路由导致 TLS 连接超时，可为当前会话启用可选 IPv4 模式：

```powershell
$env:AGNES_FORCE_IPV4="1"
```

此选项仅影响该脚本的请求，保留 TLS 证书与主机名校验，不修改系统网络配置。

## 命令示例

文本与流式文本：

```powershell
python scripts/agnes_api.py text --prompt "写一句简洁的产品宣传语。"
python scripts/agnes_api.py text --model agnes-3.0-pro --prompt "Explain this design tradeoff." --stream
```

文生图与图生图：

```powershell
python scripts/agnes_api.py image --prompt "未来城市集市，飞行汽车，全息招牌，电影感写实风格" --size 2K --ratio 16:9
python scripts/agnes_api.py image --prompt "Turn the scene into a rainy cyberpunk night while preserving composition" --image https://example.com/input.png --size 1K
```

Image 2.1/2.5 推荐尺寸为 `1K`、`2K`、`3K`、`4K`，配合 `--ratio`。仍接受 `1024x768` 这类旧尺寸，但服务可能归一化实际输出尺寸。显式选用 Image 2.0 时默认使用旧式 `1024x768`。重复 `--image` 可用于多图合成。

文生视频、单图动画与首尾帧控制：

```powershell
python scripts/agnes_api.py video --prompt "A cat walks on the beach at sunset, gentle camera tracking" --seconds 5 --size 720P --poll
python scripts/agnes_api.py video --prompt "Animate subtle camera movement and natural lighting" --image https://example.com/input.png --poll
python scripts/agnes_api.py video --prompt "A smooth transition between the two compositions" --mode keyframe --first-frame https://example.com/first.png --last-frame https://example.com/last.png --poll
```

单个 `--image` 默认按首帧生成；多个 `--image` 默认使用参考模式。参考图片、音频或视频：

```powershell
python scripts/agnes_api.py video --mode reference --prompt "Use the character in <Picture 1> and rhythm in <Audio 1>" --image https://example.com/character.png --audio https://example.com/music.mp3 --poll
python scripts/agnes_api.py video --mode reference --prompt "Follow the motion of <Video 1> in a moonlit setting" --reference-video https://example.com/motion.mp4 --poll
```

Video 2.5 使用 `seconds` 和分辨率档位 `size`；文本与参考模式默认发送 `aspect_ratio=16:9`。首尾帧模式的服务端会拒绝 `aspect_ratio`，脚本在该模式省略它，并提前拒绝显式传入的 `--aspect-ratio`。不接受旧版 `num_frames`、`frame_rate`、`width`、`height` 等参数；脚本会提前拒绝。`agnes-video-2.5-flash` 仅支持 `720P`，最多 5 张参考图、3 段参考音频，不支持参考视频。

旧命令 `--mode keyframes` 仍可将一到两张 `--image` 映射为首尾帧。旧帧数等参数仅在显式选择 `--model agnes-video-v2.0` 时保留；该模型当前服务可用性未核验。

查询时保持创建任务的模型名和 ID 类型：

```powershell
python scripts/agnes_api.py video-get video_123456 --id-kind video_id --model-name agnes-video-2.5
python scripts/agnes_api.py video-get video_123456 --id-kind video_id --model-name agnes-video-2.5-flash
```

创建命令的 `next_steps` 包含后续查询所需参数；`--poll` 自动保留 ID 类型和创建模型。仅在 `status=completed` 时交付视频 URL；失败任务会以非零状态退出。

## 提示词与输出

默认直接发送原始提示词。需要英文翻译时显式加 `--translate-prompt`，这会额外调用文本模型并可能消耗额度；旧的 `--no-translate-prompt` 仍可用。保留中文文字、引号或具体视觉约束时可直接使用原文。

常用输出包括 `content`、`urls`、`prompt_used`、`translated_prompt`、`next_steps` 和原始响应 `raw`；`--raw` 返回 provider 原始结果。默认返回媒体 URL，按用户要求再下载。流式文本会聚合为 `content`，并返回事件数及完成状态。

工具调用参数可用 `text --tools-json` 和 `--tool-choice-json` 发送。脚本不执行工具，也不实现自动多轮工具循环。旧版对 Responses API 的失败记录不代表新模型的当前能力；本脚本使用 Chat Completions。

## 验证

离线回归测试无需 Key，也不调用 Agnes：

```powershell
python -m unittest discover -s tests -v
```

以下是**真实 API 测试**，会发送文本和图片生成请求，可能消耗额度；默认不创建视频：

```powershell
python scripts/agnes_api.py smoke-test
python scripts/agnes_api.py smoke-test --include-image-edit
python scripts/agnes_api.py smoke-test --video-case text-to-video --poll-video
```

视频测试项为 `text-to-video`、`image-to-video`、`multi-image`、`keyframes`。工具调用无 `tool_calls` 时默认警告，可加 `--strict-tools` 视为失败。

**2026-12-02 真实 API 验证**已通过 3.0 Flash 普通文本、SSE 聚合及工具调用结构检查、3.0 Pro 普通文本，以及 Image 2.5 生成和编辑。两项图片结果均可读取并解码为 1024×1024 PNG，像素检查及独立查看确认近白底居中的红方块改为蓝方块；这只验证简单指令和文件结果，不代表复杂视觉质量已评估。可选 IPv4 模式另已通过真实模型发现和流式文本请求。

Flash 文生视频已完成创建、查询、MP4 获取及实际播放解码：1280×720，返回时长 4.48 秒，简单运动成立。Standard 创建被 `insufficient_user_quota` 阻止；首尾帧比例参数问题已修复，修复后复测及 Flash 图片参考模式均被 `503 video_queue_full` 阻止，尚未验证这两种模式的最终生成。详见[本轮验证记录](references/live-validation-2026-12-02.md)。40 项离线回归测试覆盖请求构造、模型传递、任务查询、网络与错误处理；v0.1.0 历史实测不作为新模型验证证据。

详细参数、官方来源及已知文档差异见 [references/api.md](references/api.md)。

## 许可证

MIT License. See [LICENSE](LICENSE).

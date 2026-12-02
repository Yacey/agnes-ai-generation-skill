# Agnes AI Generation Skill

[中文](README.md)

An Agent Skills package for generating text, images, and videos through the official Agnes API. It supports Codex, Claude Code, OpenClaw, Cursor, Windsurf, and other Agent Skills clients. The Python CLI uses only the standard library.

- [API platform](https://platform.agnes-ai.com/)
- [Current documentation](https://wiki.agnes-ai.com/en/docs/overview)
- [Current release v0.2.0](https://github.com/Yacey/agnes-ai-generation-skill/releases/tag/v0.2.0)

**v0.2.0 · 2026-12-02** updates default models, migrates to the Video 2.5 API, fixes keyframe requests, task retrieval, and failure handling, and adds optional IPv4 transport plus 40 offline regression tests. See the [release notes](https://github.com/Yacey/agnes-ai-generation-skill/releases/tag/v0.2.0) for changes and live validation scope.

## Models

| Use | Default | Alternatives |
| --- | --- | --- |
| Text, streaming, tool-call requests | `agnes-3.0-flash` | `agnes-3.0-pro`, `agnes-2.5-pro`, `agnes-2.5-pro-beta`, `agnes-2.5-pro-theta` |
| Image generation, editing, composition | `agnes-image-2.5-flash` | `agnes-image-2.1-flash`, `agnes-image-2.0-flash` |
| Text-to-video, keyframes, reference media | `agnes-video-2.5` | `agnes-video-2.5-flash` |

Override each generation command with `--model`. Availability and limits depend on your account and the service response. Agnes lists **November 30, 2026** as the retirement date of `agnes-2.5-flash`, even though the Quickstart still uses it. Avoid that stale example. `agnes-2.0-flash` is also deprecated.

View the bundled documentation snapshot, or try experimental OpenAI-compatible model discovery with a key:

```powershell
python scripts/agnes_api.py models
python scripts/agnes_api.py models --live
```

On 2026-12-02, a live `GET /v1/models` returned 13 model IDs, including IDs documented as retired or deprecated. Listing does not establish invocation access. No explicit official contract was found for this endpoint, so `--live` remains experimental and preserves errors such as 401/404. The local snapshot retains documented lifecycle notes; discovery does not reactivate retired IDs. The separately documented `agnes-sys1-1.0` uses `/v1/systemone` with a decision schema. It is not wrapped by this CLI and must not be sent as a chat model.

## Install and Configure

Requires Python 3.10 or newer.

```powershell
npx skills add Yacey/agnes-ai-generation-skill
```

Add `--all` for all supported agents. Create a key at the [API platform](https://platform.agnes-ai.com/) and configure the current PowerShell session:

```powershell
$env:AGNES_API_KEY="YOUR_API_KEY"
```

`AGNES_API_TOKEN` and `APIHUB_AGNES_API_KEY` are also accepted. Never commit keys. For persistent Windows user configuration:

```powershell
[Environment]::SetEnvironmentVariable("AGNES_API_KEY", "YOUR_API_KEY", "User")
```

Open a new terminal or restart the agent to inherit persistent environment changes.

If a local IPv6 route causes TLS connection timeouts, optionally force IPv4 for this CLI session:

```powershell
$env:AGNES_FORCE_IPV4="1"
```

This affects only the script's requests, preserves TLS certificate and hostname verification, and does not change system network settings.

## Examples

Text and streaming:

```powershell
python scripts/agnes_api.py text --prompt "Write a concise product tagline."
python scripts/agnes_api.py text --model agnes-3.0-pro --prompt "Explain this design tradeoff." --stream
```

Image generation and editing:

```powershell
python scripts/agnes_api.py image --prompt "A futuristic city market, flying cars, holographic signs, cinematic realism" --size 2K --ratio 16:9
python scripts/agnes_api.py image --prompt "Turn the scene into a rainy cyberpunk night while preserving composition" --image https://example.com/input.png --size 1K
```

For Image 2.1/2.5, prefer `1K`, `2K`, `3K`, or `4K` with `--ratio`. Legacy exact sizes such as `1024x768` are accepted, but the provider may normalize dimensions. Explicit Image 2.0 selection defaults to the older `1024x768` format. Repeat `--image` for composition.

Text-to-video, single-image animation, and first/last-frame control:

```powershell
python scripts/agnes_api.py video --prompt "A cat walks on the beach at sunset, gentle camera tracking" --seconds 5 --size 720P --poll
python scripts/agnes_api.py video --prompt "Animate subtle camera movement and natural lighting" --image https://example.com/input.png --poll
python scripts/agnes_api.py video --prompt "A smooth transition between the two compositions" --mode keyframe --first-frame https://example.com/first.png --last-frame https://example.com/last.png --poll
```

A single `--image` defaults to first-frame control; multiple images default to reference mode. Reference media:

```powershell
python scripts/agnes_api.py video --mode reference --prompt "Use the character in <Picture 1> and rhythm in <Audio 1>" --image https://example.com/character.png --audio https://example.com/music.mp3 --poll
python scripts/agnes_api.py video --mode reference --prompt "Follow the motion of <Video 1> in a moonlit setting" --reference-video https://example.com/motion.mp4 --poll
```

Video 2.5 uses `seconds` and resolution-tier `size`; text and reference modes default to `aspect_ratio=16:9`. The live keyframe service rejects `aspect_ratio`, so the CLI omits it in that mode and rejects explicit `--aspect-ratio` before generation. Old `num_frames`, `frame_rate`, `width`, and `height` fields are also rejected. Flash supports only `720P`, up to 5 reference images and 3 audio clips, and no reference video.

The old `--mode keyframes` alias maps one or two `--image` values to first/last frames. Frame-based parameters remain available only with explicit `--model agnes-video-v2.0`; current access to that legacy model has not been verified.

Retrieve with the creation model and ID type:

```powershell
python scripts/agnes_api.py video-get video_123456 --id-kind video_id --model-name agnes-video-2.5
python scripts/agnes_api.py video-get video_123456 --id-kind video_id --model-name agnes-video-2.5-flash
```

Creation output supplies follow-up commands in `next_steps`; polling preserves ID type and model. Deliver URLs when `status=completed`; failed tasks exit unsuccessfully.

## Prompts and Output

Prompts are sent unchanged by default. Add `--translate-prompt` to request English translation through the text model, adding an API call and possible credit usage. The old `--no-translate-prompt` remains compatible. Keep the original prompt when quoted text or language-specific details matter.

Output includes fields such as `content`, `urls`, `prompt_used`, `translated_prompt`, and `next_steps`, plus `raw`. Use `--raw` for the provider response alone. Return generated URLs by default and download when requested. Streaming text is aggregated into `content`, with event and completion information.

`text --tools-json` and `--tool-choice-json` send tool-call parameters. The CLI does not execute tools or implement an automatic multi-turn tool loop. Older Responses API failures are historical observations rather than evidence about current models. This CLI uses Chat Completions.

## Validation

Offline tests need no key and make no Agnes requests:

```powershell
python -m unittest discover -s tests -v
```

These **live tests** make text and image generation requests and may consume credit. Video creation requires explicit selection:

```powershell
python scripts/agnes_api.py smoke-test
python scripts/agnes_api.py smoke-test --include-image-edit
python scripts/agnes_api.py smoke-test --video-case text-to-video --poll-video
```

Video cases: `text-to-video`, `image-to-video`, `multi-image`, `keyframes`. Missing `tool_calls` warns by default; add `--strict-tools` to fail instead.

**Live API validation on 2026-12-02** passed 3.0 Flash plain text, aggregated SSE, and tool-call structure checks; 3.0 Pro plain text; and Image 2.5 generation and editing. Both image outputs were readable and decoded as 1024×1024 PNGs. Pixel checks and independent visual inspection confirmed a centered red square changed to blue on a near-white background. This establishes simple instruction and file-output behavior; complex visual quality was not evaluated. The optional IPv4 mode also passed live model discovery and streamed text requests.

Flash text-to-video passed creation, polling, MP4 retrieval, and actual browser playback/decoding: 1280×720, returned duration 4.48 seconds, with simple motion visible. Standard creation was blocked by `insufficient_user_quota`. The keyframe ratio defect was fixed; corrected Flash keyframe retries and image-reference tests returned `503 video_queue_full`, so those modes have no confirmed final media. See the [validation record](references/live-validation-2026-12-02.md). Forty offline regression tests cover request construction, model propagation, retrieval, transport, and failures. Historical v0.1.0 tests do not establish new-model validation.

See [references/api.md](references/api.md) for parameters, sources, and documentation differences.

## License

MIT License. See [LICENSE](LICENSE).

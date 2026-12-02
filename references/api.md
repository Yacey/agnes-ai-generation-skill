# Agnes AI API Reference

Contract review date: **2026-12-02**. These are documented request contracts with the live differences noted below, not a claim that every model is enabled or live-tested. See the [live validation record](live-validation-2026-12-02.md) for tested cases, media checks, and provider blockers.

Host: `https://apihub.agnes-ai.com`; authenticate with `Authorization: Bearer YOUR_API_KEY` and send JSON with `Content-Type: application/json`. The OpenAI SDK uses base URL `https://apihub.agnes-ai.com/v1`; the CLI stores the host without `/v1` and supplies complete paths.

## Official sources

- [Documentation index](https://wiki.agnes-ai.com/llms.txt)
- [Agnes 3.0 Flash](https://wiki.agnes-ai.com/en/docs/agnes-30-flash)
- [Agnes 3.0 Pro](https://wiki.agnes-ai.com/en/docs/agnes-30-pro)
- [Image 2.5 Flash](https://wiki.agnes-ai.com/en/docs/agnes-image-25-flash)
- [Video 2.5](https://wiki.agnes-ai.com/en/docs/agnes-video-25)
- [Video 2.5 Flash](https://wiki.agnes-ai.com/en/docs/agnes-video-25-flash)
- [Sys1 1.0](https://wiki.agnes-ai.com/en/docs/agnes-sys1-10)
- [2.5 Flash retirement notice](https://wiki.agnes-ai.com/en/docs/agnes-25-flash)

The official Quickstart still selects `agnes-2.5-flash`, whose model page announces retirement on 2026-11-30. Prefer the current model-specific pages. The local [models.json](models.json) snapshot records documented models and lifecycle notes; it does not prove account access.

## Text

Endpoint: `POST /v1/chat/completions`. Default: `agnes-3.0-flash`.

Also documented: `agnes-3.0-pro`, `agnes-2.5-pro`, `agnes-2.5-pro-beta`, `agnes-2.5-pro-theta`. Use `text --model <ID>` to select one. Do not assume deprecated `agnes-2.0-flash` or retired `agnes-2.5-flash` remains available.

```json
{
  "model": "agnes-3.0-flash",
  "messages": [{"role": "user", "content": "Hello"}],
  "max_tokens": 1024,
  "temperature": 0.7
}
```

Optional fields include `top_p`, `stream`, `tools`, and `tool_choice`. Text is returned in `choices[].message.content`; streaming uses SSE. The CLI aggregates streamed text. Sending tool definitions does not execute tools.

The 3.0 docs also describe `/v1/responses`, `/v1/messages`, multimodal message blocks, and extension fields. This CLI exposes Chat Completions generation, not every documented endpoint or a complete agent loop. Earlier v0.1.0 Responses continuation failures are historical, not a new-model reliability test.

`models --live` requests `GET /v1/models`. A live request on 2026-12-02 returned 13 IDs, including officially retired/deprecated models. The response is discovery data, not proof that each model can be invoked. This remains experimental OpenAI-compatible discovery because no explicit official Agnes contract was found for this endpoint. It requires a key and preserves provider errors; it does not change the documented lifecycle in `models.json`.

## Images

Endpoint: `POST /v1/images/generations`. Default: `agnes-image-2.5-flash`. The 2.5 page states that its request/response contract remains the same as 2.1 Flash. Earlier 2.1 and 2.0 image models remain selectable.

| Field | Meaning |
| --- | --- |
| `model` | Selected image model |
| `prompt` | Generation or edit instruction |
| `size` | Prefer `1K`, `2K`, `3K`, `4K`; CLI default `1K` |
| `ratio` | `1:1`, `3:4`, `4:3`, `16:9`, `9:16`, `2:3`, `3:2`, `21:9` |
| `extra_body.image` | Input URL/Data URI array for editing or composition |
| `extra_body.response_format` | `url` for URL output; docs also describe `b64_json` |
| `return_base64` | Documented top-level flag for text-to-image Base64 output |

The CLI requests URL output. Repeating `--image` supplies multiple input images. For Image 2.1/2.5, exact sizes such as `1024x768` remain compatible, but unsupported dimensions may be normalized. A tier plus ratio is more predictable: documented 16:9 `2K` output is `2624x1472`, not `2560x1440`. Image 2.0 retains exact-size handling and defaults to `1024x768`; do not assume newer tier/ratio options apply to it.

### Raw HTTP image body

```json
{
  "model": "agnes-image-2.5-flash",
  "prompt": "Make the scene rainy while preserving composition",
  "size": "2K",
  "ratio": "16:9",
  "extra_body": {
    "image": ["https://example.com/input.png"],
    "response_format": "url"
  }
}
```

**Keep the nested `extra_body` for images.** The current official cURL examples use it and explicitly warn against placing `response_format` at the top level. Although the parameter table also lists top-level `image`, the image-edit notes and complete cURL examples use `extra_body.image`; this CLI follows those complete examples.

URL responses normally contain `data[].url`. Do not assume Base64 results contain a URL. Preserve raw output if inspecting another documented output format.

## Video 2.5

Create: `POST /v1/videos`. Retrieve: `GET /agnesapi?video_id=<ID>&model_name=<CREATION_MODEL>`.

Defaults: `model=agnes-video-2.5`, `seconds="5"`, `size="720P"`. Text/reference modes default to `aspect_ratio="16:9"`; keyframe mode omits `aspect_ratio`.

| Field | Supported values |
| --- | --- |
| `model` | `agnes-video-2.5` or `agnes-video-2.5-flash` |
| `prompt` | Video description; reference placeholders use `<Picture N>`, `<Audio N>`, `<Video N>` |
| `mode` | `text`, `keyframe`, `reference` |
| `seconds` | String integer from `"4"` through `"12"` |
| `size` | Standard: `720P`, `1080P`, `1K`, `2K`; Flash: `720P` only |
| `aspect_ratio` | Text/reference only: `21:9`, `16:9`, `4:3`, `1:1`, `3:4`, `9:16`; omit for keyframe mode |
| `seed` | Optional integer |
| `n` | Only `1` |

Video 2.5 does **not** accept `width`, `height`, `fps`, `num_frames`, `num_inference_steps`, or `quality`; do not carry old frame-based defaults into new requests. Use `size` for a resolution tier, not `WIDTHxHEIGHT`.

### Modes

| Mode | Required media | Disallowed media |
| --- | --- | --- |
| `text` | None | All media fields |
| `keyframe` | At least one of `first_frame`, `last_frame` | `images`, `audios`, `videos` |
| `reference` | At least one nonempty `images`, `audios`, `videos` | `first_frame`, `last_frame` |

Keyframe control attempts to preserve the actual first/last composition. Reference mode uses content, style, motion, or rhythm and may recompose the scene. Media URLs must be publicly accessible until completion.

**Live contract difference:** a 2026-12-02 keyframe request with `aspect_ratio` received HTTP 400. The CLI therefore omits that field for keyframe requests and rejects an explicit `--aspect-ratio` in keyframe mode before sending a request. Text/reference modes retain the ratio option. The rejected request does not validate a completed keyframe video.

Standard 2.5 supports up to 8 reference images, 3 audio files, and 1 video, at most 12 reference files in total. Flash supports at most 5 images and 3 audios; nonempty video references are rejected. The service additionally validates media dimensions, file sizes, frame rates, and source durations; local mode/count validation does not inspect remote files.

Each reference-video object has required `url`, optional nonnegative `start_seconds` (default 0), and optional boolean `require_audio` (default false). Use repeated `--reference-video URL` for defaults, or `--videos-json` for object options.

### Raw HTTP video body

```json
{
  "model": "agnes-video-2.5",
  "prompt": "Use <Picture 1> as the character and <Audio 1> as the rhythm reference",
  "mode": "reference",
  "seconds": "5",
  "size": "720P",
  "aspect_ratio": "16:9",
  "images": ["https://example.com/character.png"],
  "audios": ["https://example.com/music.mp3"]
}
```

**Video 2.5 extension fields are top-level JSON.** Its official Python SDK example passes them through SDK `extra_body`, which the SDK merges into the request body. Do not serialize that SDK wrapper as a nested video `extra_body`. This differs from the documented raw image contract above.

CLI migration: one `--image` defaults to keyframe `first_frame`; multiple images default to `reference`. `--mode keyframes` maps one/two images to first/last frames, and `ti2vid` remains an automatic-mode alias. Explicit frame parameters are retained only for `--model agnes-video-v2.0`; current availability of that legacy service has not been verified.

### Retrieval and completion

Save `video_id` from creation; `id` and `task_id` identify the asynchronous task. The CLI preserves ID kind and selected model during polling. For a manually supplied ID, specify `--id-kind video_id` even if it lacks a `video_` prefix. `--id-kind task_id` selects the legacy `/v1/videos/{task_id}` route; `auto` retains old prefix inference for compatibility.

Always include the creation model in new result queries. The documented query without `model_name` is valid only for `text` mode; the retained `--no-model-name` option must not be used for keyframe/reference tasks.

Use public `status` and `progress`, not `internal_status` or `internal_progress`. Poll with a finite timeout until `completed` or `failed`. Deliver the top-level `url` when completed. Compatibility extraction also recognizes `video_url` and an HTTP(S) `remixed_from_video_id`; the latter is normally a source identifier, not a guaranteed result URL. Failed tasks exit unsuccessfully even when `error` is absent/null.

## Decision model

`agnes-sys1-1.0` uses `POST /v1/systemone`, with `state` and named `questions`, returning named `answers`. It is documented in the model snapshot but not implemented by this CLI. Do not pass it to Chat Completions or claim generic `--model` support implements its schema.

## Errors and validation scope

Common statuses include `400` invalid parameters, `401/403` authorization or model access, `404` unknown task or unsupported route, `429` rate limiting, and `500/503` provider failures. Preserve status and provider error details without credentials. Do not automatically repeat generation requests, since that can create duplicate billable tasks.

If a local IPv6 route causes TLS connection timeouts, `AGNES_FORCE_IPV4=1` optionally selects IPv4 for this script's requests. It preserves TLS certificate/hostname verification and does not change system networking. A connection workaround is distinct from a successful API or media result.

Offline tests verify local request contracts and error handling without a provider key. The [2026-12-02 live validation record](live-validation-2026-12-02.md) separately documents successful text/image calls, image decoding/pixel checks, completed playable Flash text-to-video, the corrected keyframe parameter, and remaining video quota/queue limits. Official examples and v0.1.0 historical tests are not new-model end-to-end verification.

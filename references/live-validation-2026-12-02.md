# Live validation — 2026-12-02

These observations come from authorized real API requests on 2026-12-02. They describe the tested account and cases at that time, alongside the separate offline regression suite. They do not establish access to every listed model or all parameter combinations.

## Results

| Case | Observed result | Verification boundary |
| --- | --- | --- |
| `GET /v1/models` | Returned 13 model IDs | Includes IDs documented as retired/deprecated; listing does not prove invocation availability or change the bundled lifecycle snapshot |
| `agnes-3.0-flash`, plain text | Passed | Nonempty completion received; broad reasoning quality was not evaluated |
| `agnes-3.0-flash`, SSE | Passed | Streamed content aggregated, with `[DONE]` received |
| `agnes-3.0-flash`, tool call | Passed | Returned structurally valid tool-call data; no tool execution or automatic continuation was tested |
| `agnes-3.0-pro`, plain text | Passed | Nonempty completion received; streaming and tool calls were not covered for Pro |
| `agnes-image-2.5-flash`, generation | Passed | Output was readable and decoded as a 1024×1024 PNG |
| `agnes-image-2.5-flash`, editing | Passed | Output was readable and decoded as a 1024×1024 PNG; red-square-to-blue-square pixel check and independent visual review passed |
| Optional IPv4 mode, real CLI requests | Passed | Model discovery returned 13 IDs and streamed text completed with `[DONE]`; TLS certificate and hostname checks remained enabled |
| `agnes-video-2.5`, creation | Blocked by provider quota | `insufficient_user_quota` prevented validating successful creation or completion |
| `agnes-video-2.5-flash`, text-to-video | Passed | Task reached `completed`; MP4 downloaded and played/decoded in a local browser without media errors, 1280×720, 4.48 seconds for a requested 4-second sample |
| Video keyframe request with `aspect_ratio` | Client defect fixed; provider queue blocked completion | Initial HTTP 400 identified the unsupported field. After fixing omission and preflight validation, two explicit Flash retries returned `503 video_queue_full`; no completed keyframe video was established |
| Video reference mode | Blocked by provider queue/quota | Flash image-reference creation returned `503 video_queue_full` twice; Standard image-reference creation returned insufficient quota. Neither produced a completed reference-mode video |

## What the checks establish

Text validation covers API responses, SSE aggregation, and tool-call structure for the cases above. A correctly shaped tool call does not prove tool execution, automatic multi-turn behavior, or general tool-selection reliability.

Image validation includes fetching and decoding the returned media, targeted pixel checks, and independent visual inspection of a simple color-edit task. The images showed a centered red square changed to blue on a near-white background, with center displacement at most 0.5 pixel. This does not assess complex composition, photorealism, typography, identity preservation, or broad instruction-following quality.

The Flash text-to-video sample passed creation, polling, media retrieval, and local browser playback. Its container and decoder reported 1280×720 and 4.48 seconds; actual playback advanced without errors or dropped frames during the short check. Frames at 0, 2, and 4 seconds showed a centered pink square on a near-white background with slight rotation. This verifies a simple moving output, not broad prompt adherence, audiovisual quality, or timing precision.

The Standard quota rejection and Flash queue errors are provider/account blockers, not successful generation. The keyframe HTTP 400 was a real rejected request and motivated a request-construction fix. The corrected requests reached a queue error but did not yield final media.

## Request and environment findings

- Keep `aspect_ratio` for text/reference video modes; omit it in keyframe mode. The CLI rejects explicit keyframe `--aspect-ratio` before sending a request.
- Smoke-test preflight validates every selected video mode before any live text/image requests, including mixed selections, so a forbidden keyframe ratio cannot consume earlier test requests before failing. The updated offline suite has 40 passing tests.
- `AGNES_FORCE_IPV4=1` provides an optional workaround for local IPv6 TLS timeouts. Real CLI model-discovery and streamed-text requests passed with this option. It applies only to this script's requests, retains TLS certificate and hostname verification, and leaves system network settings and global DNS resolution unchanged.
- Model discovery does not restore a model's documented lifecycle status. In particular, a returned retired/deprecated ID remains marked accordingly in the documentation snapshot.

Raw responses, generated media URLs, task identifiers, credentials, and account balances are excluded from this public record.

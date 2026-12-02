#!/usr/bin/env python3
"""Small CLI for Agnes AI text, image, and video generation APIs."""

from __future__ import annotations

import argparse
import http.client
import json
import math
import os
from pathlib import Path
import re
import socket
import sys
import time
import urllib.parse
import urllib.error
import urllib.request
from typing import Any


BASE_URL = "https://apihub.agnes-ai.com"
TEXT_MODEL = "agnes-3.0-flash"
IMAGE_MODEL = "agnes-image-2.5-flash"
VIDEO_MODEL = "agnes-video-2.5"
LEGACY_VIDEO_MODEL = "agnes-video-v2.0"
IMAGE_SIZES = ("1K", "2K", "3K", "4K")
IMAGE_RATIOS = ("1:1", "3:4", "4:3", "16:9", "9:16", "2:3", "3:2", "21:9")
VIDEO_SIZES = ("720P", "1080P", "1K", "2K")
VIDEO_RATIOS = ("21:9", "16:9", "4:3", "1:1", "3:4", "9:16")
SIZE_RE = re.compile(r"^[1-9]\d*x[1-9]\d*$")


def _create_ipv4_connection(
    address: tuple[str, int],
    timeout: Any = socket._GLOBAL_DEFAULT_TIMEOUT,
    source_address: tuple[str, int] | None = None,
) -> socket.socket:
    """Resolve only this connection as IPv4, without changing global DNS."""
    host, port = address
    last_error: OSError | None = None
    for family, socktype, proto, _, sockaddr in socket.getaddrinfo(
        host, port, socket.AF_INET, socket.SOCK_STREAM
    ):
        sock = None
        try:
            sock = socket.socket(family, socktype, proto)
            if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                sock.settimeout(timeout)
            if source_address:
                sock.bind(source_address)
            sock.connect(sockaddr)
            return sock
        except OSError as exc:
            last_error = exc
            if sock is not None:
                sock.close()
    if last_error is not None:
        raise last_error
    raise OSError(f"No IPv4 addresses found for {host}")


class _IPv4HTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Keep HTTPSConnection.connect() for normal TLS verification and SNI.
        self._create_connection = _create_ipv4_connection


class _IPv4HTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req: urllib.request.Request) -> Any:
        return self.do_open(_IPv4HTTPSConnection, req, context=self._context)


def _open_request(req: urllib.request.Request, timeout: int = 120) -> Any:
    if os.environ.get("AGNES_FORCE_IPV4") == "1":
        return urllib.request.build_opener(_IPv4HTTPSHandler()).open(req, timeout=timeout)
    return urllib.request.urlopen(req, timeout=timeout)


def get_api_key() -> str:
    for name in ("AGNES_API_KEY", "AGNES_API_TOKEN", "APIHUB_AGNES_API_KEY"):
        value = os.environ.get(name, "").strip()
        if value:
            return value
    raise SystemExit(
        "Missing API key. Set AGNES_API_KEY, AGNES_API_TOKEN, or APIHUB_AGNES_API_KEY."
    )


def request_json(method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        BASE_URL + path,
        data=body,
        method=method,
        headers={
            "Authorization": f"Bearer {get_api_key()}",
            "Content-Type": "application/json",
        },
    )
    try:
        with _open_request(req, timeout=120) as resp:
            text = resp.read().decode("utf-8")
            data = json.loads(text) if text else {}
            if not isinstance(data, dict):
                raise SystemExit(f"Unexpected response from {path}: expected a JSON object.")
            if data.get("error"):
                raise SystemExit(f"Provider error from {path}: {json.dumps(data, ensure_ascii=False)}")
            return data
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise SystemExit(f"HTTP {exc.code} from {path}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(f"Request failed for {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Invalid JSON response from {path}: {exc.msg}") from exc
    except TimeoutError as exc:
        raise SystemExit(f"Request timed out for {path}: {exc}") from exc


def request_text(method: str, path: str, payload: dict[str, Any] | None = None) -> str:
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        BASE_URL + path,
        data=body,
        method=method,
        headers={
            "Authorization": f"Bearer {get_api_key()}",
            "Content-Type": "application/json",
        },
    )
    try:
        with _open_request(req, timeout=120) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise SystemExit(f"HTTP {exc.code} from {path}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(f"Request failed for {path}: {exc}") from exc


def stream_summary(payload: dict[str, Any]) -> dict[str, Any]:
    raw = request_text("POST", "/v1/chat/completions", payload)
    event_count = 0
    done = False
    content_parts: list[str] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line.startswith("data:"):
            continue
        data = line.removeprefix("data:").strip()
        if data == "[DONE]":
            done = True
        elif data:
            event_count += 1
            try:
                event = json.loads(data)
            except json.JSONDecodeError:
                continue
            if isinstance(event, dict) and event.get("error"):
                raise SystemExit(f"Provider stream error: {json.dumps(event, ensure_ascii=False)}")
            try:
                delta = event["choices"][0].get("delta", {})
            except (KeyError, IndexError, TypeError, AttributeError):
                continue
            content = delta.get("content")
            if isinstance(content, str):
                content_parts.append(content)
    return {
        "type": "text-stream",
        "content": "".join(content_parts) or None,
        "events": event_count,
        "done": done,
        "raw_prefix": raw[:200],
    }


def print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def parse_json_arg(name: str, value: str) -> Any:
    try:
        return json.loads(value)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Invalid JSON for {name}: {exc.msg} at position {exc.pos}") from exc


def needs_english_translation(prompt: str) -> bool:
    return any(ord(ch) > 127 for ch in prompt)


def translate_prompt_to_english(prompt: str) -> str:
    payload = {
        "model": TEXT_MODEL,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Translate the user's image/video generation prompt into fluent English. "
                    "Preserve all concrete visual details, style words, camera motion, lighting, "
                    "composition constraints, and negative instructions. Return only the English prompt."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": 0,
        "max_tokens": 800,
    }
    data = request_json("POST", "/v1/chat/completions", payload)
    try:
        translated = data["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError) as exc:
        raise SystemExit(f"Prompt translation failed: {json.dumps(data, ensure_ascii=False)}") from exc
    if not translated:
        raise SystemExit("Prompt translation failed: empty translated prompt")
    return translated


def prepare_generation_prompt(prompt: str, translate: bool = True) -> tuple[str, str | None]:
    if translate and needs_english_translation(prompt):
        translated = translate_prompt_to_english(prompt)
        return translated, translated
    return prompt, None


def extract_text_content(data: dict[str, Any]) -> str | None:
    try:
        content = data["choices"][0]["message"].get("content")
    except (KeyError, IndexError, TypeError, AttributeError):
        return None
    return content if isinstance(content, str) else None


def output_result(
    result_type: str,
    raw: dict[str, Any],
    *,
    prompt_used: str | None = None,
    translated_prompt: str | None = None,
    urls: list[str] | None = None,
    status: str | None = None,
    next_steps: list[str] | None = None,
    raw_only: bool = False,
) -> None:
    if raw_only:
        print_json(raw)
        return
    summary: dict[str, Any] = {"type": result_type}
    if status:
        summary["status"] = status
    if urls:
        summary["urls"] = urls
    if prompt_used:
        summary["prompt_used"] = prompt_used
    if translated_prompt:
        summary["translated_prompt"] = translated_prompt
    if next_steps:
        summary["next_steps"] = next_steps
    summary["raw"] = raw
    print_json(summary)


def extract_image_urls(data: dict[str, Any]) -> list[str]:
    urls = []
    if isinstance(data.get("url"), str):
        urls.append(data["url"])
    if isinstance(data.get("image_url"), str):
        urls.append(data["image_url"])
    if isinstance(data.get("data"), list):
        for item in data["data"]:
            if isinstance(item, dict):
                for key in ("url", "image_url"):
                    if isinstance(item.get(key), str):
                        urls.append(item[key])
    return urls


def extract_video_urls(data: dict[str, Any]) -> list[str]:
    if data.get("status") is not None and str(data["status"]).lower() != "completed":
        return []
    urls = []
    for key in ("video_url", "url", "remixed_from_video_id"):
        value = data.get(key)
        if isinstance(value, str) and value.startswith(("http://", "https://")):
            urls.append(value)
    if isinstance(data.get("data"), list):
        for item in data["data"]:
            if isinstance(item, dict):
                urls.extend(extract_video_urls(item))
    return list(dict.fromkeys(urls))


def video_lookup_id(data: dict[str, Any]) -> tuple[str | None, str | None]:
    video_id = data.get("video_id")
    if isinstance(video_id, str) and video_id:
        return video_id, "video_id"
    for key in ("task_id", "id"):
        value = data.get(key)
        if isinstance(value, str) and value:
            return value, "task_id"
    return None, None


def retrieve_video(
    identifier: str,
    model_name: str | None = VIDEO_MODEL,
    id_kind: str = "auto",
) -> dict[str, Any]:
    if id_kind not in {"auto", "video_id", "task_id"}:
        raise SystemExit("Invalid video identifier kind: expected auto, video_id, or task_id.")
    if id_kind == "video_id" or (id_kind == "auto" and identifier.startswith("video_")):
        query = {"video_id": identifier}
        if model_name:
            query["model_name"] = model_name
        return request_json("GET", "/agnesapi?" + urllib.parse.urlencode(query))
    return request_json("GET", f"/v1/videos/{urllib.parse.quote(identifier, safe='')}")


def validate_size(value: str | None, name: str = "size") -> None:
    if value and value not in IMAGE_SIZES and not SIZE_RE.match(value):
        raise SystemExit(f"Invalid {name}: {value}. Expected 1K, 2K, 3K, 4K, or WIDTHxHEIGHT.")


def validate_video_args(args: argparse.Namespace) -> None:
    if args.num_frames is not None:
        if not (1 <= args.num_frames <= 441) or (args.num_frames - 1) % 8 != 0:
            raise SystemExit("Invalid --num-frames: must be 1-441 and satisfy 8n + 1, for example 81 or 121.")
    if args.frame_rate is not None and not (1 <= args.frame_rate <= 60):
        raise SystemExit("Invalid --frame-rate: supported range is 1-60.")
    for name in ("height", "width"):
        value = getattr(args, name)
        if value is not None and value <= 0:
            raise SystemExit(f"Invalid --{name.replace('_', '-')}: must be a positive integer.")


def validate_poll_settings(timeout: int, interval: int) -> None:
    if timeout <= 0:
        raise SystemExit("Invalid polling timeout: must be positive.")
    if interval <= 0:
        raise SystemExit("Invalid polling interval: must be positive.")


def image_options(model: str, size: str | None, ratio: str | None) -> dict[str, str]:
    size = size or ("1024x768" if model == "agnes-image-2.0-flash" else "1K")
    validate_size(size)
    if model == "agnes-image-2.0-flash" and (size in IMAGE_SIZES or ratio is not None):
        raise SystemExit("Agnes Image 2.0 documents pixel sizes only; use an exact size without --ratio, or select Image 2.1/2.5.")
    result = {"size": size}
    if ratio:
        result["ratio"] = ratio
    return result


def cmd_text(args: argparse.Namespace) -> None:
    messages = []
    if args.system:
        messages.append({"role": "system", "content": args.system})
    messages.append({"role": "user", "content": args.prompt})
    payload: dict[str, Any] = {
        "model": args.model,
        "messages": messages,
        "temperature": args.temperature,
        "max_tokens": args.max_tokens,
    }
    if args.top_p is not None:
        payload["top_p"] = args.top_p
    if args.stream:
        payload["stream"] = True
    if args.tools_json:
        payload["tools"] = parse_json_arg("--tools-json", args.tools_json)
    if args.tool_choice_json:
        payload["tool_choice"] = parse_json_arg("--tool-choice-json", args.tool_choice_json)
    if args.stream:
        print_json(stream_summary(payload))
    else:
        data = request_json("POST", "/v1/chat/completions", payload)
        content = extract_text_content(data)
        wrapped = {
            "type": "text",
            "content": content,
            "raw": data,
        }
        print_json(data if args.raw else wrapped)


def cmd_image(args: argparse.Namespace) -> None:
    options = image_options(args.model, args.size, args.ratio)
    prompt, translated_prompt = prepare_generation_prompt(args.prompt, args.translate_prompt)
    payload: dict[str, Any] = {
        "model": args.model,
        "prompt": prompt,
        **options,
    }
    extra: dict[str, Any] = {"response_format": "url"}
    if args.image:
        extra["image"] = args.image
    if extra:
        payload["extra_body"] = extra
    data = request_json("POST", "/v1/images/generations", payload)
    urls = extract_image_urls(data)
    output_result(
        "image-to-image" if args.image else "text-to-image",
        data,
        prompt_used=prompt,
        translated_prompt=translated_prompt,
        urls=urls,
        raw_only=args.raw,
    )


def legacy_video_payload(args: argparse.Namespace) -> dict[str, Any]:
    new_options = ("seconds", "size", "aspect_ratio", "first_frame", "last_frame", "audio", "reference_video", "videos_json")
    for name in new_options:
        if getattr(args, name, None) is not None:
            raise SystemExit(f"--{name.replace('_', '-')} requires an Agnes Video 2.5 model.")
    if args.mode not in (None, "ti2vid", "keyframes"):
        raise SystemExit("Legacy video models support only --mode ti2vid or keyframes.")
    if args.num_frames is None:
        args.num_frames = 121
    if args.frame_rate is None:
        args.frame_rate = 24
    validate_video_args(args)
    prompt, translated_prompt = prepare_generation_prompt(args.prompt, args.translate_prompt)
    args._prompt_used = prompt
    args._translated_prompt = translated_prompt
    payload: dict[str, Any] = {
        "model": args.model,
        "prompt": prompt,
    }
    for name in (
        "height",
        "width",
        "num_frames",
        "frame_rate",
        "num_inference_steps",
        "seed",
        "negative_prompt",
    ):
        value = getattr(args, name)
        if value is not None:
            payload[name] = value
    if args.mode:
        payload["mode"] = args.mode
    if args.image:
        if len(args.image) == 1 and args.mode != "keyframes":
            payload["image"] = args.image[0]
        else:
            payload["extra_body"] = {"image": args.image}
            if args.mode:
                payload["extra_body"]["mode"] = args.mode
    return payload


def video_payload(args: argparse.Namespace) -> dict[str, Any]:
    if args.model == LEGACY_VIDEO_MODEL:
        return legacy_video_payload(args)

    for name in ("height", "width", "num_frames", "frame_rate", "num_inference_steps", "negative_prompt"):
        if getattr(args, name, None) is not None:
            raise SystemExit(
                f"--{name.replace('_', '-')} is not supported by Agnes Video 2.5; "
                "use --seconds, --size, and --aspect-ratio, or select --model agnes-video-v2.0 explicitly."
            )

    seconds = args.seconds if args.seconds is not None else "5"
    if not seconds.isdigit() or str(int(seconds)) != seconds or not 4 <= int(seconds) <= 12:
        raise SystemExit("Invalid --seconds: expected an integer string from 4 to 12.")
    size = args.size or "720P"
    aspect_ratio = args.aspect_ratio or "16:9"
    if size not in VIDEO_SIZES:
        raise SystemExit(f"Invalid video --size: expected one of {', '.join(VIDEO_SIZES)}.")
    if aspect_ratio not in VIDEO_RATIOS:
        raise SystemExit(f"Invalid --aspect-ratio: expected one of {', '.join(VIDEO_RATIOS)}.")

    images = list(args.image or [])
    audios = list(args.audio or [])
    videos = [{"url": url} for url in (args.reference_video or [])]
    if args.videos_json:
        extra_videos = parse_json_arg("--videos-json", args.videos_json)
        if not isinstance(extra_videos, list):
            raise SystemExit("Invalid --videos-json: expected an array of video objects.")
        videos.extend(extra_videos)
    for item in videos:
        if not isinstance(item, dict) or not isinstance(item.get("url"), str) or not item["url"].strip():
            raise SystemExit("Invalid --videos-json: each object requires a nonempty url string.")
        if set(item) - {"url", "start_seconds", "require_audio"}:
            raise SystemExit("Invalid --videos-json: supported fields are url, start_seconds, and require_audio.")
        if "start_seconds" in item:
            offset = item["start_seconds"]
            if isinstance(offset, bool) or not isinstance(offset, (int, float)) or not math.isfinite(offset) or offset < 0:
                raise SystemExit("Invalid reference video start_seconds: expected a finite nonnegative number.")
        if "require_audio" in item and not isinstance(item["require_audio"], bool):
            raise SystemExit("Invalid reference video require_audio: expected a boolean.")

    first_frame, last_frame = args.first_frame, args.last_frame
    mode = args.mode
    if mode == "keyframes":
        mode = "keyframe"
    if mode in (None, "ti2vid"):
        if first_frame or last_frame:
            mode = "keyframe"
        elif audios or videos or len(images) > 1:
            mode = "reference"
        elif images:
            mode = "keyframe"
        else:
            mode = "text"

    payload: dict[str, Any] = {
        "model": args.model,
        "prompt": args.prompt,
        "mode": mode,
        "seconds": seconds,
        "size": size,
    }
    if mode == "keyframe":
        if args.aspect_ratio is not None:
            raise SystemExit("Keyframe mode follows the input image dimensions; omit --aspect-ratio.")
    else:
        payload["aspect_ratio"] = aspect_ratio
    if args.seed is not None:
        payload["seed"] = args.seed
    if mode == "text":
        if images or audios or videos or first_frame or last_frame:
            raise SystemExit("Text mode does not accept image, frame, audio, or video inputs.")
    elif mode == "keyframe":
        if audios or videos:
            raise SystemExit("Keyframe mode does not accept audio or video references.")
        if images:
            if first_frame or last_frame:
                raise SystemExit("Use either --image or --first-frame/--last-frame for keyframes.")
            if len(images) > 2:
                raise SystemExit("Keyframe mode accepts at most two images, in first/last frame order.")
            first_frame = images[0]
            last_frame = images[1] if len(images) > 1 else None
        if not first_frame and not last_frame:
            raise SystemExit("Keyframe mode requires --first-frame, --last-frame, or --image.")
        if first_frame:
            payload["first_frame"] = first_frame
        if last_frame:
            payload["last_frame"] = last_frame
    elif mode == "reference":
        if first_frame or last_frame:
            raise SystemExit("Reference mode does not accept first_frame or last_frame.")
        if not (images or audios or videos):
            raise SystemExit("Reference mode requires at least one image, audio, or video reference.")
        max_images = 5 if args.model == "agnes-video-2.5-flash" else 8
        if len(images) > max_images or len(audios) > 3 or len(videos) > 1 or len(images) + len(audios) + len(videos) > 12:
            raise SystemExit(f"Too many references: this model accepts at most {max_images} images, 3 audios, 1 video, and 12 files total.")
        if args.model == "agnes-video-2.5-flash" and videos:
            raise SystemExit("Agnes Video 2.5 Flash does not support video references.")
        if images:
            payload["images"] = images
        if audios:
            payload["audios"] = audios
        if videos:
            payload["videos"] = videos
    else:
        raise SystemExit("Invalid video mode: expected text, keyframe, or reference.")

    if args.model == "agnes-video-2.5-flash" and size != "720P":
        raise SystemExit("Agnes Video 2.5 Flash supports only --size 720P.")
    prompt, translated_prompt = prepare_generation_prompt(args.prompt, args.translate_prompt)
    payload["prompt"] = prompt
    args._prompt_used = prompt
    args._translated_prompt = translated_prompt
    return payload


def poll_video(
    identifier: str,
    timeout: int,
    interval: int,
    model_name: str | None = VIDEO_MODEL,
    id_kind: str = "auto",
) -> dict[str, Any]:
    validate_poll_settings(timeout, interval)
    deadline = time.monotonic() + timeout
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        last = retrieve_video(identifier, model_name, id_kind)
        if last.get("error"):
            raise SystemExit(f"Video {identifier} returned error: {json.dumps(last, ensure_ascii=False)}")
        status = str(last.get("status", "")).lower()
        progress = last.get("progress")
        if status:
            print(f"video {identifier}: status={status} progress={progress}", file=sys.stderr)
        if status == "failed":
            raise SystemExit(f"Video {identifier} failed: {json.dumps(last, ensure_ascii=False)}")
        if status == "completed":
            if not extract_video_urls(last):
                raise SystemExit(f"Video {identifier} completed without a video URL: {json.dumps(last, ensure_ascii=False)}")
            return last
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(min(interval, remaining))
    raise SystemExit(f"Timed out waiting for video {identifier}. Last response: {json.dumps(last)}")


def cmd_video(args: argparse.Namespace) -> None:
    validate_poll_settings(args.timeout, args.interval)
    created = request_json("POST", "/v1/videos", video_payload(args))
    if created.get("error") or str(created.get("status", "")).lower() == "failed":
        raise SystemExit(f"Video creation failed: {json.dumps(created, ensure_ascii=False)}")
    if not args.poll:
        identifier, id_kind = video_lookup_id(created)
        next_steps = []
        if identifier:
            command = (
                f"python scripts/agnes_api.py video-get {identifier} "
                f"--id-kind {id_kind} --model-name {args.model}"
            )
            next_steps.append(command)
        output_result(
            "video-task",
            created,
            prompt_used=getattr(args, "_prompt_used", None),
            translated_prompt=getattr(args, "_translated_prompt", None),
            status=str(created.get("status", "")) if created.get("status") is not None else None,
            next_steps=next_steps,
            raw_only=args.raw,
        )
        if id_kind == "task_id":
            print("warning: create response did not include video_id; falling back to legacy task_id lookup", file=sys.stderr)
        return
    identifier, id_kind = video_lookup_id(created)
    if not identifier:
        raise SystemExit(f"Video create response did not include video_id, task_id, or id: {json.dumps(created)}")
    if id_kind == "task_id":
        print("warning: create response did not include video_id; falling back to legacy task_id lookup", file=sys.stderr)
    data = poll_video(identifier, args.timeout, args.interval, args.model, id_kind)
    urls = extract_video_urls(data)
    output_result(
        "video-result",
        data,
        prompt_used=getattr(args, "_prompt_used", None),
        translated_prompt=getattr(args, "_translated_prompt", None),
        urls=urls,
        status=str(data.get("status", "")) if data.get("status") is not None else None,
        raw_only=args.raw,
    )


def cmd_video_get(args: argparse.Namespace) -> None:
    model_name = None if args.no_model_name else args.model_name
    data = retrieve_video(args.identifier, model_name, args.id_kind)
    urls = extract_video_urls(data)
    output_result(
        "video-result",
        data,
        urls=urls,
        status=str(data.get("status", "")) if data.get("status") is not None else None,
        next_steps=[] if urls else [
            f"python scripts/agnes_api.py video-get {args.identifier} --id-kind {args.id_kind} "
            + ("--no-model-name" if args.no_model_name else f"--model-name {args.model_name}")
        ],
        raw_only=args.raw,
    )
    if data.get("error") or str(data.get("status", "")).lower() == "failed":
        raise SystemExit(1)
    if str(data.get("status", "")).lower() == "completed" and not urls:
        raise SystemExit("Video completed without a video URL.")


def require_ok(name: str, data: dict[str, Any], keys: tuple[str, ...]) -> None:
    missing = [key for key in keys if key not in data]
    if missing:
        raise SystemExit(f"{name} response missing {missing}: {json.dumps(data)}")
    print(f"{name}: ok")


def require_video_ok(
    name: str,
    data: dict[str, Any],
    completed: bool = False,
    require_identifier: bool = True,
) -> None:
    require_ok(name, data, ("status",))
    if require_identifier and not completed and not video_lookup_id(data)[0]:
        raise SystemExit(f"{name} response missing video_id/task_id/id: {json.dumps(data)}")
    if data.get("error"):
        raise SystemExit(f"{name} returned error: {json.dumps(data, ensure_ascii=False)}")
    status = str(data.get("status", "")).lower()
    if status == "failed":
        raise SystemExit(f"{name} failed: {json.dumps(data, ensure_ascii=False)}")
    if completed and status != "completed":
        raise SystemExit(f"{name} did not complete: {json.dumps(data, ensure_ascii=False)}")
    if completed and not extract_video_urls(data):
        raise SystemExit(f"{name} completed without a video URL: {json.dumps(data, ensure_ascii=False)}")


def check_tool_call(name: str, data: dict[str, Any], strict: bool = False) -> None:
    try:
        tool_calls = data["choices"][0]["message"].get("tool_calls")
    except (KeyError, IndexError, TypeError, AttributeError):
        tool_calls = None
    if not tool_calls:
        message = f"{name}: request accepted, but response did not include tool_calls"
        if strict:
            raise SystemExit(f"{message}: {json.dumps(data, ensure_ascii=False)}")
        print(message, file=sys.stderr)
        return
    print(f"{name}: ok")


def extract_image_url(data: dict[str, Any]) -> str:
    candidates = extract_image_urls(data)
    if not candidates:
        raise SystemExit(f"Could not find image URL in response: {json.dumps(data, ensure_ascii=False)}")
    return candidates[0]


def create_video_case(name: str, payload: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    created = request_json("POST", "/v1/videos", payload)
    require_video_ok(f"{name}-create", created)
    identifier, id_kind = video_lookup_id(created)
    if not identifier:
        raise SystemExit(f"{name}-create response missing video_id/task_id/id: {json.dumps(created, ensure_ascii=False)}")
    if id_kind == "task_id":
        print(f"{name}-create: warning: falling back to legacy task_id lookup", file=sys.stderr)
    retrieved = (
        poll_video(identifier, args.video_timeout, args.video_interval, payload.get("model"), id_kind)
        if args.poll_video
        else retrieve_video(identifier, payload.get("model"), id_kind)
    )
    require_video_ok(f"{name}-get", retrieved, completed=args.poll_video, require_identifier=False)
    return {"create": created, "get": retrieved}


VIDEO_CASES = ("text-to-video", "image-to-video", "multi-image", "keyframes")


def smoke_video_payload(
    args: argparse.Namespace,
    prompt: str,
    images: list[str] | None = None,
    mode: str | None = None,
) -> dict[str, Any]:
    return video_payload(argparse.Namespace(
        model=args.video_model,
        prompt=prompt,
        image=images,
        mode=mode,
        seconds=args.video_seconds,
        size=args.video_size,
        aspect_ratio=args.video_aspect_ratio,
        first_frame=None,
        last_frame=None,
        audio=None,
        reference_video=None,
        videos_json=None,
        height=args.video_height,
        width=args.video_width,
        num_frames=args.video_num_frames,
        frame_rate=args.video_frame_rate,
        num_inference_steps=None,
        seed=None,
        negative_prompt=None,
        translate_prompt=False,
    ))


def cmd_smoke_test(args: argparse.Namespace) -> None:
    validate_poll_settings(args.video_timeout, args.video_interval)
    options = image_options(args.image_model, args.image_size, args.image_ratio)
    # Validate every selected mode before any live text/image request. Keyframes
    # inherit input dimensions and must reject an explicit aspect ratio here.
    selected_cases = set(args.video_case or [])
    for case in selected_cases or {"text-to-video"}:
        images = None
        if case in {"image-to-video", "multi-image", "keyframes"}:
            images = ["https://example.com/first.png"]
            if case != "image-to-video":
                images.append("https://example.com/last.png")
        smoke_video_payload(args, "A simple smoke test", images, "keyframes" if case == "keyframes" else None)
    text = request_json(
        "POST",
        "/v1/chat/completions",
        {
            "model": args.text_model,
            "messages": [{"role": "user", "content": "Reply with exactly: Agnes text ok"}],
            "max_tokens": 20,
            "temperature": 0,
        },
    )
    require_ok("text", text, ("choices",))

    text_stream = stream_summary(
        {
            "model": args.text_model,
            "messages": [{"role": "user", "content": "Reply with exactly: Agnes stream ok"}],
            "max_tokens": 20,
            "temperature": 0,
            "stream": True,
        }
    )
    if text_stream["events"] < 1 and not text_stream["done"]:
        raise SystemExit(f"text-stream response did not look like SSE: {json.dumps(text_stream)}")
    print("text-stream: ok")

    text_tools = request_json(
        "POST",
        "/v1/chat/completions",
        {
            "model": args.text_model,
            "messages": [{"role": "user", "content": "Use the get_test_value tool."}],
            "max_tokens": 128,
            "temperature": 0,
            "tools": [
                {
                    "type": "function",
                    "function": {
                        "name": "get_test_value",
                        "description": "Return a deterministic smoke test value.",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "label": {"type": "string", "description": "test label"}
                            },
                            "required": ["label"],
                        },
                    },
                }
            ],
            "tool_choice": {"type": "function", "function": {"name": "get_test_value"}},
        },
    )
    check_tool_call("text-tools", text_tools, strict=args.strict_tools)

    image_text = request_json(
        "POST",
        "/v1/images/generations",
        {
            "model": args.image_model,
            "prompt": "A simple red square icon centered on a white background",
            **options,
            "extra_body": {"response_format": "url"},
        },
    )
    require_ok("image-text-to-image", image_text, ("data",))
    generated_image_url = extract_image_url(image_text)

    image_edit = None
    edited_image_url = None
    needs_second_image = bool(selected_cases.intersection({"multi-image", "keyframes"}))
    if args.include_image_edit or needs_second_image:
        image_edit = request_json(
            "POST",
            "/v1/images/generations",
            {
                "model": args.image_model,
                "prompt": "Turn this into a clean blue square icon while preserving the centered composition",
                **options,
                "extra_body": {"image": [generated_image_url], "response_format": "url"},
            },
        )
        require_ok("image-to-image", image_edit, ("data",))
        edited_image_url = extract_image_url(image_edit)

    video_results = {}
    if "text-to-video" in selected_cases:
        video_results["text_to_video"] = create_video_case(
            "video-text-to-video",
            smoke_video_payload(args, "A simple cinematic shot of a red square gently moving on a white background"),
            args,
        )
    if "image-to-video" in selected_cases:
        video_results["image_to_video"] = create_video_case(
            "video-image-to-video",
            smoke_video_payload(args, "Animate the icon with subtle floating motion, stable centered composition", [generated_image_url]),
            args,
        )
    if "multi-image" in selected_cases:
        if not edited_image_url:
            raise SystemExit("multi-image test requires an edited image URL")
        video_results["multi_image"] = create_video_case(
            "video-multi-image",
            smoke_video_payload(args, "Create a smooth transformation from the first icon to the second icon, stable centered composition", [generated_image_url, edited_image_url]),
            args,
        )
    if "keyframes" in selected_cases:
        if not edited_image_url:
            raise SystemExit("keyframes test requires an edited image URL")
        video_results["keyframes"] = create_video_case(
            "video-keyframes",
            smoke_video_payload(args, "Create a smooth keyframe transition between the two icons, stable centered composition", [generated_image_url, edited_image_url], "keyframes"),
            args,
        )
    print_json(
        {
            "text": text,
            "text_stream": text_stream,
            "text_tools": text_tools,
            "image_text_to_image": image_text,
            "image_to_image": image_edit,
            "video": video_results,
        }
    )


def cmd_models(args: argparse.Namespace) -> None:
    if args.live:
        print("Experimental discovery endpoint: GET /v1/models is not documented by Agnes; account support may vary.", file=sys.stderr)
        print_json(request_json("GET", "/v1/models"))
        return
    catalog_path = Path(__file__).resolve().parents[1] / "references" / "models.json"
    try:
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Cannot read bundled model catalog: {exc}") from exc
    print_json(catalog)


def add_translation_options(parser: argparse.ArgumentParser) -> None:
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--translate-prompt", dest="translate_prompt", action="store_true",
                       help="Translate non-English prompts using a separate text-model request.")
    group.add_argument("--no-translate-prompt", dest="translate_prompt", action="store_false",
                       help="Keep the original prompt (the default).")
    parser.set_defaults(translate_prompt=False)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Call Agnes AI generation APIs.")
    sub = parser.add_subparsers(dest="command", required=True)

    models = sub.add_parser("models", help="Show the dated official-documentation model snapshot.")
    models.add_argument("--live", action="store_true", help="Try experimental account model discovery via GET /v1/models.")
    models.set_defaults(func=cmd_models)

    text = sub.add_parser("text", help="Create a chat completion.")
    text.add_argument("--model", default=TEXT_MODEL, help="Text model ID.")
    text.add_argument("--prompt", required=True)
    text.add_argument("--system")
    text.add_argument("--temperature", type=float, default=0.7)
    text.add_argument("--top-p", type=float)
    text.add_argument("--max-tokens", type=int, default=1024)
    text.add_argument("--stream", action="store_true")
    text.add_argument("--tools-json", help="JSON array for OpenAI-compatible tool definitions.")
    text.add_argument("--tool-choice-json", help="JSON object/string for OpenAI-compatible tool_choice.")
    text.add_argument("--raw", action="store_true", help="Print the raw provider response.")
    text.set_defaults(func=cmd_text)

    image = sub.add_parser("image", help="Generate or edit an image.")
    image.add_argument("--model", default=IMAGE_MODEL, help="Image model ID.")
    image.add_argument("--prompt", required=True)
    image.add_argument("--size", help="Resolution tier: 1K (default), 2K, 3K, 4K, or a legacy WIDTHxHEIGHT size; Image 2.0 defaults to 1024x768.")
    image.add_argument("--ratio", choices=IMAGE_RATIOS, help="Aspect ratio for tier-based image sizes.")
    image.add_argument("--image", action="append", help="Input image URL. Repeat for multiple images.")
    add_translation_options(image)
    image.add_argument("--raw", action="store_true", help="Print the raw provider response.")
    image.set_defaults(func=cmd_image)

    video = sub.add_parser("video", help="Create a video task.")
    video.add_argument("--model", default=VIDEO_MODEL, help="Video model ID.")
    video.add_argument("--prompt", required=True)
    video.add_argument("--image", action="append", help="Input image URL. Repeat for multi-image or keyframes.")
    video.add_argument("--mode", choices=("text", "keyframe", "reference", "ti2vid", "keyframes"))
    video.add_argument("--seconds", help="Video 2.5 duration as an integer from 4 to 12; default 5.")
    video.add_argument("--size", choices=VIDEO_SIZES, help="Video 2.5 resolution tier; default 720P.")
    video.add_argument("--aspect-ratio", choices=VIDEO_RATIOS, help="Video 2.5 aspect ratio; default 16:9.")
    video.add_argument("--first-frame", help="Public first-frame image URL for keyframe mode.")
    video.add_argument("--last-frame", help="Public last-frame image URL for keyframe mode.")
    video.add_argument("--audio", action="append", help="Public reference audio URL. Repeat for multiple references.")
    video.add_argument("--reference-video", action="append", help="Public reference video URL (Video 2.5 standard only).")
    video.add_argument("--videos-json", help="Reference-video object array with url, start_seconds, require_audio.")
    video.add_argument("--height", type=int)
    video.add_argument("--width", type=int)
    video.add_argument("--num-frames", type=int, help="Legacy Video V2.0 only; defaults to 121 for that model.")
    video.add_argument("--frame-rate", type=float, help="Legacy Video V2.0 only; defaults to 24 for that model.")
    video.add_argument("--num-inference-steps", type=int)
    video.add_argument("--seed", type=int)
    video.add_argument("--negative-prompt")
    add_translation_options(video)
    video.add_argument("--poll", action="store_true")
    video.add_argument("--timeout", type=int, default=900)
    video.add_argument("--interval", type=int, default=10)
    video.add_argument("--raw", action="store_true", help="Print the raw provider response.")
    video.set_defaults(func=cmd_video)

    video_get = sub.add_parser("video-get", help="Retrieve a video result by video_id, or by legacy task_id.")
    video_get.add_argument("identifier", help="Prefer video_id. Legacy task_id is still accepted.")
    video_get.add_argument(
        "--id-kind", choices=("auto", "video_id", "task_id"), default="auto",
        help="Use the returned ID field explicitly; auto preserves legacy video_ prefix detection.",
    )
    video_get.add_argument("--model-name", default=VIDEO_MODEL, help="Model name for video_id result lookup.")
    video_get.add_argument("--no-model-name", action="store_true", help="Do not pass model_name for video_id lookup.")
    video_get.add_argument("--raw", action="store_true", help="Print the raw provider response.")
    video_get.set_defaults(func=cmd_video_get)

    smoke = sub.add_parser("smoke-test", help="Run live text, image, and video API tests.")
    smoke.add_argument("--text-model", default=TEXT_MODEL)
    smoke.add_argument("--image-model", default=IMAGE_MODEL)
    smoke.add_argument("--video-model", default=VIDEO_MODEL)
    smoke.add_argument("--image-size")
    smoke.add_argument("--image-ratio", choices=IMAGE_RATIOS)
    smoke.add_argument("--video-seconds")
    smoke.add_argument("--video-size", choices=VIDEO_SIZES)
    smoke.add_argument("--video-aspect-ratio", choices=VIDEO_RATIOS)
    smoke.add_argument("--video-height", type=int)
    smoke.add_argument("--video-width", type=int)
    smoke.add_argument("--video-num-frames", type=int, help="Legacy Video V2.0 only.")
    smoke.add_argument("--video-frame-rate", type=float, help="Legacy Video V2.0 only.")
    smoke.add_argument("--include-image-edit", action="store_true", help="Also test image-to-image editing.")
    smoke.add_argument("--strict-tools", action="store_true", help="Fail if the tool-calling response has no tool_calls.")
    smoke.add_argument("--poll-video", action="store_true")
    smoke.add_argument("--video-timeout", type=int, default=900)
    smoke.add_argument("--video-interval", type=int, default=10)
    smoke.add_argument(
        "--video-case",
        action="append",
        choices=VIDEO_CASES,
        help="Video case to test. Repeat to test multiple cases. Omit to skip video creation.",
    )
    smoke.set_defaults(func=cmd_smoke_test)

    return parser


def main() -> None:
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

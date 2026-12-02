"""Offline regression tests; no provider credentials or paid generations."""

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "agnes_api.py"
SPEC = importlib.util.spec_from_file_location("agnes_api", SCRIPT)
api = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(api)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.requests = []
        self.responses = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.respond()

            def do_POST(self):
                self.respond()

            def respond(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                owner.requests.append((self.command, self.path, json.loads(body) if body else None))
                status, response = owner.responses.pop(0) if owner.responses else (500, {"error": "unexpected request"})
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write((response if isinstance(response, str) else json.dumps(response)).encode())

            def log_message(self, *_args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=lambda: self.server.serve_forever(poll_interval=0.01), daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = patch.object(api, "BASE_URL", f"http://127.0.0.1:{self.server.server_port}")
        self.base.start()
        self.addCleanup(self.base.stop)
        self.env = patch.dict(os.environ, {"AGNES_API_KEY": "offline-test-key"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def run_command(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            args = api.build_parser().parse_args(argv)
            args.func(args)
        return json.loads(out.getvalue())

    def test_selected_text_model_reaches_http_request(self):
        self.responses.append((200, {"choices": [{"message": {"content": "hello"}}]}))
        result = self.run_command("text", "--model", "custom-text-model", "--prompt", "Hi")
        self.assertEqual(self.requests[0][2]["model"], "custom-text-model")
        self.assertEqual(result["content"], "hello")

    def test_video_id_without_prefix_uses_explicit_video_id_route(self):
        self.responses.append((200, {"status": "completed", "video_url": "https://example.com/result.mp4"}))
        self.run_command("video-get", "uuid-123", "--id-kind", "video_id", "--model-name", "custom-video-model")
        self.assertEqual(self.requests[0][1], "/agnesapi?video_id=uuid-123&model_name=custom-video-model")

    def test_poll_preserves_creation_identifier_kind_and_model(self):
        self.responses.extend([
            (200, {"video_id": "uuid-123", "status": "queued"}),
            (200, {"video_id": "uuid-123", "status": "completed", "video_url": "https://example.com/result.mp4"}),
        ])
        result = self.run_command("video", "--model", "custom-video-model", "--prompt", "A cat", "--poll")
        self.assertEqual(self.requests[1][1], "/agnesapi?video_id=uuid-123&model_name=custom-video-model")
        self.assertEqual(result["urls"], ["https://example.com/result.mp4"])

    def test_failed_video_poll_exits_unsuccessfully_without_error_field(self):
        self.responses.append((200, {"status": "failed", "error": None}))
        with self.assertRaises(SystemExit):
            api.poll_video("video_123", 10, 1)

    def test_video_get_failed_task_exits_unsuccessfully(self):
        self.responses.append((200, {"status": "failed", "error": None}))
        with self.assertRaises(SystemExit):
            self.run_command("video-get", "video_123")

    def test_negative_frame_count_rejected_before_request(self):
        with self.assertRaises(SystemExit):
            self.run_command("video", "--model", "agnes-video-v2.0", "--prompt", "A cat", "--num-frames", "-7")
        self.assertEqual(self.requests, [])

    def test_nonpositive_poll_interval_rejected_before_creation(self):
        with self.assertRaises(SystemExit):
            self.run_command("video", "--prompt", "A cat", "--poll", "--interval", "0")
        self.assertEqual(self.requests, [])

    def test_smoke_accepts_current_video_id_only_response(self):
        with contextlib.redirect_stdout(io.StringIO()):
            api.require_video_ok("video-create", {"video_id": "uuid-123", "status": "queued"})

    def test_new_video_defaults_send_duration_and_mode_without_legacy_fields(self):
        self.responses.append((200, {"video_id": "video_123", "status": "queued"}))
        self.run_command("video", "--prompt", "A cat")
        self.assertEqual(self.requests[0][2], {
            "model": "agnes-video-2.5", "prompt": "A cat", "mode": "text",
            "seconds": "5", "size": "720P", "aspect_ratio": "16:9",
        })

    def test_single_image_maps_to_first_frame(self):
        self.responses.append((200, {"video_id": "video_123", "status": "queued"}))
        self.run_command("video", "--prompt", "A cat", "--image", "https://example.com/cat.png")
        payload = self.requests[0][2]
        self.assertEqual(payload["mode"], "keyframe")
        self.assertEqual(payload["first_frame"], "https://example.com/cat.png")
        self.assertNotIn("extra_body", payload)

    def test_multiple_images_map_to_reference_images(self):
        self.responses.append((200, {"video_id": "video_123", "status": "queued"}))
        self.run_command("video", "--prompt", "A cat", "--image", "https://example.com/a.png", "--image", "https://example.com/b.png")
        payload = self.requests[0][2]
        self.assertEqual(payload["mode"], "reference")
        self.assertEqual(payload["images"], ["https://example.com/a.png", "https://example.com/b.png"])

    def test_keyframes_alias_preserves_first_and_last_frame_order(self):
        self.responses.append((200, {"video_id": "video_123", "status": "queued"}))
        self.run_command("video", "--prompt", "Transition", "--mode", "keyframes", "--image", "https://example.com/a.png", "--image", "https://example.com/b.png")
        payload = self.requests[0][2]
        self.assertEqual(payload["mode"], "keyframe")
        self.assertEqual(payload["first_frame"], "https://example.com/a.png")
        self.assertEqual(payload["last_frame"], "https://example.com/b.png")

    def test_keyframe_omits_aspect_ratio_for_both_current_models(self):
        for model in ("agnes-video-2.5", "agnes-video-2.5-flash"):
            with self.subTest(model=model):
                self.responses.append((200, {"video_id": "video_123", "status": "queued"}))
                self.run_command("video", "--model", model, "--prompt", "A cat", "--image", "https://example.com/a.png")
                self.assertNotIn("aspect_ratio", self.requests[-1][2])

    def test_keyframe_explicit_aspect_ratio_is_rejected_before_creation(self):
        with self.assertRaises(SystemExit):
            self.run_command("video", "--prompt", "A cat", "--image", "https://example.com/a.png", "--aspect-ratio", "16:9")
        self.assertEqual(self.requests, [])

    def test_audio_and_video_reference_use_top_level_arrays(self):
        self.responses.append((200, {"video_id": "video_123", "status": "queued"}))
        self.run_command("video", "--prompt", "Follow <Video 1>", "--audio", "https://example.com/music.mp3", "--videos-json", '[{"url":"https://example.com/input.mp4","start_seconds":2,"require_audio":true}]')
        payload = self.requests[0][2]
        self.assertEqual(payload["mode"], "reference")
        self.assertEqual(payload["audios"], ["https://example.com/music.mp3"])
        self.assertEqual(payload["videos"], [{"url": "https://example.com/input.mp4", "start_seconds": 2, "require_audio": True}])

    def test_invalid_new_video_combinations_never_create_a_task(self):
        cases = [
            ("--mode", "text", "--image", "https://example.com/a.png"),
            ("--mode", "keyframe"),
            ("--mode", "reference"),
            ("--mode", "reference", "--first-frame", "https://example.com/a.png"),
            ("--first-frame", "https://example.com/a.png", "--audio", "https://example.com/a.mp3"),
            ("--num-frames", "121"),
            ("--width", "1280"),
            ("--frame-rate", "24"),
            ("--negative-prompt", "blur"),
            ("--seconds", "3"),
            ("--seconds", "13"),
        ]
        for extra in cases:
            with self.subTest(extra=extra), self.assertRaises(SystemExit):
                self.run_command("video", "--prompt", "A cat", *extra)
        self.assertEqual(self.requests, [])

    def test_flash_video_enforces_its_own_media_and_size_limits(self):
        cases = [
            ("--size", "1080P"),
            ("--reference-video", "https://example.com/input.mp4"),
            tuple(arg for i in range(6) for arg in ("--image", f"https://example.com/{i}.png")),
        ]
        for extra in cases:
            with self.subTest(extra=extra), self.assertRaises(SystemExit):
                self.run_command("video", "--model", "agnes-video-2.5-flash", "--prompt", "A cat", *extra)
        self.assertEqual(self.requests, [])

    def test_legacy_model_keeps_legacy_frame_defaults(self):
        self.responses.append((200, {"task_id": "legacy-task", "status": "queued"}))
        self.run_command("video", "--model", "agnes-video-v2.0", "--prompt", "A cat")
        self.assertEqual(self.requests[0][2], {
            "model": "agnes-video-v2.0", "prompt": "A cat", "num_frames": 121, "frame_rate": 24,
        })

    def test_image_preserves_chinese_text_and_official_extra_body(self):
        self.responses.append((200, {"data": [{"url": "https://example.com/result.png"}]}))
        result = self.run_command("image", "--prompt", "海报上写着「你好」", "--size", "2K", "--ratio", "1:1", "--image", "https://example.com/input.png")
        self.assertEqual(self.requests, [("POST", "/v1/images/generations", {
            "model": "agnes-image-2.5-flash", "prompt": "海报上写着「你好」", "size": "2K", "ratio": "1:1",
            "extra_body": {"response_format": "url", "image": ["https://example.com/input.png"]},
        })])
        self.assertEqual(result["urls"], ["https://example.com/result.png"])

    def test_explicit_prompt_translation_uses_current_text_model(self):
        self.responses.extend([
            (200, {"choices": [{"message": {"content": "A cat"}}]}),
            (200, {"data": [{"url": "https://example.com/cat.png"}]}),
        ])
        result = self.run_command("image", "--prompt", "一只猫", "--translate-prompt")
        self.assertEqual(self.requests[0][2]["model"], "agnes-3.0-flash")
        self.assertEqual(self.requests[1][2]["prompt"], "A cat")
        self.assertEqual(result["translated_prompt"], "A cat")

    def test_live_models_query_is_read_only(self):
        self.responses.append((200, {"object": "list", "data": [{"id": "account-specific-model"}]}))
        result = self.run_command("models", "--live")
        self.assertEqual(self.requests, [("GET", "/v1/models", None)])
        self.assertEqual(result["data"][0]["id"], "account-specific-model")

    def test_next_steps_preserve_video_model_and_identifier_kind(self):
        self.responses.append((200, {"video_id": "uuid-123", "status": "queued"}))
        result = self.run_command("video", "--model", "agnes-video-2.5-flash", "--prompt", "A cat")
        command = result["next_steps"][0]
        self.assertIn("--id-kind video_id", command)
        self.assertIn("--model-name agnes-video-2.5-flash", command)

    def test_legacy_task_id_route_quotes_path_segments(self):
        self.responses.append((200, {"status": "queued"}))
        self.run_command("video-get", "task/with spaces", "--id-kind", "task_id")
        self.assertEqual(self.requests[0][1], "/v1/videos/task%2Fwith%20spaces")

    def test_pending_video_url_is_not_delivered_as_finished_media(self):
        self.responses.append((200, {"status": "in_progress", "url": "https://example.com/unfinished.mp4"}))
        result = self.run_command("video-get", "video_123")
        self.assertFalse(result.get("urls"))

    def test_completed_poll_without_url_exits_unsuccessfully(self):
        self.responses.extend([
            (200, {"video_id": "video_123", "status": "queued"}),
            (200, {"status": "completed", "url": None}),
        ])
        with self.assertRaises(SystemExit):
            self.run_command("video", "--prompt", "A cat", "--poll")

    def test_http_provider_error_stays_visible_without_retrying_creation(self):
        self.responses.append((400, {"error": {"message": "Invalid mode"}}))
        with self.assertRaises(SystemExit) as caught:
            self.run_command("video", "--prompt", "A cat")
        self.assertIn("HTTP 400", str(caught.exception))
        self.assertIn("Invalid mode", str(caught.exception))
        self.assertEqual(len(self.requests), 1)

    def test_image_20_uses_documented_pixel_size_default(self):
        self.responses.append((200, {"data": [{"url": "https://example.com/result.png"}]}))
        self.run_command("image", "--model", "agnes-image-2.0-flash", "--prompt", "A cat")
        self.assertEqual(self.requests[0][2]["model"], "agnes-image-2.0-flash")
        self.assertEqual(self.requests[0][2]["size"], "1024x768")

    def test_http_200_provider_error_is_not_a_successful_generation(self):
        self.responses.append((200, {"error": {"message": "Model unavailable"}}))
        with self.assertRaises(SystemExit) as caught:
            self.run_command("image", "--prompt", "A cat")
        self.assertIn("Model unavailable", str(caught.exception))

    def test_streaming_aggregates_sse_from_selected_model(self):
        self.responses.append((200, 'data: {"choices":[{"delta":{"content":"Hello "}}]}\n\ndata: {"choices":[{"delta":{"content":"world"}}]}\n\ndata: [DONE]\n\n'))
        result = self.run_command("text", "--model", "agnes-3.0-pro", "--prompt", "Hi", "--stream")
        self.assertEqual(self.requests[0][2]["model"], "agnes-3.0-pro")
        self.assertEqual(result["content"], "Hello world")
        self.assertTrue(result["done"])

    def test_stream_provider_error_exits_unsuccessfully(self):
        self.responses.append((200, 'data: {"error":{"message":"Model unavailable"}}\n\n'))
        with self.assertRaises(SystemExit) as caught:
            self.run_command("text", "--prompt", "Hi", "--stream")
        self.assertIn("Model unavailable", str(caught.exception))

    def test_smoke_test_uses_current_models_and_new_video_contract(self):
        self.responses.extend([
            (200, {"choices": [{"message": {"content": "Agnes text ok"}}]}),
            (200, 'data: {"choices":[{"delta":{"content":"Agnes stream ok"}}]}\n\ndata: [DONE]\n\n'),
            (200, {"choices": [{"message": {"tool_calls": [{"id": "call_1", "type": "function", "function": {"name": "get_test_value", "arguments": '{"label":"test"}'}}]}}]}),
            (200, {"data": [{"url": "https://example.com/input.png"}]}),
            (200, {"data": [{"url": "https://example.com/edited.png"}]}),
            (200, {"video_id": "uuid-smoke", "status": "queued"}),
            (200, {"status": "queued"}),
        ])
        with contextlib.redirect_stdout(io.StringIO()):
            args = api.build_parser().parse_args(["smoke-test", "--video-model", "agnes-video-2.5-flash", "--video-case", "keyframes"])
            args.func(args)
        self.assertEqual(len(self.requests), 7)
        self.assertEqual(self.requests[0][2]["model"], "agnes-3.0-flash")
        self.assertEqual(self.requests[3][2]["model"], "agnes-image-2.5-flash")
        self.assertEqual(self.requests[4][2]["extra_body"]["image"], ["https://example.com/input.png"])
        self.assertEqual(self.requests[5][2], {
            "model": "agnes-video-2.5-flash",
            "prompt": "Create a smooth keyframe transition between the two icons, stable centered composition",
            "mode": "keyframe", "seconds": "5", "size": "720P",
            "first_frame": "https://example.com/input.png", "last_frame": "https://example.com/edited.png",
        })
        self.assertEqual(self.requests[6][1], "/agnesapi?video_id=uuid-smoke&model_name=agnes-video-2.5-flash")

    def test_invalid_smoke_video_options_fail_before_any_live_call(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
            args = api.build_parser().parse_args(["smoke-test", "--video-case", "text-to-video", "--video-num-frames", "81"])
            args.func(args)
        self.assertEqual(self.requests, [])

    def test_smoke_keyframe_aspect_ratio_rejected_before_any_live_call(self):
        for case in ("image-to-video", "keyframes"):
            with self.subTest(case=case), self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
                args = api.build_parser().parse_args(["smoke-test", "--video-case", case, "--video-aspect-ratio", "16:9"])
                args.func(args)
        self.assertEqual(self.requests, [])


if __name__ == "__main__":
    unittest.main()

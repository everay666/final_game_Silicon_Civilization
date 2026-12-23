"""Offline OpenAI-compatible streaming stub for local verification only.

Purpose: prove that the automatic dispatcher can keep several residents
thinking at the same time without calling a paid gateway. It echoes the
identity fields carried in the prompt and always picks candidate 0.

Usage:
    python -m tools.mock_llm_server --port 9999 --delay 2.5
    # then in the game UI: model settings -> driver=openai,
    #   base_url=http://127.0.0.1:9999/v1, model=mock-echo, api_key=anything

Environment: MOCK_LLM_DELAY (seconds, default 1.0), MOCK_LLM_CANDIDATE
(index, default 0). Never use this outside a loopback test.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_LOCK = threading.Lock()
_STATE = {"inflight": 0, "peak": 0, "served": 0, "started": time.time()}


def _identity_from_prompt(text: str) -> dict:
    try:
        body = json.loads(text)
    except (TypeError, ValueError):
        return {}
    if not isinstance(body, dict):
        return {}
    keys = ("run_id", "request_id", "agent_id", "topic_id")
    return {key: body[key] for key in keys if type(body.get(key)) is str}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "MockLLM/1.0"

    def log_message(self, fmt, *args):  # quieter stderr
        sys.stderr.write("[mock] " + (fmt % args) + "\n")

    def do_GET(self):
        if self.path.rstrip("/").endswith("/models"):
            body = json.dumps({"object": "list", "data": [{"id": "mock-echo", "object": "model"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            request = json.loads(raw)
        except ValueError:
            request = {}
        messages = request.get("messages") or []
        prompt = ""
        for message in reversed(messages):
            if isinstance(message, dict) and message.get("role") == "user":
                prompt = message.get("content") or ""
                break
        identity = _identity_from_prompt(prompt)
        candidates = ()
        try:
            candidates = (json.loads(prompt) or {}).get("candidates") or ()
        except (TypeError, ValueError, AttributeError):
            candidates = ()
        preferred = int(os.environ.get("MOCK_LLM_CANDIDATE", "0"))
        # Clamp so the echoed index always names a legal candidate.
        index = min(preferred, len(candidates) - 1) if candidates else None
        answer = dict(identity)
        answer["candidate_index"] = index
        text = json.dumps(answer, ensure_ascii=False)

        with _LOCK:
            _STATE["inflight"] += 1
            _STATE["peak"] = max(_STATE["peak"], _STATE["inflight"])
            _STATE["served"] += 1
            inline = _STATE["inflight"]
        sys.stderr.write(
            "[mock] request served=%d inflight=%d agent=%s\n"
            % (_STATE["served"], inline, identity.get("agent_id"))
        )

        delay = float(os.environ.get("MOCK_LLM_DELAY", "1.0"))
        if delay > 0:
            time.sleep(delay)

        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            base = {"id": "chatcmpl-mock", "object": "chat.completion.chunk",
                    "created": int(time.time()), "model": request.get("model") or "mock-echo"}
            self._send(dict(base, choices=[{"index": 0, "delta": {"role": "assistant", "content": ""},
                                                 "finish_reason": None}]))
            self._send(dict(base, choices=[{"index": 0, "delta": {"content": text},
                                                 "finish_reason": None}]))
            self._send(dict(base, choices=[{"index": 0, "delta": {}, "finish_reason": "stop"}],
                                  usage={"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20}))
            self._send(b"data: [DONE]\n\n")
            self._send(None)
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            with _LOCK:
                _STATE["inflight"] -= 1

    def _send(self, payload):
        if payload is None:
            self.wfile.write(b"0\r\n\r\n")
            return
        if isinstance(payload, dict):
            chunk = ("data: " + json.dumps(payload, ensure_ascii=False) + "\n\n").encode("utf-8")
        else:
            chunk = payload
        self.wfile.write(b"%x\r\n" % len(chunk) + chunk + b"\r\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=9999)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--delay", type=float, default=1.0)
    args = parser.parse_args()
    os.environ["MOCK_LLM_DELAY"] = str(args.delay)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    print("mock LLM listening on http://%s:%d/v1 (delay=%.1fs)" % (args.host, args.port, args.delay))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        print("served=%d peak_inflight=%d" % (_STATE["served"], _STATE["peak"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

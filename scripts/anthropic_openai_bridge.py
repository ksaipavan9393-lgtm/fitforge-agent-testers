#!/usr/bin/env python3
"""Zero-dependency HTTP bridge: Anthropic Messages API -> OpenAI Chat Completions API."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

UPSTREAM_URL = os.environ.get("BRIDGE_UPSTREAM_URL", "https://integrate.api.nvidia.com/v1").rstrip("/")
UPSTREAM_KEY = os.environ.get("BRIDGE_API_KEY", "")
LISTEN_HOST = os.environ.get("BRIDGE_HOST", "127.0.0.1")
LISTEN_PORT = int(os.environ.get("BRIDGE_PORT", "4100"))
FORCE_MODEL = os.environ.get("BRIDGE_MODEL", "").strip()


def _extract_text(val):
    if isinstance(val, str):
        return val
    if isinstance(val, list):
        parts = []
        for item in val:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(item.get("text", ""))
            elif isinstance(item, str):
                parts.append(item)
        return "\n".join(p for p in parts if p)
    return str(val or "")


def _convert_messages(system_prompt, anthropic_msgs):
    out = []
    if system_prompt:
        sys_text = _extract_text(system_prompt)
        if sys_text:
            out.append({"role": "system", "content": sys_text})

    for msg in anthropic_msgs or []:
        role = msg.get("role", "user")
        content = msg.get("content")
        if isinstance(content, str):
            out.append({"role": role, "content": content})
            continue
        if not isinstance(content, list):
            out.append({"role": role, "content": str(content or "")})
            continue

        if role == "assistant":
            text_parts = []
            tool_calls = []
            for block in content:
                if not isinstance(block, dict):
                    continue
                btype = block.get("type")
                if btype == "text":
                    text_parts.append(block.get("text", ""))
                elif btype == "tool_use":
                    tool_calls.append({
                        "id": block.get("id") or f"call_{uuid.uuid4().hex[:12]}",
                        "type": "function",
                        "function": {
                            "name": block.get("name", ""),
                            "arguments": json.dumps(block.get("input") or {}),
                        },
                    })
            assistant_msg = {"role": "assistant", "content": "\n".join(text_parts) if text_parts else None}
            if tool_calls:
                assistant_msg["tool_calls"] = tool_calls
            elif assistant_msg["content"] is None:
                assistant_msg["content"] = ""
            out.append(assistant_msg)
        else:
            user_parts = []
            extra_images = []
            for block in content:
                if not isinstance(block, dict):
                    continue
                btype = block.get("type")
                if btype == "text":
                    user_parts.append({"type": "text", "text": block.get("text", "")})
                elif btype == "image":
                    src = block.get("source") or {}
                    if src.get("type") == "base64":
                        media = src.get("media_type", "image/png")
                        data = src.get("data", "")
                        user_parts.append({
                            "type": "image_url",
                            "image_url": {"url": f"data:{media};base64,{data}"},
                        })
                    elif src.get("type") == "url" and src.get("url"):
                        user_parts.append({"type": "image_url", "image_url": {"url": src["url"]}})
                elif btype == "tool_result":
                    if user_parts:
                        out.append({"role": "user", "content": user_parts})
                        user_parts = []
                    res_content = block.get("content")
                    text_parts = []
                    if isinstance(res_content, list):
                        for sub in res_content:
                            if isinstance(sub, dict) and sub.get("type") == "text":
                                text_parts.append(sub.get("text", ""))
                            elif isinstance(sub, dict) and sub.get("type") == "image":
                                src = sub.get("source") or {}
                                if src.get("type") == "base64":
                                    media = src.get("media_type", "image/png")
                                    extra_images.append({
                                        "type": "image_url",
                                        "image_url": {"url": f"data:{media};base64,{src.get('data', '')}"},
                                    })
                        tool_text = "\n".join(text_parts)
                    else:
                        tool_text = _extract_text(res_content)
                    if block.get("is_error") and not tool_text:
                        tool_text = "Tool execution failed."
                    out.append({
                        "role": "tool",
                        "tool_call_id": block.get("tool_use_id", ""),
                        "content": tool_text or ("(screenshot attached)" if extra_images else "ok"),
                    })
            if extra_images:
                user_parts = [{"type": "text", "text": "Screenshot from tool output:"}] + extra_images + user_parts
            if user_parts:
                if len(user_parts) == 1 and user_parts[0]["type"] == "text":
                    out.append({"role": "user", "content": user_parts[0]["text"]})
                else:
                    out.append({"role": "user", "content": user_parts})
    return out


def _convert_tools(anthropic_tools):
    out = []
    for t in anthropic_tools or []:
        if not isinstance(t, dict) or not t.get("name"):
            continue
        schema = dict(t.get("input_schema") or {"type": "object", "properties": {}})
        schema.pop("$schema", None)
        out.append({
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description", "") or t["name"],
                "parameters": schema,
            },
        })
    return out


def _call_upstream(payload):
    url = f"{UPSTREAM_URL}/chat/completions"
    data = json.dumps(payload).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {UPSTREAM_KEY}",
    }
    last_err = None
    for attempt in range(4):
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            last_err = (e.code, body)
            if e.code in (429, 502, 503, 504) and attempt < 3:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(f"Upstream HTTP {e.code}: {body[:500]}")
        except Exception as e:
            last_err = (502, str(e))
            if attempt < 3:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(f"Upstream error: {e}")
    raise RuntimeError(f"Upstream failed: {last_err}")


def _to_anthropic_response(openai_res, model_name):
    choice = (openai_res.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    content_blocks = []
    text = msg.get("content")
    if isinstance(text, str) and text:
        content_blocks.append({"type": "text", "text": text})
    for tc in msg.get("tool_calls") or []:
        fn = tc.get("function") or {}
        raw_args = fn.get("arguments") or "{}"
        try:
            parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
        except Exception:
            parsed_args = {"raw": raw_args}
        content_blocks.append({
            "type": "tool_use",
            "id": tc.get("id") or f"toolu_{uuid.uuid4().hex[:12]}",
            "name": fn.get("name", ""),
            "input": parsed_args if isinstance(parsed_args, dict) else {},
        })
    if not content_blocks:
        content_blocks.append({"type": "text", "text": ""})

    finish = choice.get("finish_reason")
    if msg.get("tool_calls") or finish == "tool_calls":
        stop_reason = "tool_use"
    elif finish == "length":
        stop_reason = "max_tokens"
    else:
        stop_reason = "end_turn"

    usage = openai_res.get("usage") or {}
    return {
        "id": openai_res.get("id") or f"msg_{uuid.uuid4().hex[:16]}",
        "type": "message",
        "role": "assistant",
        "model": model_name,
        "content": content_blocks,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {
            "input_tokens": int(usage.get("prompt_tokens", 0) or 0),
            "output_tokens": int(usage.get("completion_tokens", 0) or 0),
        },
    }


class BridgeHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        return

    def _send_json(self, code, obj):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _format_sse(self, event, data_obj):
        return f"event: {event}\ndata: {json.dumps(data_obj)}\n\n"

    def do_GET(self):
        if self.path.startswith("/health"):
            self._send_json(200, {"status": "ok"})
            return
        self._send_json(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            self._send_json(400, {"type": "error", "error": {"type": "invalid_request_error", "message": "Invalid JSON"}})
            return

        if self.path.startswith("/v1/messages/count_tokens"):
            self._send_json(200, {"input_tokens": 0})
            return
        if not self.path.startswith("/v1/messages"):
            self._send_json(404, {"type": "error", "error": {"type": "not_found_error", "message": self.path}})
            return

        model = FORCE_MODEL or body.get("model") or "nvidia/nemotron-3.5-super-vl-120b-a12b"
        openai_req = {
            "model": model,
            "messages": _convert_messages(body.get("system"), body.get("messages")),
            "max_tokens": min(int(body.get("max_tokens") or 4096), 8192),
            "stream": False,
        }
        if "temperature" in body and body["temperature"] is not None:
            openai_req["temperature"] = body["temperature"]
        tools = _convert_tools(body.get("tools"))
        if tools:
            openai_req["tools"] = tools
            tc = body.get("tool_choice")
            if isinstance(tc, dict):
                tctype = tc.get("type")
                if tctype == "any":
                    openai_req["tool_choice"] = "required"
                elif tctype == "tool" and tc.get("name"):
                    openai_req["tool_choice"] = {"type": "function", "function": {"name": tc["name"]}}
                else:
                    openai_req["tool_choice"] = "auto"

        try:
            openai_res = _call_upstream(openai_req)
            anth = _to_anthropic_response(openai_res, model)
        except Exception as err:
            self._send_json(502, {"type": "error", "error": {"type": "api_error", "message": str(err)}})
            return

        if not body.get("stream"):
            self._send_json(200, anth)
            return

        events = []
        events.append(self._format_sse("message_start", {
            "type": "message_start",
            "message": {
                "id": anth["id"],
                "type": "message",
                "role": "assistant",
                "model": anth["model"],
                "content": [],
                "stop_reason": None,
                "stop_sequence": None,
                "usage": {"input_tokens": anth["usage"]["input_tokens"], "output_tokens": 0},
            },
        }))
        for idx, block in enumerate(anth["content"]):
            if block["type"] == "text":
                events.append(self._format_sse("content_block_start", {
                    "type": "content_block_start",
                    "index": idx,
                    "content_block": {"type": "text", "text": ""},
                }))
                if block["text"]:
                    events.append(self._format_sse("content_block_delta", {
                        "type": "content_block_delta",
                        "index": idx,
                        "delta": {"type": "text_delta", "text": block["text"]},
                    }))
                events.append(self._format_sse("content_block_stop", {"type": "content_block_stop", "index": idx}))
            elif block["type"] == "tool_use":
                events.append(self._format_sse("content_block_start", {
                    "type": "content_block_start",
                    "index": idx,
                    "content_block": {"type": "tool_use", "id": block["id"], "name": block["name"], "input": {}},
                }))
                events.append(self._format_sse("content_block_delta", {
                    "type": "content_block_delta",
                    "index": idx,
                    "delta": {"type": "input_json_delta", "partial_json": json.dumps(block["input"])},
                }))
                events.append(self._format_sse("content_block_stop", {"type": "content_block_stop", "index": idx}))
        events.append(self._format_sse("message_delta", {
            "type": "message_delta",
            "delta": {"stop_reason": anth["stop_reason"], "stop_sequence": None},
            "usage": {"output_tokens": anth["usage"]["output_tokens"]},
        }))
        events.append(self._format_sse("message_stop", {"type": "message_stop"}))

        sse_bytes = "".join(events).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(sse_bytes)))
        self.end_headers()
        self.wfile.write(sse_bytes)
        self.wfile.flush()


if __name__ == "__main__":
    if not UPSTREAM_KEY:
        sys.stderr.write("BRIDGE_API_KEY is required\n")
        sys.exit(1)
    server = ThreadingHTTPServer((LISTEN_HOST, LISTEN_PORT), BridgeHandler)
    server.serve_forever()

"""Official 2026 Multi-Provider LLM & STT Router: Gemini 4 -> Groq -> Cloudflare Workers AI -> Ollama."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx

from config import AGY_MODELS, CLAUDE_MODELS, GEMINI_4_MODELS, GROQ_MODELS, AgentSettings

_log = logging.getLogger("uvicorn.error")


def classify_provider_error(raw_error: str) -> str:
    """Reduce a raw provider/CLI error to a short public category.

    The raw text is CLI stderr or an HTTP error body: it can hold local paths, account names or prompt
    fragments, so unauthenticated endpoints (/health, /api/agent/providers) only ever show the category.
    """
    text = (raw_error or "").strip().lower()
    if not text:
        return ""
    if "timed out" in text or "timeout" in text:
        return "timeout"
    if "not found on system" in text:
        return "cli_not_found"
    if text.startswith("missing "):
        return "not_configured"
    if any(k in text for k in ("429", "rate limit", "rate_limit", "quota", "resource_exhausted")):
        return "rate_limited"
    if any(k in text for k in ("401", "403", "unauthorized", "unauthenticated", "permission", "api key", "api_key", "not logged in", "login")):
        return "auth_error"
    if any(k in text for k in ("connect", "network", "unreachable", "refused", "getaddrinfo", "name resolution")):
        return "unreachable"
    if text.startswith("empty"):
        return "empty_response"
    return "error"


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]

    def to_openai_tool(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    def to_gemini_declaration(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResult:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    provider: str = ""
    model: str = ""
    latency_ms: float = 0.0
    raw_error: str = ""


def _parse_args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return {}
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return {}
    return {}


def _resolve_node_and_js(js_candidates: list[Path]) -> tuple[str, list[str]] | None:
    node = shutil.which("node") or shutil.which("node.exe")
    if not node:
        return None
    for cand in js_candidates:
        if cand.is_file():
            return (node, [str(cand)])
    return None


def resolve_claude_binary(explicit: str = "") -> tuple[str, list[str]] | None:
    """Resolve Claude Code CLI executable without spawning interactive shell shims."""
    exp = explicit.strip()
    if exp:
        p = Path(exp)
        if p.is_file():
            if p.suffix.lower() in {".js", ".mjs"}:
                node = shutil.which("node") or shutil.which("node.exe")
                return (node, [str(p)]) if node else None
            return (str(p), [])

    # Prefer native exe or npm node + cli.js
    appdata = Path(os.environ.get("APPDATA", ""))
    localappdata = Path(os.environ.get("LOCALAPPDATA", ""))
    home = Path.home()
    for exe in (
        appdata / "npm" / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe",
        home / ".local" / "bin" / "claude.exe",
        localappdata / "Programs" / "claude" / "claude.exe",
        Path("/usr/local/bin/claude"),
    ):
        if exe.is_file():
            return (str(exe), [])

    node_pair = _resolve_node_and_js(
        [
            appdata / "npm" / "node_modules" / "@anthropic-ai" / "claude-code" / "cli.js",
            Path("/usr/local/lib/node_modules/@anthropic-ai/claude-code/cli.js"),
        ]
    )
    if node_pair:
        return node_pair

    found = shutil.which("claude")
    if found and not found.lower().endswith(".ps1"):
        return (found, [])
    return None


def resolve_agy_binary(explicit: str = "") -> tuple[str, list[str]] | None:
    """Resolve Antigravity CLI (`agy`) executable or npm entrypoint."""
    exp = explicit.strip()
    if exp:
        p = Path(exp)
        if p.is_file():
            if p.suffix.lower() in {".js", ".mjs"}:
                node = shutil.which("node") or shutil.which("node.exe")
                return (node, [str(p)]) if node else None
            return (str(p), [])

    appdata = Path(os.environ.get("APPDATA", ""))
    localappdata = Path(os.environ.get("LOCALAPPDATA", ""))
    home = Path.home()
    for exe in (
        localappdata / "agy" / "bin" / "agy.exe",
        home / ".antigravity" / "bin" / "agy.exe",
        home / ".local" / "bin" / "agy.exe",
        localappdata / "Programs" / "Antigravity" / "agy.exe",
        localappdata / "Programs" / "agy" / "agy.exe",
        Path("/usr/local/bin/agy"),
    ):
        if exe.is_file():
            return (str(exe), [])

    found = shutil.which("agy")
    if found and not found.lower().endswith(".ps1"):
        return (found, [])

    node_pair = _resolve_node_and_js(
        [
            appdata / "npm" / "node_modules" / "@google" / "antigravity" / "cli.js",
        ]
    )
    if node_pair:
        return node_pair
    return None


def _format_runner_prompt(messages: list[dict[str, Any]], tools: list[ToolSpec] | None) -> str:
    lines: list[str] = []
    if tools:
        tool_defs = [{"name": t.name, "description": t.description, "parameters": t.parameters} for t in tools]
        lines.append(
            "[TOOLS_AVAILABLE] Nếu cần gọi tool để điều khiển thiết bị/PC/bộ nhớ, "
            'CHỈ trả về 1 JSON duy nhất: {"tool_call": {"name": "<tool>", "arguments": {...}}}. '
            "Nếu không cần tool, trả lời ngắn gọn tự nhiên bằng tiếng Việt.\n"
            + json.dumps(tool_defs, ensure_ascii=False)
        )
    lines.append("[CONVERSATION]")
    for msg in messages[-8:]:
        role = str(msg.get("role", "user")).upper()
        content = str(msg.get("content", "")).strip()
        if msg.get("tool_calls"):
            lines.append(f"{role} (tool_calls): {json.dumps(msg['tool_calls'], ensure_ascii=False)}")
        elif role == "TOOL":
            lines.append(f"TOOL[{msg.get('name', '')}]: {content}")
        elif content:
            lines.append(f"{role}: {content}")
    return "\n".join(lines)


def _extract_runner_tool_or_text(raw_text: str, provider_tag: str) -> tuple[str, list[ToolCall]]:
    text = raw_text.strip()
    if not text:
        return ("", [])
    candidate = text
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if fence:
        candidate = fence.group(1)
    if candidate.startswith("{") and '"tool_call"' in candidate:
        try:
            obj = json.loads(candidate)
            tc = obj.get("tool_call") if isinstance(obj, dict) else None
            if isinstance(tc, dict) and tc.get("name"):
                return (
                    "",
                    [ToolCall(id=f"{provider_tag}_tc_0", name=str(tc["name"]), arguments=_parse_args(tc.get("arguments", {})))],
                )
        except json.JSONDecodeError:
            pass
    return (text, [])


def _runner_sandbox_cwd() -> str:
    """Return an isolated empty directory so headless CLI runners do not ingest repo files/plugins."""
    d = Path(tempfile.gettempdir()) / "holocore_runner_cwd"
    d.mkdir(parents=True, exist_ok=True)
    return str(d)


async def _terminate_proc(proc: asyncio.subprocess.Process) -> None:
    """Force-stop a timed-out runner subprocess and reap its pipes cleanly."""
    try:
        proc.kill()
    except ProcessLookupError:
        pass
    try:
        await asyncio.wait_for(proc.wait(), timeout=2.0)
    except Exception:
        pass


class AgyRunnerProvider:
    """Subscription-backed Antigravity CLI (`agy`) runner supporting Gemini 4 & Claude models without API keys."""

    name = "agy_runner"

    def __init__(self, cli_path: str = "", model: str = "gemini-4-hydrogen-low", timeout_s: float = 9.0) -> None:
        self.cli_path = cli_path.strip()
        self.model = model.strip() or "gemini-4-hydrogen-low"
        self.timeout_s = max(1.0, float(timeout_s))

    @property
    def configured(self) -> bool:
        return resolve_agy_binary(self.cli_path) is not None

    async def generate(
        self,
        messages: list[dict[str, Any]],
        system_prompt: str,
        tools: list[ToolSpec] | None = None,
        model_override: str | None = None,
        temperature: float = 0.4,
        timeout_cap_s: float | None = None,
    ) -> LLMResult:
        del temperature
        binary = resolve_agy_binary(self.cli_path)
        model = (model_override or self.model).strip()
        if binary is None:
            return LLMResult(provider=self.name, model=model, raw_error="agy CLI not found on system")

        exe, prefix = binary
        prompt = f"[SYSTEM]\n{system_prompt}\n\n{_format_runner_prompt(messages, tools)}"
        args = [
            *prefix,
            "-p",
            prompt,
            "--output-format",
            "json",
            "--sandbox",
            "--disable-slash-commands",
            "--model",
            model,
        ]
        if exe.lower().endswith((".cmd", ".bat")):
            cmd_exec = "cmd.exe"
            cmd_args = ["/c", exe, *args]
        else:
            cmd_exec = exe
            cmd_args = args

        effective_timeout = self.timeout_s if timeout_cap_s is None else max(0.05, min(self.timeout_s, float(timeout_cap_s)))
        t0 = time.perf_counter()
        proc: asyncio.subprocess.Process | None = None
        try:
            proc = await asyncio.create_subprocess_exec(
                cmd_exec,
                *cmd_args,
                cwd=_runner_sandbox_cwd(),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=effective_timeout)
        except asyncio.TimeoutError:
            if proc is not None:
                await _terminate_proc(proc)
            return LLMResult(provider=self.name, model=model, latency_ms=(time.perf_counter() - t0) * 1000.0, raw_error="agy CLI timed out")
        except Exception as exc:
            return LLMResult(provider=self.name, model=model, latency_ms=(time.perf_counter() - t0) * 1000.0, raw_error=str(exc))

        latency_ms = (time.perf_counter() - t0) * 1000.0
        stdout = stdout_b.decode("utf-8", errors="replace").strip()
        stderr = stderr_b.decode("utf-8", errors="replace").strip()
        if proc.returncode != 0:
            return LLMResult(provider=self.name, model=model, latency_ms=latency_ms, raw_error=stderr or stdout or f"agy exited {proc.returncode}")

        extracted = stdout
        try:
            parsed = json.loads(stdout)
            if isinstance(parsed, dict):
                for key in ("result", "reply", "response", "text", "content"):
                    val = parsed.get(key)
                    if isinstance(val, str) and val.strip():
                        extracted = val.strip()
                        break
        except json.JSONDecodeError:
            pass

        text, calls = _extract_runner_tool_or_text(extracted, "agy")
        return LLMResult(text=text, tool_calls=calls, provider=self.name, model=model, latency_ms=latency_ms)


class ClaudeRunnerProvider:
    """Subscription-backed Claude Code CLI runner (`claude -p --output-format stream-json`)."""

    name = "claude_runner"

    def __init__(self, cli_path: str = "", model: str = "claude-sonnet-4-6", timeout_s: float = 14.0) -> None:
        self.cli_path = cli_path.strip()
        self.model = model.strip() or "claude-sonnet-4-6"
        self.timeout_s = max(1.0, float(timeout_s))

    @property
    def configured(self) -> bool:
        return resolve_claude_binary(self.cli_path) is not None

    async def generate(
        self,
        messages: list[dict[str, Any]],
        system_prompt: str,
        tools: list[ToolSpec] | None = None,
        model_override: str | None = None,
        temperature: float = 0.4,
        timeout_cap_s: float | None = None,
    ) -> LLMResult:
        del temperature
        binary = resolve_claude_binary(self.cli_path)
        model = (model_override or self.model).strip()
        if binary is None:
            return LLMResult(provider=self.name, model=model, raw_error="claude CLI not found on system")

        exe, prefix = binary
        prompt = _format_runner_prompt(messages, tools)
        args = [
            *prefix,
            "-p",
            prompt,
            "--output-format",
            "stream-json",
            "--verbose",
            "--permission-mode",
            "dontAsk",
            "--tools",
            "",
            "--strict-mcp-config",
            "--no-session-persistence",
            "--append-system-prompt",
            system_prompt,
            "--model",
            model,
        ]
        env = dict(os.environ)
        env.pop("CLAUDECODE", None)
        env.pop("CLAUDE_CODE_ENTRYPOINT", None)
        if exe.lower().endswith((".cmd", ".bat")):
            cmd_exec = "cmd.exe"
            cmd_args = ["/c", exe, *args]
        else:
            cmd_exec = exe
            cmd_args = args

        effective_timeout = self.timeout_s if timeout_cap_s is None else max(0.05, min(self.timeout_s, float(timeout_cap_s)))
        t0 = time.perf_counter()
        proc_cl: asyncio.subprocess.Process | None = None
        try:
            proc_cl = await asyncio.create_subprocess_exec(
                cmd_exec,
                *cmd_args,
                cwd=_runner_sandbox_cwd(),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )
            stdout_b, stderr_b = await asyncio.wait_for(proc_cl.communicate(), timeout=effective_timeout)
        except asyncio.TimeoutError:
            if proc_cl is not None:
                await _terminate_proc(proc_cl)
            return LLMResult(provider=self.name, model=model, latency_ms=(time.perf_counter() - t0) * 1000.0, raw_error="claude CLI timed out")
        except Exception as exc:
            return LLMResult(provider=self.name, model=model, latency_ms=(time.perf_counter() - t0) * 1000.0, raw_error=str(exc))

        latency_ms = (time.perf_counter() - t0) * 1000.0
        stdout = stdout_b.decode("utf-8", errors="replace").strip()
        stderr = stderr_b.decode("utf-8", errors="replace").strip()
        if proc_cl.returncode != 0:
            return LLMResult(provider=self.name, model=model, latency_ms=latency_ms, raw_error=stderr or stdout or f"claude exited {proc_cl.returncode}")

        final_result = ""
        text_chunks: list[str] = []
        for raw_line in stdout.splitlines():
            line = raw_line.strip()
            if not line or not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            ev_type = ev.get("type")
            if ev_type == "assistant":
                content = (ev.get("message") or {}).get("content") or []
                for block in content:
                    if isinstance(block, dict) and block.get("type") == "text" and block.get("text"):
                        text_chunks.append(str(block["text"]))
            elif ev_type == "result" and ev.get("result"):
                final_result = str(ev["result"])

        combined = (final_result or "".join(text_chunks) or stdout).strip()
        text, calls = _extract_runner_tool_or_text(combined, "claude")
        return LLMResult(text=text, tool_calls=calls, provider=self.name, model=model, latency_ms=latency_ms)


class GeminiProvider:
    """Official Google Gemini API client supporting Gemini 4 & 3.8 series tool calling."""

    name = "gemini"

    def __init__(self, api_key: str, model: str = "gemini-4-hydrogen", thinking_level: str = "low") -> None:
        self.api_key = api_key.strip()
        self.model = model.strip() or "gemini-4-hydrogen"
        self.thinking_level = thinking_level.strip() or "low"

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def _to_gemini_contents(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        contents: list[dict[str, Any]] = []
        for msg in messages:
            role = msg.get("role", "user")
            if role == "system":
                continue
            if role == "tool":
                tool_name = msg.get("name") or "tool"
                tool_output = msg.get("content", "")
                try:
                    resp_obj = json.loads(tool_output) if isinstance(tool_output, str) else tool_output
                    if not isinstance(resp_obj, dict):
                        resp_obj = {"result": resp_obj}
                except Exception:
                    resp_obj = {"result": str(tool_output)}
                contents.append(
                    {
                        "role": "user",
                        "parts": [
                            {
                                "functionResponse": {
                                    "name": tool_name,
                                    "response": resp_obj,
                                }
                            }
                        ],
                    }
                )
                continue

            parts: list[dict[str, Any]] = []
            text = (msg.get("content") or "").strip()
            if text:
                parts.append({"text": text})
            for tc in msg.get("tool_calls") or []:
                fn = tc.get("function") or {}
                parts.append(
                    {
                        "functionCall": {
                            "name": fn.get("name", ""),
                            "args": _parse_args(fn.get("arguments", {})),
                        }
                    }
                )
            if parts:
                contents.append({"role": "model" if role == "assistant" else "user", "parts": parts})
        return contents

    async def generate(
        self,
        messages: list[dict[str, Any]],
        system_prompt: str,
        tools: list[ToolSpec] | None = None,
        model_override: str | None = None,
        temperature: float = 0.4,
        timeout_cap_s: float | None = None,
    ) -> LLMResult:
        if not self.configured:
            return LLMResult(provider=self.name, model=self.model, raw_error="missing GEMINI_API_KEY")

        model = (model_override or self.model).strip()
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": self._to_gemini_contents(messages),
            "generationConfig": {"temperature": temperature, "maxOutputTokens": 600},
        }
        if tools:
            body["tools"] = [{"functionDeclarations": [t.to_gemini_declaration() for t in tools]}]
        if model.startswith("gemini-4") or model.startswith("gemini-3"):
            body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": self.thinking_level}

        t0 = time.perf_counter()
        headers = {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}
        eff = 18.0 if timeout_cap_s is None else max(0.5, min(18.0, float(timeout_cap_s)))
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(eff, connect=min(4.0, eff))) as client:
                resp = await client.post(url, headers=headers, json=body)
                if resp.status_code == 400 and "thinkingConfig" in body.get("generationConfig", {}):
                    body["generationConfig"].pop("thinkingConfig", None)
                    resp = await client.post(url, headers=headers, json=body)
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            err_msg = str(exc)
            if self.api_key:
                err_msg = err_msg.replace(self.api_key, "[REDACTED]")
            err_msg = re.sub(r"([?&]key=)[^&\s\"']+", r"\1[REDACTED]", err_msg)
            return LLMResult(
                provider=self.name,
                model=model,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                raw_error=err_msg,
            )

        latency_ms = (time.perf_counter() - t0) * 1000.0
        candidates = data.get("candidates") or []
        if not candidates:
            return LLMResult(provider=self.name, model=model, latency_ms=latency_ms, raw_error="empty candidates")

        parts = (candidates[0].get("content") or {}).get("parts") or []
        texts: list[str] = []
        calls: list[ToolCall] = []
        for idx, part in enumerate(parts):
            if "text" in part and part["text"]:
                texts.append(str(part["text"]))
            if "functionCall" in part:
                fc = part["functionCall"] or {}
                calls.append(
                    ToolCall(
                        id=f"gemini_tc_{idx}",
                        name=str(fc.get("name", "")),
                        arguments=_parse_args(fc.get("args", {})),
                    )
                )
        return LLMResult(
            text="\n".join(texts).strip(),
            tool_calls=calls,
            provider=self.name,
            model=model,
            latency_ms=latency_ms,
        )


def _format_openai_messages(messages: list[dict[str, Any]], system_prompt: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for msg in messages:
        role = msg.get("role", "user")
        if role == "system":
            continue
        item: dict[str, Any] = {"role": role, "content": msg.get("content", "")}
        if msg.get("tool_calls"):
            item["tool_calls"] = msg["tool_calls"]
        if role == "tool":
            item["tool_call_id"] = msg.get("tool_call_id", "call_0")
            if msg.get("name"):
                item["name"] = msg["name"]
        out.append(item)
    return out


# Start of the part of Tomi's system prompt that changes from turn to turn (pet state, stored notes).
DYNAMIC_STATE_MARKER = "Trạng thái hiện tại: "


def format_ollama_messages(messages: list[dict[str, Any]], system_prompt: str) -> list[dict[str, Any]]:
    """Messages for Ollama's /api/chat. The training set (training/build_dataset.py) is built with this function.

    * Tool-call arguments are JSON objects there, not JSON strings as in the OpenAI format, and a tool result
      names its tool in `tool_name`.
    * Ollama's Qwen template puts the tool list after the system prompt, and only an unchanged beginning of the
      prompt is reused between turns. The changing part of the system prompt therefore moves to the latest user
      message, so that a CPU does not have to read the whole tool list again on every turn.
    """
    static, marker, rest = system_prompt.partition(DYNAMIC_STATE_MARKER)
    out = _format_openai_messages(messages, static.rstrip() if marker else system_prompt)
    last_user = max((i for i, m in enumerate(out) if m["role"] == "user"), default=-1)
    for i, item in enumerate(out):
        if item.get("tool_calls"):
            item["tool_calls"] = [
                {"function": {"name": fn.get("name", ""), "arguments": _parse_args(fn.get("arguments", {}))}}
                for fn in ((tc.get("function") or {}) for tc in item["tool_calls"])
            ]
        if item["role"] == "tool":
            item.pop("tool_call_id", None)
            item["tool_name"] = item.pop("name", "")
        if marker and i == last_user:
            item["content"] = f"{marker}{rest}\n\nTin nhắn mới:\n{item['content']}"
    return out


def _extract_openai_tool_calls(msg_obj: dict[str, Any]) -> list[ToolCall]:
    calls: list[ToolCall] = []
    for idx, tc in enumerate(msg_obj.get("tool_calls") or []):
        fn = tc.get("function") or {}
        calls.append(
            ToolCall(
                id=str(tc.get("id") or f"tc_{idx}"),
                name=str(fn.get("name", "")),
                arguments=_parse_args(fn.get("arguments", {})),
            )
        )
    return calls


class GroqProvider:
    """Official Groq LPU API client (Qwen 3.8, GPT-OSS, Llama 3.3, Whisper Large v3 Turbo)."""

    name = "groq"

    def __init__(
        self,
        api_key: str,
        model: str = "qwen/qwen3.8-27b",
        stt_model: str = "whisper-large-v3-turbo",
    ) -> None:
        self.api_key = api_key.strip()
        self.model = model.strip() or "qwen/qwen3.8-27b"
        self.stt_model = stt_model.strip() or "whisper-large-v3-turbo"

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    async def list_models(self) -> list[str]:
        if not self.configured:
            return list(GROQ_MODELS)
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(
                    "https://api.groq.com/openai/v1/models",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
                resp.raise_for_status()
                data = resp.json().get("data") or []
                ids = [str(item.get("id", "")) for item in data if item.get("id")]
                return ids or list(GROQ_MODELS)
        except Exception:
            return list(GROQ_MODELS)

    async def generate(
        self,
        messages: list[dict[str, Any]],
        system_prompt: str,
        tools: list[ToolSpec] | None = None,
        model_override: str | None = None,
        temperature: float = 0.4,
        timeout_cap_s: float | None = None,
    ) -> LLMResult:
        if not self.configured:
            return LLMResult(provider=self.name, model=self.model, raw_error="missing GROQ_API_KEY")

        model = (model_override or self.model).strip()
        payload: dict[str, Any] = {
            "model": model,
            "messages": _format_openai_messages(messages, system_prompt),
            "temperature": temperature,
            "max_tokens": 550,
        }
        if tools:
            payload["tools"] = [t.to_openai_tool() for t in tools]
            payload["tool_choice"] = "auto"

        t0 = time.perf_counter()
        eff = 14.0 if timeout_cap_s is None else max(0.5, min(14.0, float(timeout_cap_s)))
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(eff, connect=min(4.0, eff))) as client:
                resp = await client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json=payload,
                )
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            return LLMResult(
                provider=self.name,
                model=model,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                raw_error=str(exc),
            )

        latency_ms = (time.perf_counter() - t0) * 1000.0
        choices = data.get("choices") or []
        if not choices:
            return LLMResult(provider=self.name, model=model, latency_ms=latency_ms, raw_error="empty choices")
        msg_obj = choices[0].get("message") or {}
        return LLMResult(
            text=str(msg_obj.get("content") or "").strip(),
            tool_calls=_extract_openai_tool_calls(msg_obj),
            provider=self.name,
            model=model,
            latency_ms=latency_ms,
        )

    async def transcribe_audio(
        self,
        audio_bytes: bytes,
        filename: str = "voice.wav",
        language: str = "vi",
        timeout_s: float = 10.0,
    ) -> str:
        if not self.configured:
            raise RuntimeError("GROQ_API_KEY chưa được cấu hình")
        files = {"file": (filename, audio_bytes, "audio/wav")}
        data = {"model": self.stt_model, "language": language, "response_format": "json"}
        eff = max(0.5, float(timeout_s))
        async with httpx.AsyncClient(timeout=httpx.Timeout(eff, connect=min(4.0, eff))) as client:
            resp = await client.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                files=files,
                data=data,
            )
            resp.raise_for_status()
            return str(resp.json().get("text") or "").strip()


class CloudflareAIProvider:
    """Official single-account Cloudflare Workers AI client (OpenAI-compatible endpoint)."""

    name = "cloudflare"

    def __init__(
        self,
        account_id: str,
        api_token: str,
        model: str = "@cf/meta/llama-3.1-8b-instruct",
    ) -> None:
        self.account_id = account_id.strip()
        self.api_token = api_token.strip()
        self.model = model.strip() or "@cf/meta/llama-3.1-8b-instruct"

    @property
    def configured(self) -> bool:
        return bool(self.account_id and self.api_token)

    async def generate(
        self,
        messages: list[dict[str, Any]],
        system_prompt: str,
        tools: list[ToolSpec] | None = None,
        model_override: str | None = None,
        temperature: float = 0.4,
        timeout_cap_s: float | None = None,
    ) -> LLMResult:
        if not self.configured:
            return LLMResult(
                provider=self.name,
                model=self.model,
                raw_error="missing CLOUDFLARE_ACCOUNT_ID or CLOUDFLARE_API_TOKEN",
            )

        model = (model_override or self.model).strip()
        url = f"https://api.cloudflare.com/client/v4/accounts/{self.account_id}/ai/v1/chat/completions"
        payload: dict[str, Any] = {
            "model": model,
            "messages": _format_openai_messages(messages, system_prompt),
            "temperature": temperature,
            "max_tokens": 500,
        }
        if tools:
            payload["tools"] = [t.to_openai_tool() for t in tools]

        t0 = time.perf_counter()
        eff = 18.0 if timeout_cap_s is None else max(0.5, min(18.0, float(timeout_cap_s)))
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(eff, connect=min(4.0, eff))) as client:
                resp = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {self.api_token}"},
                    json=payload,
                )
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            return LLMResult(
                provider=self.name,
                model=model,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                raw_error=str(exc),
            )

        latency_ms = (time.perf_counter() - t0) * 1000.0
        choices = data.get("choices") or []
        if choices:
            msg_obj = choices[0].get("message") or {}
            return LLMResult(
                text=str(msg_obj.get("content") or "").strip(),
                tool_calls=_extract_openai_tool_calls(msg_obj),
                provider=self.name,
                model=model,
                latency_ms=latency_ms,
            )

        result_obj = data.get("result") or {}
        if result_obj:
            calls: list[ToolCall] = []
            for idx, tc in enumerate(result_obj.get("tool_calls") or []):
                calls.append(
                    ToolCall(
                        id=f"cf_tc_{idx}",
                        name=str(tc.get("name", "")),
                        arguments=_parse_args(tc.get("arguments", {})),
                    )
                )
            return LLMResult(
                text=str(result_obj.get("response") or "").strip(),
                tool_calls=calls,
                provider=self.name,
                model=model,
                latency_ms=latency_ms,
            )
        return LLMResult(provider=self.name, model=model, latency_ms=latency_ms, raw_error="empty response")


class OllamaProvider:
    """Local Ollama client supporting native tool calling & generous CPU timeout."""

    name = "ollama"

    def __init__(self, base_url: str = "http://127.0.0.1:11434", model: str = "qwen2.5:3b", timeout_s: float = 45.0) -> None:
        self.base_url = base_url.strip().rstrip("/")
        self.model = model.strip() or "qwen2.5:3b"
        self.timeout_s = max(5.0, float(timeout_s))

    @property
    def configured(self) -> bool:
        return bool(self.base_url)

    async def list_models(self) -> list[str]:
        if not self.configured:
            return []
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(1.5, connect=0.6)) as client:
                resp = await client.get(f"{self.base_url}/api/tags")
                resp.raise_for_status()
                models = resp.json().get("models") or []
                return [str(m.get("name", "")) for m in models if m.get("name")]
        except Exception:
            return []

    async def is_reachable(self) -> bool:
        return len(await self.list_models()) > 0

    async def generate(
        self,
        messages: list[dict[str, Any]],
        system_prompt: str,
        tools: list[ToolSpec] | None = None,
        model_override: str | None = None,
        temperature: float = 0.4,
        timeout_cap_s: float | None = None,
    ) -> LLMResult:
        if not self.configured:
            return LLMResult(provider=self.name, model=self.model, raw_error="missing OLLAMA_URL")

        model = (model_override or self.model).strip()
        payload: dict[str, Any] = {
            "model": model,
            "stream": False,
            "messages": format_ollama_messages(messages, system_prompt),
            "options": {"temperature": temperature},
        }
        if tools:
            payload["tools"] = [t.to_openai_tool() for t in tools]

        t0 = time.perf_counter()
        eff = self.timeout_s if timeout_cap_s is None else max(0.5, min(self.timeout_s, float(timeout_cap_s)))
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(eff, connect=min(1.0, eff))) as client:
                resp = await client.post(f"{self.base_url}/api/chat", json=payload)
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            return LLMResult(
                provider=self.name,
                model=model,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                raw_error=str(exc),
            )

        latency_ms = (time.perf_counter() - t0) * 1000.0
        msg_obj = data.get("message") or {}
        calls: list[ToolCall] = []
        for idx, tc in enumerate(msg_obj.get("tool_calls") or []):
            fn = tc.get("function") or {}
            calls.append(
                ToolCall(
                    id=f"ollama_tc_{idx}",
                    name=str(fn.get("name", "")),
                    arguments=_parse_args(fn.get("arguments", {})),
                )
            )
        return LLMResult(
            text=str(msg_obj.get("content") or "").strip(),
            tool_calls=calls,
            provider=self.name,
            model=model,
            latency_ms=latency_ms,
        )


class ProviderRouter:
    """Routes chat completions & STT across configured official providers with failover."""

    def __init__(self, settings: AgentSettings) -> None:
        self.settings = settings
        self.agy_runner = AgyRunnerProvider(
            cli_path=settings.agy_cli_path,
            model=settings.agy_model,
            timeout_s=settings.agy_timeout_s,
        )
        self.claude_runner = ClaudeRunnerProvider(
            cli_path=settings.claude_cli_path,
            model=settings.claude_model,
            timeout_s=settings.claude_timeout_s,
        )
        self.gemini = GeminiProvider(
            settings.gemini_api_key,
            model=settings.gemini_model,
            thinking_level=settings.gemini_thinking_level,
        )
        self.groq = GroqProvider(
            settings.groq_api_key,
            model=settings.groq_model,
            stt_model=settings.groq_stt_model,
        )
        self.cloudflare = CloudflareAIProvider(
            settings.cloudflare_account_id,
            settings.cloudflare_api_token,
            model=settings.cloudflare_model,
        )
        self.ollama = OllamaProvider(
            settings.ollama_url,
            model=settings.ollama_model,
            timeout_s=settings.ollama_timeout_s,
        )
        self.providers = {
            "agy_runner": self.agy_runner,
            "claude_runner": self.claude_runner,
            "gemini": self.gemini,
            "groq": self.groq,
            "cloudflare": self.cloudflare,
            "ollama": self.ollama,
        }
        self.health: dict[str, dict[str, Any]] = {
            name: {
                "configured": bool(prov.configured),
                "model": prov.model,
                "last_ok": None,
                "last_error": "",
                "last_latency_ms": 0.0,
            }
            for name, prov in self.providers.items()
        }
        self.last_active_provider: str = "offline_smart"
        # key -> (monotonic time of last refresh, model ids); see get_catalog()
        self._model_list_cache: dict[str, tuple[float, list[str]]] = {}

    def public_health(self) -> dict[str, dict[str, Any]]:
        """Provider status that is safe to show without a token: `last_error` is only a category."""
        return {
            name: {**st, "last_error": classify_provider_error(str(st.get("last_error") or ""))}
            for name, st in self.health.items()
        }

    def active_provider_summary(self) -> str:
        for name in self.settings.ai_provider_order:
            prov = self.providers.get(name)
            if prov and name in {"agy_runner", "claude_runner", "gemini", "groq", "cloudflare"} and prov.configured:
                return name
        if self.last_active_provider and self.last_active_provider != "offline_smart":
            return self.last_active_provider
        return "offline_smart"

    async def generate(
        self,
        messages: list[dict[str, Any]],
        system_prompt: str,
        tools: list[ToolSpec] | None = None,
        force_provider: str | None = None,
        model_override: str | None = None,
        temperature: float = 0.4,
        timeout_cap_s: float | None = None,
    ) -> LLMResult | None:
        order = [force_provider.lower().strip()] if force_provider else list(self.settings.ai_provider_order)
        t_start = time.perf_counter()
        for name in order:
            prov = self.providers.get(name)
            if prov is None or not prov.configured:
                continue
            rem_cap = None
            if timeout_cap_s is not None:
                rem_cap = float(timeout_cap_s) - (time.perf_counter() - t_start)
                if rem_cap <= 0.5:
                    break
            use_override = (
                model_override
                if (
                    force_provider
                    or (
                        model_override
                        and (
                            (name == "agy_runner" and model_override in AGY_MODELS)
                            or (name == "claude_runner" and model_override.startswith("claude-"))
                            or (name == "gemini" and model_override.startswith("gemini-"))
                        )
                    )
                )
                else None
            )
            kwargs: dict[str, Any] = {
                "messages": messages,
                "system_prompt": system_prompt,
                "tools": tools,
                "model_override": use_override,
                "temperature": temperature,
            }
            if rem_cap is not None:
                kwargs["timeout_cap_s"] = rem_cap
            res = await prov.generate(**kwargs)
            st = self.health[name]
            st["last_latency_ms"] = round(res.latency_ms, 1)
            if not res.raw_error and (res.text or res.tool_calls):
                st["last_ok"] = True
                st["last_error"] = ""
                self.last_active_provider = name
                return res
            st["last_ok"] = False
            new_error = res.raw_error or "empty response"
            if new_error != st["last_error"]:
                # The full text stays on this machine (server log); HTTP endpoints only expose its category
                _log.warning("LLM provider %s failed: %s", name, new_error[:400])
            st["last_error"] = new_error
        return None

    MODEL_LIST_TTL_S = 300.0

    async def _cached_model_list(
        self,
        key: str,
        fetch: Callable[[], Awaitable[list[str]]],
        fallback: list[str],
    ) -> list[str]:
        """Ask a provider for its model list at most once per MODEL_LIST_TTL_S.

        /api/agent/models needs no token, so every hit must not turn into an outbound API call. The
        timestamp is stored before awaiting: requests arriving during a refresh reuse the previous list.
        """
        now = time.monotonic()
        hit = self._model_list_cache.get(key)
        if hit is not None and now - hit[0] < self.MODEL_LIST_TTL_S:
            return list(hit[1])
        previous = list(hit[1]) if hit is not None else list(fallback)
        self._model_list_cache[key] = (now, previous)
        try:
            models = list(await fetch())
        except Exception:
            models = previous
        self._model_list_cache[key] = (time.monotonic(), models)
        return list(models)

    async def get_catalog(self) -> dict[str, Any]:
        if self.groq.configured:
            groq_models = await self._cached_model_list("groq", self.groq.list_models, list(GROQ_MODELS))
        else:
            groq_models = list(GROQ_MODELS)
        ollama_models = await self._cached_model_list("ollama", self.ollama.list_models, [])
        return {
            "provider_order": self.settings.ai_provider_order,
            "active_provider": self.active_provider_summary(),
            "agy_runner": {
                "configured": self.agy_runner.configured,
                "selected_model": self.agy_runner.model,
                "models": list(AGY_MODELS),
            },
            "claude_runner": {
                "configured": self.claude_runner.configured,
                "selected_model": self.claude_runner.model,
                "models": list(CLAUDE_MODELS),
            },
            "gemini": {
                "configured": self.gemini.configured,
                "selected_model": self.gemini.model,
                "recommended_models": list(GEMINI_4_MODELS),
            },
            "groq": {
                "configured": self.groq.configured,
                "selected_model": self.groq.model,
                "stt_model": self.groq.stt_model,
                "models": groq_models,
            },
            "cloudflare": {
                "configured": self.cloudflare.configured,
                "selected_model": self.cloudflare.model,
            },
            "ollama": {
                "configured": self.ollama.configured,
                "selected_model": self.ollama.model,
                "installed_models": ollama_models,
            },
        }

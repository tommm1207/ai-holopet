"""FastAPI + WebSocket AI Agent V5 Backend & Web Studio for AI HoloCore."""

from __future__ import annotations

import asyncio
import base64
import hmac
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from collections import OrderedDict
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from agent_core import MODE_NAMES, HoloPetAgent
from config import AgentSettings, is_placeholder_api_token, normalize_api_token, normalize_origin, resolve_bind_host
from llm_providers import ProviderRouter
from memory_store import MemoryStore
from pc_automation import ALLOWED_HID_CMDS, PCAutomation
from pet_state import PetState
from speaker_verify import (
    active_speaker_backend,
    audio_duration_s,
    cosine_similarity,
    extract_voiceprint,
    is_neural_backend,
    merge_voiceprints,
    resolve_speaker_threshold,
)
from voice_pipeline import VoicePipeline, extract_wake_command

ROOT_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT_DIR / "web-studio"
STL_DIR = ROOT_DIR / "hardware" / "cad" / "exports"
PCB_DIR = ROOT_DIR / "hardware" / "pcb"
LIVE_STATUS_PATH = PCB_DIR / "live_status.json"
def _find_kicad_python() -> Path:
    env_path = os.getenv("KICAD_PYTHON", "").strip()
    candidates = [
        *(Path(env_path) for _ in (0,) if env_path),
        Path(shutil.which("kicad-python") or ""),
        Path.home() / "AppData" / "Local" / "Programs" / "KiCad" / "10.0" / "bin" / "python.exe",
        Path(r"C:\Program Files\KiCad\10.0\bin\python.exe"),
    ]
    for cand in candidates:
        if str(cand) and cand.is_file():
            return cand
    return candidates[-2]


PCB_PIPELINE_SCRIPT = PCB_DIR / "run_live_pcb_pipeline.py"
KICAD_PYTHON = _find_kicad_python()
_pcb_proc: subprocess.Popen[Any] | None = None

log = logging.getLogger("uvicorn.error")

# What the Web Studio shows or offers for download from hardware/pcb (<img src> / <a href> cannot carry a
# token, so this is an allow-list, not an auth check). Everything else in that folder - pipeline scripts,
# KiCad project settings, autorouter sessions, live_status.json, history, fab outputs - is not served.
PCB_PUBLIC_SUFFIXES = frozenset({".png", ".svg", ".step", ".csv", ".xlsx", ".kicad_sch", ".kicad_pcb"})
PCB_PUBLIC_FILES = frozenset({"erc_report.json", "drc_report.json"})

_SECRET_QUERY_RE = re.compile(r"([?&](?:token|access_token|api_key)=)[^&\s\"']+", re.IGNORECASE)


def redact_secrets(text: str) -> str:
    """Mask credentials passed in a query string: "/ws?token=abc" -> "/ws?token=***"."""
    return _SECRET_QUERY_RE.sub(r"\1***", text)


class _RedactSecretsFilter(logging.Filter):
    """Keep `?token=...` out of the uvicorn logs (a browser can only authenticate /ws that way)."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if isinstance(record.msg, str):
                record.msg = redact_secrets(record.msg)
            if isinstance(record.args, tuple):
                record.args = tuple(redact_secrets(a) if isinstance(a, str) else a for a in record.args)
        except Exception:
            pass
        return True


def _install_log_redaction() -> None:
    """Attach the filter to the two loggers uvicorn writes request lines to (HTTP and WebSocket)."""
    for logger_name in ("uvicorn.access", "uvicorn.error"):
        target = logging.getLogger(logger_name)
        if not any(isinstance(f, _RedactSecretsFilter) for f in target.filters):
            target.addFilter(_RedactSecretsFilter())


_install_log_redaction()

settings = AgentSettings.from_env()
memory = MemoryStore(settings.db_path)
router = ProviderRouter(settings)
pc_auto = PCAutomation(settings, memory)
voice_pipe = VoicePipeline(router, settings=settings)
pet = PetState()
agent = HoloPetAgent(pet=pet, memory=memory, router=router, pc=pc_auto)
_voice_clips: OrderedDict[str, bytes] = OrderedDict()
# Voiceprint extraction (CAM++ ONNX) takes hundreds of ms and its lazily loaded extractor is shared:
# it runs in a worker thread, one clip at a time, so the event loop keeps serving /ws and /event.
_speaker_lock = threading.Lock()

# Restore persisted pet state cleanly if present
_saved_state = memory.load_pet_state()
if _saved_state:
    pet.size_level = int(_saved_state.get("size_level", pet.size_level))
    pet.fullness = int(_saved_state.get("fullness", pet.fullness))
    pet.hunger = int(_saved_state.get("hunger", pet.hunger))
    pet.stuck = bool(_saved_state.get("stuck", pet.stuck))
    pet.mode = int(_saved_state.get("mode", pet.mode)) % 3
    pet.mood = str(_saved_state.get("mood", pet.mood))
    pet.feeds_count = int(_saved_state.get("feeds_count", pet.feeds_count))
    pet.last_pc_cmd = str(_saved_state.get("last_pc_cmd", pet.last_pc_cmd))
    pet.last_caption = str(_saved_state.get("last_caption", pet.last_caption))
    if _saved_state.get("last_reply"):
        pet.last_reply = str(_saved_state["last_reply"])

# Keep lightweight history mirror for /state backward compatibility
history: list[dict[str, str]] = []


def configure_runtime(new_settings: AgentSettings | None = None) -> None:
    """Rebind runtime modules (used in tests or runtime config reload)."""
    global settings, memory, router, pc_auto, voice_pipe, agent
    settings = new_settings or AgentSettings.from_env()
    memory = MemoryStore(settings.db_path)
    router = ProviderRouter(settings)
    pc_auto = PCAutomation(settings, memory)
    voice_pipe = VoicePipeline(router, settings=settings)
    agent = HoloPetAgent(pet=pet, memory=memory, router=router, pc=pc_auto)


class EventRequest(BaseModel):
    type: str = Field(..., description="feed | touch | chat | tick | reset | mode")
    message: str = Field(default="", description="Optional user chat message")
    flakes: int = Field(default=1, ge=1, le=5)
    dt_sec: float = Field(default=1.0, gt=0.0, le=60.0)
    mode: int | None = Field(default=None, ge=0, le=2)
    session_id: str = Field(default="default")


class PcActionRequest(BaseModel):
    cmd: str = Field(..., description="wake | lock | sleep | play_pause | vol_up | vol_down | mute")


class AgentChatRequest(BaseModel):
    message: str
    session_id: str = "default"
    source: str = "api"
    force_provider: str | None = None
    model: str | None = None


class MemoryFactRequest(BaseModel):
    key: str
    value: str
    category: str = "general"


class LaunchAppRequest(BaseModel):
    app_name: str
    args: list[str] = Field(default_factory=list)


class ClaudeRemoteRequest(BaseModel):
    action: str = Field(default="start", description="start | stop | status")
    project_dir: str | None = None


class AntigravityBridgeRequest(BaseModel):
    prompt: str
    mode: str = Field(default="explain", description="explain | task_brief")
    focus_file: str | None = None
    project_dir: str | None = None


class RemoteCommandRequest(BaseModel):
    command: str = Field(..., description="wake | wake_and_run | chat | launch_app | claude_remote")
    message: str = ""
    app_name: str = ""
    source: str = "remote"
    execute_now: bool = False


class ConnectionManager:
    def __init__(self) -> None:
        self.active: list[WebSocket] = []

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.active.append(ws)

    def disconnect(self, ws: WebSocket) -> None:
        if ws in self.active:
            self.active.remove(ws)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in self.active:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


manager = ConnectionManager()


def _new_turn_id() -> str:
    """Id shared by the HTTP reply and the WebSocket broadcast of one action, so a device that
    receives both executes `pc_cmd` once (same format as AgentResponse.turn_id)."""
    return uuid.uuid4().hex[:12]


_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}
# Names the `Host` header may carry when a client really addresses this machine. Without a token
# (loopback-only mode) any other name means a DNS-rebinding page: a public hostname resolving to 127.0.0.1.
_LOOPBACK_HOST_NAMES = {"127.0.0.1", "localhost", "::1"}
_PROXY_HEADERS = ("x-forwarded-for", "cf-connecting-ip", "x-real-ip", "forwarded")
_DEFAULT_PORTS = {"http": 80, "https": 443}


def _is_loopback_client(host: str | None) -> bool:
    return (host or "").strip().lower() in _LOOPBACK_HOSTS


def _has_proxy_headers(headers: Any) -> bool:
    return any(bool(headers.get(h)) for h in _PROXY_HEADERS)


def _split_hostport(value: str | None) -> tuple[str, int | None]:
    """Split a `Host` header: "PC:8765" -> ("pc", 8765), "[::1]:8765" -> ("::1", 8765), "pc" -> ("pc", None).

    A port that is not a number gives -1, which never equals a real port.
    """
    raw = (value or "").strip().lower()
    if raw.startswith("["):
        end = raw.find("]")
        if end < 0:
            return raw, -1
        host, rest = raw[1:end], raw[end + 1 :]
    elif raw.count(":") == 1:
        host, _, port_text = raw.partition(":")
        rest = ":" + port_text
    else:
        host, rest = raw, ""  # plain name, IPv4, or a bare IPv6 address
    if not rest:
        return host, None
    if rest.startswith(":") and rest[1:].isdigit():
        return host, int(rest[1:])
    return host, -1


def _origin_allowed(origin: str | None, host_header: str | None) -> bool:
    """Cross-site guard: a page of another site must not drive this API, with or without a token.

    Browsers attach `Origin` to every cross-site fetch and to every WebSocket handshake. It is accepted
    when it is this server itself (same host and port as the `Host` header) or listed in ALLOWED_ORIGINS.
    Clients that send no Origin at all (curl, the ESP32 firmware, scripts) are not affected.
    """
    if origin is None:
        return True
    norm = normalize_origin(origin)
    if norm and norm in {normalize_origin(item) for item in settings.allowed_origins}:
        return True
    try:
        parts = urlsplit(norm)
        origin_host, origin_port = parts.hostname or "", parts.port
    except ValueError:
        return False
    if parts.scheme not in _DEFAULT_PORTS or not origin_host or parts.username is not None:
        return False  # "null", file://, chrome-extension:// ... are never this server
    host, port = _split_hostport(host_header)
    if not host or port == -1 or host != origin_host:
        return False
    default_port = _DEFAULT_PORTS[parts.scheme]
    return (origin_port or default_port) == (port or default_port)


def _host_names_this_machine(host_header: str | None) -> bool:
    """Loopback-only mode: the `Host` header, when present, must be 127.0.0.1 / localhost / [::1]."""
    if not host_header:
        return True  # HTTP/1.0 tools; a browser (the only client that can be rebound) always sends Host
    host, port = _split_hostport(host_header)
    return port != -1 and host in _LOOPBACK_HOST_NAMES


def _token_matches(presented: str | None, expected: str) -> bool:
    return bool(presented) and hmac.compare_digest(str(presented).encode("utf-8"), expected.encode("utf-8"))


def _auth_rejection(
    headers: Any,
    client_host: str | None,
    bearer: str | None = None,
    query_token: str | None = None,
) -> tuple[int, str] | None:
    """Shared gate of the protected HTTP routes and /ws: None when the caller may pass, else (status, detail)."""
    host_header = headers.get("host")
    if not _origin_allowed(headers.get("origin"), host_header):
        return 403, "Cross-origin request rejected: Origin is not this server (see ALLOWED_ORIGINS)"
    token = normalize_api_token(settings.agent_api_token)
    if not token:
        # No usable token (blank or the .env.example placeholder): only this machine may call the API.
        if not _is_loopback_client(client_host) or _has_proxy_headers(headers):
            return 403, "AGENT_API_TOKEN must be configured for non-localhost or proxied requests"
        if not _host_names_this_machine(host_header):
            return 403, "Host header must be 127.0.0.1 or localhost while AGENT_API_TOKEN is not configured"
        return None
    if _token_matches(bearer, f"Bearer {token}") or _token_matches(query_token, token):
        return None
    return 401, "Invalid or missing Bearer token"


def _require_auth(request: Request, authorization: str | None = Header(default=None)) -> None:
    client_host = request.client.host if request.client else ""
    rejection = _auth_rejection(request.headers, client_host, bearer=authorization)
    if rejection is not None:
        raise HTTPException(status_code=rejection[0], detail=rejection[1])


def startup_notices() -> list[str]:
    """Warnings about how this instance is exposed; logged once when the server starts."""
    if is_placeholder_api_token(settings.agent_api_token):
        return [
            "AGENT_API_TOKEN still holds the placeholder from .env.example, so it counts as NOT configured: "
            "only this machine (127.0.0.1 / localhost) may call the API. Set a long random token to allow "
            "the ESP32, your phone or any other device."
        ]
    if not normalize_api_token(settings.agent_api_token):
        return [
            "AGENT_API_TOKEN is not set: loopback-only mode, only this machine (127.0.0.1 / localhost) "
            "may call the API."
        ]
    return []


async def _execute_remote_task(task: dict[str, Any]) -> dict[str, Any]:
    """Execute one queued remote task safely and mark it completed in SQLite."""
    tid = int(task["id"])
    cmd = str(task.get("command", "")).lower()
    payload = task.get("payload") or {}
    try:
        if cmd == "launch_app":
            res = await asyncio.to_thread(
                pc_auto.launch_app, str(payload.get("app_name", "antigravity")), actor="remote_task"
            )
            ok = bool(res.get("ok"))
            text = str(res.get("message") or res.get("error") or res)
        elif cmd == "claude_remote":
            res = await asyncio.to_thread(
                pc_auto.start_claude_remote, project_dir=payload.get("project_dir"), actor="remote_task"
            )
            ok = bool(res.get("ok"))
            text = str(res.get("message") or res.get("error") or res)
        elif cmd == "antigravity_brief":
            # A brief written by the Antigravity bridge has nothing to run on this PC. It is kept as the
            # task result (GET /api/remote/tasks) for the user to paste into Antigravity, so it is done.
            ok = True
            text = str(payload.get("brief") or payload.get("prompt") or "").strip() or "Brief trống."
        elif cmd in {"chat", "wake_and_run"}:
            msg = str(payload.get("message") or "")
            if payload.get("app_name"):
                app_res = await asyncio.to_thread(pc_auto.launch_app, str(payload["app_name"]), actor="remote_task")
                msg_part = str(app_res.get("message") or app_res.get("error"))
                if msg:
                    chat_res = await agent.chat(msg, session_id="remote", source="remote")
                    text = f"{msg_part}; {chat_res.reply}"
                    ok = bool(app_res.get("ok"))
                else:
                    text = msg_part
                    ok = bool(app_res.get("ok"))
            elif msg:
                chat_res = await agent.chat(msg, session_id="remote", source="remote")
                text = chat_res.reply
                ok = True
            else:
                ok = True
                text = "PC đã thức và sẵn sàng nhận lệnh từ xa."
        else:
            ok = False
            text = f"Unsupported remote command: {cmd}"
        memory.complete_remote_task(tid, ok, text)
        return {"id": tid, "ok": ok, "result": text}
    except Exception as exc:
        memory.complete_remote_task(tid, False, str(exc))
        return {"id": tid, "ok": False, "result": str(exc)}


async def _background_loop() -> None:
    """Poll due reminders and optional Cloudflare Worker relay while running."""
    while True:
        try:
            due = memory.pop_due_reminders()
            for rem in due:
                pet.last_caption = "REMIND!"
                pet.last_reply = f"Nhắc việc: {rem['title']}"
                memory.save_pet_state(pet.to_dict())
                await manager.broadcast({"event": "reminder", "reminder": rem, "state": pet.to_dict()})

            task = memory.claim_next_remote_task()
            if task:
                res = await _execute_remote_task(task)
                await manager.broadcast({"event": "remote_task_done", "task": res, "state": pet.to_dict()})

            if settings.remote_relay_url:
                headers = {"Authorization": f"Bearer {settings.remote_relay_token}"} if settings.remote_relay_token else {}
                async with httpx.AsyncClient(timeout=5.0) as client:
                    resp = await client.get(f"{settings.remote_relay_url}/pc/poll", headers=headers)
                    if resp.status_code == 200:
                        data = resp.json()
                        remote_task = data.get("task")
                        if isinstance(remote_task, dict) and remote_task.get("command"):
                            queued = memory.enqueue_remote_task(
                                command=str(remote_task["command"]),
                                payload=remote_task.get("payload") or {},
                                source="cloudflare_relay",
                            )
                            # Run exactly the task just received (not an older queued one) and report it
                            # under the relay's own id, so the phone sees its command change to done/failed.
                            claimed = memory.claim_next_remote_task(task_id=int(queued["id"]))
                            if claimed:
                                done = await _execute_remote_task(claimed)
                                await client.post(
                                    f"{settings.remote_relay_url}/pc/result",
                                    headers=headers,
                                    json={
                                        **done,
                                        "id": remote_task.get("id") or queued["id"],
                                        "local_task_id": done["id"],
                                    },
                                )
        except asyncio.CancelledError:
            break
        except Exception:
            pass
        await asyncio.sleep(3.0)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _install_log_redaction()
    for notice in startup_notices():
        log.warning(notice)
    interrupted = memory.fail_interrupted_remote_tasks()
    if interrupted:
        log.warning("%d remote task(s) were still marked running from a previous run: marked failed.", interrupted)
    worker = asyncio.create_task(_background_loop())
    try:
        yield
    finally:
        worker.cancel()
        try:
            await worker
        except asyncio.CancelledError:
            pass


app = FastAPI(title="AI HoloCore V5 Agent Server", version="0.5.0", lifespan=lifespan)

if WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")
if STL_DIR.exists():
    app.mount("/stl", StaticFiles(directory=str(STL_DIR)), name="stl")


class PublicPcbFiles(StaticFiles):
    """Serve only top-level files matching PCB_PUBLIC_SUFFIXES / PCB_PUBLIC_FILES; 404 for the rest."""

    async def get_response(self, path: str, scope: Any) -> Response:
        rel = path.replace("\\", "/").strip("/")
        public = Path(rel).suffix.lower() in PCB_PUBLIC_SUFFIXES or rel.lower() in PCB_PUBLIC_FILES
        if not rel or "/" in rel or not public:
            raise StarletteHTTPException(status_code=404)
        return await super().get_response(path, scope)


if PCB_DIR.exists():
    app.mount("/pcb", PublicPcbFiles(directory=str(PCB_DIR)), name="pcb")


async def _process_event(req: EventRequest) -> dict[str, Any]:
    kind = req.type.lower().strip()
    pc_cmd: str | None = None
    extra: dict[str, Any] = {}
    if kind == "feed":
        state = pet.feed(req.flakes)
        memory.save_pet_state(state)
    elif kind == "touch":
        state = pet.pet_head()
        memory.save_pet_state(state)
    elif kind == "tick":
        state = pet.tick(req.dt_sec)
        memory.save_pet_state(state)
    elif kind == "reset":
        history.clear()
        memory.clear_session(req.session_id)
        state = pet.reset()
        memory.save_pet_state(state)
    elif kind == "mode":
        pet.mode = req.mode if req.mode is not None else (pet.mode + 1) % 3
        pet.last_caption = MODE_NAMES[pet.mode]
        pet.last_reply = f"HoloCore V5: Đã chuyển sang chế độ {MODE_NAMES[pet.mode]}!"
        state = pet.to_dict()
        memory.save_pet_state(state)
    elif kind == "chat":
        res = await agent.chat(req.message or "Chào HoloCore!", session_id=req.session_id, source="event")
        pc_cmd = res.pc_cmd
        if res.mode is not None:
            pet.mode = res.mode
        pet.last_caption = res.caption
        pet.last_reply = res.reply
        history.append({"user": req.message, "assistant": res.reply})
        if len(history) > 20:
            del history[0]
        state = pet.to_dict()
        memory.save_pet_state(state)
        extra = {
            "provider": res.provider,
            "model": res.model,
            "tool_calls": res.tool_calls,
            "latency_ms": round(res.latency_ms, 1),
            "turn_id": res.turn_id,
        }
    else:
        raise ValueError(f"Unsupported event type: {req.type}")

    payload: dict[str, Any] = {"event": kind, "mode": pet.mode, "state": state, **extra}
    if pc_cmd:
        payload["pc_cmd"] = pc_cmd
    await manager.broadcast(payload)
    return payload


@app.get("/")
def serve_web_studio() -> FileResponse:
    return FileResponse(str(WEB_DIR / "index.html"))


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "version": "0.5.0",
        "gemini_enabled": router.gemini.configured or bool(os.environ.get("GEMINI_API_KEY", "").strip()),
        "groq_enabled": router.groq.configured,
        "cloudflare_enabled": router.cloudflare.configured,
        "ai_provider": router.active_provider_summary(),
        "default_models": {
            "agy_runner": settings.agy_model,
            "claude_runner": settings.claude_model,
            "gemini": settings.gemini_model,
            "groq": settings.groq_model,
            "cloudflare": settings.cloudflare_model,
            "ollama": settings.ollama_model,
        },
        "providers": router.public_health(),
        "memory_facts_count": memory.count_facts(),
        "pending_reminders": len(memory.list_reminders(status="pending")),
        "pc_automation_ready": settings.pc_automation_enabled,
        "assistant_name": settings.assistant_name,
        "tts_provider": settings.tts_provider,
        "vieneu_api_url": settings.vieneu_api_url,
        "speaker_verify_enabled": settings.speaker_verify_enabled,
        "voice_profile_samples": (memory.get_voice_profile("owner") or {}).get("sample_count", 0),
    }


@app.get("/state", dependencies=[Depends(_require_auth)])
def get_state() -> dict[str, Any]:
    return {"state": pet.to_dict(), "history": history[-5:], "recent_turns": memory.get_recent_turns("default", limit=8)}


@app.post("/event")
async def post_event(req: EventRequest, _: None = Depends(_require_auth)) -> dict[str, Any]:
    return await _process_event(req)


@app.post("/api/pc/action")
async def post_pc_action(req: PcActionRequest, _: None = Depends(_require_auth)) -> dict[str, Any]:
    cmd = req.cmd.strip().lower()
    if cmd not in ALLOWED_HID_CMDS:
        raise HTTPException(status_code=400, detail=f"Unsupported pc_cmd: {req.cmd}")
    pet.last_pc_cmd = cmd
    pet.last_caption = f"PC: {cmd}"
    pet.last_reply = f"HoloCore USB HID -> laptop: {cmd}"
    state = pet.to_dict()
    memory.save_pet_state(state)
    memory.log_audit("api", "pc_hid_action", {"cmd": cmd}, True, f"Direct API HID {cmd}")
    turn_id = _new_turn_id()
    await manager.broadcast(
        {"event": "pc_cmd", "type": "pc_cmd", "cmd": cmd, "pc_cmd": cmd, "turn_id": turn_id, "state": state}
    )
    return {"ok": True, "cmd": cmd, "turn_id": turn_id, "state": state}


@app.post("/api/agent/chat")
async def api_agent_chat(req: AgentChatRequest, _: None = Depends(_require_auth)) -> dict[str, Any]:
    res = await agent.chat(
        message=req.message,
        session_id=req.session_id,
        source=req.source,
        force_provider=req.force_provider,
        model_override=req.model,
    )
    state = pet.to_dict()
    payload: dict[str, Any] = {
        "ok": True,
        "reply": res.reply,
        "caption": res.caption,
        "mood": res.mood,
        "mode": pet.mode,
        "pc_cmd": res.pc_cmd,
        "provider": res.provider,
        "model": res.model,
        "latency_ms": round(res.latency_ms, 1),
        "tool_calls": res.tool_calls,
        "artifacts": res.artifacts,
        "turn_id": res.turn_id,
        "state": state,
    }
    await manager.broadcast(
        {"event": "chat", "mode": pet.mode, "pc_cmd": res.pc_cmd, "turn_id": res.turn_id, "state": state}
    )
    return payload


@app.get("/api/agent/providers")
def api_agent_providers() -> dict[str, Any]:
    return {
        "order": settings.ai_provider_order,
        "active": router.active_provider_summary(),
        "providers": router.public_health(),
    }


@app.get("/api/agent/models")
async def api_agent_models() -> dict[str, Any]:
    return await router.get_catalog()


@app.get("/api/agent/memory", dependencies=[Depends(_require_auth)])
def api_list_memory(session_id: str = "default") -> dict[str, Any]:
    return {
        "facts": memory.list_facts(),
        "recent_turns": memory.get_recent_turns(session_id=session_id, limit=20),
    }


@app.post("/api/agent/memory", dependencies=[Depends(_require_auth)])
def api_upsert_memory(req: MemoryFactRequest) -> dict[str, Any]:
    fact = memory.upsert_fact(req.key, req.value, req.category)
    return {"ok": True, "fact": fact}


@app.get("/api/agent/reminders", dependencies=[Depends(_require_auth)])
def api_list_reminders() -> dict[str, Any]:
    return {"reminders": memory.list_reminders()}


@app.get("/api/agent/audit", dependencies=[Depends(_require_auth)])
def api_list_audit() -> dict[str, Any]:
    return {"audit": memory.list_audit()}


@app.get("/api/pc/status", dependencies=[Depends(_require_auth)])
def api_pc_status() -> dict[str, Any]:
    return {"ok": True, "pc": pc_auto.get_pc_status()}


@app.post("/api/pc/launch", dependencies=[Depends(_require_auth)])
def api_pc_launch(req: LaunchAppRequest) -> dict[str, Any]:
    res = pc_auto.launch_app(req.app_name, args=req.args, actor="api")
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Launch failed"))
    return res


@app.post("/api/dev/claude-remote", dependencies=[Depends(_require_auth)])
def api_claude_remote(req: ClaudeRemoteRequest) -> dict[str, Any]:
    act = req.action.strip().lower()
    if act == "stop":
        return pc_auto.stop_claude_remote(actor="api")
    if act == "status":
        return {"ok": True, **pc_auto.get_claude_remote_status()}
    if act == "start":
        res = pc_auto.start_claude_remote(project_dir=req.project_dir, actor="api")
        if not res.get("ok"):
            raise HTTPException(status_code=400, detail=res.get("error", "Start failed"))
        return res
    raise HTTPException(status_code=400, detail=f"Unsupported action: {req.action}")


@app.post("/api/dev/antigravity", dependencies=[Depends(_require_auth)])
async def api_antigravity_bridge(req: AntigravityBridgeRequest) -> dict[str, Any]:
    return await agent.ask_antigravity_bridge(
        prompt=req.prompt,
        mode=req.mode,
        focus_file=req.focus_file,
        project_dir=req.project_dir,
    )


def _store_voice_clip(wav_bytes: bytes) -> str:
    clip_id = uuid.uuid4().hex[:12]
    _voice_clips[clip_id] = wav_bytes
    while len(_voice_clips) > 8:
        _voice_clips.popitem(last=False)
    return clip_id


@app.get("/api/voice/audio/{clip_id}")
def api_voice_audio(clip_id: str, _: None = Depends(_require_auth)) -> Response:
    clip = _voice_clips.get(clip_id)
    if clip is None:
        raise HTTPException(status_code=404, detail="Voice clip not found or expired")
    return Response(content=clip, media_type="audio/wav")


@app.get("/api/voice/profile", dependencies=[Depends(_require_auth)])
def api_get_voice_profile(speaker_id: str = "owner") -> dict[str, Any]:
    prof = memory.get_voice_profile(speaker_id)
    act_backend = active_speaker_backend(settings.speaker_model_path)
    neural_ready = is_neural_backend(act_backend)
    eff_threshold = resolve_speaker_threshold(act_backend, settings.speaker_verify_threshold)
    if prof is None:
        return {
            "enrolled": False,
            "speaker_id": speaker_id,
            "sample_count": 0,
            "active_backend": act_backend,
            "neural_ready": neural_ready,
            "verify_enabled": settings.speaker_verify_enabled,
            "threshold": eff_threshold,
        }
    return {
        "enrolled": True,
        "speaker_id": prof["speaker_id"],
        "display_name": prof["display_name"],
        "backend": prof["backend"],
        "active_backend": act_backend,
        "neural_ready": neural_ready,
        "sample_count": prof["sample_count"],
        "verify_enabled": settings.speaker_verify_enabled,
        "threshold": eff_threshold,
        "updated_at": prof["updated_at"],
    }


async def _read_capped_body(request: Request, limit: int) -> bytes:
    """Read the request body, refusing with 413 as soon as it exceeds `limit` bytes."""
    too_large = HTTPException(
        status_code=413,
        detail=f"Audio upload too large (max {limit // 1024} KB, see VOICE_MAX_UPLOAD_MB)",
    )
    declared = (request.headers.get("content-length") or "").strip()
    if declared.isdigit() and int(declared) > limit:
        raise too_large
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > limit:
            raise too_large
    return bytes(body)


async def _parse_form(request: Request, body: bytes) -> Any:
    """Parse a multipart body that was already read (with the size cap) by replaying it to Starlette."""
    pending = [body]

    async def replay() -> dict[str, Any]:
        if pending:
            return {"type": "http.request", "body": pending.pop(), "more_body": False}
        return {"type": "http.disconnect"}

    return await Request(request.scope, receive=replay).form()


def _run_speaker_job(func: Any, *args: Any, **kwargs: Any) -> Any:
    with _speaker_lock:
        return func(*args, **kwargs)


async def _read_audio_upload(request: Request, transcript_hint: str = "") -> tuple[bytes, str]:
    raw_bytes = await _read_capped_body(request, int(settings.voice_max_upload_bytes))
    content_type = (request.headers.get("content-type") or "").lower()
    if "multipart/form-data" in content_type:
        form = await _parse_form(request, raw_bytes)
        up = form.get("file") or form.get("audio")
        if up is not None and hasattr(up, "read"):
            raw_bytes = await up.read()  # type: ignore[assignment]
        if form.get("transcript_hint"):
            transcript_hint = str(form.get("transcript_hint"))
    return raw_bytes, transcript_hint


def _verify_speaker_against_owner(raw_bytes: bytes, speaker_id: str = "owner") -> dict[str, Any]:
    act_backend = active_speaker_backend(settings.speaker_model_path)
    neural_ready = is_neural_backend(act_backend)
    eff_threshold = resolve_speaker_threshold(act_backend, settings.speaker_verify_threshold)
    if not neural_ready:
        return {
            "verified": False,
            "reason": "speaker_neural_model_unavailable",
            "score": None,
            "threshold": eff_threshold,
            "backend": act_backend,
            "neural_ready": False,
            "duration_s": 0.0,
            "short_clip": False,
        }
    owner_prof = memory.get_voice_profile(speaker_id)
    if not owner_prof or not owner_prof.get("embedding"):
        return {
            "verified": False,
            "reason": "voice_profile_not_enrolled",
            "score": None,
            "threshold": eff_threshold,
            "backend": act_backend,
            "neural_ready": True,
            "duration_s": 0.0,
            "short_clip": False,
        }
    if not raw_bytes:
        return {
            "verified": False,
            "reason": "speaker_audio_required",
            "score": 0.0,
            "threshold": eff_threshold,
            "backend": act_backend,
            "neural_ready": True,
            "duration_s": 0.0,
            "short_clip": False,
        }
    dur_s = audio_duration_s(raw_bytes)
    try:
        cur_vec, cur_backend = extract_voiceprint(
            raw_bytes, model_path=settings.speaker_model_path, require_neural=True
        )
    except (ValueError, RuntimeError):
        return {
            "verified": False,
            "reason": "speaker_mismatch",
            "score": 0.0,
            "threshold": eff_threshold,
            "backend": act_backend,
            "neural_ready": True,
            "duration_s": round(dur_s, 2),
            "short_clip": dur_s < 1.0,
        }

    if cur_backend != owner_prof.get("backend"):
        return {
            "verified": False,
            "reason": "speaker_profile_backend_mismatch",
            "score": 0.0,
            "threshold": eff_threshold,
            "backend": cur_backend,
            "neural_ready": True,
            "duration_s": round(dur_s, 2),
            "short_clip": dur_s < 1.0,
        }

    score = float(cosine_similarity(cur_vec, owner_prof["embedding"]))
    verified = score >= eff_threshold
    return {
        "verified": verified,
        "reason": "verified" if verified else "speaker_mismatch",
        "score": round(score, 3),
        "threshold": eff_threshold,
        "backend": cur_backend,
        "neural_ready": True,
        "duration_s": round(dur_s, 2),
        "short_clip": dur_s < 1.0,
    }


@app.delete("/api/voice/profile", dependencies=[Depends(_require_auth)])
def api_delete_voice_profile(speaker_id: str = "owner") -> dict[str, Any]:
    deleted = memory.delete_voice_profile(speaker_id)
    return {"ok": True, "deleted": deleted, "speaker_id": speaker_id}


@app.post("/api/voice/verify", dependencies=[Depends(_require_auth)])
async def api_voice_verify(
    request: Request,
    speaker_id: str = "owner",
) -> dict[str, Any]:
    t0 = time.perf_counter()
    raw_bytes, _ = await _read_audio_upload(request)
    res = await asyncio.to_thread(_run_speaker_job, _verify_speaker_against_owner, raw_bytes, speaker_id=speaker_id)
    res["ok"] = True
    res["speaker_id"] = speaker_id
    res["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
    return res


@app.post("/api/voice/enroll", dependencies=[Depends(_require_auth)])
async def api_voice_enroll(
    request: Request,
    speaker_id: str = "owner",
    display_name: str = "Owner",
    reset: bool = False,
) -> dict[str, Any]:
    raw_bytes, _ = await _read_audio_upload(request)

    act_backend = active_speaker_backend(settings.speaker_model_path)
    if not is_neural_backend(act_backend):
        raise HTTPException(
            status_code=503,
            detail=(
                "Thiếu model nhận diện giọng nói neural (CAM++ ONNX). "
                "Hãy chạy `python scripts/download_speaker_model.py` hoặc kiểm tra SPEAKER_MODEL_PATH."
            ),
        )

    dur_s = audio_duration_s(raw_bytes)
    if dur_s < 0.8:
        raise HTTPException(
            status_code=400,
            detail=f"Đoạn thu đăng ký quá ngắn ({dur_s:.2f}s). Cần tối thiểu 0.8s (khuyên 2–4s).",
        )

    try:
        vec, backend = await asyncio.to_thread(
            _run_speaker_job,
            extract_voiceprint,
            raw_bytes,
            model_path=settings.speaker_model_path,
            require_neural=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    existing = memory.get_voice_profile(speaker_id)
    enroll_similarity: float | None = None
    if existing and existing.get("embedding"):
        prev_backend = str(existing.get("backend") or "")
        if prev_backend == backend:
            enroll_similarity = float(cosine_similarity(vec, existing["embedding"]))
            eff_threshold = resolve_speaker_threshold(backend, settings.speaker_verify_threshold)
            if enroll_similarity < eff_threshold:
                raise HTTPException(
                    status_code=403,
                    detail=(
                        f"Giọng mới không khớp với chủ máy hiện tại "
                        f"(score={enroll_similarity:.3f} < {eff_threshold:.2f}). "
                        "Hãy xóa mẫu cũ (DELETE /api/voice/profile) trước nếu muốn đổi người dùng."
                    ),
                )
        elif is_neural_backend(prev_backend):
            raise HTTPException(
                status_code=409,
                detail="Profile hiện tại dùng backend neural khác; hãy xóa mẫu cũ trước khi đăng ký lại.",
            )

    if not reset and existing and existing.get("embedding") and existing.get("backend") == backend:
        prev_count = int(existing["sample_count"])
        merged = merge_voiceprints(existing["embedding"], prev_count, vec)
        new_count = prev_count + 1
    else:
        merged = vec
        new_count = 1

    saved = memory.save_voice_profile(
        embedding=merged,
        speaker_id=speaker_id,
        display_name=display_name,
        backend=backend,
        sample_count=new_count,
    )
    return {
        "ok": True,
        "speaker_id": saved["speaker_id"],
        "display_name": saved["display_name"],
        "backend": saved["backend"],
        "sample_count": saved["sample_count"],
        "duration_s": round(dur_s, 2),
        "enroll_similarity": round(enroll_similarity, 3) if enroll_similarity is not None else None,
    }


@app.post("/api/voice/chat")
async def api_voice_chat(
    request: Request,
    session_id: str = "voice",
    include_tts: bool = True,
    transcript_hint: str = "",
    require_wake: bool = False,
    esp32_stream: bool = False,
    verify_speaker: bool | None = None,
    _: None = Depends(_require_auth),
) -> dict[str, Any]:
    raw_bytes, transcript_hint = await _read_audio_upload(request, transcript_hint)

    t_voice0 = time.perf_counter()
    total_budget = max(1.0, float(settings.chat_budget_s))

    should_verify = bool(settings.speaker_verify_enabled or verify_speaker)
    speaker_score: float | None = None
    speaker_verified: bool | None = None
    if should_verify:
        v = await asyncio.to_thread(_run_speaker_job, _verify_speaker_against_owner, raw_bytes, speaker_id="owner")
        speaker_score = v["score"]
        if not v["verified"]:
            return {
                "ok": True,
                "ignored": True,
                "reason": v["reason"],
                "speaker_verified": False,
                "speaker_score": speaker_score,
                "backend": v["backend"],
                "neural_ready": v["neural_ready"],
                "transcript": "",
                "stt_provider": "skipped",
                "reply": "",
                "provider": "speaker_gate",
                "model": "",
                "pc_cmd": None,
                "mode": pet.mode,
                "tts_provider": "skipped",
                "audio_mime": "",
                "audio_base64": "",
                "audio_url": "",
                "elapsed_ms": round((time.perf_counter() - t_voice0) * 1000.0, 1),
                "state": pet.to_dict(),
            }
        speaker_verified = True

    transcript = transcript_hint.strip()
    stt_provider = "hint" if transcript else "none"
    if not transcript and raw_bytes:
        stt_rem = min(8.0, max(1.0, total_budget - (time.perf_counter() - t_voice0) - 5.0))
        transcript, stt_provider = await voice_pipe.transcribe(raw_bytes, timeout_cap_s=stt_rem)

    if not transcript:
        msg = "Chưa nghe rõ giọng nói (cần GROQ_API_KEY hoặc faster-whisper để nhận diện âm thanh)."
        pet.last_caption = "NO STT"
        pet.last_reply = msg
        return {
            "ok": False,
            "ignored": False,
            "transcript": "",
            "stt_provider": stt_provider,
            "reply": msg,
            "elapsed_ms": round((time.perf_counter() - t_voice0) * 1000.0, 1),
            "state": pet.to_dict(),
        }

    prompt_for_agent = transcript
    if require_wake:
        matched, stripped_cmd = extract_wake_command(transcript, settings.assistant_name)
        if not matched:
            return {
                "ok": True,
                "ignored": True,
                "reason": "no_wake_word",
                "transcript": transcript,
                "stt_provider": stt_provider,
                "reply": "",
                "provider": "wake_gate",
                "model": "",
                "pc_cmd": None,
                "mode": pet.mode,
                "tts_provider": "skipped",
                "audio_mime": "",
                "audio_base64": "",
                "audio_url": "",
                "elapsed_ms": round((time.perf_counter() - t_voice0) * 1000.0, 1),
                "state": pet.to_dict(),
            }
        prompt_for_agent = stripped_cmd

    reserve_tts = 3.5 if include_tts else 0.5
    llm_budget = max(0.25, total_budget - (time.perf_counter() - t_voice0) - reserve_tts)
    res = await agent.chat(prompt_for_agent, session_id=session_id, source="voice", budget_s=llm_budget)
    audio_b64 = ""
    audio_mime = ""
    audio_url = ""
    tts_provider = "skipped"
    if include_tts:
        from voice_pipeline import generate_chime_wav

        tts_rem = total_budget - (time.perf_counter() - t_voice0)
        target_fmt = "wav16k" if esp32_stream else "auto"
        if tts_rem >= 1.2:
            audio_bytes, audio_mime, tts_provider = await voice_pipe.synthesize(
                res.reply, target_format=target_fmt, timeout_cap_s=tts_rem
            )
        else:
            audio_bytes, audio_mime, tts_provider = generate_chime_wav(), "audio/wav", "budget_chime"
        if audio_mime == "audio/wav":
            clip_id = _store_voice_clip(audio_bytes)
            audio_url = f"/api/voice/audio/{clip_id}"
        if not esp32_stream:
            audio_b64 = base64.b64encode(audio_bytes).decode("ascii")

    state = pet.to_dict()
    await manager.broadcast(
        {"event": "voice_chat", "mode": pet.mode, "pc_cmd": res.pc_cmd, "turn_id": res.turn_id, "state": state}
    )
    return {
        "ok": True,
        "ignored": False,
        "speaker_verified": speaker_verified,
        "speaker_score": round(float(speaker_score), 3) if speaker_score is not None else None,
        "transcript": transcript,
        "command": prompt_for_agent,
        "stt_provider": stt_provider,
        "reply": res.reply,
        "provider": res.provider,
        "model": res.model,
        "pc_cmd": res.pc_cmd,
        "turn_id": res.turn_id,
        "mode": pet.mode,
        "tts_provider": tts_provider,
        "audio_mime": audio_mime,
        "audio_base64": audio_b64,
        "audio_url": audio_url,
        "elapsed_ms": round((time.perf_counter() - t_voice0) * 1000.0, 1),
        "state": state,
    }


@app.post("/api/remote/command", dependencies=[Depends(_require_auth)])
async def api_remote_command(req: RemoteCommandRequest) -> dict[str, Any]:
    cmd = req.command.strip().lower()
    if cmd == "wake":
        wol = pc_auto.send_wol() if settings.pc_mac_address else {"ok": False, "reason": "PC_MAC_ADDRESS empty"}
        pet.last_pc_cmd = "wake"
        turn_id = _new_turn_id()
        await manager.broadcast(
            {"event": "pc_cmd", "cmd": "wake", "pc_cmd": "wake", "turn_id": turn_id, "state": pet.to_dict()}
        )
        return {"ok": True, "command": "wake", "turn_id": turn_id, "wol": wol}

    task = memory.enqueue_remote_task(
        command=cmd,
        payload={"message": req.message, "app_name": req.app_name},
        source=req.source,
    )
    if req.execute_now:
        claimed = memory.claim_next_remote_task(task_id=int(task["id"]))
        if claimed:
            done = await _execute_remote_task(claimed)
            return {"ok": done["ok"], "task_id": task["id"], "executed": done}
    return {"ok": True, "queued": True, "task": task}


@app.get("/api/remote/tasks", dependencies=[Depends(_require_auth)])
def api_remote_tasks() -> dict[str, Any]:
    return {"tasks": memory.list_remote_tasks()}


@app.get("/api/pcb/live", dependencies=[Depends(_require_auth)])
def get_pcb_live() -> dict[str, Any]:
    """Return current live PCB pipeline progress, logs, and DRC status."""
    exit_code = _pcb_proc.poll() if _pcb_proc is not None else None
    running = _pcb_proc is not None and exit_code is None
    data: dict[str, Any] = {
        "state": "idle",
        "progress": 0,
        "stage": "Chưa chạy",
        "logs": [],
        "updated_at": 0,
        "drc": {},
    }
    if LIVE_STATUS_PATH.exists():
        try:
            loaded = json.loads(LIVE_STATUS_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            pass
    data["process_running"] = running
    if exit_code is not None:
        # The pipeline exits non-zero when ERC/DRC/parity checks fail (it then writes state "error"
        # itself) or when it crashes. A crash leaves the last "running"/"done" in the file: report the
        # run as failed instead of showing a build that never finishes or looks clean.
        data["exit_code"] = exit_code
        if exit_code != 0 and data.get("state") != "error":
            data["state"] = "error"
            data["stage"] = f"Pipeline PCB dừng với mã lỗi {exit_code}"
    return data


@app.post("/api/pcb/rebuild")
def rebuild_pcb_live(_: None = Depends(_require_auth)) -> dict[str, Any]:
    """Launch KiCad + FreeRouting live PCB pipeline in background."""
    global _pcb_proc
    if _pcb_proc is not None and _pcb_proc.poll() is None:
        return {"started": False, "already_running": True}
    if not KICAD_PYTHON.exists() or not PCB_PIPELINE_SCRIPT.exists():
        return {"started": False, "error": "Missing KiCad Python or pipeline script"}
    try:
        _pcb_proc = subprocess.Popen(
            [str(KICAD_PYTHON), str(PCB_PIPELINE_SCRIPT)],
            cwd=str(PCB_DIR),
        )
    except OSError as exc:
        return {"started": False, "error": f"Không khởi chạy được pipeline PCB ({type(exc).__name__})"}
    return {"started": True}


async def _handle_ws_frame(ws: WebSocket, message: dict[str, Any]) -> None:
    """Process one client frame. A bad frame is answered with an error event; the socket stays open."""
    text = message.get("text")
    if text is None and message.get("bytes") is not None:
        text = bytes(message["bytes"]).decode("utf-8", errors="replace")
    try:
        raw = json.loads(text or "")
        if not isinstance(raw, dict):
            raise ValueError("frame must be a JSON object")
        await _process_event(EventRequest(**raw))
    except WebSocketDisconnect:
        raise
    except (ValueError, TypeError) as exc:  # bad JSON, wrong shape, failed validation, unknown event type
        await ws.send_json({"event": "error", "error": "invalid_frame", "detail": type(exc).__name__})
    except Exception as exc:
        log.warning("WebSocket event failed: %s", type(exc).__name__)
        await ws.send_json({"event": "error", "error": "event_failed", "detail": type(exc).__name__})


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    # Same gate as the HTTP routes. The token may come as `Authorization: Bearer` (ESP32 firmware, scripts)
    # or as `?token=` (browsers cannot set headers on a WebSocket).
    rejection = _auth_rejection(
        ws.headers,
        ws.client.host if ws.client else "",
        bearer=ws.headers.get("authorization"),
        query_token=ws.query_params.get("token"),
    )
    if rejection is not None:
        await ws.close(code=1008)
        return
    await manager.connect(ws)
    try:
        await ws.send_json({"event": "connected", "mode": pet.mode, "state": pet.to_dict()})
        while True:
            message = await ws.receive()
            if message.get("type") == "websocket.disconnect":
                break
            await _handle_ws_frame(ws, message)
    except (WebSocketDisconnect, RuntimeError):
        pass  # peer went away, possibly while we were replying
    finally:
        manager.disconnect(ws)


if __name__ == "__main__":
    # `python app.py` (used by open_web_studio.bat and the autostart task): listens on 127.0.0.1 unless a
    # real AGENT_API_TOKEN is configured, then on every interface. HOST / PORT override both.
    import uvicorn

    try:
        _port = int(os.environ.get("PORT", "").strip() or 8765)
    except ValueError:
        _port = 8765
    uvicorn.run(app, host=resolve_bind_host(settings), port=_port)

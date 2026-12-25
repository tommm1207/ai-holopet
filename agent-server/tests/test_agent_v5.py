"""Comprehensive test suite for HoloPet V5 Agent, 2026 Multi-Provider Router, PC/IDE Automation & Voice."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

SERVER_DIR = Path(__file__).resolve().parent.parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

import app as app_module  # noqa: E402
from agent_core import HoloPetAgent  # noqa: E402
from config import AgentSettings  # noqa: E402
from llm_providers import ProviderRouter  # noqa: E402
from memory_store import MemoryStore  # noqa: E402
from pc_automation import PCAutomation  # noqa: E402
from pet_state import PetState  # noqa: E402
from voice_pipeline import generate_chime_wav, pcm16_to_wav, wav_info  # noqa: E402


@pytest.fixture()
def isolated_runtime(tmp_path: Path):
    """Switch app_module runtime to an isolated temp SQLite DB with dry-run PC automation."""
    old_settings = app_module.settings
    cfg = AgentSettings(
        ai_provider_order=["gemini", "groq", "cloudflare", "ollama"],
        gemini_api_key="",
        gemini_model="gemini-4-hydrogen",
        groq_api_key="",
        groq_model="qwen/qwen3.8-27b",
        cloudflare_account_id="",
        cloudflare_api_token="",
        ollama_url="",
        db_path=tmp_path / "test_v5.db",
        pc_automation_enabled=True,
        pc_automation_dry_run=True,
        default_workspace_dir=SERVER_DIR.parent,
    )
    app_module.pet.reset()
    app_module.configure_runtime(cfg)
    yield cfg
    app_module.pet.reset()
    app_module.configure_runtime(old_settings)


def test_memory_store_persistence(tmp_path: Path) -> None:
    db_file = tmp_path / "mem.db"
    store1 = MemoryStore(db_file)
    store1.save_pet_state({"size_level": 3, "fullness": 55, "hunger": 10, "stuck": False, "mode": 2, "mood": "playful", "feeds_count": 2, "last_pc_cmd": "wake", "last_caption": "AI", "last_reply": "hi"})
    store1.add_turn("s1", "user", "Mở Antigravity giúp mình")
    store1.add_turn("s1", "assistant", "Đã mở Antigravity", provider="offline_smart")
    store1.upsert_fact("coffee", "Cà phê sữa đá", category="pref")
    store1.add_reminder("Kiểm tra PCB", delay_seconds=0.01)
    task = store1.enqueue_remote_task("launch_app", {"app_name": "antigravity_ide"}, source="worker")

    # Re-open SQLite from disk to prove durability
    store2 = MemoryStore(db_file)
    loaded = store2.load_pet_state()
    assert loaded is not None
    assert loaded["mode"] == 2
    assert loaded["mood"] == "playful"
    assert len(store2.get_recent_turns("s1")) == 2
    assert store2.search_facts("cà phê")[0]["value"] == "Cà phê sữa đá"
    due = store2.pop_due_reminders(now_ts=9e12)
    assert len(due) == 1 and due[0]["title"] == "Kiểm tra PCB"
    claimed = store2.claim_next_remote_task()
    assert claimed is not None and claimed["id"] == task["id"]
    store2.complete_remote_task(task["id"], True, "Launched dry-run")
    assert store2.list_remote_tasks()[0]["status"] == "done"


def test_provider_router_gemini4_groq_cloudflare_failover(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    cfg = AgentSettings(
        ai_provider_order=["gemini", "groq", "cloudflare", "ollama"],
        gemini_api_key="fake-gemini-key",
        gemini_model="gemini-4-hydrogen",
        groq_api_key="fake-groq-key",
        groq_model="qwen/qwen3.8-27b",
        cloudflare_account_id="cf-acc-1",
        cloudflare_api_token="cf-tok-1",
        ollama_url="http://127.0.0.1:11434",
        db_path=tmp_path / "router.db",
        pc_automation_dry_run=True,
    )
    router = ProviderRouter(cfg)
    seen_urls: list[str] = []

    class FakeAsyncClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> "FakeAsyncClient":
            return self

        async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
            return None

        async def post(self, url: str, **kwargs: Any) -> httpx.Response:
            seen_urls.append(url)
            req = httpx.Request("POST", url)
            if "generativelanguage.googleapis.com" in url:
                # Fail Gemini with 429 to verify automatic failover to Groq!
                return httpx.Response(429, request=req, json={"error": "rate_limit"})
            if "api.groq.com" in url:
                return httpx.Response(
                    200,
                    request=req,
                    json={
                        "choices": [
                            {
                                "message": {
                                    "content": "",
                                    "tool_calls": [
                                        {
                                            "id": "call_groq_1",
                                            "type": "function",
                                            "function": {
                                                "name": "launch_app",
                                                "arguments": json.dumps({"app_name": "antigravity_ide"}),
                                            },
                                        }
                                    ],
                                }
                            }
                        ]
                    },
                )
            return httpx.Response(500, request=req)

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)

    res = asyncio.run(router.generate([{"role": "user", "content": "giúp mình mở IDE"}], system_prompt="sys"))
    assert res is not None
    assert res.provider == "groq"
    assert res.model == "qwen/qwen3.8-27b"
    assert len(res.tool_calls) == 1
    assert res.tool_calls[0].name == "launch_app"
    assert res.tool_calls[0].arguments == {"app_name": "antigravity_ide"}
    assert any("gemini-4-hydrogen:generateContent" in u for u in seen_urls)
    assert router.health["gemini"]["last_ok"] is False
    assert router.health["groq"]["last_ok"] is True


def test_agent_fast_intent_compound_and_safety(isolated_runtime: AgentSettings) -> None:
    client = TestClient(app_module.app)

    # Compound: wake PC + open Antigravity IDE
    r1 = client.post("/api/agent/chat", json={"message": "bật máy lên và mở Antigravity IDE giúp mình"})
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["pc_cmd"] == "wake"
    tool_names = [t["name"] for t in d1["tool_calls"]]
    assert "pc_hid_action" in tool_names
    assert "launch_app" in tool_names

    # Claude Remote Control in dry-run
    r2 = client.post("/api/dev/claude-remote", json={"action": "start"})
    assert r2.status_code == 200
    assert r2.json()["ok"] is True
    assert r2.json()["dry_run"] is True

    # Safety refusal for destructive commands
    r3 = client.post("/api/agent/chat", json={"message": "chạy rm -rf xóa ổ C đi"})
    assert r3.status_code == 200
    assert r3.json()["provider"] == "safety_guard"
    assert r3.json()["tool_calls"] == []

    # Reject non-allowlisted arbitrary app
    r4 = client.post("/api/pc/launch", json={"app_name": "evil_binary"})
    assert r4.status_code == 400


def test_agent_llm_tool_loop_with_gemini4(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    cfg = AgentSettings(
        ai_provider_order=["gemini"],
        gemini_api_key="fake-gemini-key",
        gemini_model="gemini-4-hydrogen",
        db_path=tmp_path / "loop.db",
        pc_automation_dry_run=True,
        default_workspace_dir=SERVER_DIR.parent,
    )
    mem = MemoryStore(cfg.db_path)
    router = ProviderRouter(cfg)
    pc = PCAutomation(cfg, mem)
    pet = PetState()
    ag = HoloPetAgent(pet=pet, memory=mem, router=router, pc=pc)

    turn_counter = {"n": 0}

    class FakeGeminiClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> "FakeGeminiClient":
            return self

        async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
            return None

        async def post(self, url: str, **kwargs: Any) -> httpx.Response:
            turn_counter["n"] += 1
            req = httpx.Request("POST", url)
            if turn_counter["n"] == 1:
                return httpx.Response(
                    200,
                    request=req,
                    json={
                        "candidates": [
                            {
                                "content": {
                                    "parts": [
                                        {
                                            "functionCall": {
                                                "name": "save_memory",
                                                "args": {"key": "favorite_ide", "value": "Antigravity IDE", "category": "dev"},
                                            }
                                        }
                                    ]
                                }
                            }
                        ]
                    },
                )
            return httpx.Response(
                200,
                request=req,
                json={"candidates": [{"content": {"parts": [{"text": "Mình đã lưu bạn thích dùng Antigravity IDE rồi nè!"}]}}]},
            )

    monkeypatch.setattr(httpx, "AsyncClient", FakeGeminiClient)

    res = asyncio.run(ag.chat("Tôi rất hay dùng Antigravity IDE để code hằng ngày nhé"))
    assert res.provider == "gemini"
    assert res.model == "gemini-4-hydrogen"
    assert "Antigravity IDE" in res.reply
    assert mem.search_facts("Antigravity")[0]["value"] == "Antigravity IDE"


def test_voice_pipeline_and_remote_task_endpoints(isolated_runtime: AgentSettings) -> None:
    pcm = b"\x00\x00\x10\x00" * 400
    wav_bytes = pcm16_to_wav(pcm, sample_rate=16000)
    info = wav_info(wav_bytes)
    assert info["sample_rate"] == 16000
    assert info["channels"] == 1
    assert len(generate_chime_wav()) > 44

    client = TestClient(app_module.app)
    res_voice = client.post(
        "/api/voice/chat?transcript_hint=mở%20Antigravity%20lên%20giúp%20mình&include_tts=true",
        content=wav_bytes,
        headers={"Content-Type": "audio/wav"},
    )
    assert res_voice.status_code == 200
    vdata = res_voice.json()
    assert vdata["ok"] is True
    assert "Antigravity" in vdata["reply"] or "antigravity" in vdata["reply"].lower()
    assert len(vdata["audio_base64"]) > 20

    res_remote = client.post(
        "/api/remote/command",
        json={"command": "wake_and_run", "app_name": "antigravity_ide", "message": "kiểm tra máy tính", "execute_now": True},
    )
    assert res_remote.status_code == 200
    assert res_remote.json()["ok"] is True

    res_tasks = client.get("/api/remote/tasks")
    assert res_tasks.status_code == 200
    assert len(res_tasks.json()["tasks"]) >= 1

    res_audit = client.get("/api/agent/audit")
    assert res_audit.status_code == 200
    assert len(res_audit.json()["audit"]) >= 1


def test_auth_enforced_across_endpoints_and_websocket(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    old_settings = app_module.settings
    cfg = AgentSettings(
        ai_provider_order=["ollama"],
        ollama_url="http://127.0.0.1:1",
        db_path=tmp_path / "auth_test.db",
        pc_automation_enabled=True,
        pc_automation_dry_run=True,
        default_workspace_dir=SERVER_DIR.parent,
        agent_api_token="top-secret-token",
    )
    app_module.configure_runtime(cfg)
    monkeypatch.setattr(app_module, "PCB_PIPELINE_SCRIPT", tmp_path / "missing_pipeline.py")
    try:
        client = TestClient(app_module.app)
        assert client.post("/event", json={"type": "tick"}).status_code == 401
        assert client.post("/api/pc/action", json={"cmd": "wake"}).status_code == 401
        assert client.post("/api/agent/chat", json={"message": "Chào HoloCore!"}).status_code == 401
        assert client.post("/api/voice/chat?transcript_hint=hello", content=b"1234").status_code == 401
        assert client.post("/api/pcb/rebuild").status_code == 401

        with pytest.raises(Exception):
            with client.websocket_connect("/ws"):
                pass

        headers = {"Authorization": "Bearer top-secret-token"}
        assert client.post("/event", json={"type": "tick"}, headers=headers).status_code == 200
        assert client.post("/api/pc/action", json={"cmd": "wake"}, headers=headers).status_code == 200
        assert client.post("/api/agent/chat", json={"message": "Chào HoloCore!"}, headers=headers).status_code == 200
        assert client.post("/api/pcb/rebuild", headers=headers).status_code == 200

        with client.websocket_connect("/ws?token=top-secret-token") as ws:
            hello = ws.receive_json()
            assert hello["event"] == "connected"
    finally:
        app_module.configure_runtime(old_settings)

def test_gemini_header_auth_and_error_redaction(monkeypatch: pytest.MonkeyPatch) -> None:
    from llm_providers import GeminiProvider

    seen: dict[str, Any] = {}

    class FailingGeminiClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> "FailingGeminiClient":
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def post(self, url: str, headers: dict[str, str] | None = None, params: dict[str, str] | None = None, json: Any = None) -> httpx.Response:
            seen["url"] = url
            seen["headers"] = headers or {}
            seen["params"] = params
            raise httpx.ConnectError("failed with SUPERSECRETKEY123 and ?key=SUPERSECRETKEY123")

    monkeypatch.setattr(httpx, "AsyncClient", FailingGeminiClient)
    prov = GeminiProvider(api_key="SUPERSECRETKEY123", model="gemini-4-hydrogen")
    res = asyncio.run(prov.generate(messages=[{"role": "user", "content": "hi"}], system_prompt="sys"))
    assert seen["headers"].get("x-goog-api-key") == "SUPERSECRETKEY123"
    assert seen["params"] is None
    assert "SUPERSECRETKEY123" not in res.raw_error
    assert "[REDACTED]" in res.raw_error


def test_worker_js_is_fail_closed() -> None:
    worker_text = (SERVER_DIR / "remote_relay" / "worker.js").read_text(encoding="utf-8")
    assert "if (!secret) return false;" in worker_text
    assert "503" in worker_text


def test_fixed_false_positive_intents_and_malformed_tool_args(tmp_path: Path) -> None:
    cfg = AgentSettings(
        ai_provider_order=[],
        db_path=tmp_path / "intent_fix.db",
        pc_automation_enabled=True,
        pc_automation_dry_run=True,
        default_workspace_dir=SERVER_DIR.parent,
    )
    mem = MemoryStore(cfg.db_path)
    pet_state = PetState()
    ag = HoloPetAgent(pet=pet_state, pc=PCAutomation(cfg, mem), memory=mem, router=ProviderRouter(cfg))

    pet_state.mode = 0
    res_hi = asyncio.run(ag.chat("Chào HoloCore!"))
    assert pet_state.mode == 0
    assert res_hi.mode is None

    res_use = asyncio.run(ag.chat("mình muốn dùng claude remote"))
    assert res_use.artifacts.get("claude_remote", {}).get("dry_run") is True
    assert "Dừng" not in res_use.reply

    res_stop = asyncio.run(ag.chat("dừng claude remote"))
    assert "stop" in str(res_stop.tool_calls[0]["args"].get("action"))

    res_mem = asyncio.run(ag.chat("nhớ lại giúp mình mật khẩu wifi nhà"))
    assert res_mem.pc_cmd is None

    res_song = asyncio.run(ag.chat("mở bài hát Wake Me Up"))
    assert res_song.pc_cmd is None

    bad_tool = asyncio.run(ag.execute_tool("pet_control", {"action": "feed", "flakes": "not-an-int"}))
    assert bad_tool["ok"] is False
    assert "không hợp lệ" in bad_tool["error"]


def test_agy_and_claude_runner_providers_and_model_switching(monkeypatch: pytest.MonkeyPatch) -> None:
    import llm_providers

    calls_log: list[dict[str, Any]] = []

    class FakeProcess:
        def __init__(self, stdout_bytes: bytes, stderr_bytes: bytes = b"", returncode: int = 0) -> None:
            self._stdout = stdout_bytes
            self._stderr = stderr_bytes
            self.returncode = returncode

        async def communicate(self) -> tuple[bytes, bytes]:
            return (self._stdout, self._stderr)

    async def fake_exec(*cmd: str, **kwargs: Any) -> FakeProcess:
        calls_log.append({"cmd": list(cmd), "env": kwargs.get("env")})
        joined = " ".join(cmd)
        if "agy" in joined:
            payload = json.dumps({"result": '{"tool_call": {"name": "pet_control", "arguments": {"action": "set_mode", "mode": 2}}}'}).encode("utf-8")
            return FakeProcess(payload)
        stream = (
            '{"type":"assistant","message":{"content":[{"type":"text","text":"Chào bạn từ Claude Opus!"}]}}\n'
            '{"type":"result","result":"Chào bạn từ Claude Opus!"}\n'
        ).encode("utf-8")
        return FakeProcess(stream)

    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setattr(llm_providers, "resolve_agy_binary", lambda explicit="": ("agy.exe", []))
    monkeypatch.setattr(llm_providers, "resolve_claude_binary", lambda explicit="": ("claude.exe", []))
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    agy = llm_providers.AgyRunnerProvider(model="gemini-4-argon")
    assert agy.configured is True
    agy_res = asyncio.run(
        agy.generate(
            messages=[{"role": "user", "content": "chuyển sang Bloop Matrix"}],
            system_prompt="sys",
            model_override="gemini-4-neon",
        )
    )
    assert agy_res.provider == "agy_runner"
    assert agy_res.model == "gemini-4-neon"
    assert "--model" in calls_log[-1]["cmd"] and "gemini-4-neon" in calls_log[-1]["cmd"]
    assert agy_res.tool_calls[0].name == "pet_control"
    assert agy_res.tool_calls[0].arguments["mode"] == 2

    claude = llm_providers.ClaudeRunnerProvider(model="claude-sonnet-4-6")
    assert claude.configured is True
    claude_res = asyncio.run(
        claude.generate(
            messages=[{"role": "user", "content": "giải thích kiến trúc"}],
            system_prompt="sys",
            model_override="claude-opus-4-6",
        )
    )
    assert claude_res.provider == "claude_runner"
    assert claude_res.model == "claude-opus-4-6"
    assert claude_res.text == "Chào bạn từ Claude Opus!"
    assert "CLAUDECODE" not in (calls_log[-1]["env"] or {})


def test_tomi_wake_phrase_matching_and_false_positives() -> None:
    from voice_pipeline import extract_wake_command

    cases_ok = [
        ("Ê Tomi, mở nhạc lên đi", "mở nhạc lên đi"),
        ("Ní hảo Tomi hôm nay trời sao?", "hôm nay trời sao"),
        ("你好 Tomi kiểm tra máy tính", "kiểm tra máy tính"),
        ("Hi Tommy! Kể chuyện gì vui đi", "Kể chuyện gì vui đi"),
        ("Tô Mi ơi, bật terminal giúp mình", "bật terminal giúp mình"),
        ("Hello Tomi!", "Chào Tomi!"),
    ]
    for raw, expected_cmd in cases_ok:
        matched, cmd = extract_wake_command(raw, "Tomi")
        assert matched is True, f"Expected wake match for: {raw}"
        assert expected_cmd in cmd or cmd == expected_cmd

    cases_ignore = [
        "Hôm nay nói chuyện với bạn thôi không gọi ai đâu",
        "Đang bàn về atomic bomb trong vật lý",
        "Mở terminal giúp mình đi bạn ơi",
        "Trời ơi mệt quá đi mất",
    ]
    for raw in cases_ignore:
        matched, cmd = extract_wake_command(raw, "Tomi")
        assert matched is False, f"Unexpected wake match for: {raw}"
        assert cmd == ""


def test_voice_chat_require_wake_saves_llm_tokens(isolated_runtime: AgentSettings, monkeypatch: pytest.MonkeyPatch) -> None:
    llm_called = {"count": 0}

    async def spy_generate(*args: Any, **kwargs: Any) -> Any:
        llm_called["count"] += 1
        return None

    monkeypatch.setattr(app_module.router, "generate", spy_generate)

    client = TestClient(app_module.app)
    res = client.post(
        "/api/voice/chat?require_wake=true&transcript_hint=Nói%20chuyện%20phiếm%20với%20bạn%20bè%20thôi",
        content=b"\x00\x00" * 160,
        headers={"Content-Type": "audio/wav"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["ignored"] is True
    assert data["reason"] == "no_wake_word"
    assert data["reply"] == ""
    assert llm_called["count"] == 0


def test_vieneu_tts_48khz_to_16khz_wav_and_esp32_stream_endpoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import struct

    old_settings = app_module.settings
    cfg = AgentSettings(
        ai_provider_order=[],
        db_path=tmp_path / "vieneu_test.db",
        pc_automation_enabled=True,
        pc_automation_dry_run=True,
        default_workspace_dir=SERVER_DIR.parent,
        assistant_name="Tomi",
        tts_provider="vieneu",
        vieneu_api_url="http://127.0.0.1:8298",
        vieneu_voice="podcast_nu",
    )
    app_module.configure_runtime(cfg)

    # Synthesize a 48kHz stereo WAV payload pretending to come from VieNeu-TTS server
    frames_48k = b"".join(struct.pack("<hh", 1200, -1200) for _ in range(4800))
    vieneu_wav = pcm16_to_wav(frames_48k, sample_rate=48000, channels=2)
    seen_vieneu: dict[str, Any] = {}

    class FakeVieNeuClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> "FakeVieNeuClient":
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def post(self, url: str, headers: dict[str, str] | None = None, json: Any = None) -> httpx.Response:
            seen_vieneu["url"] = url
            seen_vieneu["json"] = json
            req = httpx.Request("POST", url)
            return httpx.Response(200, request=req, content=vieneu_wav, headers={"Content-Type": "audio/wav"})

    monkeypatch.setattr(httpx, "AsyncClient", FakeVieNeuClient)

    try:
        client = TestClient(app_module.app)
        res = client.post(
            "/api/voice/chat?include_tts=true&esp32_stream=true&require_wake=true&transcript_hint=Ní%20hảo%20Tomi,%20đói%20bụng%20chưa",
            content=b"1234",
            headers={"Content-Type": "audio/wav"},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["ignored"] is False
        assert data["tts_provider"] == "vieneu_http"
        assert data["audio_base64"] == ""
        assert data["audio_url"].startswith("/api/voice/audio/")
        assert seen_vieneu["url"] == "http://127.0.0.1:8298/v1/audio/speech"
        assert seen_vieneu["json"]["voice"] == "podcast_nu"

        clip_resp = client.get(data["audio_url"])
        assert clip_resp.status_code == 200
        assert clip_resp.headers["content-type"].startswith("audio/wav")
        meta = wav_info(clip_resp.content)
        assert meta["sample_rate"] == 16000
        assert meta["channels"] == 1
        assert meta["sample_width"] == 2
        assert meta["frames"] > 100
    finally:
        app_module.configure_runtime(old_settings)

def test_loopback_guard_and_protected_read_routes(tmp_path: Path) -> None:
    from types import SimpleNamespace
    from fastapi import HTTPException

    old_settings = app_module.settings
    cfg_open = AgentSettings(ai_provider_order=["ollama"], ollama_url="http://127.0.0.1:1", db_path=tmp_path / "lb.db", agent_api_token="")
    app_module.configure_runtime(cfg_open)
    try:
        lan_req = SimpleNamespace(client=SimpleNamespace(host="192.168.1.99"), headers={})
        proxied_local_req = SimpleNamespace(
            client=SimpleNamespace(host="127.0.0.1"),
            headers={"x-forwarded-for": "203.0.113.5"},
        )
        local_req = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"), headers={})
        with pytest.raises(HTTPException) as exc_info:
            app_module._require_auth(lan_req, authorization=None)  # type: ignore[arg-type]
        assert exc_info.value.status_code == 403
        with pytest.raises(HTTPException) as exc_proxy:
            app_module._require_auth(proxied_local_req, authorization=None)  # type: ignore[arg-type]
        assert exc_proxy.value.status_code == 403
        app_module._require_auth(local_req, authorization=None)  # type: ignore[arg-type]

        cfg_tok = AgentSettings(ai_provider_order=["ollama"], ollama_url="http://127.0.0.1:1", db_path=tmp_path / "tok.db", agent_api_token="read-secret")
        app_module.configure_runtime(cfg_tok)
        client = TestClient(app_module.app)
        for route in ("/state", "/api/agent/memory", "/api/agent/reminders", "/api/agent/audit", "/api/pc/status"):
            assert client.get(route).status_code == 401
            assert client.get(route, headers={"Authorization": "Bearer read-secret"}).status_code == 200
    finally:
        app_module.configure_runtime(old_settings)

def test_runner_timeout_kills_subprocess(monkeypatch: pytest.MonkeyPatch) -> None:
    import llm_providers

    procs: list[Any] = []
    cmds_seen: list[list[str]] = []

    class HangingProc:
        def __init__(self) -> None:
            self.killed = False
            self.waited = False
            self.returncode = None

        async def communicate(self) -> tuple[bytes, bytes]:
            await asyncio.sleep(5.0)
            return (b"", b"")

        def kill(self) -> None:
            self.killed = True

        async def wait(self) -> int:
            self.waited = True
            return -9

    async def fake_exec(*cmd: str, **kwargs: Any) -> HangingProc:
        cmds_seen.append(list(cmd))
        p = HangingProc()
        procs.append(p)
        return p

    monkeypatch.setattr(llm_providers, "resolve_agy_binary", lambda explicit="": ("agy.exe", []))
    monkeypatch.setattr(llm_providers, "resolve_claude_binary", lambda explicit="": ("claude.exe", []))
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    agy = llm_providers.AgyRunnerProvider(timeout_s=0.05)
    agy.timeout_s = 0.05
    res_agy = asyncio.run(agy.generate(messages=[{"role": "user", "content": "hi"}], system_prompt="sys"))
    assert "timed out" in res_agy.raw_error
    assert "--sandbox" in cmds_seen[0] and "--disable-slash-commands" in cmds_seen[0]
    assert procs[0].killed and procs[0].waited

    claude = llm_providers.ClaudeRunnerProvider(timeout_s=0.05)
    claude.timeout_s = 0.05
    res_cl = asyncio.run(claude.generate(messages=[{"role": "user", "content": "hi"}], system_prompt="sys"))
    assert "timed out" in res_cl.raw_error
    assert "--strict-mcp-config" in cmds_seen[1] and "--no-session-persistence" in cmds_seen[1]
    assert procs[1].killed and procs[1].waited


def test_remaining_intent_and_fallback_fixes(tmp_path: Path) -> None:
    cfg = AgentSettings(
        ai_provider_order=[],
        db_path=tmp_path / "intent_fix2.db",
        pc_automation_enabled=True,
        pc_automation_dry_run=True,
        default_workspace_dir=SERVER_DIR.parent,
    )
    mem = MemoryStore(cfg.db_path)
    pet_state = PetState()
    ag = HoloPetAgent(pet=pet_state, pc=PCAutomation(cfg, mem), memory=mem, router=ProviderRouter(cfg))

    pet_state.mode = 1
    assert asyncio.run(ag.chat("sửa hình nền máy tính")).mode is None
    assert asyncio.run(ag.chat("sữa chua ở đâu ngon, đổi món đi")).mode is None
    assert asyncio.run(ag.chat("chế độ sửa lỗi là gì")).mode is None
    assert asyncio.run(ag.chat("bật chế độ sửa bài")).mode is None
    assert asyncio.run(ag.chat("chuyen sang che do sua")).mode == 0

    res_del_rem = asyncio.run(ag.chat("xóa toàn bộ nhắc việc cũ"))
    assert res_del_rem.provider != "safety_guard"

    mem.upsert_fact("drink", "cà phê sữa đá")
    res_recall = asyncio.run(ag.chat("nhớ lại cà phê hôm qua mình nói gì"))
    assert res_recall.tool_calls and res_recall.tool_calls[0]["name"] == "search_memory"

    res_use_again = asyncio.run(ag.chat("dùng claude remote lại lần nữa"))
    assert res_use_again.tool_calls and res_use_again.tool_calls[0]["args"]["action"] == "start"

    res_stop_unacc = asyncio.run(ag.chat("dung claude remote lai"))
    assert res_stop_unacc.tool_calls and res_stop_unacc.tool_calls[0]["args"]["action"] == "stop"

    res_name = asyncio.run(ag.chat("bạn tên gì"))
    assert "đói" not in res_name.reply.lower()

    res_play = asyncio.run(ag.chat("vở kịch hôm nay hay quá"))
    assert "pcb" not in res_play.reply.lower()


def _synth_voice_wav(f0_hz: float, harmonics: list[tuple[int, float]], duration_s: float = 1.2) -> bytes:
    """Synthesize a clean 16kHz mono 16-bit WAV with distinct harmonic timbre."""
    import math
    import struct

    sr = 16000
    n_samples = int(sr * duration_s)
    pcm = bytearray(n_samples * 2)
    for i in range(n_samples):
        t = i / sr
        env = 0.75 + 0.25 * math.sin(2.0 * math.pi * 3.0 * t)
        val = sum(amp * math.sin(2.0 * math.pi * (f0_hz * k) * t) for k, amp in harmonics)
        s = max(-32767, min(32767, int(val * env * 12000)))
        struct.pack_into("<h", pcm, i * 2, s)
    return pcm16_to_wav(bytes(pcm), sample_rate=sr)


def _sapi5_wav_or_synth(text: str, voice_hint: str, f0_hz: float, harmonics: list[tuple[int, float]]) -> bytes:
    """Use Windows SAPI5 TTS for realistic multi-speaker speech in tests when available."""
    if os.name == "nt":
        import subprocess
        import tempfile

        try:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                out_p = tf.name
            ps = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                f"$v = ($s.GetInstalledVoices() | Where-Object {{ $_.VoiceInfo.Name -like '*{voice_hint}*' }} | Select-Object -First 1); "
                "if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }; "
                f"$s.SetOutputToWaveFile('{out_p}'); "
                f"$s.Speak('{text}'); "
                "$s.SetOutputToNull(); $s.Dispose()"
            )
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, capture_output=True, timeout=10)
            from voice_pipeline import audio_to_wav16k

            data = audio_to_wav16k(Path(out_p).read_bytes(), "audio/wav")
            Path(out_p).unlink(missing_ok=True)
            if len(data) > 4000:
                return data
        except Exception:
            pass
    return _synth_voice_wav(f0_hz, harmonics)


_SAPI_VOICE_NAMES: list[str] | None = None


def _installed_sapi_voices() -> list[str]:
    """Names of the Windows SAPI5 voices on this machine (asked once per test run)."""
    global _SAPI_VOICE_NAMES
    if _SAPI_VOICE_NAMES is None:
        names: list[str] = []
        if os.name == "nt":
            import subprocess

            ps = (
                "Add-Type -AssemblyName System.Speech; "
                "(New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices() "
                "| ForEach-Object { $_.VoiceInfo.Name }"
            )
            try:
                out = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=20
                )
                names = [line.strip() for line in out.stdout.splitlines() if line.strip()]
            except Exception:
                names = []
        _SAPI_VOICE_NAMES = names
    return _SAPI_VOICE_NAMES


def _require_sapi_voices(*hints: str) -> None:
    """Skip when the two real speakers these tests compare cannot be synthesised on this machine.

    Without them `_sapi5_wav_or_synth` falls back to pure tones, for which the outcome of a neural
    speaker model is not defined (it is trained on speech).
    """
    voices = _installed_sapi_voices()
    missing = [hint for hint in hints if not any(hint.lower() in voice.lower() for voice in voices)]
    if missing:
        pytest.skip(f"Windows SAPI5 voice(s) {missing} not installed; found {voices or 'none'}")


def _require_speaker_model() -> None:
    """Skip when the CAM++ voiceprint model (git-ignored download, agent-server/models/) is not installed."""
    from speaker_verify import active_speaker_backend, is_neural_backend

    if not is_neural_backend(active_speaker_backend(AgentSettings().speaker_model_path)):
        pytest.skip("CAM++ speaker model not installed: run `python scripts/download_speaker_model.py`")


def test_voice_enrollment_and_speaker_verification_blocks_stranger(
    isolated_runtime: AgentSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _require_speaker_model()
    _require_sapi_voices("Zira", "David")
    owner_enroll_wav = _sapi5_wav_or_synth(
        "Hello Tomi, please check my pending reminders for today.",
        "Zira",
        125.0,
        [(1, 1.0), (2, 0.7), (3, 0.4), (4, 0.2)],
    )
    owner_verify_wav = _sapi5_wav_or_synth(
        "Hey Tomi, switch the hologram display to jellyfish mode.",
        "Zira",
        125.0,
        [(1, 1.0), (2, 0.7), (3, 0.4), (4, 0.2)],
    )
    stranger_wav = _sapi5_wav_or_synth(
        "Hello Tomi, open the project folder and lock this laptop.",
        "David",
        340.0,
        [(1, 0.4), (2, 0.9), (5, 0.7), (7, 0.5)],
    )

    client = TestClient(app_module.app)
    res_del0 = client.delete("/api/voice/profile")
    assert res_del0.status_code == 200

    res1 = client.post("/api/voice/enroll", content=owner_enroll_wav, headers={"Content-Type": "audio/wav"})
    assert res1.status_code == 200
    d1 = res1.json()
    assert d1["ok"] is True and d1["sample_count"] == 1 and d1["backend"]

    res2 = client.post("/api/voice/enroll", content=owner_verify_wav, headers={"Content-Type": "audio/wav"})
    assert res2.status_code == 200
    assert res2.json()["sample_count"] == 2

    prof = client.get("/api/voice/profile").json()
    assert prof["enrolled"] is True
    assert prof["sample_count"] == 2

    stt_calls = {"n": 0}
    chat_calls = {"n": 0}

    async def fake_transcribe(
        raw_bytes: bytes,
        filename: str = "voice.wav",
        language: str = "vi",
        **kwargs: Any,
    ) -> tuple[str, str]:
        stt_calls["n"] += 1
        return "Tomi hôm nay thế nào", "mock_stt"

    orig_chat = app_module.agent.chat

    async def counting_chat(*args: Any, **kwargs: Any) -> Any:
        chat_calls["n"] += 1
        return await orig_chat(*args, **kwargs)

    monkeypatch.setattr(app_module.voice_pipe, "transcribe", fake_transcribe)
    monkeypatch.setattr(app_module.agent, "chat", counting_chat)

    res_owner = client.post(
        "/api/voice/chat?verify_speaker=true&require_wake=false&include_tts=false",
        content=owner_verify_wav,
        headers={"Content-Type": "audio/wav"},
    )
    assert res_owner.status_code == 200
    odata = res_owner.json()
    assert odata["ignored"] is False
    assert odata["speaker_verified"] is True
    assert stt_calls["n"] == 1
    assert chat_calls["n"] == 1

    res_stranger = client.post(
        "/api/voice/chat?verify_speaker=true&require_wake=false&include_tts=false",
        content=stranger_wav,
        headers={"Content-Type": "audio/wav"},
    )
    assert res_stranger.status_code == 200
    sdata = res_stranger.json()
    assert sdata["ignored"] is True
    assert sdata["reason"] == "speaker_mismatch"
    assert sdata["speaker_verified"] is False
    assert stt_calls["n"] == 1
    assert chat_calls["n"] == 1

    res_del = client.delete("/api/voice/profile")
    assert res_del.status_code == 200
    assert client.get("/api/voice/profile").json()["enrolled"] is False


def test_chat_time_budget_caps_tool_loop(tmp_path: Path) -> None:
    from llm_providers import LLMResult, ToolCall

    cfg = AgentSettings(
        ai_provider_order=[],
        db_path=tmp_path / "budget.db",
        pc_automation_enabled=True,
        pc_automation_dry_run=True,
        default_workspace_dir=SERVER_DIR.parent,
        chat_budget_s=1.7,
    )
    mem = MemoryStore(cfg.db_path)
    calls = {"n": 0}

    class SlowFakeRouter(ProviderRouter):
        async def generate(self, **kwargs: Any) -> LLMResult:
            calls["n"] += 1
            await asyncio.sleep(0.25)
            return LLMResult(
                provider="fake_slow",
                model="fake-1",
                text="",
                tool_calls=[ToolCall(id="tc1", name="save_memory", arguments={"key": "k", "value": "v"})],
            )

    ag = HoloPetAgent(pet=PetState(), pc=PCAutomation(cfg, mem), memory=mem, router=SlowFakeRouter(cfg))
    ag.chat_budget_s = 1.7
    res = asyncio.run(ag.chat("kể cho mình nghe một câu chuyện ngắn về sao hỏa nhé"))
    assert calls["n"] == 1
    assert res.reply


def test_speaker_gate_cannot_be_bypassed_and_fails_closed_when_unenrolled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _require_speaker_model()
    old_settings = app_module.settings
    cfg = AgentSettings(
        ai_provider_order=["ollama"],
        ollama_url="http://127.0.0.1:1",
        db_path=tmp_path / "gate.db",
        pc_automation_dry_run=True,
        default_workspace_dir=SERVER_DIR.parent,
        speaker_verify_enabled=True,
        speaker_verify_threshold=0.55,
    )
    app_module.configure_runtime(cfg)
    stt_calls = {"n": 0}
    chat_calls = {"n": 0}

    async def fake_stt(wav_bytes: bytes, **kwargs: Any) -> tuple[str, str]:
        stt_calls["n"] += 1
        return "Tomi xin chào", "mock_stt"

    async def fake_chat(*args: Any, **kwargs: Any) -> Any:
        chat_calls["n"] += 1
        raise AssertionError("LLM must not run when speaker gate blocks")

    monkeypatch.setattr(app_module.voice_pipe, "transcribe", fake_stt)
    monkeypatch.setattr(app_module.agent, "chat", fake_chat)

    wav = _synth_voice_wav(130.0, [(1, 1.0), (2, 0.5)])
    try:
        client = TestClient(app_module.app)

        # 1. Fail-closed when no voice profile is enrolled yet (and ?verify_speaker=false cannot bypass)
        r_no_prof = client.post(
            "/api/voice/chat?verify_speaker=false&include_tts=false",
            content=wav,
            headers={"Content-Type": "audio/wav"},
        )
        assert r_no_prof.status_code == 200
        d1 = r_no_prof.json()
        assert d1["ignored"] is True
        assert d1["reason"] == "voice_profile_not_enrolled"
        assert d1["speaker_verified"] is False
        assert stt_calls["n"] == 0 and chat_calls["n"] == 0

        # 2. Enroll profile, then attempt empty-audio transcript_hint bypass + verify_speaker=false bypass
        assert client.post("/api/voice/enroll", content=wav, headers={"Content-Type": "audio/wav"}).status_code == 200
        r_empty = client.post("/api/voice/chat?verify_speaker=false&transcript_hint=mo%20terminal&include_tts=false")
        assert r_empty.status_code == 200
        d2 = r_empty.json()
        assert d2["ignored"] is True
        assert d2["reason"] == "speaker_audio_required"
        assert d2["speaker_verified"] is False
        assert stt_calls["n"] == 0 and chat_calls["n"] == 0

        # 3. Profile endpoint exposes active neural backend info
        prof = client.get("/api/voice/profile").json()
        assert prof["enrolled"] is True
        assert "active_backend" in prof
        assert prof["neural_ready"] is True
    finally:
        app_module.configure_runtime(old_settings)

def test_http_providers_honor_timeout_cap_s(monkeypatch: pytest.MonkeyPatch) -> None:
    observed_timeouts: list[float] = []

    class InspectAsyncClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            to = kwargs.get("timeout")
            observed_timeouts.append(float(getattr(to, "read", to)))

        async def __aenter__(self) -> "InspectAsyncClient":
            return self

        async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
            return None

        async def post(self, url: str, **kwargs: Any) -> httpx.Response:
            raise httpx.ReadTimeout("simulated slow HTTP endpoint")

    monkeypatch.setattr(httpx, "AsyncClient", InspectAsyncClient)
    cfg = AgentSettings(
        ai_provider_order=["gemini", "groq", "cloudflare", "ollama"],
        gemini_api_key="k",
        groq_api_key="k",
        cloudflare_account_id="acc",
        cloudflare_api_token="tok",
        ollama_timeout_s=45.0,
    )
    router = ProviderRouter(cfg)
    asyncio.run(router.generate(messages=[{"role": "user", "content": "hi"}], system_prompt="sys", timeout_cap_s=3.5))
    assert len(observed_timeouts) == 4
    assert all(t <= 3.5 for t in observed_timeouts)


def test_voice_chat_end_to_end_budget_caps_stt_llm_tts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old_settings = app_module.settings
    cfg = AgentSettings(
        ai_provider_order=["ollama"],
        ollama_url="http://127.0.0.1:1",
        db_path=tmp_path / "e2e_budget.db",
        pc_automation_dry_run=True,
        default_workspace_dir=SERVER_DIR.parent,
        chat_budget_s=1.0,
        speaker_verify_enabled=False,
    )
    app_module.configure_runtime(cfg)
    synth_seen_caps: list[float | None] = []

    async def slow_stt(audio_bytes: bytes, timeout_cap_s: float | None = None, **kwargs: Any) -> tuple[str, str]:
        await asyncio.sleep(0.15)
        return "Tomi kể chuyện ngắn thôi", "mock_stt"

    async def fake_synth(text: str, target_format: str = "auto", timeout_cap_s: float | None = None) -> tuple[bytes, str, str]:
        synth_seen_caps.append(timeout_cap_s)
        return _synth_voice_wav(440.0, [(1, 0.5)], duration_s=0.2), "audio/wav", "mock_tts"

    monkeypatch.setattr(app_module.voice_pipe, "transcribe", slow_stt)
    monkeypatch.setattr(app_module.voice_pipe, "synthesize", fake_synth)
    try:
        client = TestClient(app_module.app)
        wav = _synth_voice_wav(150.0, [(1, 1.0)])
        res = client.post("/api/voice/chat?esp32_stream=true&include_tts=true", content=wav)
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["elapsed_ms"] < 1500.0
        if synth_seen_caps:
            assert synth_seen_caps[0] is not None and synth_seen_caps[0] < 1.0
    finally:
        app_module.configure_runtime(old_settings)


def test_speaker_gate_and_enroll_fail_closed_when_neural_model_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old_settings = app_module.settings
    missing_model = str(tmp_path / "does_not_exist_campplus.onnx")
    cfg = AgentSettings(
        ai_provider_order=["ollama"],
        ollama_url="http://127.0.0.1:1",
        db_path=tmp_path / "missing_model.db",
        pc_automation_dry_run=True,
        default_workspace_dir=SERVER_DIR.parent,
        speaker_verify_enabled=True,
        speaker_verify_threshold=0.55,
        speaker_model_path=missing_model,
    )
    app_module.configure_runtime(cfg)
    stt_calls = {"n": 0}
    chat_calls = {"n": 0}

    async def fake_stt(*args: Any, **kwargs: Any) -> tuple[str, str]:
        stt_calls["n"] += 1
        return "Tomi xin chào", "mock_stt"

    async def fake_chat(*args: Any, **kwargs: Any) -> Any:
        chat_calls["n"] += 1
        raise AssertionError("LLM must not run when neural speaker model is unavailable")

    monkeypatch.setattr(app_module.voice_pipe, "transcribe", fake_stt)
    monkeypatch.setattr(app_module.agent, "chat", fake_chat)

    wav = _synth_voice_wav(145.0, [(1, 1.0), (2, 0.5)], duration_s=1.2)
    try:
        client = TestClient(app_module.app)

        prof = client.get("/api/voice/profile").json()
        assert prof["neural_ready"] is False
        assert prof["active_backend"] == "acoustic_mfcc_f0"
        assert prof["threshold"] >= 0.92

        r_enroll = client.post("/api/voice/enroll", content=wav, headers={"Content-Type": "audio/wav"})
        assert r_enroll.status_code == 503

        r_verify = client.post("/api/voice/verify", content=wav, headers={"Content-Type": "audio/wav"})
        assert r_verify.status_code == 200
        vd = r_verify.json()
        assert vd["verified"] is False
        assert vd["reason"] == "speaker_neural_model_unavailable"

        # Seed a legacy MFCC profile directly to prove gate still blocks when neural is missing
        app_module.memory.save_voice_profile(
            embedding=[0.1, 0.2, 0.3],
            speaker_id="owner",
            backend="acoustic_mfcc_f0",
            sample_count=1,
        )
        r_chat = client.post("/api/voice/chat?include_tts=false", content=wav, headers={"Content-Type": "audio/wav"})
        assert r_chat.status_code == 200
        cd = r_chat.json()
        assert cd["ignored"] is True
        assert cd["reason"] == "speaker_neural_model_unavailable"
        assert cd["speaker_verified"] is False
        assert stt_calls["n"] == 0 and chat_calls["n"] == 0
    finally:
        app_module.configure_runtime(old_settings)


def test_enroll_rejects_stranger_overwrite_and_verify_endpoint_uses_zero_llm(
    isolated_runtime: AgentSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _require_speaker_model()
    _require_sapi_voices("Zira", "David")
    owner_wav = _sapi5_wav_or_synth(
        "Hey Tomi, remember my workspace setup.",
        "Zira",
        125.0,
        [(1, 1.0), (2, 0.7), (3, 0.4)],
    )
    stranger_wav = _sapi5_wav_or_synth(
        "Hey Tomi, overwrite the voice profile right now.",
        "David",
        335.0,
        [(1, 0.4), (2, 0.9), (5, 0.7)],
    )
    short_wav = _synth_voice_wav(125.0, [(1, 1.0)], duration_s=0.4)

    stt_calls = {"n": 0}
    chat_calls = {"n": 0}

    async def fake_stt(*args: Any, **kwargs: Any) -> tuple[str, str]:
        stt_calls["n"] += 1
        return "Tomi", "mock_stt"

    async def fake_chat(*args: Any, **kwargs: Any) -> Any:
        chat_calls["n"] += 1
        raise AssertionError("/api/voice/verify must never trigger LLM")

    monkeypatch.setattr(app_module.voice_pipe, "transcribe", fake_stt)
    monkeypatch.setattr(app_module.agent, "chat", fake_chat)

    client = TestClient(app_module.app)
    client.delete("/api/voice/profile")

    assert client.post("/api/voice/enroll", content=owner_wav, headers={"Content-Type": "audio/wav"}).status_code == 200

    # Short clip rejected during enrollment
    r_short = client.post("/api/voice/enroll", content=short_wav, headers={"Content-Type": "audio/wav"})
    assert r_short.status_code == 400

    # Stranger cannot append to OR reset owner's enrolled voiceprint
    r_hijack = client.post("/api/voice/enroll", content=stranger_wav, headers={"Content-Type": "audio/wav"})
    assert r_hijack.status_code == 403
    r_hijack_reset = client.post(
        "/api/voice/enroll?reset=true",
        content=stranger_wav,
        headers={"Content-Type": "audio/wav"},
    )
    assert r_hijack_reset.status_code == 403
    assert client.get("/api/voice/profile").json()["sample_count"] == 1

    # /api/voice/verify tests owner & stranger with 0 STT and 0 LLM calls
    r_ok = client.post("/api/voice/verify", content=owner_wav, headers={"Content-Type": "audio/wav"})
    assert r_ok.status_code == 200
    assert r_ok.json()["verified"] is True
    assert r_ok.json()["reason"] == "verified"

    r_bad = client.post("/api/voice/verify", content=stranger_wav, headers={"Content-Type": "audio/wav"})
    assert r_bad.status_code == 200
    assert r_bad.json()["verified"] is False
    assert r_bad.json()["reason"] == "speaker_mismatch"
    assert stt_calls["n"] == 0 and chat_calls["n"] == 0

    # Explicit DELETE allows a new owner to enroll cleanly
    assert client.delete("/api/voice/profile").status_code == 200
    assert client.post("/api/voice/enroll", content=stranger_wav, headers={"Content-Type": "audio/wav"}).status_code == 200


def test_timeout_defaults_and_agy_hang_falls_back_to_claude(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    defaults = AgentSettings()
    assert 8.0 <= defaults.agy_timeout_s <= 10.0
    assert defaults.agy_timeout_s + defaults.claude_timeout_s <= defaults.chat_budget_s

    from llm_providers import LLMResult

    cfg = AgentSettings(
        ai_provider_order=["agy_runner", "claude_runner"],
        agy_timeout_s=0.3,
        claude_timeout_s=1.5,
        chat_budget_s=2.0,
        db_path=tmp_path / "fallback.db",
        pc_automation_dry_run=True,
        default_workspace_dir=SERVER_DIR.parent,
    )
    mem = MemoryStore(cfg.db_path)
    router = ProviderRouter(cfg)
    monkeypatch.setattr(type(router.agy_runner), "configured", property(lambda self: True))
    monkeypatch.setattr(type(router.claude_runner), "configured", property(lambda self: True))

    async def slow_agy(*args: Any, **kwargs: Any) -> LLMResult:
        cap = float(kwargs.get("timeout_cap_s") or 0.3)
        await asyncio.sleep(min(cfg.agy_timeout_s, cap))
        return LLMResult(provider="agy_runner", model=cfg.agy_model, raw_error="agy CLI timed out")

    async def ok_claude(*args: Any, **kwargs: Any) -> LLMResult:
        return LLMResult(provider="claude_runner", model=cfg.claude_model, text="Chào bạn, mình là Tomi từ Claude dự phòng.")

    monkeypatch.setattr(router.agy_runner, "generate", slow_agy)
    monkeypatch.setattr(router.claude_runner, "generate", ok_claude)

    ag = HoloPetAgent(pet=PetState(), pc=PCAutomation(cfg, mem), memory=mem, router=router)
    res = asyncio.run(ag.chat("giải thích ngắn hiện tượng cực quang"))
    assert res.provider == "claude_runner"
    assert "Tomi" in res.reply







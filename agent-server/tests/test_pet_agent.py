"""Tests for PetState, FastAPI HoloPet Agent backend, and Web Studio routes."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_TEST_DIR = tempfile.mkdtemp(prefix="holopet_pet_test_")
os.environ["HOLOPET_DB_PATH"] = os.path.join(_TEST_DIR, "holopet_test.db")
os.environ["AI_PROVIDER_ORDER"] = "ollama"
os.environ["OLLAMA_URL"] = "http://127.0.0.1:1"

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_module  # noqa: E402
from app import app, pet  # noqa: E402


def test_overfeed_stuck_and_recover() -> None:
    pet.reset()
    assert pet.size_level == 1
    assert not pet.stuck

    for _ in range(4):
        pet.feed(1)

    assert pet.stuck is True
    assert pet.size_level == 5
    assert "too big" in pet.last_caption

    pet.pet_head()
    assert pet.stuck is False
    assert pet.last_caption == "phew"


def test_api_events_and_websocket() -> None:
    pet.reset()
    client = TestClient(app)

    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    with client.websocket_connect("/ws") as ws:
        hello = ws.receive_json()
        assert hello["event"] == "connected"

        res_feed = client.post("/event", json={"type": "feed", "flakes": 2})
        assert res_feed.status_code == 200
        assert res_feed.json()["state"]["size_level"] >= 2

        ws_msg = ws.receive_json()
        assert ws_msg["event"] == "feed"

        res_chat = client.post("/event", json={"type": "chat", "message": "Tomi vẽ PCB đi"})
        assert res_chat.status_code == 200
        assert "Tomi" in res_chat.json()["state"]["last_reply"]


def test_web_studio_and_stl_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = TestClient(app)
    res_home = client.get("/")
    assert res_home.status_code == 200
    assert "AI HoloPet Studio" in res_home.text

    res_js = client.get("/static/app.js")
    assert res_js.status_code == 200

    res_stl = client.get("/stl/holocore_base.STL")
    assert res_stl.status_code == 200
    assert len(res_stl.content) > 84

    for pcb_asset in (
        "/pcb/ai_holopet_3d_iso.png",
        "/pcb/ai_holopet_2d.svg",
        "/pcb/ai_holopet_fcu.svg",
        "/pcb/ai_holopet_bcu.svg",
        "/pcb/ai_holopet_sch.svg",
        "/pcb/bom.csv",
        "/pcb/erc_report.json",
        "/pcb/ai_holopet.step",
        "/pcb/ai_holopet_pcba_full.STEP",
        "/pcb/ai_holopet_pcba_full.png",
        "/stl/holocore_assembly.STEP",
        "/stl/holocore_cad_preview.png",
        "/stl/holocore_enclosure_views.png",
    ):
        res_pcb = client.get(pcb_asset)
        assert res_pcb.status_code == 200
        assert len(res_pcb.content) > 100

    # hardware/pcb/live_status.json is git-ignored and rewritten by every pipeline run (also with
    # state "error"), so the route is checked against a status file this test owns.
    status_file = tmp_path / "live_status.json"
    status_file.write_text(
        json.dumps(
            {
                "state": "done",
                "progress": 100,
                "stage": "Hoàn tất",
                "logs": ["ok"],
                "updated_at": 1.0,
                "erc": {"violation_count": 0},
                "drc": {"violation_count": 0, "unconnected_count": 0, "schematic_parity_count": 0},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(app_module, "LIVE_STATUS_PATH", status_file)
    monkeypatch.setattr(app_module, "_pcb_proc", None)

    res_live = client.get("/api/pcb/live")
    assert res_live.status_code == 200
    live_data = res_live.json()
    assert live_data["state"] == "done"
    assert live_data["process_running"] is False
    assert live_data["erc"]["violation_count"] == 0
    assert live_data["drc"]["violation_count"] == 0
    assert live_data["drc"]["unconnected_count"] == 0
    assert live_data["drc"]["schematic_parity_count"] == 0


def test_v3_holocore_pc_hid_modes_and_dodecahedron_exports() -> None:
    pet.reset()
    client = TestClient(app)

    res_health = client.get("/health")
    assert res_health.status_code == 200
    assert "ai_provider" in res_health.json()

    # Mode switching via /event
    res_mode = client.post("/event", json={"type": "mode", "mode": 1})
    assert res_mode.status_code == 200
    assert res_mode.json()["state"]["mode"] == 1

    # Chat Vietnamese intent -> laptop wake trigger (offline zero-quota fallback)
    res_wake_chat = client.post("/event", json={"type": "chat", "message": "bật laptop giúp mình"})
    assert res_wake_chat.status_code == 200
    assert res_wake_chat.json()["pc_cmd"] == "wake"

    # Explicit PC action API + WebSocket broadcast + invalid command validation
    with client.websocket_connect("/ws") as ws:
        _ = ws.receive_json()
        res_pc = client.post("/api/pc/action", json={"cmd": "wake"})
        assert res_pc.status_code == 200
        assert res_pc.json()["cmd"] == "wake"
        ws_msg = ws.receive_json()
        assert ws_msg["cmd"] == "wake"

    res_bad = client.post("/api/pc/action", json={"cmd": "format_disk"})
    assert res_bad.status_code == 400

    # V4 Dual-Screen Aero-Core 12-Face Dodecahedron CAD + ECAD-MCAD STEP exports
    for cad_asset in (
        "/stl/holocore_shell.STEP",
        "/stl/holocore_shell.STL",
        "/stl/holocore_halo_ring.STEP",
        "/stl/holocore_halo_ring.STL",
        "/stl/holocore_battery_cover.STEP",
        "/stl/holocore_battery_cover.STL",
        "/stl/holocore_accents.STEP",
        "/stl/holocore_accents.STL",
        "/stl/holocore_base.STEP",
        "/stl/holocore_base.STL",
        "/stl/holocore_assembly.STEP",
    ):
        r = client.get(cad_asset)
        assert r.status_code == 200
        assert len(r.content) > 500
        if cad_asset.endswith(".STEP"):
            assert r.content.startswith(b"ISO-10303-21")

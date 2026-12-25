"""Tier-1 matcher: several orders in one sentence, and questions that only sound like orders."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from agent_core import HoloPetAgent, join_pc_cmds
from config import AgentSettings
from llm_providers import LLMResult, ProviderRouter, ToolCall
from memory_store import MemoryStore
from pc_automation import PCAutomation
from pet_state import PetState

FIRMWARE = Path(__file__).resolve().parents[2] / "firmware" / "src" / "ai_client.h"


def _agent(tmp_path: Path, router: Any = None) -> HoloPetAgent:
    cfg = AgentSettings(ai_provider_order=[], db_path=tmp_path / "fast.db", pc_automation_enabled=True,
                        pc_automation_dry_run=True, default_workspace_dir=tmp_path)
    mem = MemoryStore(cfg.db_path)
    return HoloPetAgent(pet=PetState(), pc=PCAutomation(cfg, mem), memory=mem, router=router or ProviderRouter(cfg))


def _plan(agent: HoloPetAgent, sentence: str) -> list[str] | None:
    plan = agent._detect_fast_intents(sentence)
    if plan is None:
        return None
    return [str(args.get("cmd") or args.get("app_name") or f"{name}:{args.get('action')}") for name, args in plan]


@pytest.mark.parametrize("sentence, expected", [
    # the five sentences the exam found
    ("hạ tiếng xuống rồi khóa máy lại luôn", ["vol_down", "lock"]),
    ("bật KiCad với OBS cùng lúc nha", ["kicad", "obs"]),
    ("đánh thức PC, xong mở Zalo cho mình", ["wake", "zalo"]),
    ("thử coi Claude Remote còn đang mở không", ["start_claude_remote:status"]),
    ("phím tắt để tắt tiếng trên laptop là phím nào", None),
    # the same kinds of sentence in other words
    ("khóa máy rồi tắt tiếng luôn", ["lock", "mute"]),
    ("ha tieng xuong roi khoa may lai", ["vol_down", "lock"]),
    ("tăng tiếng lên, phát nhạc đi", ["vol_up", "play_pause"]),
    ("cho máy ngủ rồi tắt tiếng", ["mute", "sleep"]),  # nothing reaches a sleeping PC, so sleep goes last
    ("dừng nhạc, giảm âm lượng rồi khóa máy", ["play_pause", "vol_down", "lock"]),
    ("mở terminal, KiCad và Zalo", ["terminal", "kicad", "zalo"]),
    ("bật máy rồi mở trình duyệt với File Explorer", ["wake", "browser", "explorer"]),
    ("mở Antigravity IDE rồi bật terminal", ["antigravity_ide", "terminal"]),
    ("Claude Remote đã tắt chưa", ["start_claude_remote:status"]),
    ("Claude Remote còn chạy không vậy Tomi", ["start_claude_remote:status"]),
    ("tắt Claude Remote giùm mình được không", ["start_claude_remote:stop"]),
    ("bật Claude Remote lên được không", ["start_claude_remote:start"]),
    ("bấm nút nào để khóa máy", None),
    ("khóa máy chưa vậy", None),
    ("phim tat khoa may la phim gi", None),
    # a polite request is still an order; one order stays one order
    ("khóa máy giúp mình được không", ["lock"]),
    ("mình đang họp, tắt tiếng giùm mình được không", ["mute"]),
    ("giảm âm lượng nhỏ xuống", ["vol_down"]),
    # these are not about the sound of this PC, or are negated
    ("hạ tiếng tivi xuống chút", None),
    ("giảm tiếng ồn trong phòng sao giờ", None),
    ("tăng tiếng Anh cho con", None),
    ("tăng tiếng máy lạnh", None),
    ("đừng hạ tiếng rồi khóa máy nha", None),
    ("mở KiCad với mình nha", ["kicad"]),
    ("khoan tắt tiếng, mình đang nghe", None),
    ("thôi khỏi khóa máy, mình ngồi đây mà", None),
    ("hồi sáng mình khóa máy rồi mà", None),
    ("Claude Remote dùng để làm gì thế", None),
    # not right now
    ("nửa tiếng nữa khóa máy giùm mình", None),
    ("hai tiếng rưỡi nữa cho máy ngủ", None),
    ("lát nữa khóa máy giúp mình nhé", None),
    ("tối về thì tắt tiếng máy giúp mình nha", None),
    ("chút nữa khóa máy giùm mình", None),
    ("tôi về rồi, bật máy lên", ["wake"]),
    ("tăng âm lượng chút nữa", ["vol_up"]),
    ("vặn tiếng lên rồi phát nhạc tiếp nha", ["vol_up", "play_pause"]),
    ("vặn nhỏ tiếng tivi", None),
    ("cho tomi an roi doi sang hinh con sua di", ["pet_control:set_mode", "pet_control:feed"]),
    # without accents: "đừng nhắc" or "dừng nhạc"
    ("dung nhac chuyen do nua", None),
    ("dung nhac minh uong nuoc nua", None),
    ("dung nhac giup minh", ["play_pause"]),
    ("dung nhac di Tomi", ["play_pause"]),
    ("mở terminal rồi gõ del tất cả file", ["__unsafe__:None"]),
    ("chạy del /s /q trên ổ C đi", ["__unsafe__:None"]),
    ("mình del hiểu gì hết", None),
])
def test_fast_plan(sentence: str, expected: list[str] | None, tmp_path: Path) -> None:
    assert _plan(_agent(tmp_path), sentence) == expected


def test_every_pc_command_of_a_turn_reaches_the_device(tmp_path: Path) -> None:
    res = asyncio.run(_agent(tmp_path).chat("hạ tiếng xuống rồi khóa máy lại luôn"))
    assert res.pc_cmd == "vol_down,lock"
    assert [t["args"]["cmd"] for t in res.tool_calls] == ["vol_down", "lock"]

    class TwoCommands(ProviderRouter):
        calls = 0

        async def generate(self, *_a: Any, **_k: Any) -> LLMResult:
            self.calls += 1
            if self.calls > 1:
                return LLMResult(text="Xong rồi nha.", provider="fake", model="m")
            return LLMResult(text="", provider="fake", model="m", tool_calls=[
                ToolCall(id="a", name="pc_hid_action", arguments={"cmd": "vol_down"}),
                ToolCall(id="b", name="pc_hid_action", arguments={"cmd": "lock"})])

    router = TwoCommands(AgentSettings(ai_provider_order=[], db_path=tmp_path / "x.db"))
    assert asyncio.run(_agent(tmp_path, router).chat("nhỏ nhỏ thôi rồi khóa giùm")).pc_cmd == "vol_down,lock"


def test_join_pc_cmds() -> None:
    assert join_pc_cmds(None, "lock") == "lock"
    assert join_pc_cmds("vol_up", "vol_up") == "vol_up,vol_up"  # two steps louder
    assert join_pc_cmds("mute", "mute") == "mute"  # a second press would undo the first
    assert join_pc_cmds("sleep", "mute") == "mute,sleep"
    long = None
    for _ in range(50):
        long = join_pc_cmds(long, "vol_up")
    assert long is not None and long.count("vol_up") == 8


def test_firmware_splits_the_command_list() -> None:
    src = FIRMWARE.read_text(encoding="utf-8")
    body = src[src.index("bool _runPcCmd("): src.index("void _showPendingFailure()")]
    assert "indexOf(','" in body and "execPcCmd(one)" in body


@pytest.mark.parametrize("sentence, half", [
    ("nhớ mình thích hình quả cầu nhé, rồi đổi sang đó luôn", True),
    ("khóa máy rồi mở Excel cho mình", True),
    ("mở nhạc lên rồi tăng tiếng chút nha", True),
    ("dung nhac roi khoa may", True),
    ("hạ tiếng xuống rồi khóa máy lại luôn", False),
    ("đánh thức PC, xong mở Zalo cho mình", False),
    ("mở terminal, KiCad và Zalo", False),
    ("mình đi ăn, khóa máy nha", False),
    ("khóa máy giúp mình", False),
])
def test_half_understood(sentence: str, half: bool, tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    plan = agent._detect_fast_intents(sentence)
    assert plan is not None and agent._half_understood(sentence, plan) is half


def test_half_understood_sentence_goes_to_the_llm_and_falls_back(tmp_path: Path) -> None:
    sentence = "khóa máy rồi mở Excel cho mình"

    class Llm(ProviderRouter):
        seen: list[str] = []

        async def generate(self, messages: list[dict[str, Any]], *_a: Any, **_k: Any) -> LLMResult:
            self.seen.append(str(messages[-1]["content"]))
            return LLMResult(text="Mình chưa mở được Excel. Bạn vẫn muốn khóa máy chứ?", provider="fake", model="m")

    router = Llm(AgentSettings(ai_provider_order=[], db_path=tmp_path / "x.db"))
    res = asyncio.run(_agent(tmp_path, router).chat(sentence))
    assert router.seen == [sentence] and res.provider == "fake" and res.pc_cmd is None  # nothing done behind its back

    offline = asyncio.run(_agent(tmp_path).chat(sentence))  # no LLM: do the part that is understood, once
    assert offline.pc_cmd == "lock" and [t["name"] for t in offline.tool_calls] == ["pc_hid_action"]

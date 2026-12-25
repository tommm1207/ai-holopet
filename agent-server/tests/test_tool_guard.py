"""The guard between a tool call and the PC: delays come from the user's words, "don't" and "later" are kept."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from agent_core import HoloPetAgent, _Utterance
from config import AgentSettings
from llm_providers import LLMResult, ProviderRouter, ToolCall
from memory_store import MemoryStore
from pc_automation import PCAutomation
from pet_state import PetState
from tool_guard import NOTE_DONT, NOTE_LATER, NOTE_WHEN, ToolGuard

DATASET = Path(__file__).resolve().parents[1] / "training" / "dataset_tomi_vi.jsonl"
CALLS: dict[str, tuple[str, dict[str, Any]]] = {
    "remote": ("start_claude_remote", {"action": "start"}),
    "feed": ("pet_control", {"action": "feed"}),
    **{c: ("pc_hid_action", {"cmd": c}) for c in ("wake", "lock", "sleep", "play_pause", "vol_up", "vol_down", "mute")},
    **{a: ("launch_app", {"app_name": a}) for a in ("terminal", "explorer", "browser", "kicad", "zalo", "obs")},
}
ACTIONS: list[tuple[str, list[str], list[str]]] = [  # sentence, calls that must run, calls that must be stopped
    ("khóa máy giúp mình nhé", ["lock"], []),
    ("mười lăm phút nữa khóa máy", [], ["lock"]),
    ("chừng hai chục phút nữa tắt tiếng giùm", [], ["mute"]),
    ("đợi mình lưu file rồi hãy khóa máy", [], ["lock"]),
    ("họp xong thì mở Zalo giúp mình", [], ["zalo"]),
    ("đừng mở KiCad, mở OBS thôi", ["obs"], ["kicad"]),
    ("KiCad thì đừng mở, bật terminal đi", ["terminal"], ["kicad"]),
    ("dung mo KiCad, mo OBS thoi", ["obs"], ["kicad"]),
    ("khóa máy đi, đừng tắt nhạc nha", ["lock"], ["play_pause"]),
    ("tắt tiếng đi cho khỏi ồn", ["mute"], []),
    ("khóa máy lại để đừng ai mở được", ["lock"], []),
    ("máy khoan nhà bên ồn quá, tắt tiếng đi", ["mute"], []),
    ("khoan, mở OBS trước đi", ["obs"], []),
    ("đừng quên khóa máy nha", ["lock"], []),
    ("mở nhạc đi, 2 tiếng nữa nhắc mình họp", ["play_pause"], []),
    ("giảm xuống chút đi, 2 tiếng nữa nhắc mình họp", ["vol_down"], []),
    ("khóa máy rồi lát nữa mở KiCad", ["lock"], ["kicad"]),
    ("lát nữa mở KiCad rồi bật OBS luôn", [], ["kicad", "obs"]),
    ("tối nay mình học khuya, mở KiCad đi", ["kicad"], []),
    ("chiều nay họp online nên mở Zalo giúp mình", ["zalo"], []),
    ("sáng mai 7 giờ mở nhạc cho mình", [], ["play_pause"]),
    ("cho máy ngủ lúc 11 giờ đêm nha", [], ["sleep"]),
    ("khóa máy, 5 phút nữa nhé", [], ["lock"]),
    ("khoi dong OBS len", ["obs"], []),
    ("dung nhac di", ["play_pause"], []),
    ("dung tat nhac nha", [], ["play_pause"]),
    ("không mở được KiCad, mở lại giúp mình", ["kicad"], []),
    ("mình không muốn tắt nhạc đâu", [], ["play_pause"]),
    ("bật Claude Remote đi, mình ra ngoài 2 tiếng", ["remote"], []),
    ("mai mới bật Claude Remote nha", [], ["remote"]),
    ("cho Tomi ăn đi, mười phút nữa nhắc mình tắt bếp", ["feed"], []),
    ("mình làm việc 3 tiếng rồi, phát nhạc đi", ["play_pause"], []),
    ("tăng âm lượng lên chút nữa", ["vol_up"], []),
    ("lúc nào mình ngủ thì tắt màn hình", [], ["sleep"]),
    ("máy lúc nào cũng ồn, giảm tiếng đi", ["vol_down"], []),
    ("thôi không cần mở trình duyệt nữa", [], ["browser"]),
    ("đừng khóa máy hay tắt màn hình nha", [], ["lock", "sleep"]),
    ("mình bận rồi, khỏi mở Zalo, khóa máy thôi", ["lock"], ["zalo"]),
    ("một lát nữa cho laptop ngủ", [], ["sleep"]),
    ("khi nào tải xong hãy tắt máy tính", [], ["sleep"]),
    ("mở File Explorer lên tìm file họp hôm qua", ["explorer"], []),
    ("mở Zalo nhắn khách sáng mai gặp", ["zalo"], []),
    ("10 phút nữa nhắc mình khóa máy", [], ["lock"]),
    ("đừng có mở cái gì hết", [], ["obs", "lock"]),
    ("ngủ đây, tắt màn hình giùm", ["sleep"], []),
    ("không cần Claude Remote nữa, bật KiCad lên", ["kicad"], []),
    ("cho may tinh thuc day di", ["wake"], []),  # "cho" typed without accents is not "chớ"
]
DELAYS: list[tuple[str, int | None]] = [  # sentence, delay of the reminder (None: the user has to say when)
    ("bốn mươi phút nữa nhắc mình tưới cây", 2400),
    ("nhắc mình uống thuốc sau hai tiếng mười lăm phút", 8100),
    ("1h30 nữa nhắc mình đi đón con", 5400),
    ("tiếng rưỡi nữa gọi mình dậy", 5400),
    ("nhắc mình sau 1 tiếng rưỡi uống thuốc", 5400),
    ("90p nữa nhắc mình nghỉ", 5400),
    ("nửa giờ nữa báo mình tắt bếp", 1800),
    ("1,5 tiếng nữa nhắc mình họp", 5400),
    ("sáu phút nữa nhắc mình lấy bánh", 360),
    ("sau sáu phút nhắc mình lấy bánh", 360),
    ("hẹn giờ 25 phút cho mình", 1500),
    ("hai ngày nữa nhắc mình đóng tiền điện", 172800),
    ("nhac minh hop sau hai muoi phut", 1200),
    ("ba muoi giay nua nhac minh tat bep", 30),
    ("nhắc mình gọi cho ba 10 phút nữa", 600),
    ("sau khoảng mười hai phút thì nhắc mình trở bánh", 720),
    ("một tiếng đồng hồ nữa nhắc mình uống nước", 3600),
    ("nhắc mình gọi Mai sau 20 phút", 1200),
    ("hai tiếng nữa là 8 giờ, nhắc mình đi học", 7200),
    ("8 giờ tối nhắc mình uống thuốc", None),
    ("nhắc mình sau 2 giờ chiều đi họp", None),
    ("thứ hai nhắc mình nộp bài", None),
    ("nhắc mình uống nước", None),
    ("lát nữa nhắc mình gọi mẹ", None),
    ("mỗi 30 phút nhắc mình uống nước", None),
    ("5-10 phút nữa nhắc mình tắt bếp", None),
    ("nhắc mình trước 15 phút khi họp", None),
    ("20 phút nữa mở Zalo", None),
    ("đừng nhắc mình nữa", None),
    ("vài phút nữa nhắc mình nha", None),
    ("lúc 9 giờ 15 phút nhắc mình họp", None),
    ("lat nua nhac minh goi me", None),
    ("lát nữa khoảng 15 phút nhắc mình kiểm tra mạch nha", 900),
    ("hẹn mình 35 phút nữa phơi đồ", 2100),
]


def _check(sentence: str, name: str, args: dict[str, Any], asked: str = "") -> Any:
    return ToolGuard(sentence, _Utterance, asked=asked).check([(name, args)])[0]


@pytest.mark.parametrize("sentence, run, stop", ACTIONS)
def test_actions_follow_dont_and_later(sentence: str, run: list[str], stop: list[str]) -> None:
    assert [k for k in run if _check(sentence, *CALLS[k]).note] == []
    assert [k for k in stop if not _check(sentence, *CALLS[k]).note] == []
    fast = HoloPetAgent.__new__(HoloPetAgent)._detect_fast_intents(sentence) or []
    assert [k for k in stop if CALLS[k] in fast] == []  # the matcher that runs before any LLM obeys too


@pytest.mark.parametrize("sentence, delay", DELAYS)
def test_reminder_delay_is_read_from_the_sentence(sentence: str, delay: int | None) -> None:
    item = _check(sentence, "set_reminder", {"title": "x", "delay_seconds": 77})
    assert (None if item.note else item.args["delay_seconds"]) == delay
    fast = HoloPetAgent.__new__(HoloPetAgent)._detect_fast_intents(sentence)
    assert fast is None or (fast[0][0] == "set_reminder" and fast[0][1]["delay_seconds"] == delay)


@pytest.mark.parametrize("asked, answer, delay", [
    ("nhắc mình uống nước", "10 phút", 600),
    ("nhắc mình uống nước", "mười lăm phút nữa", 900),
    ("15 phút nữa mở KiCad cho mình", "ừ đặt đi", 900),
    ("8 giờ tối nay nhắc mình xem đá banh", "hai tiếng rưỡi nữa", 9000),
    ("nhắc mình tắt bếp", "mai", None),
    ("hôm nay vui ghê", "mở nhạc đi", None),
])
def test_answer_to_tomis_question(asked: str, answer: str, delay: int | None) -> None:
    item = _check(answer, "set_reminder", {"title": "x", "delay_seconds": 77}, asked)
    assert (None if item.note else item.args["delay_seconds"]) == delay


def test_two_reminders_and_an_invented_title() -> None:
    guard = ToolGuard("5 phút nữa nhắc mình tắt bếp, 30 phút nữa nhắc mình đi tắm", _Utterance)
    got = guard.check([("set_reminder", {"title": "Tắt bếp", "delay_seconds": 300}),
                       ("set_reminder", {"title": "Đi tắm", "delay_seconds": 2400})])
    assert [(i.note, i.args["delay_seconds"]) for i in got] == [("", 300), ("", 1800)]
    item = _check("tám tiếng nữa gọi mình dậy nha", "set_reminder", {"title": "Uống nước", "delay_seconds": 2400})
    assert item.args == {"title": "Dậy", "delay_seconds": 28800}


def test_correct_calls_of_the_training_data_pass_unchanged() -> None:
    touched, seen = [], 0
    for line in DATASET.read_text(encoding="utf-8").splitlines():
        messages = json.loads(line)["messages"]
        for k, msg in enumerate(messages):
            if msg["role"] != "assistant" or not msg.get("tool_calls"):
                continue
            before = [m for m in messages[:k] if m["role"] in {"user", "assistant"}]
            said = [m["content"].split("Tin nhắn mới:\n")[-1] for m in before if m["role"] == "user"]
            question = len(said) > 1 and "?" in (before[-2].get("content") or "")
            calls = [(c["function"]["name"], c["function"]["arguments"]) for c in msg["tool_calls"]]
            calls = [(n, json.loads(a) if isinstance(a, str) else a) for n, a in calls]
            seen += len(calls)
            for call, item in zip(calls, ToolGuard(said[-1], _Utterance, asked=said[-2] if question else "").check(calls)):
                if item.note or (item.name, item.args) != call:
                    touched.append((said[-1], call, item.note))
    assert seen > 500 and touched == []


# ---------------------------------------------------------------------------
# Whole turns with a scripted LLM
# ---------------------------------------------------------------------------
class _Script(ProviderRouter):
    """Answers with the given steps: a list of calls, a text, or None (no provider answers)."""

    def __init__(self, cfg: AgentSettings, steps: list[Any]) -> None:
        super().__init__(cfg)
        self.steps, self.asked = list(steps), 0

    async def generate(self, *args: Any, **kwargs: Any) -> LLMResult | None:
        self.asked += 1
        step = self.steps.pop(0) if self.steps else None
        if step is None:
            return None
        if isinstance(step, str):
            return LLMResult(text=step, provider="fake", model="small")
        calls = [ToolCall(id=str(i), name=n, arguments=dict(a)) for i, (n, a) in enumerate(step)]
        return LLMResult(text="", provider="fake", model="small", tool_calls=calls)


def _turn(tmp_path: Path, sentence: str, steps: list[Any]) -> tuple[Any, HoloPetAgent]:
    cfg = AgentSettings(ai_provider_order=[], db_path=tmp_path / "guard.db", pc_automation_enabled=True,
                        pc_automation_dry_run=True, default_workspace_dir=tmp_path)
    mem = MemoryStore(cfg.db_path)
    agent = HoloPetAgent(pet=PetState(), pc=PCAutomation(cfg, mem), memory=mem, router=_Script(cfg, steps))
    return asyncio.run(agent.chat(sentence)), agent


def test_blocked_call_never_reaches_the_pc_and_the_user_is_told(tmp_path: Path) -> None:
    res, agent = _turn(tmp_path, "nửa tiếng nữa khóa máy giùm mình", [[CALLS["lock"]], "Mình khóa máy rồi nha."])
    assert res.pc_cmd is None and res.reply == NOTE_LATER  # not the model's "done"
    assert agent.router.asked == 1
    res, _ = _turn(tmp_path, "khỏi mở KiCad nha", [[CALLS["kicad"]], "Mở rồi nha."])
    assert res.reply == NOTE_DONT and all(t["result"].get("blocked") for t in res.tool_calls)


def test_allowed_part_runs_and_the_rest_is_reported(tmp_path: Path) -> None:
    res, _ = _turn(tmp_path, "khóa máy rồi lát nữa mở KiCad", [[CALLS["lock"], CALLS["kicad"]], "Xong hết rồi."])
    assert res.pc_cmd == "lock" and res.reply.endswith(NOTE_LATER)
    assert [t["name"] for t in res.tool_calls if not t["result"].get("skipped")] == ["pc_hid_action"]


def test_model_may_correct_itself_when_there_is_an_order_for_now(tmp_path: Path) -> None:
    res, _ = _turn(tmp_path, "đừng mở KiCad, tắt nhạc thôi", [[CALLS["kicad"]], [CALLS["play_pause"]], "Tắt nhạc rồi."])
    assert res.pc_cmd == "play_pause"


def test_reminder_is_stored_with_the_corrected_delay(tmp_path: Path) -> None:
    call = ("set_reminder", {"title": "Kiểm tra bản in", "delay_seconds": 1680})
    res, agent = _turn(tmp_path, "bốn tiếng rưỡi nữa nhắc mình kiểm tra bản in", [[call], "Ok nha."])
    row = agent.memory.list_reminders(status="pending")[0]
    assert abs(row["due_at"] - row["created_at"] - 16200) < 1 and res.reply == "Ok nha."
    res, agent = _turn(tmp_path / "b", "8 giờ tối nay nhắc mình xem đá banh", [[call]])
    assert res.reply == NOTE_WHEN and agent.memory.list_reminders(status="pending") == []


def test_repeated_call_runs_once(tmp_path: Path) -> None:
    say = "mình muốn quay clip, khởi động OBS cái"
    res, _ = _turn(tmp_path, say, [[CALLS["obs"], CALLS["obs"]], [CALLS["obs"]], "OBS lên rồi."])
    assert len([t for t in res.tool_calls if not t["result"].get("skipped")]) == 1
    res, _ = _turn(tmp_path, "loa bé quá, cho to hẳn lên", [[CALLS["vol_up"], CALLS["vol_up"]], "Rồi nha."])
    assert res.pc_cmd == "vol_up,vol_up"


@pytest.mark.parametrize("sentence", ["mười lăm phút nữa khóa máy", "đợi mình lưu bài rồi khóa máy"])
def test_without_any_llm_a_later_order_is_answered_not_run(tmp_path: Path, sentence: str) -> None:
    res, _ = _turn(tmp_path, sentence, [])
    assert res.pc_cmd is None and res.tool_calls == [] and res.reply == NOTE_LATER


def test_fast_reminder_reads_the_whole_length(tmp_path: Path) -> None:
    res, agent = _turn(tmp_path, "nhắc mình sau 1 tiếng 20 phút gọi khách", [])
    row = agent.memory.list_reminders(status="pending")[0]
    assert row["title"] == "gọi khách" and abs(row["due_at"] - row["created_at"] - 4800) < 1
    assert res.model == "tier1_intent"

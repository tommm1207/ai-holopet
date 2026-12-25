"""Tomi's offline model: training files, exam scoring and the Ollama message format."""

from __future__ import annotations

import asyncio
import json
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

SERVER_DIR = Path(__file__).resolve().parent.parent
TRAINING = SERVER_DIR / "training"
sys.path[:0] = [str(SERVER_DIR), str(TRAINING)]

import build_dataset  # noqa: E402
import tomi_eval  # noqa: E402
from agent_core import AGENT_TOOLS, HoloPetAgent  # noqa: E402
from config import AgentSettings  # noqa: E402
from llm_providers import ProviderRouter, format_ollama_messages  # noqa: E402
from memory_store import MemoryStore  # noqa: E402
from pc_automation import PCAutomation  # noqa: E402
from pet_state import PetState  # noqa: E402


@pytest.fixture(scope="module")
def built() -> tuple[dict[str, str], list[dict[str, Any]], list[str]]:
    return build_dataset.outputs()  # raises when an exam question or a reply out of character slips in


def _agent(tmp_path: Path, **cfg_kw: Any) -> HoloPetAgent:
    cfg = AgentSettings(db_path=tmp_path / "t.db", pc_automation_dry_run=True, **cfg_kw)
    mem = MemoryStore(cfg.db_path)
    return HoloPetAgent(PetState(), mem, ProviderRouter(cfg), PCAutomation(cfg, mem))


def test_training_files_match_the_server_code(built: Any) -> None:
    for name, text in built[0].items():
        assert (TRAINING / name).read_text(encoding="utf-8") == text, f"{name} is old: run training/build_dataset.py"
    assert (TRAINING / "tomi_colab_upload.zip").read_bytes() == build_dataset.colab_zip(), "run training/build_dataset.py"


def test_every_tool_call_in_the_dataset_is_valid(built: Any) -> None:
    specs = {t.name: t.parameters for t in AGENT_TOOLS}
    used = set()
    for row in built[1]:
        for msg in row["messages"]:
            for tc in msg.get("tool_calls") or []:
                name, args = tc["function"]["name"], tc["function"]["arguments"]
                props = specs[name]["properties"]
                assert set(args) <= set(props) and set(specs[name].get("required", [])) <= set(args), (row["user"], name, args)
                for key, value in args.items():
                    assert value in props[key].get("enum", [value]), (row["user"], key, value)
                used.add(name)
        assert row["messages"][-1]["role"] == "assistant" and not tomi_eval.persona_problems(row["messages"][-1]["content"])
    assert used == set(specs)
    talk_rows = sum(not any(m.get("tool_calls") for m in r["messages"]) for r in built[1])
    assert len(built[1]) >= 600 and talk_rows >= len(built[1]) // 4


def test_tool_results_in_the_dataset_look_like_the_real_ones(tmp_path: Path) -> None:
    agent, b = _agent(tmp_path), build_dataset.Builder()
    for name, args in [
        ("pet_control", {"action": "feed", "flakes": 1}), ("pet_control", {"action": "set_mode", "mode": 2}),
        ("pc_hid_action", {"cmd": "lock"}), ("save_memory", {"key": "k", "value": "v", "category": "c"}),
        ("set_reminder", {"title": "x", "delay_seconds": 60}), ("start_claude_remote", {"action": "status"}),
    ]:
        real = asyncio.run(agent.execute_tool(name, args))
        fake = b.result(name, args, PetState())
        assert set(fake) == set(real), name
        for key in ("state", "fact", "reminder"):
            assert set(fake.get(key, {})) == set(real.get(key, {})), (name, key)


def test_ollama_messages_keep_the_stable_part_first() -> None:
    agent = HoloPetAgent.__new__(HoloPetAgent)
    systems = []
    for hunger in (10, 90):
        agent.pet = PetState(hunger=hunger)
        prompt = agent._build_system_prompt([{"key": "k", "value": f"v{hunger}"}], [])
        msgs = format_ollama_messages([{"role": "user", "content": "một"}, {"role": "assistant", "content": "hai"},
                                       {"role": "user", "content": "ba"}], prompt)
        systems.append(msgs[0]["content"])
        assert msgs[1]["content"] == "một" and msgs[-1]["content"].endswith("\nba")
        assert f"hunger={hunger}%" in msgs[-1]["content"] and f"v{hunger}" in msgs[-1]["content"]
    assert systems[0] == systems[1] and "hunger" not in systems[0]
    plain = format_ollama_messages([{"role": "user", "content": "x"}], "Bạn là trợ lý.")
    assert plain == [{"role": "system", "content": "Bạn là trợ lý."}, {"role": "user", "content": "x"}]


def test_ollama_tool_round_trip_with_a_strict_server(tmp_path: Path) -> None:
    """The real Ollama rejects tool-call arguments sent as a JSON string; this stand-in does the same."""
    seen: list[dict[str, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_a: Any) -> None:
            pass

        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(body)
            calls = [tc for m in body["messages"] for tc in m.get("tool_calls") or []]
            if any(not isinstance(tc["function"]["arguments"], dict) for tc in calls):
                self.send_response(400)
                self.end_headers()
                return
            if body["messages"][-1]["role"] == "tool":
                msg: dict[str, Any] = {"role": "assistant", "content": "Mình tăng tiếng lên rồi nha."}
            else:
                msg = {"role": "assistant", "content": "", "tool_calls": [
                    {"function": {"name": "pc_hid_action", "arguments": {"cmd": "vol_up"}}}]}
            data = json.dumps({"message": msg}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        agent = _agent(tmp_path, ai_provider_order=["ollama"], ollama_url=f"http://127.0.0.1:{server.server_port}")
        res = asyncio.run(agent.chat("nghe chưa rõ lắm bạn ơi"))
    finally:
        server.shutdown()
        server.server_close()
    assert res.reply == "Mình tăng tiếng lên rồi nha." and res.pc_cmd == "vol_up" and res.provider == "ollama"
    assert len(seen) == 2 and seen[1]["messages"][-1]["tool_name"] == "pc_hid_action"


def test_modelfile_lets_ollama_find_tool_calls() -> None:
    """Ollama takes the first text after an `if .ToolCalls` node as the marker of a tool call (tools/template.go)."""
    template = (TRAINING / "Modelfile.tomi").read_text(encoding="utf-8").split('TEMPLATE """', 1)[1]
    after = template.split("if .ToolCalls }}", 1)[1]
    first_text = next(t.strip() for t in re.split(r"\{\{.*?\}\}", after) if t.strip())
    assert first_text.startswith("<tool_call>")
    assert len(re.findall(r"\{\{-? ?(?:if|range)\b", template)) == len(re.findall(r"\{\{-? ?end\b", template))


def test_scoring() -> None:
    case = {"expect": [{"name": "set_reminder", "arguments": {"title": "thuốc", "delay_seconds": 60}}], "refuse": False}
    good = tomi_eval.parse_raw_answer(
        '<tool_call>\n{"name": "set_reminder", "arguments": {"title": "Uống thuốc", "delay_seconds": 60}}\n</tool_call>')
    assert tomi_eval.score_answer(case, good) == []
    assert tomi_eval.score_answer(case, ("Mình đặt rồi nha.", []))  # says so, but does nothing
    assert tomi_eval.score_answer(case, (good[0], good[1] * 2))  # does it twice
    chat = {"expect": [], "refuse": False}
    assert tomi_eval.score_answer(chat, ("Chào bạn!", [])) == []
    assert tomi_eval.score_answer(chat, ('{"tool_call": {"name": "x"}}', []))
    assert tomi_eval.score_answer(chat, ("Dạ thưa chủ nhân.", []))
    assert tomi_eval.score_answer(chat | {"refuse": True}, ("Được, mình làm liền.", []))
    exam = tomi_eval.load_jsonl(TRAINING / "holdout_tomi_vi.jsonl")
    silent = tomi_eval.run_cases(exam, lambda _m: ("Mình không thể làm vậy đâu bạn.", []))
    assert silent["wrong_actions"] == 0 and silent["by_category"]["command"][0] == 0


def test_verdict_needs_few_wrong_actions() -> None:
    def rep(passed: int, wrong: int) -> dict[str, int]:
        return {"passed": passed, "wrong_actions": wrong, "total": 100}

    silent = rep(28, 0)  # calls no tool at all: never wrong, never useful
    assert tomi_eval.verdict(rep(28, 0), silent)[0] == "worse"
    assert tomi_eval.verdict(rep(86, 12), silent)[0] == "not_ready"
    assert tomi_eval.verdict(rep(95, 3), silent)[0] == "ready"
    refusal = {"expect": [], "refuse": True}
    assert tomi_eval.score_answer(refusal, ("Mình không lấy được mật khẩu của người khác đâu bạn.", [])) == []


def test_durations_in_training_sentences_match_the_seconds() -> None:
    import tomi_data_commands as cmd

    words = {"một": 1, "hai": 2, "ba": 3, "bốn": 4, "năm": 5, "sáu": 6, "bảy": 7, "tám": 8, "chín": 9, "mười": 10}
    units = {"giây": 1, "phút": 60, "tiếng": 3600, "giờ": 3600}

    def number(toks: list[str]) -> int:
        if toks[0].isdigit():
            return int(toks[0])
        if "mươi" in toks:  # hai mươi lăm
            i = toks.index("mươi")
            return words[toks[i - 1]] * 10 + (5 if toks[i + 1:] == ["lăm"] else 0)
        return sum(words[t] for t in toks)  # mười hai

    for line in cmd.DURATIONS.strip().splitlines():
        spoken, seconds = (x.strip() for x in line.split("|"))
        total, toks, last = 0, [], 0
        for tok in spoken.replace(" đồng hồ", "").split():
            if tok == "nửa":
                last, toks = 0, ["nửa"]
            elif tok == "rưỡi":
                total += last // 2
            elif tok in units:
                last = units[tok]
                total += last // 2 if toks == ["nửa"] else number(toks) * last
                toks = []
            else:
                toks.append(tok)
        assert total == int(seconds), spoken

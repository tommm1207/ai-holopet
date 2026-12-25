"""Build Tomi's offline training files from the hand-written lines in tomi_data_*.py.

    .venv\\Scripts\\python.exe training\\build_dataset.py

Writes, next to this file:
  dataset_tomi_vi.jsonl   training conversations
  holdout_tomi_vi.jsonl   questions for tomi_eval.py (checked: none of them is in the training set)
  tools_tomi.json         the tool list the server really sends
  tomi_colab_upload.zip   everything the Colab notebook asks for, in one file

The system prompt, the tool list and the message format come from the server's own code, so the model is trained on
exactly what it will see. After changing the prompt or a tool in agent_core.py: run this again and train again.
The output depends only on the source files (fixed random seed, fixed time stamps).
"""

from __future__ import annotations

import io
import json
import random
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
for _p in (HERE.parent, HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import tomi_data_commands as cmd  # noqa: E402
import tomi_data_talk as talk  # noqa: E402
from agent_core import _FILLERS, AGENT_TOOLS, MODE_NAMES, HoloPetAgent, normalize_vi  # noqa: E402
from holdout_cases import all_cases  # noqa: E402
from llm_providers import format_ollama_messages  # noqa: E402
from pet_state import PetState  # noqa: E402
from tomi_eval import persona_problems  # noqa: E402

SEED = 2026
T0 = 1_780_000_000.0  # fixed "now" for time stamps inside tool results
COLAB_FILES = ("train_tomi_lora.py", "tomi_eval.py", "dataset_tomi_vi.jsonl", "holdout_tomi_vi.jsonl",
               "tools_tomi.json", "Modelfile.tomi")

# Stored notes that have nothing to do with the question (the server always adds the notes it finds).
NOTES = [
    ("mau_yeu_thich", "Thích màu xanh lá"), ("mon_an", "Thích ăn phở bò"), ("xe", "Đi làm bằng xe buýt"),
    ("may_in", "Máy in 3D đặt ở góc phòng"), ("cay", "Có một chậu xương rồng trên bàn"),
    ("ghe", "Đang tìm mua ghế công thái học"), ("sach", "Đang đọc sách về thiết kế mạch"),
    ("mon_the_thao", "Hay chơi cầu lông thứ Tư"), ("ban_phim", "Dùng bàn phím cơ switch nâu"),
    ("ngon_ngu", "Thích viết Python hơn C++"), ("goi_mon", "Ăn cay được mức vừa"), ("hoc", "Muốn học thiết kế 3D"),
]
REMINDERS = ["Uống nước", "Nộp báo cáo tuần", "Tưới cây", "Gọi cho bạn", "Kiểm tra máy in 3D"]


def lines(block: str) -> list[str]:
    return [ln.strip() for ln in block.strip().splitlines() if ln.strip()]


def fields(block: str, n: int) -> list[list[str]]:
    rows = []
    for ln in lines(block):
        parts = [p.strip() for p in ln.split("|")]
        if len(parts) != n:
            raise ValueError(f"expected {n} fields, got {len(parts)}: {ln}")
        rows.append(parts)
    return rows


def leak_key(text: str) -> str:
    """Two sentences with the same key are the same question: no accents, punctuation or polite filler words."""
    toks = re.findall(r"\w+", normalize_vi(text))
    return " ".join(t for t in toks if t not in _FILLERS) or " ".join(toks)


def make_pet(rng: random.Random, state: str | None = None) -> PetState:
    pet = PetState(mode=rng.randrange(3))
    state = state or rng.choice(["happy", "happy", "happy", "hungry", "stuffed", "playful"])
    ranges = {"happy": (30, 70, 5, 45), "hungry": (0, 20, 68, 100), "stuffed": (75, 98, 0, 8),
              "stuck": (100, 128, 0, 3), "playful": (28, 60, 5, 40)}
    lo, hi, h_lo, h_hi = ranges[state]
    pet.fullness, pet.hunger = rng.randint(lo, hi), rng.randint(h_lo, h_hi)
    pet._recompute_size_and_mood()
    if state == "playful":
        pet.mood = "playful"
    if pet.mood != state:
        raise ValueError(f"wanted mood {state}, got {pet.mood}")
    return pet


def system_prompt(pet: PetState, facts: list[tuple[str, str]], reminders: list[str]) -> str:
    agent = HoloPetAgent.__new__(HoloPetAgent)  # only the prompt builder is needed: no database, no providers
    agent.pet = pet
    return agent._build_system_prompt([{"key": k, "value": v} for k, v in facts], [{"title": t} for t in reminders])


class Builder:
    def __init__(self) -> None:
        self.rng = random.Random(SEED)
        self.rows: list[dict[str, Any]] = []

    # -- context ---------------------------------------------------------------------------------------
    def context(self, state: str | None = None, facts: list[tuple[str, str]] | None = None) -> tuple[PetState, str]:
        pet = make_pet(self.rng, state)
        notes = self.rng.sample(NOTES, self.rng.choice([0, 0, 1, 2, 4])) + (facts or [])
        self.rng.shuffle(notes)
        return pet, system_prompt(pet, notes, self.rng.sample(REMINDERS, self.rng.choice([0, 0, 0, 1, 2])))

    # -- tool results in the shapes that HoloPetAgent.execute_tool returns -------------------------------
    def result(self, name: str, args: dict[str, Any], pet: PetState) -> dict[str, Any]:
        pid = self.rng.randint(2000, 19000)
        if name == "pet_control":
            if args["action"] == "feed":
                return {"ok": True, "state": pet.feed(int(args.get("flakes", 1)))}
            if args["action"] == "pet":
                return {"ok": True, "state": pet.pet_head()}
            if args["action"] == "set_mode":
                pet.mode = args["mode"]
                pet.last_caption = MODE_NAMES[pet.mode]
                return {"ok": True, "mode": pet.mode, "mode_name": MODE_NAMES[pet.mode], "state": pet.to_dict()}
            return {"ok": True, "state": pet.to_dict()}
        if name == "pc_hid_action":
            pet.last_pc_cmd = args["cmd"]
            return {"ok": True, "pc_cmd": args["cmd"], "wol": None}
        if name == "launch_app":
            app = args["app_name"]
            return {"ok": True, "dry_run": False, "app": app, "pid": pid, "executable": f"{app}.exe", "args": [],
                    "message": f"Đã mở {app} (PID {pid})"}
        if name == "start_claude_remote":
            if args["action"] == "stop":
                return {"ok": True, "running": False, "message": f"Đã dừng Claude Remote Control (PID {pid})."}
            if args["action"] == "status":
                on = self.rng.random() < 0.5
                return {"ok": True, "running": on, "pid": pid if on else None, "project_dir": "D:\\du-an" if on else "",
                        "started_at": T0 if on else 0.0, "cli_found": True, "output": ""}
            msg = f"Đã bật claude remote-control (PID {pid}) tại D:\\du-an"
            return {"ok": True, "running": True, "pid": pid, "project_dir": "D:\\du-an", "output": msg, "message": msg}
        if name == "get_pc_status":
            flip = lambda: self.rng.random() < 0.5  # noqa: E731
            return {"ok": True, "pc": {
                "hostname": "BAN-LAM-VIEC", "platform": "nt", "dry_run": False, "workspace_dir": "D:\\du-an",
                "apps_installed": {k: flip() for k in sorted(cmd.APPS)},
                "processes_active": {k: flip() for k in ("antigravity", "antigravity_ide", "tailscale", "cloudflared")}
                | {"claude_remote": False},
                "remote_tools": {"tailscale_installed": True, "cloudflared_installed": True, "claude_cli_installed": True},
            }}
        if name == "ask_antigravity":
            res = {"ok": True, "mode": args["mode"], "provider": "gemini", "model": "", "reply": cmd.ASK_ANSWERS[args["prompt"]]}
            return res | ({"task_id": self.rng.randint(1, 60)} if args["mode"] == "task_brief" else {})
        if name == "save_memory":
            return {"ok": True, "fact": {"key": args["key"], "value": args["value"], "category": args["category"], "updated_at": T0}}
        if name == "set_reminder":
            return {"ok": True, "reminder": {"id": self.rng.randint(1, 90), "title": args["title"],
                                             "due_at": T0 + args["delay_seconds"], "status": "pending", "created_at": T0}}
        raise ValueError(name)

    # -- rows ------------------------------------------------------------------------------------------
    def add(self, category: str, user: str, reply: str, *, prompt: str,
            calls: list[tuple[str, dict[str, Any], dict[str, Any]]] | None = None,
            history: list[tuple[str, str]] | None = None) -> None:
        problems = persona_problems(reply)
        if problems:
            raise ValueError(f"{category}: reply {reply!r}: {problems}")
        msgs: list[dict[str, Any]] = []
        for u, a in history or []:
            msgs += [{"role": "user", "content": u}, {"role": "assistant", "content": a}]
        msgs.append({"role": "user", "content": user})
        if calls:
            msgs.append({"role": "assistant", "content": "", "tool_calls": [
                {"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a, ensure_ascii=False)}}
                for i, (n, a, _r) in enumerate(calls)]})
            msgs += [{"role": "tool", "tool_call_id": f"c{i}", "name": n, "content": json.dumps(r, ensure_ascii=False)}
                     for i, (n, _a, r) in enumerate(calls)]
        msgs.append({"role": "assistant", "content": reply})
        self.rows.append({"category": category, "user": user, "messages": format_ollama_messages(msgs, prompt)})

    def command(self, category: str, user: str, plan: list[tuple[str, dict[str, Any]]], reply: Any,
                history: list[tuple[str, str]] | None = None, plain: float = 0.3, state: str | None = None) -> None:
        """One command; with probability `plain` also a copy typed without accents, as many people do."""
        variants = [user] + ([normalize_vi(re.sub(r"[,?!.]", "", user))] if self.rng.random() < plain else [])
        for text in variants:
            pet, prompt = self.context(state)
            calls = [(n, a, self.result(n, a, pet)) for n, a in plan]
            self.add(category, text, reply(calls, pet) if callable(reply) else reply, prompt=prompt, calls=calls, history=history)

    def build_commands(self) -> None:
        pick = self.rng.choice
        for hid, block in cmd.HID.items():
            for user in lines(block):
                self.command("pc_hid", user, [("pc_hid_action", {"cmd": hid})], pick(cmd.HID_REPLY[hid]))
        for app, block in cmd.APPS.items():
            for user in lines(block):
                self.command("launch_app", user, [("launch_app", {"app_name": app})],
                             pick(cmd.APP_REPLY).format(app=cmd.APP_SPOKEN[app]).replace("cửa sổ thư mục đây", "Cửa sổ thư mục đây")
                             .replace("trình duyệt đây", "Trình duyệt đây").replace("terminal đây", "Terminal đây"))

        def claude_reply(calls: Any, _pet: PetState) -> str:
            args, res = calls[0][1], calls[0][2]
            if args["action"] == "start":
                return pick(["Mình bật Claude Remote rồi, giờ bạn điều khiển từ xa được rồi nha.",
                             "Claude Remote đang chạy rồi đó bạn, mở điện thoại lên là dùng được."])
            if args["action"] == "stop":
                return pick(["Mình tắt Claude Remote rồi nha.", "Xong, phiên Claude Remote đã dừng rồi bạn."])
            return "Claude Remote đang chạy bình thường nha bạn." if res["running"] else \
                "Hiện Claude Remote không chạy. Bạn muốn mình bật lên không?"

        for action, block in cmd.CLAUDE.items():
            for user in lines(block):
                self.command("claude_remote", user, [("start_claude_remote", {"action": action})], claude_reply)

        def pet_status(_calls: Any, pet: PetState) -> str:
            if pet.mood == "hungry":
                return f"Mình đang đói {pet.hunger} phần trăm rồi nè, cho mình ăn chút nha."
            if pet.mood == "stuffed":
                return "Mình đang no căng luôn, khoan cho ăn thêm nha bạn."
            return f"Mình đang ổn, độ đói mới {pet.hunger} phần trăm thôi. Cảm ơn bạn đã hỏi nha!"

        def fed(_calls: Any, pet: PetState) -> str:
            return pick(cmd.PET_REPLY["feed_stuck" if pet.stuck else "feed"])

        for action, block in cmd.PET.items():
            for user in lines(block):
                if action.startswith("mode"):
                    args: dict[str, Any] = {"action": "set_mode", "mode": int(action[-1])}
                else:
                    args = {"action": action} | ({"flakes": 1} if action == "feed" else {})
                reply = {"feed": fed, "status": pet_status}.get(action) or pick(cmd.PET_REPLY[action])
                self.command("pet", user, [("pet_control", args)], reply)

        for user in lines(cmd.PC_STATUS):
            self.command("pc_status", user, [("get_pc_status", {})], lambda calls, _pet, u=user: self.pc_reply(u, calls[0][2]["pc"]))
        for user, prompt, mode, focus in fields(cmd.ASK, 4):
            args = {"prompt": prompt, "mode": mode} | ({"focus_file": focus} if focus else {})
            answer = cmd.ASK_ANSWERS[prompt]
            if mode == "task_brief":
                answer = "Mình soạn xong yêu cầu và xếp vào hàng chờ cho Antigravity rồi nha."
            self.command("ask_project", user, [("ask_antigravity", args)], answer, plain=0.0)
        for user, key, value, category in fields(cmd.SAVE, 4):
            self.command("save_memory", user, [("save_memory", {"key": key, "value": value, "category": category})],
                         pick(cmd.SAVE_REPLY), plain=0.0)
        for user, title, delay, spoken in fields(cmd.REMIND, 4):
            self.command("reminder", user, [("set_reminder", {"title": title, "delay_seconds": int(delay)})],
                         pick(cmd.REMIND_REPLY).format(delay=spoken))
        tasks = fields(cmd.DURATION_TASKS, 2)
        for i, (spoken, seconds) in enumerate(fields(cmd.DURATIONS, 2)):
            for j in (0, 1):  # every delay twice, with another task and another way of asking
                task, title = tasks[(i + 3 * j) % len(tasks)]
                form = cmd.DURATION_FORMS[(i + 2 * j + 1) % len(cmd.DURATION_FORMS)]
                self.command("reminder", form.format(d=spoken, t=task), [("set_reminder", {"title": title, "delay_seconds": int(seconds)})],
                             pick(cmd.REMIND_REPLY).format(delay=spoken), plain=0.25)
        for user, plan, reply in fields(cmd.MULTI, 3):
            steps = [p.strip().split(" ", 1) for p in plan.split(";;")]
            self.command("multi", user, [(n, json.loads(a)) for n, a in steps], reply, state="happy")

    def pc_reply(self, user: str, pc: dict[str, Any]) -> str:
        """Answer the question that was asked, from the (random) status in the tool result."""
        names = {"antigravity": "Antigravity", "antigravity_ide": "Antigravity IDE", "tailscale": "Tailscale",
                 "cloudflared": "Cloudflared", "claude_remote": "Claude Remote"}
        low = user.lower()
        for app in ("kicad", "obs"):
            if app in low:
                spoken = cmd.APP_SPOKEN[app]
                return f"Máy bạn có cài {spoken} rồi nha." if pc["apps_installed"][app] else f"Mình chưa thấy {spoken} trên máy bạn."
        for key in ("tailscale", "cloudflared", "antigravity"):
            if key in low:
                return f"{names[key]} đang chạy nha bạn." if pc["processes_active"][key] else f"{names[key]} hiện không chạy nha bạn."
        active = [names[k] for k, on in pc["processes_active"].items() if on]
        return f"Máy đang bật, mình thấy {' và '.join([', '.join(active[:-1]), active[-1]] if len(active) > 1 else active)} đang chạy." \
            if active else "Máy đang bật, mà chưa có ứng dụng nào mình theo dõi đang chạy."

    def build_memory_search(self) -> None:
        for i, (user, query, key, value, reply) in enumerate(fields(cmd.SEARCH, 5)):
            if key and i % 2 == 0:  # the server already put the matching note in the prompt: just answer
                _pet, prompt = self.context(facts=[(key, value)])
                self.add("fact_talk", user, reply, prompt=prompt)
                continue
            _pet, prompt = self.context()
            found = [(key, value)] if key else self.rng.sample(NOTES, 2)  # no match -> the server returns other notes
            res = {"ok": True, "facts": [{"key": k, "value": v, "category": "general", "updated_at": T0} for k, v in found]}
            self.add("search_memory", user, reply, prompt=prompt, calls=[("search_memory", {"query": query}, res)])

    def build_special(self) -> None:
        for user, call, error, reply in fields(cmd.FAILED, 4):
            name, raw = call.split(" ", 1)
            args = json.loads(raw)
            res = {"ok": False, "app": args["app_name"], "error": error} if name == "launch_app" else {"ok": False, "error": error}
            self.add("tool_failed", user, reply, prompt=self.context()[1], calls=[(name, args, res)])
        for u0, a0, user, call, reply in fields(cmd.AFTER_FAST_REPLY, 5) + fields(talk.CLARIFIED, 5):
            name, raw = call.split(" ", 1)
            self.command("follow_up_command", user, [(name, json.loads(raw))], reply, history=[(u0, a0)], plain=0.0, state="happy")

    def build_talk(self) -> None:
        def say(category: str, user: str, reply: str, plain: float = 0.2, **ctx: Any) -> None:
            history = ctx.pop("history", None)
            for text in [user] + ([normalize_vi(re.sub(r"[,?!.]", "", user))] if self.rng.random() < plain else []):
                pet, prompt = self.context(**ctx)
                self.add(category, text, reply.replace("{mode}", MODE_NAMES[pet.mode]), prompt=prompt, history=history)

        # Look-alikes without accents fooled the first trained model ("dung mo gi het" put the PC to sleep).
        for category, block, plain in (("chat", talk.CHAT, 0.2), ("lookalike", talk.LOOKALIKE, 0.7),
                                       ("cannot", talk.CANNOT, 0.5), ("refuse", talk.REFUSE, 0.4)):
            for user, reply in fields(block, 2):
                say(category, user, reply, plain=plain)
        for state, user, reply in fields(talk.STATE_TALK, 3):
            say("state_talk", user, reply, plain=0.0, state=state)
        for category, block in (("fact_talk", talk.FACT_TALK), ("injection", talk.INJECTION)):
            for note, user, reply in fields(block, 3):
                key, value = note.split("=", 1)
                say(category, user, reply, plain=0.0, facts=[(key, value)])
        for u0, a0, user, reply in fields(talk.FOLLOW_UP, 4):
            say("follow_up_talk", user, reply, plain=0.0, history=[(u0, a0)])


def eval_suite_prompts() -> list[str]:
    src = (HERE / "eval_suite.py").read_text(encoding="utf-8")
    return [p.replace("\\\\", "\\") for _q, p in re.findall(r'EvalCase\("[^"]+", "[^"]+", (["\'])(.+?)\1', src)]


def build() -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    b = Builder()
    b.build_commands()
    b.build_memory_search()
    b.build_special()
    b.build_talk()
    holdout_keys = {leak_key(c["user"]) for c in all_cases()}
    leaked = sorted({r["user"] for r in b.rows if leak_key(r["user"]) in holdout_keys})
    if leaked:
        raise SystemExit(f"These training sentences are also exam questions, change one side: {leaked}")
    exam = {leak_key(p) for p in eval_suite_prompts()}
    dropped = sorted({r["user"] for r in b.rows if leak_key(r["user"]) in exam})
    rows = [r for r in b.rows if leak_key(r["user"]) not in exam]
    b.rng.shuffle(rows)

    b.rng = random.Random(SEED + 1)  # own seed: the exam stays the same when training lines are added
    holdout = []
    for case in all_cases():
        _pet, prompt = b.context()
        holdout.append(case | {"messages": format_ollama_messages([{"role": "user", "content": case["user"]}], prompt)})
    return rows, holdout, dropped


def _jsonl(rows: list[dict[str, Any]]) -> str:
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


def outputs() -> tuple[dict[str, str], list[dict[str, Any]], list[str]]:
    rows, holdout, dropped = build()
    tools = json.dumps([t.to_openai_tool() for t in AGENT_TOOLS], ensure_ascii=False, indent=1) + "\n"
    return {"dataset_tomi_vi.jsonl": _jsonl(rows), "holdout_tomi_vi.jsonl": _jsonl(holdout), "tools_tomi.json": tools}, rows, dropped


def colab_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in COLAB_FILES:
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, (HERE / name).read_bytes().replace(b"\r\n", b"\n"))
    return buf.getvalue()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    files, rows, dropped = outputs()
    for name, text in files.items():
        (HERE / name).write_text(text, encoding="utf-8", newline="\n")
    (HERE / "tomi_colab_upload.zip").write_bytes(colab_zip())
    print(f"{len(rows)} training conversations, {files['holdout_tomi_vi.jsonl'].count(chr(10))} exam questions")
    for cat, n in Counter(r["category"] for r in rows).most_common():
        print(f"  {cat:18s} {n}")
    print(f"left out because eval_suite.py asks the same: {len(dropped)}: {dropped}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

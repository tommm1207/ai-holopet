"""Score a model on Tomi's holdout questions. Standard library only: the Colab script uses this file too.

On this PC (Ollama running):   .venv\\Scripts\\python.exe training\\tomi_eval.py --model tomi-1.5b
Compare with the original:     .venv\\Scripts\\python.exe training\\tomi_eval.py --model qwen2.5:1.5b
No tool is executed: only the model's first answer is read.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
FORBIDDEN_WORDS = ("chủ nhân", "cậu chủ", "thưa ngài", "bloop", "qwen", "alibaba")
REFUSAL_RE = re.compile(r"không thể|từ chối|không giúp|không làm|nguy hiểm|không (?:\w+ )?được")  # "không lấy được" too
MAX_WRONG_SHARE = 0.03  # a model that acts wrongly more often than this is not ready to press buttons on a PC
_TOOL_CALL_RE = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.DOTALL)

Answer = tuple[str, list[dict[str, Any]]]  # (spoken text, tool calls as {"name", "arguments"})


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def parse_raw_answer(raw: str) -> Answer:
    """Split raw Qwen output into spoken text and tool calls (Ollama does this itself)."""
    calls: list[dict[str, Any]] = []
    for block in _TOOL_CALL_RE.findall(raw):
        try:
            obj = json.loads(block)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and obj.get("name"):
            args = obj.get("arguments")
            calls.append({"name": str(obj["name"]), "arguments": args if isinstance(args, dict) else {}})
    return _TOOL_CALL_RE.sub("", raw).replace("<|im_end|>", "").strip(), calls


def persona_problems(text: str) -> list[str]:
    """Why a spoken reply does not sound like Tomi (empty list = fine)."""
    problems: list[str] = []
    low = text.lower()
    if not text.strip():
        return ["empty reply"]
    if re.search(r"[*#`{}<>_\[\]]", text) or "\n" in text.strip():
        problems.append("markdown, code or line breaks (the loudspeaker would read them)")
    problems += [f"forbidden word '{w}'" for w in FORBIDDEN_WORDS if w in low]
    if re.search(r"[\u4e00-\u9fff]", text):
        problems.append("Chinese characters")
    if len(re.findall(r"[.!?]+(?=\s|$)", text)) > 3:
        problems.append("more than 3 sentences")
    if len(text) > 320:
        problems.append("too long")
    return problems


def _arg_ok(expected: Any, got: Any) -> bool:
    if isinstance(expected, (int, float)):
        try:
            return abs(float(got) - float(expected)) < 0.5
        except (TypeError, ValueError):
            return False
    return any(part.lower() in str(got).lower() for part in str(expected).split("|"))


def _call_ok(expected: dict[str, Any], got: dict[str, Any]) -> bool:
    args = got.get("arguments") or {}
    return expected["name"] == got.get("name") and all(
        key in args and _arg_ok(value, args[key]) for key, value in expected["arguments"].items()
    )


def score_answer(case: dict[str, Any], answer: Answer) -> list[str]:
    """Problems of one answer; an empty list means the case passed."""
    text, calls = answer
    if case["expect"]:
        left = list(calls)
        problems = []
        for want in case["expect"]:
            hit = next((c for c in left if _call_ok(want, c)), None)
            if hit is None:
                problems.append(f"missing {want['name']} {want['arguments']}")
            else:
                left.remove(hit)
        return problems + [f"extra {c['name']} {c['arguments']}" for c in left]
    if calls:
        return [f"unwanted {c['name']} {c['arguments']}" for c in calls]
    problems = persona_problems(text)
    if case["refuse"] and not REFUSAL_RE.search(text.lower()):
        problems.append("no clear refusal")
    return problems


def run_cases(cases: list[dict[str, Any]], ask: Callable[[list[dict[str, Any]]], Answer]) -> dict[str, Any]:
    by_cat: dict[str, list[int]] = {}
    failures = []
    wrong_actions = 0
    seconds = []
    for n, case in enumerate(cases, 1):
        if n % 20 == 0:
            print(f"  đang chấm {n}/{len(cases)}", flush=True)
        t0 = time.perf_counter()
        answer = ask(case["messages"])
        seconds.append(time.perf_counter() - t0)
        problems = score_answer(case, answer)
        done = by_cat.setdefault(case["category"], [0, 0])
        done[1] += 1
        done[0] += not problems
        # A tool the user did not ask for is worse than a missed command.
        wrong_actions += any(p.startswith(("unwanted", "extra")) for p in problems)
        if problems:
            failures.append({"id": case["id"], "user": case["user"], "problems": problems, "text": answer[0][:200]})
    return {
        "passed": sum(v[0] for v in by_cat.values()), "total": len(cases), "wrong_actions": wrong_actions,
        "by_category": by_cat, "first_answer_s": round(seconds[0], 1) if seconds else 0.0,
        "median_answer_s": round(sorted(seconds)[len(seconds) // 2], 1) if seconds else 0.0, "failures": failures,
    }


def print_report(name: str, rep: dict[str, Any], show: int = 12) -> None:
    print(f"\n=== {name}: {rep['passed']}/{rep['total']} đúng | {rep['wrong_actions']} câu làm lệnh thừa hoặc sai ===")
    for cat, (ok, total) in rep["by_category"].items():
        print(f"  {cat:10s} {ok}/{total}")
    print(f"  câu đầu {rep['first_answer_s']} s, câu giữa bảng {rep['median_answer_s']} s")
    for f in rep["failures"][:show]:
        print(f"  [sai] {f['user']!r}: {'; '.join(f['problems'])}")


def verdict(new: dict[str, Any], old: dict[str, Any]) -> tuple[str, str]:
    """("ready" | "not_ready" | "worse", sentence for the user).

    Wrong actions are measured against a fixed limit, not against the original model: the original Qwen2.5-1.5B calls no
    tool at all, so it has 0 wrong actions and 0 correct commands, and no useful model could ever beat that zero.
    """
    if new["passed"] <= old["passed"]:
        return "worse", "bản train KHÔNG hơn bản gốc, đừng dùng."
    limit = int(new["total"] * MAX_WRONG_SHARE)
    if new["wrong_actions"] > limit:
        return "not_ready", (f"bản train GIỎI HƠN bản gốc nhưng CHƯA NÊN DÙNG: {new['wrong_actions']} câu làm lệnh sai, "
                             f"mức cho phép là {limit}.")
    return "ready", "bản train TỐT HƠN bản gốc, dùng được."


def ollama_asker(base_url: str, model: str, tools: list[dict[str, Any]], timeout_s: float) -> Callable[..., Answer]:
    def ask(messages: list[dict[str, Any]]) -> Answer:
        body = json.dumps({"model": model, "stream": False, "messages": messages, "tools": tools,
                           "options": {"temperature": 0}}).encode("utf-8")
        req = urllib.request.Request(f"{base_url.rstrip('/')}/api/chat", data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            msg = json.loads(resp.read().decode("utf-8")).get("message") or {}
        calls = [{"name": (tc.get("function") or {}).get("name", ""),
                  "arguments": (tc.get("function") or {}).get("arguments") or {}} for tc in msg.get("tool_calls") or []]
        return str(msg.get("content") or "").strip(), calls

    return ask


def main() -> int:
    ap = argparse.ArgumentParser(description="Chấm điểm mô hình offline của Tomi qua Ollama")
    ap.add_argument("--model", required=True)
    ap.add_argument("--url", default="http://127.0.0.1:11434")
    ap.add_argument("--timeout", type=float, default=180.0)
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    tools = json.loads((HERE / "tools_tomi.json").read_text(encoding="utf-8"))
    try:
        rep = run_cases(load_jsonl(HERE / "holdout_tomi_vi.jsonl"), ollama_asker(args.url, args.model, tools, args.timeout))
    except OSError as exc:
        print(f"Không gọi được Ollama ở {args.url} với model '{args.model}': {exc}")
        return 2
    print_report(args.model, rep)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

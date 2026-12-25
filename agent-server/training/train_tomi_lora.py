"""Train Tomi's offline model on a Colab GPU (called by train_tomi_colab.ipynb; it does not run on the laptop).

    python train_tomi_lora.py --size 1.5b

1. scores the original Qwen2.5 on the exam questions, 2. trains a LoRA on dataset_tomi_vi.jsonl, 3. scores again and
says whether the result is better, 4. writes tomi-<size>.zip with the GGUF file and its Modelfile for Ollama.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import zipfile
from pathlib import Path
from typing import Any

from tomi_eval import load_jsonl, parse_raw_answer, print_report, run_cases, verdict

BASE_MODELS = {
    "1.5b": "unsloth/Qwen2.5-1.5B-Instruct-bnb-4bit",  # Apache 2.0
    "3b": "unsloth/Qwen2.5-3B-Instruct-bnb-4bit",  # Qwen Research licence: not for commercial use
}
MAX_TOKENS = 4096  # same as num_ctx in Modelfile.tomi


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", choices=sorted(BASE_MODELS), default="1.5b")
    ap.add_argument("--epochs", type=float, default=2.0)
    args = ap.parse_args()

    from unsloth import FastLanguageModel  # must be imported before trl / transformers  # isort: skip
    import torch
    from datasets import Dataset
    from trl import SFTConfig, SFTTrainer
    from unsloth.chat_templates import train_on_responses_only

    if not torch.cuda.is_available():
        raise SystemExit("Chưa có GPU: trong Colab chọn Runtime > Change runtime type > T4 GPU rồi chạy lại.")

    here = Path(__file__).resolve().parent
    rows = load_jsonl(here / "dataset_tomi_vi.jsonl")
    exam = load_jsonl(here / "holdout_tomi_vi.jsonl")
    tools = json.loads((here / "tools_tomi.json").read_text(encoding="utf-8"))

    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=BASE_MODELS[args.size], max_seq_length=MAX_TOKENS, dtype=None, load_in_4bit=True
    )

    def render(messages: list[dict[str, Any]], for_answer: bool) -> str:
        return tokenizer.apply_chat_template(messages, tools=tools, tokenize=False, add_generation_prompt=for_answer)

    def ask(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
        inputs = tokenizer(render(messages, True), return_tensors="pt", add_special_tokens=False).to("cuda")
        with torch.no_grad():
            out = model.generate(**inputs, max_new_tokens=200, do_sample=False, use_cache=True)
        return parse_raw_answer(tokenizer.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True))

    FastLanguageModel.for_inference(model)
    before = run_cases(exam, ask)
    print_report(f"Qwen2.5-{args.size} gốc", before, show=5)

    model = FastLanguageModel.get_peft_model(
        model,
        r=16,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
        lora_alpha=16,
        lora_dropout=0,
        bias="none",
        use_gradient_checkpointing="unsloth",
        random_state=2026,
    )
    FastLanguageModel.for_training(model)

    # Rendered to plain text first: a Dataset of nested tool arguments would fill every missing key with None.
    texts = [render(r["messages"], False) for r in rows]
    longest = max(len(tokenizer(t, add_special_tokens=False)["input_ids"]) for t in texts)
    print(f"{len(texts)} mẫu, mẫu dài nhất {longest} token")
    if longest > MAX_TOKENS:
        raise SystemExit(f"Mẫu dài {longest} token, vượt {MAX_TOKENS}: phần trả lời sẽ bị cắt mất.")

    trainer = SFTTrainer(
        model=model,
        tokenizer=tokenizer,
        train_dataset=Dataset.from_dict({"text": texts}),
        dataset_text_field="text",
        max_seq_length=MAX_TOKENS,
        packing=False,
        args=SFTConfig(
            per_device_train_batch_size=2,
            gradient_accumulation_steps=4,
            warmup_steps=10,
            num_train_epochs=args.epochs,
            learning_rate=2e-4,
            weight_decay=0.01,
            lr_scheduler_type="linear",
            optim="adamw_8bit",
            logging_steps=10,
            save_strategy="no",
            seed=2026,
            output_dir="outputs_tomi",
            report_to="none",
        ),
    )
    # Learn only Tomi's own words and tool calls, not the prompt, the user's text or the tool results.
    trainer = train_on_responses_only(
        trainer, instruction_part="<|im_start|>user\n", response_part="<|im_start|>assistant\n"
    )
    trainer.train()
    model.save_pretrained(f"tomi-{args.size}-lora")  # kept in case the export below fails
    tokenizer.save_pretrained(f"tomi-{args.size}-lora")

    FastLanguageModel.for_inference(model)
    after = run_cases(exam, ask)
    print_report(f"Tomi-{args.size} đã train", after)
    result, sentence = verdict(after, before)
    print("\nKẾT LUẬN:", sentence)
    result_file = Path(f"ket_qua_tomi-{args.size}.json")
    result_file.write_text(json.dumps({"verdict": result, "before": before, "after": after}, ensure_ascii=False, indent=1), encoding="utf-8")

    gguf_name = f"tomi-{args.size}-q4_k_m.gguf"
    model.save_pretrained_gguf(f"tomi-{args.size}-gguf", tokenizer, quantization_method="q4_k_m")
    # The output folder differs between Unsloth versions, so look for the file itself.
    found = [p for p in Path.cwd().rglob("*.gguf") if "q4_k_m" in p.name.lower() and p.name != gguf_name]
    if not found:
        raise SystemExit("Không thấy file GGUF. Bản LoRA vẫn còn trong thư mục tomi-*-lora.")
    shutil.move(str(max(found, key=lambda p: p.stat().st_mtime)), gguf_name)
    modelfile = re.sub(r"(?m)^FROM .*$", f"FROM ./{gguf_name}", (here / "Modelfile.tomi").read_text(encoding="utf-8"))
    with zipfile.ZipFile(f"tomi-{args.size}.zip", "w", zipfile.ZIP_STORED) as zf:
        zf.write(gguf_name)
        zf.writestr("Modelfile.tomi", modelfile)
        zf.write(result_file)
    print(f"Xong: tải file tomi-{args.size}.zip về máy.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

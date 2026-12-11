"""Training script run as subprocess by FinetuneWorker.
Outputs PROGRESS:percent:message lines for the parent to parse."""
from __future__ import annotations

import json
import sys
from pathlib import Path


def main():
    if len(sys.argv) < 2:
        print("Usage: _finetune_script.py <config.json>", file=sys.stderr)
        sys.exit(1)

    config = json.loads(Path(sys.argv[1]).read_text())
    base_model = config["base_model"]
    dataset_path = Path(config["dataset_path"])
    output_dir = Path(config["output_dir"])
    lora_rank = config["lora_rank"]
    lora_alpha = config["lora_alpha"]
    epochs = config["epochs"]
    lr = config["learning_rate"]
    batch_size = config["batch_size"]
    max_seq_len = config["max_seq_len"]

    print(f"PROGRESS:5:Loading base model {base_model}…", flush=True)

    import torch
    from transformers import (  # type: ignore
        AutoTokenizer, AutoModelForCausalLM, TrainingArguments, Trainer, TrainerCallback,
    )
    from peft import LoraConfig, get_peft_model, TaskType  # type: ignore
    from datasets import Dataset  # type: ignore

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"PROGRESS:10:Using device: {device}", flush=True)

    tokenizer = AutoTokenizer.from_pretrained(base_model, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    print("PROGRESS:20:Loading model weights…", flush=True)
    model = AutoModelForCausalLM.from_pretrained(
        base_model,
        torch_dtype=torch.float16 if device == "cuda" else torch.float32,
        trust_remote_code=True,
        low_cpu_mem_usage=True,
    )

    lora_config = LoraConfig(
        task_type=TaskType.CAUSAL_LM,
        r=lora_rank,
        lora_alpha=lora_alpha,
        lora_dropout=0.05,
        bias="none",
        target_modules=["q_proj", "v_proj"],
    )
    model = get_peft_model(model, lora_config)
    model.print_trainable_parameters()

    print("PROGRESS:30:Loading dataset…", flush=True)
    records = []
    with open(dataset_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))

    def format_sample(sample):
        instruction = sample.get("instruction", "")
        output = sample.get("output", "")
        text = f"### Instruction:\n{instruction}\n\n### Response:\n{output}{tokenizer.eos_token}"
        return tokenizer(text, truncation=True, max_length=max_seq_len, padding="max_length")

    dataset = Dataset.from_list(records)
    dataset = dataset.map(format_sample, remove_columns=dataset.column_names)
    dataset = dataset.map(lambda x: {"labels": x["input_ids"]})

    output_dir.mkdir(parents=True, exist_ok=True)

    class _ProgressCB(TrainerCallback):
        def on_log(self, args, state, control, logs=None, **kwargs):
            if logs and state.max_steps > 0:
                pct = 30 + int(65 * state.global_step / state.max_steps)
                loss = logs.get("loss", 0)
                print(f"PROGRESS:{pct}:Step {state.global_step}/{state.max_steps} — loss {loss:.4f}", flush=True)

    training_args = TrainingArguments(
        output_dir=str(output_dir / "checkpoints"),
        num_train_epochs=epochs,
        per_device_train_batch_size=batch_size,
        learning_rate=lr,
        fp16=device == "cuda",
        logging_steps=5,
        save_steps=100,
        save_total_limit=2,
        report_to="none",
        dataloader_num_workers=0,
    )

    trainer = Trainer(
        model=model,
        args=training_args,
        train_dataset=dataset,
        callbacks=[_ProgressCB()],
    )

    print(f"PROGRESS:35:Training started — {len(records)} samples, {epochs} epochs…", flush=True)
    trainer.train()

    print("PROGRESS:95:Saving LoRA adapter…", flush=True)
    model.save_pretrained(str(output_dir / "adapter"))
    tokenizer.save_pretrained(str(output_dir / "adapter"))
    print(f"PROGRESS:100:Training complete! Adapter saved to {output_dir}/adapter", flush=True)


if __name__ == "__main__":
    main()

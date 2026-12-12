"""LoRA fine-tuning manager — trains LoRA adapters on user data using transformers+peft."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Signal, QThread

_REQUIRED_PACKAGES = ["torch", "transformers", "peft", "accelerate", "datasets"]


def check_dependencies() -> tuple[bool, list[str]]:
    """Return (all_available, missing_packages)."""
    missing = []
    for pkg in _REQUIRED_PACKAGES:
        try:
            __import__(pkg)
        except ImportError:
            missing.append(pkg)
    return len(missing) == 0, missing


def install_dependencies() -> subprocess.CompletedProcess:
    """Install training dependencies. Returns subprocess result."""
    return subprocess.run(
        [sys.executable, "-m", "pip", "install"] + _REQUIRED_PACKAGES,
        capture_output=True, text=True,
    )


class DatasetBuilder:
    """Converts user documents to instruction-following JSONL training format."""

    SUPPORTED = {".txt", ".md", ".py", ".js", ".ts", ".json", ".yaml", ".yml",
                 ".html", ".css", ".sql", ".rst", ".csv"}

    def __init__(self, output_path: Path):
        self._output = output_path

    def build_from_folder(self, folder: Path, instruction: str = "") -> int:
        """Build dataset from all supported files in folder. Returns sample count."""
        samples = []
        default_instruction = instruction or "Continue the following text naturally:"
        for file in folder.rglob("*"):
            if file.suffix.lower() not in self.SUPPORTED:
                continue
            try:
                content = file.read_text(encoding="utf-8", errors="replace").strip()
            except Exception:
                continue
            if len(content) < 50:
                continue
            words = content.split()
            chunk_size = 400
            for i in range(0, len(words), chunk_size):
                chunk = " ".join(words[i:i + chunk_size])
                samples.append({
                    "instruction": default_instruction,
                    "input": "",
                    "output": chunk,
                })
        self._output.parent.mkdir(parents=True, exist_ok=True)
        with open(self._output, "w", encoding="utf-8") as f:
            for s in samples:
                f.write(json.dumps(s) + "\n")
        return len(samples)

    def build_from_conversations(self, conversations: list[dict]) -> int:
        """Build dataset from Nexus conversation history."""
        samples = []
        for conv in conversations:
            messages: list[dict] = []
            for branch_msgs in conv.get("messages_by_branch", {}).values():
                messages = [m for m in branch_msgs if m.get("role") in ("user", "assistant")]
                break
            for i in range(0, len(messages) - 1, 2):
                if messages[i].get("role") == "user" and messages[i + 1].get("role") == "assistant":
                    user_text = messages[i].get("content", "")
                    asst_text = messages[i + 1].get("content", "")
                    if isinstance(user_text, str) and isinstance(asst_text, str):
                        samples.append({
                            "instruction": user_text,
                            "input": "",
                            "output": asst_text,
                        })
        self._output.parent.mkdir(parents=True, exist_ok=True)
        with open(self._output, "w", encoding="utf-8") as f:
            for s in samples:
                f.write(json.dumps(s) + "\n")
        return len(samples)


class FinetuneConfig:
    def __init__(self, base_model: str, dataset_path: Path, output_dir: Path,
                 lora_rank: int = 16, lora_alpha: int = 32,
                 epochs: int = 3, learning_rate: float = 2e-4,
                 batch_size: int = 4, max_seq_len: int = 512):
        self.base_model = base_model
        self.dataset_path = dataset_path
        self.output_dir = output_dir
        self.lora_rank = lora_rank
        self.lora_alpha = lora_alpha
        self.epochs = epochs
        self.learning_rate = learning_rate
        self.batch_size = batch_size
        self.max_seq_len = max_seq_len

    def to_dict(self) -> dict:
        return {
            "base_model": self.base_model,
            "dataset_path": str(self.dataset_path),
            "output_dir": str(self.output_dir),
            "lora_rank": self.lora_rank,
            "lora_alpha": self.lora_alpha,
            "epochs": self.epochs,
            "learning_rate": self.learning_rate,
            "batch_size": self.batch_size,
            "max_seq_len": self.max_seq_len,
        }


class FinetuneWorker(QThread):
    """Runs fine-tuning in a subprocess, parses PROGRESS: lines from stdout."""

    progress = Signal(int, str)      # percent, status message
    log_line = Signal(str)           # raw log output
    finished = Signal(bool, str)     # success, output_path or error message
    dep_check_done = Signal(bool, list)  # available, missing

    def __init__(self, config: FinetuneConfig, parent=None):
        super().__init__(parent)
        self._config = config
        self._stop = False
        self._proc = None

    def stop(self):
        self._stop = True
        if self._proc:
            self._proc.terminate()

    def run(self):
        available, missing = check_dependencies()
        self.dep_check_done.emit(available, missing)
        if not available:
            self.finished.emit(False, f"Missing packages: {', '.join(missing)}")
            return

        self.progress.emit(5, "Preparing training script…")
        script_path = Path(__file__).parent / "_finetune_script.py"
        config_path = self._config.output_dir / "finetune_config.json"
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps(self._config.to_dict(), indent=2))

        self.progress.emit(10, "Starting training…")
        self._proc = subprocess.Popen(
            [sys.executable, str(script_path), str(config_path)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1,
        )

        for line in self._proc.stdout:
            if self._stop:
                break
            line = line.rstrip()
            self.log_line.emit(line)
            if line.startswith("PROGRESS:"):
                parts = line.split(":", 2)
                if len(parts) == 3:
                    try:
                        self.progress.emit(int(parts[1]), parts[2])
                    except ValueError:
                        pass

        self._proc.wait()
        if self._proc.returncode == 0:
            try:
                from backend.adapter_vault import encrypt_adapter_dir
                n = encrypt_adapter_dir(self._config.output_dir)
                if n:
                    self.log_line.emit(f"Encrypted {n} adapter file(s) at rest.")
            except Exception as e:
                self.log_line.emit(f"Warning: could not encrypt adapter: {e}")
            self.finished.emit(True, str(self._config.output_dir))
        else:
            self.finished.emit(False, "Training failed — check logs above")

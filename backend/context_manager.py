import io
import os
import uuid
from pathlib import Path
from typing import Optional

_KV_MAGIC = b"NXKVNPZ1"


class ContextManager:
    def __init__(self, base_dir: Optional[str] = None):
        if base_dir is None:
            base_dir = str(Path.home() / ".nexus" / "kvcache")
        self.kv_dir = Path(base_dir)
        self.kv_dir.mkdir(parents=True, exist_ok=True)

    # KV cache persistence

    def save_kv(self, model_manager, conv_id: str, branch: str = "main"):
        state = model_manager.save_state()
        if state:
            path = self.kv_dir / f"{conv_id}_{branch}.bin"
            if isinstance(state, (bytes, bytearray, memoryview)):
                payload = bytes(state)
            elif hasattr(state, "llama_state") and hasattr(state, "input_ids"):
                import numpy as np

                buf = io.BytesIO()
                np.savez(
                    buf,
                    input_ids=state.input_ids,
                    scores=state.scores,
                    n_tokens=np.array([int(state.n_tokens)], dtype=np.int64),
                    llama_state=np.frombuffer(state.llama_state, dtype=np.uint8),
                    llama_state_size=np.array([int(state.llama_state_size)], dtype=np.int64),
                    seed=np.array([int(state.seed)], dtype=np.int64),
                )
                payload = _KV_MAGIC + buf.getvalue()
            else:
                raise TypeError(f"Unsupported KV state type: {type(state).__name__}")
            path.write_bytes(payload)
        model_manager.reset_kv()

    def load_kv(self, model_manager, conv_id: str, branch: str = "main") -> bool:
        path = self.kv_dir / f"{conv_id}_{branch}.bin"
        if not path.exists():
            return False
        raw = path.read_bytes()
        if raw.startswith(_KV_MAGIC):
            import numpy as np
            from llama_cpp import LlamaState

            buf = io.BytesIO(raw[len(_KV_MAGIC) :])
            with np.load(buf, allow_pickle=False) as npz:
                state = LlamaState(
                    input_ids=npz["input_ids"],
                    scores=npz["scores"],
                    n_tokens=int(npz["n_tokens"][0]),
                    llama_state=npz["llama_state"].tobytes(),
                    llama_state_size=int(npz["llama_state_size"][0]),
                    seed=int(npz["seed"][0]),
                )
        else:
            state = raw
        model_manager.load_state(state)
        return True

    def kv_exists(self, conv_id: str, branch: str = "main") -> bool:
        return (self.kv_dir / f"{conv_id}_{branch}.bin").exists()

    def delete_kv(self, conv_id: str, branch: Optional[str] = None):
        if branch:
            p = self.kv_dir / f"{conv_id}_{branch}.bin"
            if p.exists():
                p.unlink()
        else:
            for p in self.kv_dir.glob(f"{conv_id}_*.bin"):
                p.unlink()

    def kv_disk_usage_mb(self) -> float:
        total = sum(p.stat().st_size for p in self.kv_dir.glob("*.bin"))
        return round(total / (1024 * 1024), 1)

    def clear_all_kv(self):
        for p in self.kv_dir.glob("*.bin"):
            p.unlink()

    # Branch management

    def create_branch(self, conv: dict, name: str, fork_at_index: int) -> str:
        branch_id = str(uuid.uuid4())[:8]
        current = conv.get("current_branch", "main")
        current_messages = self.get_branch_messages(conv, current)
        forked = current_messages[:fork_at_index]

        if "branches" not in conv:
            conv["branches"] = {}
        if "messages_by_branch" not in conv:
            conv["messages_by_branch"] = {}

        conv["branches"][branch_id] = {
            "name": name,
            "fork_at": fork_at_index,
            "parent": current,
        }
        conv["messages_by_branch"][branch_id] = [dict(m) for m in forked]
        return branch_id

    def switch_branch(self, conv: dict, branch_id: str):
        if branch_id in conv.get("branches", {}):
            conv["current_branch"] = branch_id
            conv["messages"] = conv.get("messages_by_branch", {}).get(branch_id, [])

    def get_branch_messages(self, conv: dict, branch_id: Optional[str] = None) -> list:
        if branch_id is None:
            branch_id = conv.get("current_branch", "main")
        return conv.get("messages_by_branch", {}).get(branch_id, conv.get("messages", []))

    def set_branch_messages(self, conv: dict, messages: list, branch_id: Optional[str] = None):
        if branch_id is None:
            branch_id = conv.get("current_branch", "main")
        if "messages_by_branch" not in conv:
            conv["messages_by_branch"] = {}
        conv["messages_by_branch"][branch_id] = messages
        conv["messages"] = messages

    def delete_branch(self, conv: dict, branch_id: str):
        if branch_id == "main":
            return
        conv.get("branches", {}).pop(branch_id, None)
        conv.get("messages_by_branch", {}).pop(branch_id, None)
        if conv.get("current_branch") == branch_id:
            conv["current_branch"] = "main"
            conv["messages"] = conv.get("messages_by_branch", {}).get("main", [])
        conv_id = conv.get("id", "")
        if conv_id:
            self.delete_kv(conv_id, branch_id)

    def merge_branch(self, conv: dict, source_branch: str, model_manager, settings: dict) -> bool:
        """Summarize unique messages from source_branch and append to current branch."""
        current = conv.get("current_branch", "main")
        source_msgs = self.get_branch_messages(conv, source_branch)
        current_msgs = self.get_branch_messages(conv, current)

        fork_at = conv.get("branches", {}).get(source_branch, {}).get("fork_at", 0)
        unique = source_msgs[fork_at:]
        if not unique:
            return False

        summary_prompt = [
            {"role": "system", "content": "You are a concise summarizer."},
            {
                "role": "user",
                "content": (
                    "Summarize the key decisions, findings, and outcomes from this conversation branch "
                    "in 3-5 bullet points:\n\n"
                    + "\n".join(f"{m['role'].upper()}: {m['content']}" for m in unique)
                ),
            },
        ]
        gen = {
            "max_tokens": 512,
            "temperature": 0.3,
            "top_p": 0.9,
        }
        try:
            summary = model_manager.complete(summary_prompt, gen)
        except Exception as e:
            summary = f"[Merge summary unavailable: {e}]"

        branch_name = conv.get("branches", {}).get(source_branch, {}).get("name", source_branch)
        merge_msg = {
            "role": "system",
            "content": f"[Merged from branch '{branch_name}']\n{summary}",
        }
        new_msgs = current_msgs + [merge_msg]
        self.set_branch_messages(conv, new_msgs, current)
        return True

    # Context compression

    def should_compress(self, model_manager, threshold: float = 0.70) -> bool:
        info = model_manager.context_info()
        return info["ratio"] >= threshold

    def compress(self, messages: list, model_manager, settings: dict) -> list:
        """Keep system message + last 6 messages; summarize the rest."""
        system_msgs = [m for m in messages if m.get("role") == "system"]
        non_system = [m for m in messages if m.get("role") != "system"]

        if len(non_system) <= 6:
            return messages

        to_summarize = non_system[:-6]
        keep = non_system[-6:]

        summary_prompt = [
            {"role": "system", "content": "You are a concise summarizer."},
            {
                "role": "user",
                "content": (
                    "Summarize this conversation history in 3-5 sentences, preserving key context:\n\n"
                    + "\n".join(f"{m['role'].upper()}: {m['content']}" for m in to_summarize)
                ),
            },
        ]
        gen = {"max_tokens": 400, "temperature": 0.3, "top_p": 0.9}
        try:
            summary = model_manager.complete(summary_prompt, gen)
        except Exception:
            return messages

        compressed = system_msgs + [
            {"role": "system", "content": f"[Conversation summary]: {summary}"}
        ] + keep
        return compressed

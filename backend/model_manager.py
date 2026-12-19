import os
import threading
import time
from pathlib import Path
from typing import Optional, List, Dict, Any
import numpy as np
from PySide6.QtCore import QThread, Signal


THINKING_MODES = {
    "low": {
        "temperature": 0.3,
        "top_p": 0.85,
        "think_tokens": False,
        "max_think_tokens": 0,
        "label": "Low",
    },
    "medium": {
        "temperature": 0.6,
        "top_p": 0.9,
        "think_tokens": True,
        "max_think_tokens": 2048,
        "label": "Medium",
    },
    "high": {
        "temperature": 0.8,
        "top_p": 0.95,
        "think_tokens": True,
        "max_think_tokens": 8192,
        "label": "High",
    },
    "max": {
        "temperature": 0.9,
        "top_p": 0.98,
        "think_tokens": True,
        "max_think_tokens": 16384,
        "label": "Max",
    },
}


def apply_thinking_mode(messages: List[Dict], mode: str, model_name: str) -> List[Dict]:
    msgs = [dict(m) for m in messages]
    cfg = THINKING_MODES.get(mode, THINKING_MODES["medium"])
    is_qwen3 = "qwen3" in model_name.lower() or "qwen-3" in model_name.lower()

    if is_qwen3:
        # In the system message the switch stays put, so a follow-up reuses what was read.
        switch = "/think" if cfg["think_tokens"] else "/no_think"
        if msgs and msgs[0].get("role") == "system":
            msgs[0]["content"] += "\n\n" + switch
        else:
            msgs.insert(0, {"role": "system", "content": switch})
    else:
        if cfg["think_tokens"]:
            system_inject = {
                "role": "system",
                "content": (
                    f"Think carefully and thoroughly before answering. "
                    f"Use up to {cfg['max_think_tokens']} tokens for reasoning inside <think>...</think> tags, "
                    "then provide your final answer."
                ),
            }
            if msgs and msgs[0].get("role") == "system":
                msgs[0]["content"] += "\n\n" + system_inject["content"]
            else:
                msgs.insert(0, system_inject)
    return msgs


class LoadWorker(QThread):
    """Load a model in a background thread with a configurable timeout.

    If llama.cpp hangs on a corrupt GGUF, the calling code can call
    wait(timeout_ms) and treat a False return as a stall.
    """
    finished = Signal()
    error = Signal(str)

    def __init__(self, model_manager, path: str, kwargs: dict):
        super().__init__()
        self._mm = model_manager
        self._path = path
        self._kwargs = kwargs

    def run(self):
        try:
            from llama_cpp import Llama
            from backend.memory_guard import kv_cache_mb, model_size_mb, check_before_load
            size_mb = model_size_mb(self._path)
            if size_mb > 0:
                check = check_before_load(size_mb,
                                          self._kwargs.get("n_ctx", 4096),
                                          self._kwargs.get("n_gpu_layers", 0),
                                          kv_cache_mb(self._path, self._kwargs.get("n_ctx", 4096),
                                                      self._kwargs.get("type_k", 1)),
                                          self._mm._shared_gpu)
                if not check["safe"]:
                    raise MemoryError(f"OOM risk: {check['reason']}. {check['suggestion']}")
            self._mm._model = Llama(**self._kwargs)
            self._mm._model_path = self._path
            self._mm._n_ctx = self._kwargs.get("n_ctx", 4096)
            self._mm.kv_dirty = True
            # Prime GPU pipelines so the first real message isn't slow.
            self._mm.warmup()
            self.finished.emit()
        except Exception as e:
            self.error.emit(str(e))


class Interrupted(RuntimeError):
    """Background work gave way to the user's own message."""


class ThinkSplitter:
    """Splits streamed text into answer and reasoning, with the tags removed."""

    _OPEN = "<think>"
    _CLOSE = "</think>"

    def __init__(self):
        self._buf = ""
        self._thinking = False

    def feed(self, chunk: str) -> List[tuple]:
        """Return [(is_reasoning, text), ...] for everything that is safe to show."""
        self._buf += chunk
        out = []
        while True:
            tag = self._CLOSE if self._thinking else self._OPEN
            at = self._buf.find(tag)
            if at < 0:
                break
            if at:
                out.append((self._thinking, self._buf[:at]))
            self._buf = self._buf[at + len(tag):]
            self._thinking = not self._thinking
        # Hold back an ending that could be the first part of a tag.
        held = next((n for n in range(min(len(tag) - 1, len(self._buf)), 0, -1)
                     if tag.startswith(self._buf[-n:])), 0)
        cut = len(self._buf) - held
        if cut:
            out.append((self._thinking, self._buf[:cut]))
            self._buf = self._buf[cut:]
        return out

    def flush(self) -> List[tuple]:
        rest, self._buf = self._buf, ""
        return [(self._thinking, rest)] if rest else []


def split_thinking(text: str) -> tuple:
    """Return (answer, reasoning) for a whole reply."""
    # Some chat templates open the reasoning themselves, so only the end tag appears.
    if "</think>" in text and "<think>" not in text.partition("</think>")[0]:
        text = "<think>" + text
    splitter = ThinkSplitter()
    parts = splitter.feed(text) + splitter.flush()
    answer = "".join(t for thinking, t in parts if not thinking)
    reasoning = "".join(t for thinking, t in parts if thinking)
    return answer.strip(), reasoning.strip()


class InferenceWorker(QThread):
    token_received = Signal(str)
    think_token_received = Signal(str)
    finished = Signal(str)
    error = Signal(str)

    def __init__(self, model_manager, messages, gen_settings):
        super().__init__()
        self._mm = model_manager
        self._messages = messages
        self._gen = gen_settings
        self._stop = False

    def stop(self):
        self._stop = True

    def _emit(self, pieces):
        for thinking, text in pieces:
            (self.think_token_received if thinking else self.token_received).emit(text)

    def run(self):
        try:
            parts = []
            splitter = ThinkSplitter()
            for chunk in self._mm.stream(self._messages, self._gen):
                if self._stop:
                    break
                # The model now holds this chat, so its state is worth saving.
                self._mm.kv_dirty = False
                parts.append(chunk)
                self._emit(splitter.feed(chunk))
            self._emit(splitter.flush())
            self.finished.emit("".join(parts))
        except Exception as e:
            self.error.emit(str(e))


class ModelManager:
    def __init__(self):
        self._model = None
        self._model_path = ""
        self._n_ctx = 4096
        self._draft_model = None
        self._draft_path = ""
        # One reply at a time: the chat, title, memory and API workers share one model.
        self._infer_lock = threading.Lock()
        # Set while the user waits for a reply, so background work gives way.
        self._user_waiting = threading.Event()
        # Arguments of the last load, so a comparison can put the chat model back.
        self.last_load: Dict[str, Any] = {}
        # True when the model's state does not belong to the open chat.
        self.kv_dirty = True
        self._shared_gpu = False
        # How the last prompt was read: tokens read, tokens reused, seconds.
        self.last_read: Dict[str, Any] = {}
        # Tokens read per second, from the last prompt long enough to measure.
        self.read_speed = 0.0

    def is_loaded(self) -> bool:
        return self._model is not None

    def warmup(self) -> None:
        """Prime GPU shader / kernel compilation so the user's first real
        message isn't slow. On Vulkan especially, pipelines compile lazily on
        first use; a short prompt plus a couple of generated tokens exercises
        both the prompt-eval (batch) and single-token decode paths, which use
        different pipelines. Non-fatal and resets context afterwards so it does
        not pollute the first conversation.
        """
        if self._model is None:
            return
        try:
            self._model.reset()
            # A few prompt tokens compile the batch pipelines; max_tokens>1
            # compiles the decode pipeline.
            self._model("The quick brown fox", max_tokens=2, echo=False)
        except Exception:
            pass
        finally:
            try:
                self._model.reset()
            except Exception:
                pass

    def current_path(self) -> str:
        return self._model_path

    def _build_load_kwargs(self, path: str, n_ctx: int, n_threads: int,
                           n_gpu_layers: int, n_batch: int, n_threads_batch: int,
                           use_mmap: bool, use_mlock: bool, flash_attn: bool,
                           type_k: int, type_v: int, main_gpu: int, tensor_split,
                           lora_path: str, lora_scale: float) -> dict:
        if n_threads_batch <= 0:
            n_threads_batch = n_threads
        kwargs = dict(
            model_path=path, n_ctx=n_ctx, n_batch=n_batch,
            n_threads=n_threads, n_threads_batch=n_threads_batch,
            n_gpu_layers=n_gpu_layers, use_mmap=use_mmap, use_mlock=use_mlock,
            flash_attn=flash_attn, verbose=False,
        )
        if n_gpu_layers > 0:
            # Older settings can hold 2 (Q4_0), which badly damages answers. Use Q8_0.
            kwargs["type_k"] = 8 if type_k == 2 else type_k
            kwargs["type_v"] = 8 if type_v == 2 else type_v
            if main_gpu > 0:
                kwargs["main_gpu"] = main_gpu
            if tensor_split:
                kwargs["tensor_split"] = tensor_split
        if lora_path and Path(lora_path).exists():
            kwargs["lora_path"] = lora_path
            kwargs["lora_scale"] = lora_scale
        return kwargs

    def load(self, path: str, n_ctx: int = 4096, n_threads: int = 4,
             n_gpu_layers: int = 0, n_batch: int = 512,
             n_threads_batch: int = 0,
             use_mmap: bool = True, use_mlock: bool = False,
             flash_attn: bool = False,
             type_k: int = 1, type_v: int = 1,
             main_gpu: int = 0, tensor_split=None,
             lora_path: str = "", lora_scale: float = 1.0,
             shared_gpu: bool = False):
        """Synchronous model load (blocks caller thread).

        type_k / type_v control KV cache quantization:
          1  = F16  (default, full precision)
          8  = Q8_0 (~50% less VRAM, negligible quality loss)
        Flash attention + Q8 KV is the recommended combo for GPU offload.
        """
        self.last_load = dict(
            path=path, n_ctx=n_ctx, n_threads=n_threads, n_gpu_layers=n_gpu_layers,
            n_batch=n_batch, n_threads_batch=n_threads_batch, use_mmap=use_mmap,
            use_mlock=use_mlock, flash_attn=flash_attn, type_k=type_k, type_v=type_v,
            main_gpu=main_gpu, tensor_split=tensor_split, lora_path=lora_path, lora_scale=lora_scale,
            shared_gpu=shared_gpu)
        self._shared_gpu = shared_gpu
        self.unload()
        from llama_cpp import Llama
        from backend.memory_guard import kv_cache_mb, model_size_mb, check_before_load
        size_mb = model_size_mb(path)
        if size_mb > 0:
            check = check_before_load(size_mb, n_ctx, n_gpu_layers,
                                      kv_cache_mb(path, n_ctx, type_k if n_gpu_layers > 0 else 1), shared_gpu)
            if not check["safe"]:
                raise MemoryError(f"OOM risk: {check['reason']}. {check['suggestion']}")
        kwargs = self._build_load_kwargs(
            path, n_ctx, n_threads, n_gpu_layers, n_batch, n_threads_batch,
            use_mmap, use_mlock, flash_attn, type_k, type_v, main_gpu, tensor_split,
            lora_path, lora_scale,
        )
        try:
            self._model = Llama(**kwargs)
        except ValueError as e:
            if "lora" in str(e).lower():
                raise ValueError(f"LoRA adapter incompatible with this model: {e}") from e
            raise
        self._model_path = path
        self._n_ctx = n_ctx
        self.kv_dirty = True
        # Prime GPU pipelines so the first real message isn't slow.
        self.warmup()

    def load_async(self, path: str, n_ctx: int = 4096, n_threads: int = 4,
                   n_gpu_layers: int = 0, n_batch: int = 512, n_threads_batch: int = 0,
                   use_mmap: bool = True, use_mlock: bool = False, flash_attn: bool = False,
                   type_k: int = 1, type_v: int = 1, main_gpu: int = 0, tensor_split=None,
                   lora_path: str = "", lora_scale: float = 1.0,
             shared_gpu: bool = False) -> "LoadWorker":
        """Return a LoadWorker (not yet started). Connect its signals then call .start()."""
        self.last_load = dict(
            path=path, n_ctx=n_ctx, n_threads=n_threads, n_gpu_layers=n_gpu_layers,
            n_batch=n_batch, n_threads_batch=n_threads_batch, use_mmap=use_mmap,
            use_mlock=use_mlock, flash_attn=flash_attn, type_k=type_k, type_v=type_v,
            main_gpu=main_gpu, tensor_split=tensor_split, lora_path=lora_path, lora_scale=lora_scale,
            shared_gpu=shared_gpu)
        self._shared_gpu = shared_gpu
        self.unload()
        kwargs = self._build_load_kwargs(
            path, n_ctx, n_threads, n_gpu_layers, n_batch, n_threads_batch,
            use_mmap, use_mlock, flash_attn, type_k, type_v, main_gpu, tensor_split,
            lora_path, lora_scale,
        )
        return LoadWorker(self, path, kwargs)

    def load_draft(self, draft_path: str, n_draft: int = 5) -> bool:
        """Load a small draft model for speculative decoding.

        The draft model generates candidate tokens that the main model verifies,
        yielding 2-4× speedup on GPU when the draft model is accurate.
        Returns True on success.
        """
        if not Path(draft_path).exists():
            return False
        try:
            from llama_cpp import Llama
            # Match main model's context so draft can generate coherent candidates.
            # Keeping draft on CPU (n_gpu_layers=0) leaves GPU VRAM for the main model.
            draft_ctx = max(2048, self._n_ctx)
            self._draft_model = Llama(
                model_path=draft_path,
                n_ctx=draft_ctx,
                n_threads=2,
                n_gpu_layers=0,
                verbose=False,
            )
            self._draft_path = draft_path
            return True
        except Exception:
            self._draft_model = None
            return False

    def unload_draft(self):
        import gc
        if self._draft_model is not None:
            del self._draft_model
            self._draft_model = None
            self._draft_path = ""
            gc.collect()

    def has_draft(self) -> bool:
        return self._draft_model is not None

    def unload(self):
        import gc
        self.unload_draft()
        if self._model is not None:
            del self._model
            self._model = None
            self._model_path = ""
            gc.collect()

    def model_name(self) -> str:
        return os.path.basename(self._model_path) if self._model_path else ""

    def stream(self, messages: List[Dict], gen_settings: Dict,
               json_mode: bool = False):
        if self._model is None:
            raise RuntimeError("No model loaded")
        with self._infer_lock:
            self.kv_dirty = True
            held = self._held_tokens()
            start = time.monotonic()
            chunks = self._stream_locked(messages, gen_settings, json_mode)
            for first in chunks:
                self._note_read(held, time.monotonic() - start)
                yield first
                break
            yield from chunks

    def _held_tokens(self) -> Optional[np.ndarray]:
        try:
            return np.array(self._model.input_ids[:self._model.n_tokens])
        except (AttributeError, TypeError, IndexError):
            return None

    def _note_read(self, before: Optional[np.ndarray], seconds: float) -> None:
        """Work out how much of the prompt was already in the model."""
        now = self._held_tokens()
        if before is None or now is None:
            return
        n = min(len(before), len(now))
        differs = np.flatnonzero(before[:n] != now[:n])
        reused = int(differs[0]) if len(differs) else n
        read = len(now) - reused
        self.last_read = {"read": read, "reused": reused, "seconds": seconds}
        if read >= 64 and seconds > 0:
            self.read_speed = read / seconds

    def reread_seconds(self) -> float:
        """How long the model would need to read its current chat again."""
        try:
            return self._model.n_tokens / self.read_speed
        except (AttributeError, ZeroDivisionError, TypeError):
            return 0.0

    def _stream_locked(self, messages: List[Dict], gen_settings: Dict, json_mode: bool):
        if self._model is None:
            raise RuntimeError("No model loaded")
        if self._draft_model is not None:
            yield from self._stream_speculative(messages, gen_settings)
            return
        kwargs: Dict = dict(
            messages=messages,
            max_tokens=gen_settings.get("max_tokens", 2048),
            temperature=gen_settings.get("temperature", 0.7),
            top_p=gen_settings.get("top_p", 0.9),
            top_k=gen_settings.get("top_k", 40),
            min_p=gen_settings.get("min_p", 0.05),
            repeat_penalty=gen_settings.get("repeat_penalty", 1.1),
            stream=True,
        )
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        for chunk in self._model.create_chat_completion(**kwargs):
            delta = chunk["choices"][0]["delta"]
            if "content" in delta and delta["content"]:
                yield delta["content"]

    def _stream_speculative(self, messages: List[Dict], gen_settings: Dict,
                             n_draft: int = 5):
        """Speculative decoding using llama-cpp's native draft_model support.

        llama-cpp batches the verification of all n_draft tokens in ONE forward
        pass through the main model, achieving the 2-4× speedup speculative
        decoding is known for. Falls back to plain streaming on any error.
        """
        try:
            # llama-cpp-python ≥ 0.2.65 accepts a draft_model keyword in
            # create_chat_completion and handles the propose/verify loop natively.
            kwargs: Dict = dict(
                messages=messages,
                max_tokens=gen_settings.get("max_tokens", 2048),
                temperature=gen_settings.get("temperature", 0.7),
                top_p=gen_settings.get("top_p", 0.9),
                top_k=gen_settings.get("top_k", 40),
                min_p=gen_settings.get("min_p", 0.05),
                repeat_penalty=gen_settings.get("repeat_penalty", 1.1),
                stream=True,
                draft_model=self._draft_model,
            )
            for chunk in self._model.create_chat_completion(**kwargs):
                delta = chunk["choices"][0]["delta"]
                if "content" in delta and delta["content"]:
                    yield delta["content"]
        except TypeError:
            # Older llama-cpp-python without native draft_model support.
            yield from self._stream_normal(messages, gen_settings)
        except Exception:
            yield from self._stream_normal(messages, gen_settings)

    def _stream_normal(self, messages: List[Dict], gen_settings: Dict):
        """Plain streaming without speculative decoding."""
        kwargs: Dict = dict(
            messages=messages,
            max_tokens=gen_settings.get("max_tokens", 2048),
            temperature=gen_settings.get("temperature", 0.7),
            top_p=gen_settings.get("top_p", 0.9),
            top_k=gen_settings.get("top_k", 40),
            min_p=gen_settings.get("min_p", 0.05),
            repeat_penalty=gen_settings.get("repeat_penalty", 1.1),
            stream=True,
        )
        for chunk in self._model.create_chat_completion(**kwargs):
            delta = chunk["choices"][0]["delta"]
            if "content" in delta and delta["content"]:
                yield delta["content"]

    def complete(self, messages: List[Dict], gen_settings: Dict,
                 json_mode: bool = False) -> str:
        if self._model is None:
            raise RuntimeError("No model loaded")
        kwargs: Dict = dict(
            messages=messages,
            max_tokens=gen_settings.get("max_tokens", 2048),
            temperature=gen_settings.get("temperature", 0.7),
            top_p=gen_settings.get("top_p", 0.9),
            top_k=gen_settings.get("top_k", 40),
            min_p=gen_settings.get("min_p", 0.05),
            repeat_penalty=gen_settings.get("repeat_penalty", 1.1),
            stream=False,
        )
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        with self._infer_lock:
            if self._model is None:
                raise RuntimeError("No model loaded")
            self.kv_dirty = True
            result = self._model.create_chat_completion(**kwargs)
        return result["choices"][0]["message"]["content"]

    def set_user_waiting(self, waiting: bool) -> None:
        """Background work stops while this is on."""
        if waiting:
            self._user_waiting.set()
        else:
            self._user_waiting.clear()

    def is_busy(self) -> bool:
        return self._user_waiting.is_set() or self._infer_lock.locked()

    def complete_background(self, messages: List[Dict], gen_settings: Dict) -> str:
        """Like complete(), but raises Interrupted as soon as the user sends a message."""
        parts = []
        if self._user_waiting.is_set():
            raise Interrupted()
        for chunk in self.stream(messages, gen_settings):
            if self._user_waiting.is_set():
                raise Interrupted()
            parts.append(chunk)
        return split_thinking("".join(parts))[0]

    def complete_json(self, messages: List[Dict], gen_settings: Dict) -> str:
        """Convenience wrapper that forces JSON output mode."""
        return self.complete(messages, gen_settings, json_mode=True)

    def save_state(self) -> Optional[bytes]:
        if self._model is None:
            return None
        with self._infer_lock:
            try:
                return self._model.save_state()
            except Exception:
                return None

    def load_state(self, state: bytes):
        if self._model is None or state is None:
            return
        with self._infer_lock:
            try:
                self._model.load_state(state)
                self.kv_dirty = False
            except Exception:
                self.kv_dirty = True

    def reset_kv(self):
        if self._model is None:
            return
        with self._infer_lock:
            try:
                self._model.reset()
            except Exception:
                try:
                    self._model._ctx.kv_cache_clear()
                except Exception:
                    pass

    def context_info(self):
        if self._model is None:
            return {"used": 0, "total": self._n_ctx, "ratio": 0.0}
        try:
            used = self._model.n_tokens
            total = self._n_ctx
            return {"used": used, "total": total, "ratio": used / max(total, 1)}
        except Exception:
            return {"used": 0, "total": self._n_ctx, "ratio": 0.0}


class RequantizeWorker(QThread):
    """Background worker that re-quantizes a GGUF model using llama_cpp."""

    progress = Signal(int)   # 0–100
    finished = Signal(str)   # destination path on success
    error = Signal(str)

    _QUANT_TYPES = {
        "q4_0": 2, "q4_k_m": 15, "q5_0": 8, "q5_k_m": 17,
        "q6_k": 18, "q8_0": 7, "f16": 1,
    }

    def __init__(self, src_path: str, dst_path: str, quant_type: str = "q4_k_m"):
        super().__init__()
        self._src = src_path
        self._dst = dst_path
        self._quant = quant_type.lower()

    def run(self):
        try:
            import llama_cpp
            qt = self._QUANT_TYPES.get(self._quant)
            if qt is None:
                self.error.emit(f"Unknown quant type: {self._quant}")
                return
            self.progress.emit(10)
            llama_cpp.llama_model_quantize(self._src, self._dst, qt)
            self.progress.emit(100)
            self.finished.emit(self._dst)
        except AttributeError:
            self.error.emit("llama_cpp.llama_model_quantize not available in this build.")
        except Exception as e:
            self.error.emit(str(e))

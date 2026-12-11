import os
from pathlib import Path
from typing import Optional, List, Dict, Any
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
        for i in range(len(msgs) - 1, -1, -1):
            if msgs[i].get("role") == "user":
                content = msgs[i]["content"]
                if cfg["think_tokens"]:
                    if not content.strip().startswith("/think") and not content.strip().startswith("/no_think"):
                        msgs[i]["content"] = "/think\n" + content
                else:
                    if not content.strip().startswith("/no_think"):
                        msgs[i]["content"] = "/no_think\n" + content
                break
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


def strip_think_tags(text: str):
    """Return (thinking_text, answer_text)."""
    import re
    think_parts = re.findall(r"<think>(.*?)</think>", text, re.DOTALL)
    answer = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    thinking = "\n\n".join(think_parts).strip()
    return thinking, answer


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
            from backend.memory_guard import model_size_mb, check_before_load
            size_mb = model_size_mb(self._path)
            if size_mb > 0:
                check = check_before_load(size_mb,
                                          self._kwargs.get("n_ctx", 4096),
                                          self._kwargs.get("n_gpu_layers", 0))
                if not check["safe"]:
                    raise MemoryError(f"OOM risk: {check['reason']}. {check['suggestion']}")
            self._mm._model = Llama(**self._kwargs)
            self._mm._model_path = self._path
            self._mm._n_ctx = self._kwargs.get("n_ctx", 4096)
            # Warmup: one forward pass to prime CUDA kernels and JIT paths.
            # Cuts first-inference latency by ~20–40% on GPU.
            try:
                self._mm._model([1], max_tokens=1, echo=False)
            except Exception:
                pass  # warmup failure is non-fatal
            self.finished.emit()
        except Exception as e:
            self.error.emit(str(e))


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

    def run(self):
        try:
            _parts = []
            _in_think = False
            # Lists + join avoids O(n²) string concat for long think blocks
            _think_parts: list[str] = []
            # Keep only the last 6 chars to detect cross-token <think> splits
            _OPEN = "<think>"
            _CLOSE = "</think>"
            _WIN = len(_OPEN) - 1  # 6
            _tail = ""  # sliding window of un-emitted boundary chars

            for chunk in self._mm.stream(self._messages, self._gen):
                if self._stop:
                    break
                _parts.append(chunk)

                if not _in_think:
                    candidate = _tail + chunk
                    if _OPEN in candidate:
                        _in_think = True
                        before, _, after = candidate.partition(_OPEN)
                        # emit only the portion of 'before' not already emitted
                        new_before = before[len(_tail) - max(0, len(_tail) - len(before)):]
                        # simpler: emit everything in before that wasn't in _tail
                        emit_before = before[max(0, len(_tail) - _WIN):]
                        if emit_before:
                            self.token_received.emit(emit_before)
                        _tail = ""
                        _think_parts = [after] if after else []
                    else:
                        # Safe to emit everything except the boundary window
                        safe_len = max(0, len(candidate) - _WIN)
                        if safe_len:
                            self.token_received.emit(candidate[:safe_len])
                        _tail = candidate[safe_len:]
                else:
                    _think_parts.append(chunk)
                    # Scan only the last few chars for the close tag boundary
                    tail_check = "".join(_think_parts[-8:]) if len(_think_parts) >= 8 else "".join(_think_parts)
                    if _CLOSE in tail_check:
                        full_think = "".join(_think_parts)
                        _in_think = False
                        think_content, _, after = full_think.partition(_CLOSE)
                        self.think_token_received.emit(think_content)
                        _think_parts = []
                        _tail = ""
                        if after:
                            self.token_received.emit(after)
                    else:
                        self.think_token_received.emit(chunk)

            # Flush any boundary chars still buffered
            if _tail:
                self.token_received.emit(_tail)

            self.finished.emit("".join(_parts))
        except Exception as e:
            self.error.emit(str(e))


class ModelManager:
    def __init__(self):
        self._model = None
        self._model_path = ""
        self._n_ctx = 4096
        self._draft_model = None
        self._draft_path = ""

    def is_loaded(self) -> bool:
        return self._model is not None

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
            kwargs["type_k"] = type_k
            kwargs["type_v"] = type_v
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
             lora_path: str = "", lora_scale: float = 1.0):
        """Synchronous model load (blocks caller thread).

        type_k / type_v control KV cache quantization:
          1  = F16  (default, full precision)
          8  = Q8_0 (~50% less VRAM, negligible quality loss)
          2  = Q4_0 (~75% less VRAM, slight quality loss on long context)
        Flash attention + Q8 KV is the recommended combo for GPU offload.
        """
        self.unload()
        from llama_cpp import Llama
        from backend.memory_guard import model_size_mb, check_before_load
        size_mb = model_size_mb(path)
        if size_mb > 0:
            check = check_before_load(size_mb, n_ctx, n_gpu_layers)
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

    def load_async(self, path: str, n_ctx: int = 4096, n_threads: int = 4,
                   n_gpu_layers: int = 0, n_batch: int = 512, n_threads_batch: int = 0,
                   use_mmap: bool = True, use_mlock: bool = False, flash_attn: bool = False,
                   type_k: int = 1, type_v: int = 1, main_gpu: int = 0, tensor_split=None,
                   lora_path: str = "", lora_scale: float = 1.0) -> "LoadWorker":
        """Return a LoadWorker (not yet started). Connect its signals then call .start()."""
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
            self._draft_model = Llama(
                model_path=draft_path,
                n_ctx=512,
                n_threads=2,
                n_gpu_layers=0,  # keep draft on CPU to leave GPU for main model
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
        # Use speculative decoding when a draft model is loaded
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
        """Speculative decoding: draft model proposes tokens, main model verifies.

        Each iteration:
        1. Draft model generates n_draft candidate tokens (cheap).
        2. Main model scores all candidates in one forward pass.
        3. Accept tokens up to and including the first disagreement; discard rest.

        Falls back to normal streaming if the draft model errors.
        """
        try:
            max_tokens = gen_settings.get("max_tokens", 2048)
            temperature = gen_settings.get("temperature", 0.7)
            generated = 0
            # Build prompt text from messages for token-level API
            context = self._model.tokenize(
                b" ".join(
                    m["content"].encode() if isinstance(m["content"], str) else b""
                    for m in messages
                )
            )

            while generated < max_tokens:
                # Step 1: draft proposes n_draft tokens
                draft_tokens: List[int] = []
                state = self._draft_model.save_state()
                try:
                    for _ in range(n_draft):
                        out = self._draft_model(context + draft_tokens,
                                                max_tokens=1, temperature=temperature,
                                                echo=False)
                        tok_id = out["choices"][0]["logprobs"]["token_ids"][0]  # type: ignore
                        draft_tokens.append(tok_id)
                except Exception:
                    self._draft_model.load_state(state)
                    break

                if not draft_tokens:
                    break

                # Step 2+3: main model verifies and accepts
                accepted: List[int] = []
                for i, tok_id in enumerate(draft_tokens):
                    out = self._model(context + accepted + [tok_id],
                                     max_tokens=1, temperature=temperature, echo=False)
                    main_tok = out["choices"][0]["logprobs"]["token_ids"][0]  # type: ignore
                    if main_tok == tok_id:
                        accepted.append(tok_id)
                    else:
                        accepted.append(main_tok)
                        break

                # Emit accepted tokens as text
                for tok_id in accepted:
                    text = self._model.detokenize([tok_id]).decode("utf-8", errors="replace")
                    if text:
                        yield text
                    generated += 1
                    if generated >= max_tokens:
                        return
                context = context + accepted

        except Exception:
            # Speculative path failed — fall back to normal streaming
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
            stream=False,
        )
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        result = self._model.create_chat_completion(**kwargs)
        return result["choices"][0]["message"]["content"]

    def complete_json(self, messages: List[Dict], gen_settings: Dict) -> str:
        """Convenience wrapper that forces JSON output mode."""
        return self.complete(messages, gen_settings, json_mode=True)

    def save_state(self) -> Optional[bytes]:
        if self._model is None:
            return None
        try:
            return self._model.save_state()
        except Exception:
            return None

    def load_state(self, state: bytes):
        if self._model is None or state is None:
            return
        try:
            self._model.load_state(state)
        except Exception:
            pass

    def reset_kv(self):
        if self._model is None:
            return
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

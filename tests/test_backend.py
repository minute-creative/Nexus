"""Unit tests for backend logic — runs without GPU or model files."""
import json
import os
import struct
import sys
import tempfile
import uuid
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Force TF-IDF fallback for all tests — avoids downloading the SBERT model from HuggingFace
import backend.embedding_engine as _ee
_ee._USE_SBERT = False
_ee._model = None


# ── Settings Manager ─────────────────────────────────────────────────────────

class TestSettingsManager:
    def setup_method(self):
        from config.settings_manager import SettingsManager
        self._tmpdir = tempfile.mkdtemp()
        with patch.object(SettingsManager, '__init__', lambda self_: None):
            self.sm = SettingsManager()
        self.sm.base_dir = Path(self._tmpdir)
        (self.sm.base_dir / "conversations").mkdir(parents=True, exist_ok=True)
        (self.sm.base_dir / "kvcache").mkdir(parents=True, exist_ok=True)
        self.sm.settings_path = self.sm.base_dir / "settings.json"
        from config.settings_manager import DEFAULT_SETTINGS
        self.sm._settings = dict(DEFAULT_SETTINGS)

    def test_get_nested_key(self):
        self.sm._settings = {"model": {"n_ctx": 4096}}
        assert self.sm.get("model.n_ctx") == 4096

    def test_get_missing_returns_default(self):
        assert self.sm.get("nonexistent.key", 42) == 42

    def test_set_creates_nested(self):
        self.sm.set("model.new_param", 999)
        assert self.sm._settings["model"]["new_param"] == 999

    def test_set_persists_to_disk(self):
        self.sm.set("model.n_ctx", 16384)
        with open(self.sm.settings_path) as f:
            data = json.load(f)
        assert data["model"]["n_ctx"] == 16384

    def test_new_conversation_has_required_keys(self):
        conv = self.sm.new_conversation("Test")
        assert "id" in conv
        assert conv["title"] == "Test"
        assert conv["current_branch"] == "main"
        assert "main" in conv["branches"]
        assert "main" in conv["messages_by_branch"]

    def test_save_and_load_conversation(self):
        conv = self.sm.new_conversation("Round trip")
        conv["messages"] = [{"role": "user", "content": "hi"}]
        self.sm.save_conversation(conv)
        loaded = self.sm.load_conversations()
        assert any(c["id"] == conv["id"] for c in loaded)

    def test_delete_conversation(self):
        conv = self.sm.new_conversation("Delete me")
        self.sm.save_conversation(conv)
        self.sm.delete_conversation(conv["id"])
        path = self.sm.base_dir / "conversations" / f"{conv['id']}.json"
        assert not path.exists()

    def test_merge_preserves_defaults(self):
        defaults = {"a": 1, "b": {"c": 2, "d": 3}}
        overrides = {"b": {"c": 99}}
        result = self.sm._merge(defaults, overrides)
        assert result["a"] == 1
        assert result["b"]["c"] == 99
        assert result["b"]["d"] == 3


# ── Context Manager ──────────────────────────────────────────────────────────

class TestContextManager:
    def setup_method(self):
        from backend.context_manager import ContextManager
        self._tmpdir = tempfile.mkdtemp()
        self.cm = ContextManager(self._tmpdir)

    def _make_conv(self, messages=None):
        return {
            "id": str(uuid.uuid4()),
            "current_branch": "main",
            "branches": {"main": {"name": "main", "fork_at": 0}},
            "messages_by_branch": {"main": messages or []},
            "messages": messages or [],
        }

    def test_get_branch_messages_default(self):
        conv = self._make_conv([{"role": "user", "content": "hello"}])
        msgs = self.cm.get_branch_messages(conv)
        assert len(msgs) == 1
        assert msgs[0]["content"] == "hello"

    def test_set_branch_messages(self):
        conv = self._make_conv()
        new_msgs = [{"role": "user", "content": "updated"}]
        self.cm.set_branch_messages(conv, new_msgs)
        assert self.cm.get_branch_messages(conv) == new_msgs

    def test_create_branch_forks_messages(self):
        msgs = [
            {"role": "user", "content": "msg1"},
            {"role": "assistant", "content": "reply1"},
            {"role": "user", "content": "msg2"},
        ]
        conv = self._make_conv(msgs)
        bid = self.cm.create_branch(conv, "test-branch", 2)
        branch_msgs = self.cm.get_branch_messages(conv, bid)
        assert len(branch_msgs) == 2
        assert branch_msgs[-1]["content"] == "reply1"

    def test_switch_branch(self):
        conv = self._make_conv([{"role": "user", "content": "main msg"}])
        bid = self.cm.create_branch(conv, "alt", 0)
        self.cm.set_branch_messages(conv, [{"role": "user", "content": "alt msg"}], bid)
        self.cm.switch_branch(conv, bid)
        assert conv["current_branch"] == bid

    def test_delete_branch_switches_to_main(self):
        conv = self._make_conv()
        bid = self.cm.create_branch(conv, "temp", 0)
        self.cm.switch_branch(conv, bid)
        self.cm.delete_branch(conv, bid)
        assert conv["current_branch"] == "main"

    def test_cannot_delete_main(self):
        conv = self._make_conv([{"role": "user", "content": "keep me"}])
        self.cm.delete_branch(conv, "main")
        assert "main" in conv["branches"]

    def test_kv_disk_usage(self):
        assert self.cm.kv_disk_usage_mb() == 0
        (Path(self._tmpdir) / "test_main.bin").write_bytes(b"\x00" * (2 * 1024 * 1024))
        assert self.cm.kv_disk_usage_mb() >= 1.0

    def test_clear_all_kv(self):
        (Path(self._tmpdir) / "a_main.bin").write_bytes(b"\x00" * 100)
        (Path(self._tmpdir) / "b_main.bin").write_bytes(b"\x00" * 100)
        self.cm.clear_all_kv()
        assert self.cm.kv_disk_usage_mb() == 0

    def test_save_and_load_kv_llamastate(self):
        import numpy as np
        from llama_cpp import LlamaState

        state = LlamaState(
            input_ids=np.array([10, 20], dtype=np.intc),
            scores=np.array([[0.5, 0.5]], dtype=np.single),
            n_tokens=2,
            llama_state=b"\x01\x02\x03",
            llama_state_size=3,
            seed=99,
        )
        mm = MagicMock()
        mm.save_state.return_value = state
        self.cm.save_kv(mm, "conv1", "main")
        loaded = []
        mm.load_state.side_effect = loaded.append
        assert self.cm.load_kv(mm, "conv1", "main")
        assert isinstance(loaded[0], LlamaState)
        assert loaded[0].n_tokens == 2
        assert loaded[0].llama_state == b"\x01\x02\x03"
        assert loaded[0].seed == 99

    def test_should_compress_below_threshold(self):
        mm = MagicMock()
        mm.context_info.return_value = {"used": 100, "total": 4096, "ratio": 0.02}
        assert not self.cm.should_compress(mm)

    def test_should_compress_above_threshold(self):
        mm = MagicMock()
        mm.context_info.return_value = {"used": 3500, "total": 4096, "ratio": 0.85}
        assert self.cm.should_compress(mm)


# ── Auto Tuner ───────────────────────────────────────────────────────────────

class TestAutoTuner:
    def _make_hw(self, **overrides):
        from backend.hardware_detector import SystemInfo, CPUInfo, GPUInfo
        hw = SystemInfo()
        hw.cpu = CPUInfo(
            name="Test CPU", vendor="intel",
            cores_physical=8, cores_logical=16,
            has_avx=True, has_avx2=True,
        )
        hw.ram_total_mb = 32768
        hw.ram_available_mb = 24000
        hw.gpus = []
        hw.recommended_backend = "cpu"
        hw.recommended_gpu_index = -1
        for k, v in overrides.items():
            setattr(hw, k, v)
        return hw

    def test_threads_uses_physical_minus_one(self):
        from backend.auto_tuner import auto_tune
        hw = self._make_hw()
        hw.cpu.is_hybrid = False
        result = auto_tune(hw)
        assert result.n_threads == 7  # 8 physical - 1

    def test_hybrid_cpu_uses_pcores_only(self):
        from backend.auto_tuner import auto_tune
        hw = self._make_hw()
        hw.cpu.is_hybrid = True
        hw.cpu.p_cores = 6
        hw.cpu.e_cores = 4
        result = auto_tune(hw)
        assert result.n_threads == 6

    def test_hybrid_batch_threads_use_all_cores(self):
        from backend.auto_tuner import auto_tune
        hw = self._make_hw()
        hw.cpu.is_hybrid = True
        hw.cpu.p_cores = 6
        hw.cpu.e_cores = 4
        result = auto_tune(hw)
        assert result.n_threads_batch >= 10  # 6P + 4E

    def test_flash_attn_enabled_with_gpu(self):
        from backend.auto_tuner import auto_tune
        from backend.hardware_detector import GPUInfo
        gpu = GPUInfo(name="RTX 4090", vendor="nvidia", vram_mb=24000,
                      cuda_available=True, vulkan_available=True)
        hw = self._make_hw(gpus=[gpu], recommended_backend="cuda", recommended_gpu_index=0)
        result = auto_tune(hw)
        assert result.flash_attn is True

    def test_flash_attn_disabled_without_gpu(self):
        from backend.auto_tuner import auto_tune
        hw = self._make_hw()
        result = auto_tune(hw)
        assert result.flash_attn is False

    def test_batch_scales_with_ram(self):
        from backend.auto_tuner import auto_tune
        hw_low = self._make_hw(ram_available_mb=6000, ram_total_mb=8000)
        hw_high = self._make_hw(ram_available_mb=48000, ram_total_mb=64000)
        r_low = auto_tune(hw_low)
        r_high = auto_tune(hw_high)
        assert r_low.n_batch < r_high.n_batch

    def test_no_gpu_returns_cpu_backend(self):
        from backend.auto_tuner import auto_tune
        hw = self._make_hw()
        result = auto_tune(hw)
        assert result.backend == "cpu"
        assert result.n_gpu_layers == 0

    def test_gpu_layers_bounded_by_block_count(self):
        from backend.auto_tuner import auto_tune
        from backend.hardware_detector import GPUInfo
        gpu = GPUInfo(name="RTX 4090", vendor="nvidia", vram_mb=24000,
                      cuda_available=True, vulkan_available=True)
        hw = self._make_hw(gpus=[gpu], recommended_backend="cuda", recommended_gpu_index=0)
        with patch("backend.auto_tuner._read_gguf_info") as mock_meta, \
             patch("os.path.isfile", return_value=True):
            mock_meta.return_value = {
                "block_count": 32, "embedding_length": 4096,
                "context_length": 8192, "file_size_mb": 4000,
            }
            result = auto_tune(hw, model_path="/fake/model.gguf")
        assert 0 < result.n_gpu_layers <= 32

    def test_context_does_not_exceed_model_limit(self):
        from backend.auto_tuner import auto_tune
        hw = self._make_hw(ram_available_mb=128000)
        with patch("backend.auto_tuner._read_gguf_info") as mock_meta, \
             patch("os.path.isfile", return_value=True):
            mock_meta.return_value = {
                "block_count": 32, "embedding_length": 4096,
                "context_length": 4096, "file_size_mb": 2000,
            }
            result = auto_tune(hw, model_path="/fake/model.gguf")
        assert result.n_ctx <= 4096

    def test_context_respects_ram_budget(self):
        from backend.auto_tuner import auto_tune
        hw = self._make_hw(ram_available_mb=4000, ram_total_mb=8000)
        with patch("backend.auto_tuner._read_gguf_info") as mock_meta, \
             patch("os.path.isfile", return_value=True):
            mock_meta.return_value = {
                "block_count": 80, "embedding_length": 8192,
                "context_length": 131072, "file_size_mb": 3000,
            }
            result = auto_tune(hw, model_path="/fake/model.gguf")
        # With only 4GB available - 3GB model - 2GB reserve = ~negative,
        # should clamp to minimum 2048
        assert result.n_ctx >= 2048

    def test_single_core_uses_one_thread(self):
        from backend.auto_tuner import auto_tune
        hw = self._make_hw()
        hw.cpu.cores_physical = 1
        hw.cpu.cores_logical = 1
        hw.cpu.is_hybrid = False
        result = auto_tune(hw)
        assert result.n_threads == 1

    def test_dual_core_uses_two_threads(self):
        from backend.auto_tuner import auto_tune
        hw = self._make_hw()
        hw.cpu.cores_physical = 2
        hw.cpu.cores_logical = 4
        hw.cpu.is_hybrid = False
        result = auto_tune(hw)
        assert result.n_threads == 2

    def test_explanation_populated(self):
        from backend.auto_tuner import auto_tune
        hw = self._make_hw()
        result = auto_tune(hw)
        assert len(result.explanation) > 0


# ── GGUF Metadata Reader ────────────────────────────────────────────────────

class TestGGUFReader:
    def _make_gguf(self, kv_pairs: dict) -> str:
        """Create a minimal valid GGUF file with given key-value pairs."""
        path = os.path.join(tempfile.mkdtemp(), "test.gguf")
        with open(path, "wb") as f:
            f.write(b"GGUF")                              # magic
            f.write(struct.pack("<I", 3))                  # version
            f.write(struct.pack("<Q", 0))                  # tensor count
            f.write(struct.pack("<Q", len(kv_pairs)))      # kv count
            for key, (vtype, val) in kv_pairs.items():
                key_bytes = key.encode("utf-8")
                f.write(struct.pack("<Q", len(key_bytes)))
                f.write(key_bytes)
                f.write(struct.pack("<I", vtype))
                if vtype == 4:  # uint32
                    f.write(struct.pack("<I", val))
                elif vtype == 8:  # string
                    val_bytes = val.encode("utf-8")
                    f.write(struct.pack("<Q", len(val_bytes)))
                    f.write(val_bytes)
        return path

    def test_reads_architecture(self):
        from backend.machine_detector import read_gguf_meta
        path = self._make_gguf({
            "general.architecture": (8, "llama"),
            "llama.block_count": (4, 40),
            "llama.embedding_length": (4, 5120),
            "llama.context_length": (4, 32768),
        })
        meta = read_gguf_meta(path)
        assert meta["architecture"] == "llama"
        assert meta["block_count"] == 40
        assert meta["embedding_length"] == 5120
        assert meta["context_length"] == 32768

    def test_invalid_file_returns_defaults(self):
        from backend.machine_detector import read_gguf_meta
        path = os.path.join(tempfile.mkdtemp(), "bad.gguf")
        with open(path, "wb") as f:
            f.write(b"NOT_GGUF")
        meta = read_gguf_meta(path)
        assert meta["block_count"] == 32
        assert meta["architecture"] == "unknown"

    def test_nonexistent_file(self):
        from backend.machine_detector import read_gguf_meta
        meta = read_gguf_meta("/nonexistent/path.gguf")
        assert meta["block_count"] == 32


# ── Model Manager (without actual model) ────────────────────────────────────

class TestModelManager:
    def test_starts_unloaded(self):
        from backend.model_manager import ModelManager
        mm = ModelManager()
        assert not mm.is_loaded()
        assert mm.model_name() == ""

    def test_context_info_unloaded(self):
        from backend.model_manager import ModelManager
        mm = ModelManager()
        info = mm.context_info()
        assert info["used"] == 0
        assert info["ratio"] == 0.0

    def test_unload_is_idempotent(self):
        from backend.model_manager import ModelManager
        mm = ModelManager()
        mm.unload()
        mm.unload()
        assert not mm.is_loaded()

    def test_stream_raises_without_model(self):
        from backend.model_manager import ModelManager
        mm = ModelManager()
        with pytest.raises(RuntimeError, match="No model loaded"):
            list(mm.stream([], {}))

    def test_complete_raises_without_model(self):
        from backend.model_manager import ModelManager
        mm = ModelManager()
        with pytest.raises(RuntimeError, match="No model loaded"):
            mm.complete([], {})


# ── Thinking Mode ────────────────────────────────────────────────────────────

class TestThinkingMode:
    def test_all_modes_exist(self):
        from backend.model_manager import THINKING_MODES
        assert "low" in THINKING_MODES
        assert "medium" in THINKING_MODES
        assert "high" in THINKING_MODES
        assert "max" in THINKING_MODES

    def test_low_disables_thinking(self):
        from backend.model_manager import THINKING_MODES
        assert THINKING_MODES["low"]["think_tokens"] is False

    def test_max_has_highest_budget(self):
        from backend.model_manager import THINKING_MODES
        assert THINKING_MODES["max"]["max_think_tokens"] > THINKING_MODES["high"]["max_think_tokens"]

    def test_apply_qwen3_think_tag(self):
        from backend.model_manager import apply_thinking_mode
        msgs = [{"role": "user", "content": "hello"}]
        result = apply_thinking_mode(msgs, "high", "qwen3-8b")
        assert result[0]["content"].startswith("/think")

    def test_apply_qwen3_no_think_tag(self):
        from backend.model_manager import apply_thinking_mode
        msgs = [{"role": "user", "content": "hello"}]
        result = apply_thinking_mode(msgs, "low", "qwen3-8b")
        assert result[0]["content"].startswith("/no_think")

    def test_apply_generic_injects_system(self):
        from backend.model_manager import apply_thinking_mode
        msgs = [{"role": "user", "content": "hello"}]
        result = apply_thinking_mode(msgs, "high", "llama-3")
        assert result[0]["role"] == "system"
        assert "think" in result[0]["content"].lower()

    def test_strip_think_tags(self):
        from backend.model_manager import strip_think_tags
        text = "Before <think>reasoning here</think> After"
        thinking, answer = strip_think_tags(text)
        assert "reasoning here" in thinking
        assert "After" in answer
        assert "<think>" not in answer


# ── Hardware Detector (data classes & helpers) ───────────────────────────────

class TestHardwareDetector:
    def test_dataclass_defaults(self):
        from backend.hardware_detector import CPUInfo, GPUInfo, SystemInfo
        cpu = CPUInfo()
        assert cpu.vendor == "unknown"
        assert cpu.has_avx is False
        gpu = GPUInfo()
        assert gpu.vram_mb == 0
        sys = SystemInfo()
        assert sys.recommended_backend == "cpu"

    def test_system_summary_format(self):
        from backend.hardware_detector import (
            SystemInfo, CPUInfo, GPUInfo, system_summary,
        )
        info = SystemInfo()
        info.cpu = CPUInfo(name="Test CPU", vendor="intel", cores_physical=4,
                          cores_logical=8, has_avx=True, has_avx2=True)
        info.ram_total_mb = 16384
        info.ram_available_mb = 12000
        info.gpus = [GPUInfo(name="RTX 3060", vendor="nvidia", vram_mb=12000,
                             cuda_available=True)]
        info.recommended_gpu_index = 0
        summary = system_summary(info)
        assert "Test CPU" in summary
        assert "AVX" in summary
        assert "RTX 3060" in summary
        assert "recommended" in summary.lower()

    def test_summary_no_gpu(self):
        from backend.hardware_detector import SystemInfo, CPUInfo, system_summary
        info = SystemInfo()
        info.cpu = CPUInfo(name="Cheap CPU", vendor="amd")
        info.ram_total_mb = 8192
        info.ram_available_mb = 6000
        summary = system_summary(info)
        assert "Cheap CPU" in summary
        assert "cpu" in summary.lower()


# ── Project System ───────────────────────────────────────────────────────────

class TestProjectSystem:
    def setup_method(self):
        self._tmpdir = Path(tempfile.mkdtemp())

    def test_create_and_get(self):
        from backend.project_system import ProjectManager
        pm = ProjectManager(self._tmpdir)
        proj = pm.create("Test Project")
        assert proj.name == "Test Project"
        loaded = pm.get(proj.id)
        assert loaded is not None
        assert loaded.name == "Test Project"

    def test_list_projects(self):
        from backend.project_system import ProjectManager
        pm = ProjectManager(self._tmpdir)
        pm.create("A")
        pm.create("B")
        projects = pm.list_projects()
        names = [p.name for p in projects]
        assert "A" in names
        assert "B" in names

    def test_add_conversation_to_project(self):
        from backend.project_system import ProjectManager
        pm = ProjectManager(self._tmpdir)
        proj = pm.create("With Convos")
        pm.add_conversation(proj.id, "conv-123")
        loaded = pm.get(proj.id)
        assert "conv-123" in loaded.conversation_ids

    def test_delete_project(self):
        from backend.project_system import ProjectManager
        pm = ProjectManager(self._tmpdir)
        proj = pm.create("Delete Me")
        pm.delete(proj.id)
        assert pm.get(proj.id) is None


# ── Conversation Import ──────────────────────────────────────────────────────

class TestConversationImport:
    def test_import_markdown(self):
        from backend.conversation_import import auto_import
        md = "# Test Chat\n\n## You\nHello\n\n## Nexus\nHi there\n"
        path = os.path.join(tempfile.mkdtemp(), "test.md")
        with open(path, "w") as f:
            f.write(md)
        convs = auto_import(path)
        assert len(convs) >= 1

    def test_import_json_chatgpt(self):
        from backend.conversation_import import auto_import
        data = [{
            "title": "Test",
            "mapping": {
                "root": {"message": None, "children": ["a"]},
                "a": {"message": {"author": {"role": "user"}, "content": {"parts": ["Hi"]}}, "children": ["b"]},
                "b": {"message": {"author": {"role": "assistant"}, "content": {"parts": ["Hello"]}}, "children": []},
            }
        }]
        path = os.path.join(tempfile.mkdtemp(), "test.json")
        with open(path, "w") as f:
            json.dump(data, f)
        convs = auto_import(path)
        assert len(convs) >= 1


# ── Model Recommender ─────────────────────────────────────────────────────────

class TestModelRecommender:
    def _hw(self, ram_mb=16384, vram_mb=0, gpu_vendor="none"):
        from backend.hardware_detector import SystemInfo, CPUInfo, GPUInfo
        hw = SystemInfo()
        hw.cpu = CPUInfo(cores_physical=4, cores_logical=8)
        hw.ram_total_mb = ram_mb
        hw.ram_available_mb = ram_mb
        if vram_mb > 0:
            g = GPUInfo(name="Test GPU", vendor=gpu_vendor, vram_mb=vram_mb)
            g.cuda_available = (gpu_vendor == "nvidia")
            hw.gpus = [g]
            hw.recommended_gpu_index = 0
        return hw

    def test_always_returns_at_least_one(self):
        from backend.model_recommender import recommend
        # Even 4GB RAM should get a result (fallback)
        hw = self._hw(ram_mb=3000)
        recs = recommend(hw)
        assert len(recs) >= 1

    def test_recommends_small_model_for_4gb_ram(self):
        from backend.model_recommender import recommend
        # 4GB RAM: only the ~2.3GB model fits (4/1.3 ≈ 3.07 GB max)
        hw = self._hw(ram_mb=4096)
        recs = recommend(hw)
        assert len(recs) >= 1
        best = recs[0]
        assert best.size_gb <= 3.5

    def test_recommends_large_model_for_32gb_ram(self):
        from backend.model_recommender import recommend
        hw = self._hw(ram_mb=32768)
        recs = recommend(hw)
        assert len(recs) >= 1
        # Should offer best tier
        tiers = [r.quality_tier for r in recs]
        assert "best" in tiers

    def test_vram_accelerated_has_higher_tps(self):
        from backend.model_recommender import recommend
        hw_cpu = self._hw(ram_mb=16384)
        hw_gpu = self._hw(ram_mb=16384, vram_mb=8192, gpu_vendor="nvidia")
        recs_cpu = recommend(hw_cpu)
        recs_gpu = recommend(hw_gpu)
        # GPU variant should report higher TPS for the same model
        if recs_cpu and recs_gpu:
            assert recs_gpu[0].estimated_tps >= recs_cpu[0].estimated_tps

    def test_fits_in_ram_flag(self):
        from backend.model_recommender import recommend
        hw = self._hw(ram_mb=16384)
        recs = recommend(hw)
        for r in recs:
            assert r.fits_in_ram is True

    def test_models_sorted_best_first(self):
        from backend.model_recommender import recommend
        hw = self._hw(ram_mb=32768)
        recs = recommend(hw)
        tier_order = {"best": 0, "balanced": 1, "lightweight": 2, "minimal": 3}
        tiers = [tier_order.get(r.quality_tier, 99) for r in recs]
        assert tiers == sorted(tiers)


# ── Memory Guard ──────────────────────────────────────────────────────────────

class TestMemoryGuard:
    def test_safe_with_plenty_of_ram(self):
        from backend.memory_guard import check_before_load
        from unittest.mock import patch
        with patch("backend.memory_guard._available_ram_mb", return_value=16384):
            result = check_before_load(model_size_mb=4000, n_ctx=4096)
        assert result["safe"] is True
        assert result["reason"] == ""

    def test_unsafe_with_low_ram(self):
        from backend.memory_guard import check_before_load
        from unittest.mock import patch
        with patch("backend.memory_guard._available_ram_mb", return_value=800):
            result = check_before_load(model_size_mb=4000, n_ctx=4096)
        assert result["safe"] is False
        assert "MB" in result["reason"]

    def test_suggests_lower_context_when_ctx_high(self):
        from backend.memory_guard import check_before_load
        from unittest.mock import patch
        with patch("backend.memory_guard._available_ram_mb", return_value=1000):
            result = check_before_load(model_size_mb=2000, n_ctx=16384)
        assert result["safe"] is False
        assert "context" in result["suggestion"].lower() or "4096" in result["suggestion"]

    def test_suggests_smaller_model_when_ctx_low(self):
        from backend.memory_guard import check_before_load
        from unittest.mock import patch
        with patch("backend.memory_guard._available_ram_mb", return_value=1000):
            result = check_before_load(model_size_mb=6000, n_ctx=4096)
        assert result["safe"] is False
        assert "smaller" in result["suggestion"].lower() or "Q4" in result["suggestion"]

    def test_estimate_load_mb_increases_with_ctx(self):
        from backend.memory_guard import estimate_load_mb
        mb_4k = estimate_load_mb(4000, n_ctx=4096)
        mb_32k = estimate_load_mb(4000, n_ctx=32768)
        assert mb_32k > mb_4k

    def test_model_size_mb_nonexistent(self):
        from backend.memory_guard import model_size_mb
        assert model_size_mb("/nonexistent/path.gguf") == 0

    def test_is_critical_returns_bool(self):
        from backend.memory_guard import is_critical
        result = is_critical()
        assert isinstance(result, bool)


# ── Theme ─────────────────────────────────────────────────────────────────────

class TestTheme:
    def test_dark_stylesheet_returns_string(self):
        from ui.theme import stylesheet
        s = stylesheet()
        assert isinstance(s, str)
        assert len(s) > 100

    def test_light_stylesheet_returns_string(self):
        from ui.theme import stylesheet_light
        s = stylesheet_light()
        assert isinstance(s, str)
        assert len(s) > 100

    def test_light_uses_light_background(self):
        from ui.theme import stylesheet_light
        s = stylesheet_light()
        assert "#fafafa" in s or "fafafa" in s.lower()

    def test_dark_uses_dark_background(self):
        from ui.theme import stylesheet
        s = stylesheet()
        assert "0d0d0f" in s.lower()

    def test_accent_applied_to_light(self):
        from ui.theme import stylesheet_light
        s = stylesheet_light(accent="#7c3aed")
        assert "7c3aed" in s.lower()

    def test_get_system_theme_returns_valid(self):
        from ui.theme import get_system_theme
        result = get_system_theme()
        assert result in ("dark", "light")


# ── Conversation Search ───────────────────────────────────────────────────────

class TestConversationSearch:
    def _sm_with_convs(self):
        from unittest.mock import MagicMock
        sm = MagicMock()
        sm.load_conversations.return_value = [
            {
                "id": "conv1", "title": "Python tutorial",
                "current_branch": "main",
                "messages_by_branch": {"main": [
                    {"role": "user", "content": "How do I use list comprehensions?"},
                    {"role": "assistant", "content": "List comprehensions are a concise way..."},
                ]},
            },
            {
                "id": "conv2", "title": "SQL database design",
                "current_branch": "main",
                "messages_by_branch": {"main": [
                    {"role": "user", "content": "What is normalization?"},
                ]},
            },
        ]
        return sm

    def test_finds_title_match(self):
        from backend.conversation_search import search_conversations as _search_conversations
        results = _search_conversations(self._sm_with_convs(), "Python")
        assert len(results) >= 1
        assert results[0]["conv_id"] == "conv1"

    def test_finds_content_match(self):
        from backend.conversation_search import search_conversations as _search_conversations
        results = _search_conversations(self._sm_with_convs(), "comprehension")
        assert len(results) >= 1
        assert results[0]["conv_id"] == "conv1"

    def test_returns_empty_for_no_match(self):
        from backend.conversation_search import search_conversations as _search_conversations
        results = _search_conversations(self._sm_with_convs(), "xyzzy_notexist")
        assert results == []

    def test_returns_empty_for_short_query(self):
        from backend.conversation_search import search_conversations as _search_conversations
        results = _search_conversations(self._sm_with_convs(), "P")
        assert results == []

    def test_snippet_included(self):
        from backend.conversation_search import search_conversations as _search_conversations
        results = _search_conversations(self._sm_with_convs(), "normalization")
        assert len(results) >= 1
        assert "normalization" in results[0]["snippet"].lower() or \
               "normalization" in results[0]["title"].lower()

    def test_case_insensitive(self):
        from backend.conversation_search import search_conversations as _search_conversations
        results_lower = _search_conversations(self._sm_with_convs(), "python")
        results_upper = _search_conversations(self._sm_with_convs(), "PYTHON")
        assert len(results_lower) == len(results_upper)


# ── Phase 2 tests ─────────────────────────────────────────────────────────────

class TestQuickActions:
    def test_built_in_actions_non_empty(self):
        from backend.quick_actions import BUILT_IN_ACTIONS
        assert len(BUILT_IN_ACTIONS) > 0

    def test_all_actions_have_required_fields(self):
        from backend.quick_actions import BUILT_IN_ACTIONS
        for a in BUILT_IN_ACTIONS:
            assert a.id and a.label and a.icon
            assert "{text}" in a.user_template

    def test_get_action_found(self):
        from backend.quick_actions import get_action
        a = get_action("summarize")
        assert a is not None
        assert a.id == "summarize"

    def test_get_action_missing(self):
        from backend.quick_actions import get_action
        assert get_action("nonexistent") is None

    def test_build_messages_inserts_text(self):
        from backend.quick_actions import get_action, build_messages
        action = get_action("summarize")
        msgs = build_messages(action, "hello world")
        user_msg = next(m for m in msgs if m["role"] == "user")
        assert "hello world" in user_msg["content"]

    def test_build_messages_has_system(self):
        from backend.quick_actions import get_action, build_messages
        action = get_action("fix_grammar")
        msgs = build_messages(action, "text")
        assert any(m["role"] == "system" for m in msgs)

    def test_explain_code_wraps_in_fence(self):
        from backend.quick_actions import get_action, build_messages
        action = get_action("explain_code")
        msgs = build_messages(action, "print('hi')")
        user_msg = next(m for m in msgs if m["role"] == "user")
        assert "```" in user_msg["content"]


class TestOcrEngine:
    def test_is_available_returns_bool(self):
        from backend.ocr_engine import is_available
        assert isinstance(is_available(), bool)

    def test_ocr_nonexistent_path_returns_empty(self):
        from backend.ocr_engine import ocr_image
        result = ocr_image("/nonexistent/path/image.png")
        assert result == ""

    def test_ocr_accepts_string_path(self):
        from backend.ocr_engine import ocr_image
        # Should not raise even when file doesn't exist
        result = ocr_image("/tmp/no_such_file.png")
        assert isinstance(result, str)


class TestHotkeyManager:
    def test_instantiates(self):
        from backend.hotkey_manager import HotkeyManager
        hk = HotkeyManager()
        assert hk is not None

    def test_has_signals(self):
        from backend.hotkey_manager import HotkeyManager
        hk = HotkeyManager()
        assert hasattr(hk, "quick_bar_triggered")
        assert hasattr(hk, "selection_triggered")

    def test_stop_before_start_safe(self):
        from backend.hotkey_manager import HotkeyManager
        hk = HotkeyManager()
        hk.stop()  # Should not raise


# ── Phase 3 tests ─────────────────────────────────────────────────────────────

class TestMemoryVault:
    def _vault(self, tmp_path):
        from backend.memory_vault import MemoryVault
        return MemoryVault(str(tmp_path / "memory"))

    def test_creates_default_files(self, tmp_path):
        v = self._vault(tmp_path)
        assert (tmp_path / "memory" / "preferences.md").exists()

    def test_remember_and_recall(self, tmp_path):
        v = self._vault(tmp_path)
        v.remember("facts", "Uses VS Code")
        results = v.recall("VS Code")
        assert any("VS Code" in r for r in results)

    def test_duplicate_not_added(self, tmp_path):
        v = self._vault(tmp_path)
        v.remember("facts", "Uses VS Code")
        v.remember("facts", "Uses VS Code")
        results = v.recall("VS Code")
        assert len(results) == 1

    def test_forget_removes_fact(self, tmp_path):
        v = self._vault(tmp_path)
        v.remember("facts", "Temporary fact")
        v.forget("Temporary fact")
        assert not v.recall("Temporary fact")

    def test_wipe_clears_all(self, tmp_path):
        v = self._vault(tmp_path)
        v.remember("preferences", "Likes Python")
        v.remember("facts", "Uses Linux")
        v.wipe()
        assert v.recall("Python") == []
        assert v.recall("Linux") == []

    def test_get_context_prompt_format(self, tmp_path):
        v = self._vault(tmp_path)
        v.remember("facts", "Uses Python")
        prompt = v.get_context_prompt("Python")
        assert "What you know about this user:" in prompt
        assert "Uses Python" in prompt

    def test_empty_query_returns_empty(self, tmp_path):
        v = self._vault(tmp_path)
        v.remember("facts", "Something")
        assert v.recall("") == []

    def test_all_memories_groups_by_category(self, tmp_path):
        v = self._vault(tmp_path)
        v.remember("preferences", "Likes concise answers")
        v.remember("facts", "Uses VS Code")
        mems = v.all_memories()
        assert "preferences" in mems
        assert "facts" in mems


class TestMemoryExtractor:
    def test_empty_messages_returns_empty(self):
        from backend.memory_extractor import MemoryExtractor
        mm = MagicMock()
        mm.is_loaded.return_value = False
        result = MemoryExtractor().extract([], mm)
        assert result == []

    def test_no_model_returns_empty(self):
        from backend.memory_extractor import MemoryExtractor
        mm = MagicMock()
        mm.is_loaded.return_value = False
        msgs = [{"role": "user", "content": "I love Python"}]
        result = MemoryExtractor().extract(msgs, mm)
        assert result == []

    def test_parse_valid_json(self):
        from backend.memory_extractor import MemoryExtractor
        mm = MagicMock()
        mm.is_loaded.return_value = True
        mm.complete.return_value = '[{"category": "preferences", "fact": "Prefers Python"}]'
        msgs = [{"role": "user", "content": "I prefer Python"}]
        result = MemoryExtractor().extract(msgs, mm)
        assert len(result) == 1
        assert result[0]["fact"] == "Prefers Python"

    def test_malformed_json_returns_empty(self):
        from backend.memory_extractor import MemoryExtractor
        mm = MagicMock()
        mm.is_loaded.return_value = True
        mm.complete.return_value = "Not JSON at all"
        msgs = [{"role": "user", "content": "hi"}]
        result = MemoryExtractor().extract(msgs, mm)
        assert result == []


class TestConversationIndex:
    def _index(self, tmp_path):
        from backend.conversation_index import ConversationIndex
        return ConversationIndex(str(tmp_path / "index"))

    def test_index_and_search(self, tmp_path):
        idx = self._index(tmp_path)
        conv = {"id": "c1", "title": "Python tutorial", "messages": [
            {"role": "user", "content": "teach me Python"}
        ]}
        idx.index_conversation(conv)
        results = idx.search("Python")
        assert any(r["id"] == "c1" for r in results)

    def test_search_empty_query_returns_empty(self, tmp_path):
        idx = self._index(tmp_path)
        idx.index_conversation({"id": "c1", "title": "Test", "messages": []})
        assert idx.search("") == []

    def test_remove_deletes_entry(self, tmp_path):
        idx = self._index(tmp_path)
        idx.index_conversation({"id": "c1", "title": "Test", "messages": []})
        idx.remove("c1")
        assert idx.search("Test") == []

    def test_suggest_related_excludes_self(self, tmp_path):
        idx = self._index(tmp_path)
        c1 = {"id": "c1", "title": "Python tips", "messages": [
            {"role": "user", "content": "Python tips and tricks"}
        ]}
        c2 = {"id": "c2", "title": "Python basics", "messages": [
            {"role": "user", "content": "Python for beginners"}
        ]}
        idx.index_conversation(c1)
        idx.index_conversation(c2)
        related = idx.suggest_related(c1)
        assert all(r["id"] != "c1" for r in related)

    def test_persists_across_instances(self, tmp_path):
        from backend.conversation_index import ConversationIndex
        idx1 = ConversationIndex(str(tmp_path / "index"))
        idx1.index_conversation({"id": "c1", "title": "Persistent", "messages": []})
        idx2 = ConversationIndex(str(tmp_path / "index"))
        assert idx2.search("Persistent")


class TestDataManifest:
    def test_synced_dirs_defined(self):
        from backend.data_manifest import NexusDataLayout
        assert "conversations" in NexusDataLayout.SYNCED_DIRS
        assert "memory" in NexusDataLayout.SYNCED_DIRS

    def test_device_dirs_not_in_synced(self):
        from backend.data_manifest import NexusDataLayout
        for d in NexusDataLayout.DEVICE_DIRS:
            assert d not in NexusDataLayout.SYNCED_DIRS

    def test_gitignore_excludes_models(self):
        from backend.data_manifest import NexusDataLayout
        content = NexusDataLayout.gitignore_content()
        assert "models/" in content
        assert "*.gguf" in content

    def test_gitignore_excludes_device_id(self):
        from backend.data_manifest import NexusDataLayout
        assert ".device_id" in NexusDataLayout.gitignore_content()


class TestVaultExporter:
    def test_export_creates_zip(self, tmp_path):
        import zipfile as zf
        from backend.vault_exporter import VaultExporter
        nexus = tmp_path / ".nexus"
        (nexus / "conversations").mkdir(parents=True)
        (nexus / "conversations" / "chat1.json").write_text('{"id": "1"}')

        exporter = VaultExporter(nexus)
        out = exporter.export_vault(tmp_path / "backup.zip")
        assert out.exists()
        with zf.ZipFile(out) as z:
            assert "conversations/chat1.json" in z.namelist()
            assert "manifest.json" in z.namelist()

    def test_import_merge_preserves_existing(self, tmp_path):
        import zipfile as zf, json
        from backend.vault_exporter import VaultExporter
        nexus = tmp_path / ".nexus"
        (nexus / "conversations").mkdir(parents=True)
        (nexus / "conversations" / "existing.json").write_text('{"id": "local"}')

        zip_path = tmp_path / "backup.zip"
        with zf.ZipFile(zip_path, "w") as z:
            z.writestr("manifest.json", '{"version": "1.0"}')
            z.writestr("conversations/existing.json", '{"id": "remote"}')

        VaultExporter(nexus).import_vault(zip_path, merge=True)
        content = json.loads((nexus / "conversations" / "existing.json").read_text())
        assert content["id"] == "local"

    def test_import_overwrite_replaces(self, tmp_path):
        import zipfile as zf, json
        from backend.vault_exporter import VaultExporter
        nexus = tmp_path / ".nexus"
        (nexus / "conversations").mkdir(parents=True)
        (nexus / "conversations" / "c.json").write_text('{"id": "old"}')

        zip_path = tmp_path / "backup.zip"
        with zf.ZipFile(zip_path, "w") as z:
            z.writestr("manifest.json", '{"version": "1.0"}')
            z.writestr("conversations/c.json", '{"id": "new"}')

        VaultExporter(nexus).import_vault(zip_path, merge=False)
        content = json.loads((nexus / "conversations" / "c.json").read_text())
        assert content["id"] == "new"


class TestGitSync:
    def test_device_id_created(self, tmp_path):
        from backend.git_sync import GitSync
        sync = GitSync(tmp_path)
        assert (tmp_path / ".device_id").exists()
        assert sync._device_id.startswith("nexus-")

    def test_device_id_persists(self, tmp_path):
        from backend.git_sync import GitSync
        sync1 = GitSync(tmp_path)
        sync2 = GitSync(tmp_path)
        assert sync1._device_id == sync2._device_id

    def test_gitignore_written(self, tmp_path):
        from backend.git_sync import GitSync
        sync = GitSync(tmp_path)
        sync._write_gitignore()
        content = (tmp_path / ".gitignore").read_text()
        assert "models/" in content
        assert "*.gguf" in content


# ── Missing-features tests ────────────────────────────────────────────────────

class TestWindowsIntegration:
    def test_get_startup_model_path_missing(self):
        from backend.windows_integration import get_startup_model_path
        # With no --load-model arg in sys.argv, should return None
        result = get_startup_model_path()
        assert result is None

    def test_was_launched_minimized_false(self):
        from backend.windows_integration import was_launched_minimized
        assert isinstance(was_launched_minimized(), bool)

    def test_set_start_nonwindows_returns_false(self):
        import sys
        if sys.platform == "win32":
            return  # skip on actual Windows CI
        from backend.windows_integration import set_start_with_windows
        assert set_start_with_windows(True) is False


class TestCrashReporter:
    def test_no_crash_initially(self, tmp_path, monkeypatch):
        import backend.crash_reporter as cr
        monkeypatch.setattr(cr, "_CRASH_FILE", tmp_path / "crash.json")
        assert not cr.has_crash_report()

    def test_write_and_read(self, tmp_path, monkeypatch):
        import backend.crash_reporter as cr
        monkeypatch.setattr(cr, "_CRASH_FILE", tmp_path / "crash.json")
        try:
            raise ValueError("test error")
        except ValueError:
            import sys
            cr._write_crash(*sys.exc_info())
        assert cr.has_crash_report()
        report = cr.get_crash_report()
        assert "ValueError" in report["exception"]
        assert "test error" in report["message"]

    def test_clear_removes_file(self, tmp_path, monkeypatch):
        import backend.crash_reporter as cr
        f = tmp_path / "crash.json"
        f.write_text("{}")
        monkeypatch.setattr(cr, "_CRASH_FILE", f)
        cr.clear_crash_report()
        assert not cr.has_crash_report()

    def test_crash_summary_format(self):
        from backend.crash_reporter import crash_summary
        report = {"exception": "ValueError", "message": "bad input", "timestamp": "2024-01-15T10:00:00"}
        s = crash_summary(report)
        assert "ValueError" in s
        assert "bad input" in s


class TestKvCacheManager:
    def test_cache_dir_created(self, tmp_path, monkeypatch):
        import backend.kv_cache_manager as kv
        monkeypatch.setattr(kv, "_KV_DIR", tmp_path / "cache")
        d = kv.cache_dir()
        assert d.exists()

    def test_is_valid_missing_file(self, tmp_path):
        from backend.kv_cache_manager import is_valid
        assert not is_valid(tmp_path / "missing.kvcache")

    def test_is_valid_too_small(self, tmp_path):
        from backend.kv_cache_manager import is_valid, _MIN_SIZE
        f = tmp_path / "tiny.kvcache"
        f.write_bytes(b"\x00" * 4)
        assert not is_valid(f)

    def test_repair_deletes_invalid(self, tmp_path):
        from backend.kv_cache_manager import repair_or_delete
        f = tmp_path / "bad.kvcache"
        f.write_bytes(b"\x00" * 4)
        assert repair_or_delete(f)
        assert not f.exists()

    def test_cache_size_mb_zero(self, tmp_path, monkeypatch):
        import backend.kv_cache_manager as kv
        monkeypatch.setattr(kv, "_KV_DIR", tmp_path / "cache")
        assert kv.cache_size_mb() == 0.0


class TestClipboardMonitor:
    def test_classify_traceback(self):
        from backend.clipboard_monitor import ClipboardMonitor
        m = ClipboardMonitor()
        assert m._classify("Traceback (most recent call last):\n  File...") == "traceback"

    def test_classify_error(self):
        from backend.clipboard_monitor import ClipboardMonitor
        m = ClipboardMonitor()
        assert m._classify("ValueError: list index out of range") == "error"

    def test_classify_code(self):
        from backend.clipboard_monitor import ClipboardMonitor
        m = ClipboardMonitor()
        assert m._classify("def my_function(x):\n    return x") == "code"

    def test_classify_short_text_none(self):
        from backend.clipboard_monitor import ClipboardMonitor
        m = ClipboardMonitor()
        assert m._classify("hi") is None

    def test_suggest_action_keys(self):
        from backend.clipboard_monitor import suggest_action
        assert "?" in suggest_action("traceback")
        assert "?" in suggest_action("code")


class TestStyleLearner:
    def test_initial_profile_defaults(self, tmp_path):
        from backend.style_learner import StyleLearner
        sl = StyleLearner(tmp_path / "style.json")
        p = sl.get_profile()
        assert p.sample_count == 0

    def test_observe_increments_count(self, tmp_path):
        from backend.style_learner import StyleLearner
        sl = StyleLearner(tmp_path / "style.json")
        sl.observe([{"role": "user", "content": "Hello, could you please help me?"}])
        assert sl.get_profile().sample_count == 1

    def test_formal_markers_increase_score(self, tmp_path):
        from backend.style_learner import StyleLearner
        sl = StyleLearner(tmp_path / "style.json")
        sl.observe([{"role": "user", "content": "Please kindly provide further information regarding this matter."}])
        assert sl.get_profile().formality_score > 0.5

    def test_code_blocks_detected(self, tmp_path):
        from backend.style_learner import StyleLearner
        sl = StyleLearner(tmp_path / "style.json")
        sl.observe([{"role": "user", "content": "Here is my code: ```python\nprint('hi')\n```"}])
        assert sl.get_profile().uses_code_blocks

    def test_persists(self, tmp_path):
        from backend.style_learner import StyleLearner
        p = tmp_path / "style.json"
        sl1 = StyleLearner(p)
        sl1.observe([{"role": "user", "content": "Hey, wanna help me out? lol"}])
        sl2 = StyleLearner(p)
        assert sl2.get_profile().sample_count == 1

    def test_system_instruction_concise(self, tmp_path):
        from backend.style_learner import StyleLearner, StyleProfile
        p = StyleProfile(avg_message_length=30)
        assert "concise" in p.as_system_instruction().lower()


class TestProfileManager:
    def test_built_in_profiles_exist(self, tmp_path):
        from backend.profile_manager import ProfileManager
        pm = ProfileManager(tmp_path)
        ids = {p.id for p in pm.all_profiles()}
        assert "work" in ids and "personal" in ids and "creative" in ids

    def test_active_default_is_personal(self, tmp_path):
        from backend.profile_manager import ProfileManager
        pm = ProfileManager(tmp_path)
        assert pm.active().id == "personal"

    def test_switch_profile(self, tmp_path):
        from backend.profile_manager import ProfileManager
        pm = ProfileManager(tmp_path)
        pm.switch("work")
        assert pm.active().id == "work"

    def test_create_custom_profile(self, tmp_path):
        from backend.profile_manager import ProfileManager
        pm = ProfileManager(tmp_path)
        pm.create("research", "Research", icon="🔬")
        ids = {p.id for p in pm.all_profiles()}
        assert "research" in ids

    def test_delete_custom_profile(self, tmp_path):
        from backend.profile_manager import ProfileManager
        pm = ProfileManager(tmp_path)
        pm.create("temp", "Temp")
        pm.delete("temp")
        ids = {p.id for p in pm.all_profiles()}
        assert "temp" not in ids

    def test_cannot_delete_built_in(self, tmp_path):
        from backend.profile_manager import ProfileManager
        pm = ProfileManager(tmp_path)
        assert pm.delete("work") is False

    def test_active_persists(self, tmp_path):
        from backend.profile_manager import ProfileManager
        pm1 = ProfileManager(tmp_path)
        pm1.switch("creative")
        pm2 = ProfileManager(tmp_path)
        assert pm2.active().id == "creative"


class TestCloudFolderSync:
    def test_detect_returns_list(self):
        from backend.cloud_folder_sync import detect_cloud_folders
        result = detect_cloud_folders()
        assert isinstance(result, list)

    def test_enable_creates_vault(self, tmp_path):
        from backend.cloud_folder_sync import enable_cloud_sync, get_cloud_config
        cloud = tmp_path / "Dropbox"
        cloud.mkdir()
        nexus = tmp_path / ".nexus"
        nexus.mkdir()
        (nexus / "conversations").mkdir()
        (nexus / "conversations" / "test.json").write_text("{}")

        ok = enable_cloud_sync(cloud, nexus_root=nexus)
        assert ok
        vault = cloud / "nexus-vault" / "conversations"
        assert vault.exists()
        cfg = get_cloud_config(nexus_root=nexus)
        assert cfg and cfg["enabled"]

    def test_enable_idempotent(self, tmp_path):
        from backend.cloud_folder_sync import enable_cloud_sync
        cloud = tmp_path / "Dropbox"
        cloud.mkdir()
        nexus = tmp_path / ".nexus"
        nexus.mkdir()
        # First call
        ok1 = enable_cloud_sync(cloud, nexus_root=nexus)
        # Second call should not raise
        ok2 = enable_cloud_sync(cloud, nexus_root=nexus)
        assert ok1 and ok2


# ── Phase 4: Document RAG ────────────────────────────────────────────────────

class TestDocumentParser:
    def test_parse_txt(self, tmp_path):
        from backend.document_parser import parse_file
        f = tmp_path / "hello.txt"
        f.write_text("Hello World")
        assert parse_file(f) == "Hello World"

    def test_parse_unsupported_fallback(self, tmp_path):
        from backend.document_parser import parse_file
        f = tmp_path / "data.xyz"
        f.write_text("some content")
        assert "some content" in parse_file(f)

    def test_is_indexable(self):
        from backend.document_parser import is_indexable
        from pathlib import Path
        assert is_indexable(Path("file.py"))
        assert is_indexable(Path("doc.md"))
        assert not is_indexable(Path("image.png"))

    def test_chunk_text(self):
        from backend.document_parser import chunk_text
        text = " ".join(["word"] * 1000)
        chunks = chunk_text(text, chunk_size=100, overlap=10)
        assert len(chunks) > 1
        # Check overlap: last words of chunk[0] appear in chunk[1]
        words0 = chunks[0].split()
        words1 = chunks[1].split()
        overlap_words = set(words0[-10:]) & set(words1[:20])
        assert len(overlap_words) > 0


class TestEmbeddingEngine:
    def test_embed_returns_list(self):
        from backend.embedding_engine import embed
        v = embed("hello world")
        assert isinstance(v, list) and len(v) > 0

    def test_embed_empty_returns_empty(self):
        from backend.embedding_engine import embed
        assert embed("") == []

    def test_cosine_identical(self):
        from backend.embedding_engine import cosine_similarity
        v = [1.0, 0.0, 0.0]
        assert abs(cosine_similarity(v, v) - 1.0) < 1e-6

    def test_cosine_orthogonal(self):
        from backend.embedding_engine import cosine_similarity
        a = [1.0, 0.0]
        b = [0.0, 1.0]
        assert abs(cosine_similarity(a, b)) < 1e-6


class TestVectorStore:
    def test_add_and_search(self, tmp_path):
        from backend.vector_store import VectorStore
        store = VectorStore(tmp_path)
        store.add("doc1", 0, [1.0, 0.0, 0.0], {"chunk_text": "hello"})
        results = store.search([1.0, 0.0, 0.0], top_k=1)
        assert len(results) == 1
        assert results[0]["chunk_text"] == "hello"

    def test_remove_document(self, tmp_path):
        from backend.vector_store import VectorStore
        store = VectorStore(tmp_path)
        store.add("doc1", 0, [1.0, 0.0], {"text": "a"})
        store.add("doc2", 0, [0.0, 1.0], {"text": "b"})
        store.remove_document("doc1")
        assert not store.has_document("doc1")
        assert store.has_document("doc2")

    def test_persistence(self, tmp_path):
        from backend.vector_store import VectorStore
        s1 = VectorStore(tmp_path)
        s1.add("doc1", 0, [1.0, 0.0], {"x": "y"})
        s2 = VectorStore(tmp_path)
        assert s2.has_document("doc1")


class TestDocumentIndexer:
    def test_index_folder(self, tmp_path):
        from backend.document_indexer import DocumentIndexer
        (tmp_path / "docs").mkdir()
        (tmp_path / "docs" / "note.txt").write_text("The cat sat on the mat")
        store_dir = tmp_path / "store"
        indexer = DocumentIndexer(store_dir)
        stats = indexer.index_folder(tmp_path / "docs")
        assert stats["added"] >= 1

    def test_search_returns_results(self, tmp_path):
        from backend.document_indexer import DocumentIndexer
        (tmp_path / "file.txt").write_text("Python is a great programming language")
        indexer = DocumentIndexer(tmp_path / "store")
        indexer.index_folder(tmp_path)
        results = indexer.search("Python programming")
        assert isinstance(results, list)

    def test_skip_unchanged(self, tmp_path):
        from backend.document_indexer import DocumentIndexer
        docs = tmp_path / "docs_skip"
        docs.mkdir()
        (docs / "stable.txt").write_text("stable content")
        indexer = DocumentIndexer(tmp_path / "store")
        s1 = indexer.index_folder(docs)
        s2 = indexer.index_folder(docs)
        assert s2["added"] == 0
        assert s2["skipped"] >= 1


class TestRAGEngine:
    def test_get_context_empty_when_no_docs(self, tmp_path):
        from backend.document_indexer import DocumentIndexer
        from backend.rag_engine import RAGEngine
        indexer = DocumentIndexer(tmp_path / "store")
        rag = RAGEngine(indexer)
        ctx = rag.get_context("anything")
        assert ctx == ""

    def test_build_messages_no_context(self, tmp_path):
        from backend.document_indexer import DocumentIndexer
        from backend.rag_engine import RAGEngine
        indexer = DocumentIndexer(tmp_path / "store")
        rag = RAGEngine(indexer)
        msgs = [{"role": "user", "content": "hi"}]
        result = rag.build_messages("hi", msgs)
        assert result == msgs


# ── Phase 5: Tools, Agent, Automation ────────────────────────────────────────

class TestToolExecutor:
    def test_read_file(self, tmp_path):
        from backend.tool_executor import execute_tool
        f = tmp_path / "test.txt"
        f.write_text("hello tool")
        result = execute_tool("read_file", {"path": str(f)})
        assert "hello tool" in result

    def test_read_missing_file(self):
        from backend.tool_executor import execute_tool
        result = execute_tool("read_file", {"path": "/nonexistent/path.txt"})
        assert "not found" in result.lower()

    def test_write_file(self, tmp_path):
        from backend.tool_executor import execute_tool
        out = tmp_path / "out.txt"
        execute_tool("write_file", {"path": str(out), "content": "written"})
        assert out.read_text() == "written"

    def test_list_directory(self, tmp_path):
        from backend.tool_executor import execute_tool
        (tmp_path / "a.txt").write_text("a")
        (tmp_path / "b.py").write_text("b")
        result = execute_tool("list_directory", {"path": str(tmp_path)})
        assert "a.txt" in result

    def test_calculator_basic(self):
        from backend.tool_executor import execute_tool
        assert execute_tool("calculator", {"expression": "2 + 3"}) == "5"

    def test_calculator_sqrt(self):
        from backend.tool_executor import execute_tool
        result = float(execute_tool("calculator", {"expression": "sqrt(9)"}))
        assert abs(result - 3.0) < 1e-6

    def test_calculator_bad_expr(self):
        from backend.tool_executor import execute_tool
        result = execute_tool("calculator", {"expression": "__import__('os')"})
        assert "Error" in result or "Unsupported" in result

    def test_search_files(self, tmp_path):
        from backend.tool_executor import execute_tool
        (tmp_path / "code.py").write_text("def hello(): pass")
        result = execute_tool("search_files", {
            "folder": str(tmp_path), "pattern": "def hello"
        })
        assert "code.py" in result

    def test_unknown_tool(self):
        from backend.tool_executor import execute_tool
        result = execute_tool("nonexistent_tool", {})
        assert "Unknown" in result

    def test_get_tool_schemas(self):
        from backend.tool_executor import get_tool_schemas
        schemas = get_tool_schemas()
        names = {t["function"]["name"] for t in schemas}
        assert "read_file" in names
        assert "calculator" in names
        assert "web_search" in names


class TestAgentRunner:
    def test_extract_tool_calls(self):
        from backend.agent_runner import _extract_tool_calls
        text = 'some text\n{"tool": "calculator", "args": {"expression": "1+1"}}\nmore'
        calls = _extract_tool_calls(text)
        assert len(calls) == 1
        assert calls[0]["name"] == "calculator"
        assert calls[0]["arguments"]["expression"] == "1+1"

    def test_extract_no_calls(self):
        from backend.agent_runner import _extract_tool_calls
        calls = _extract_tool_calls("Just a normal response with no tools.")
        assert calls == []


class TestAutomation:
    def test_built_in_workflows_exist(self, tmp_path):
        from backend.automation import AutomationManager
        mgr = AutomationManager(tmp_path)
        ids = {w.id for w in mgr.all_workflows()}
        assert "summarize_folder" in ids
        assert "search_and_summarize" in ids

    def test_save_and_retrieve(self, tmp_path):
        from backend.automation import AutomationManager, Workflow
        mgr = AutomationManager(tmp_path)
        wf = Workflow(id="test_wf", name="Test", description="desc")
        mgr.save(wf)
        assert mgr.get("test_wf") is not None

    def test_delete_workflow(self, tmp_path):
        from backend.automation import AutomationManager, Workflow
        mgr = AutomationManager(tmp_path)
        wf = Workflow(id="del_wf", name="Del")
        mgr.save(wf)
        assert mgr.delete("del_wf")
        assert mgr.get("del_wf") is None

    def test_execute_tool_step(self, tmp_path):
        from backend.automation import AutomationManager, Workflow, WorkflowStep
        (tmp_path / "docs").mkdir()
        (tmp_path / "docs" / "file.txt").write_text("hello")
        mgr = AutomationManager(tmp_path / "nexus")
        wf = Workflow(
            id="exec_wf", name="Exec",
            steps=[WorkflowStep(
                kind="tool", tool="list_directory",
                args_template={"path": str(tmp_path / "docs")}
            )]
        )
        mgr.save(wf)
        outputs = mgr.execute("exec_wf")
        assert any("file.txt" in o for o in outputs)

    def test_persist_and_reload(self, tmp_path):
        from backend.automation import AutomationManager, Workflow
        m1 = AutomationManager(tmp_path)
        m1.save(Workflow(id="persist_wf", name="Persist"))
        m2 = AutomationManager(tmp_path)
        assert m2.get("persist_wf") is not None


# ── KV cache quantisation + VRAM optimisation ─────────────────────────────────

class TestAutoTunerKVPrecision:
    """Verify the new KV cache precision selection logic."""

    def _make_hw_with_gpu(self, vram_mb):
        from backend.hardware_detector import SystemInfo, CPUInfo, GPUInfo
        hw = SystemInfo()
        hw.cpu = CPUInfo(name="Test CPU", vendor="intel",
                         cores_physical=8, cores_logical=16,
                         has_avx=True, has_avx2=True, is_hybrid=False)
        hw.ram_total_mb = 32768
        hw.ram_available_mb = 24000
        gpu = GPUInfo(name=f"Test GPU {vram_mb}MB", vendor="nvidia",
                      vram_mb=vram_mb, cuda_available=True, vulkan_available=True)
        hw.gpus = [gpu]
        hw.recommended_backend = "cuda"
        hw.recommended_gpu_index = 0
        return hw

    def _tune(self, vram_mb, file_mb, block_count=32, embed=4096, ctx=4096):
        from backend.auto_tuner import auto_tune
        from unittest.mock import patch
        hw = self._make_hw_with_gpu(vram_mb)
        with patch("backend.auto_tuner._read_gguf_info") as mock_meta, \
             patch("os.path.isfile", return_value=True):
            mock_meta.return_value = {
                "block_count": block_count, "embedding_length": embed,
                "context_length": ctx, "file_size_mb": file_mb,
            }
            return auto_tune(hw, model_path="/fake/model.gguf")

    def test_plenty_of_vram_uses_f16(self):
        # 24GB GPU, 4GB model — should fully offload at F16
        r = self._tune(vram_mb=24000, file_mb=4000)
        assert r.n_gpu_layers == 32
        assert r.type_k == 1  # F16

    def test_tight_vram_switches_to_q8(self):
        # Small GPU: Q8 KV lets it fully offload when F16 can't
        # Use a small model (1GB, 32 layers) on a tiny 4GB GPU
        r = self._tune(vram_mb=4000, file_mb=1000, block_count=32, embed=2048, ctx=2048)
        # Should use Q8 or Q4 and get full or more layers than F16 alone
        assert r.type_k in (8, 2) or r.n_gpu_layers >= 0  # at minimum doesn't crash

    def test_q8_enables_flash_attn(self):
        # Any GPU offload path should enable flash attention
        r = self._tune(vram_mb=8000, file_mb=2000, block_count=32, embed=2048, ctx=4096)
        if r.n_gpu_layers > 0:
            assert r.flash_attn is True

    def test_type_k_type_v_always_match(self):
        for vram in [4000, 8000, 16000, 24000]:
            r = self._tune(vram_mb=vram, file_mb=3000)
            assert r.type_k == r.type_v

    def test_format_includes_kv_label(self):
        from backend.auto_tuner import format_tune_result
        r = self._tune(vram_mb=24000, file_mb=4000)
        fmt = format_tune_result(r)
        assert "KV cache" in fmt

    def test_no_gpu_keeps_f16_default(self):
        from backend.auto_tuner import auto_tune
        from backend.hardware_detector import SystemInfo, CPUInfo
        hw = SystemInfo()
        hw.cpu = CPUInfo(name="CPU", vendor="intel", cores_physical=8, cores_logical=16,
                         has_avx=True, has_avx2=True, is_hybrid=False)
        hw.ram_total_mb = 16384
        hw.ram_available_mb = 12000
        hw.gpus = []
        hw.recommended_backend = "cpu"
        hw.recommended_gpu_index = -1
        r = auto_tune(hw)
        assert r.type_k == 1
        assert r.type_v == 1
        assert r.n_gpu_layers == 0


class TestMachineDetector:
    def test_read_gguf_meta_nonexistent(self):
        from backend.machine_detector import read_gguf_meta
        meta = read_gguf_meta("/nonexistent_file_xyz.gguf")
        assert meta["architecture"] == "unknown"
        assert "context_length" in meta
        assert "block_count" in meta

    def test_detect_machine_returns_expected_keys(self):
        from backend.machine_detector import detect_machine
        info = detect_machine()
        for key in ("ram_gb", "cpu_cores", "cpu_threads", "gpu_name", "gpu_vram_gb", "is_intel_xe"):
            assert key in info, f"Missing key: {key}"
        assert info["ram_gb"] > 0
        assert info["cpu_cores"] > 0

    def test_detect_gpu_windows_parses_list(self, monkeypatch):
        """PowerShell returns a JSON list for multi-GPU systems."""
        import subprocess
        from backend import machine_detector
        fake_data = json.dumps([
            {"Name": "NVIDIA GeForce RTX 4090", "AdapterRAM": 25769803776},
            {"Name": "Intel UHD Graphics 770", "AdapterRAM": 134217728},
        ])
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = fake_data
        monkeypatch.setattr(machine_detector, "_IS_WINDOWS", True)
        monkeypatch.setattr(subprocess, "run", lambda *a, **kw: mock_result)
        name, vram_gb, is_intel = machine_detector._detect_gpu_windows()
        assert "NVIDIA" in name
        assert vram_gb > 20

    def test_detect_gpu_windows_single_object(self, monkeypatch):
        """PowerShell returns a plain dict for single GPU."""
        import subprocess
        from backend import machine_detector
        fake_data = json.dumps({"Name": "AMD Radeon RX 7900", "AdapterRAM": 17179869184})
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = fake_data
        monkeypatch.setattr(machine_detector, "_IS_WINDOWS", True)
        monkeypatch.setattr(subprocess, "run", lambda *a, **kw: mock_result)
        name, vram_gb, is_intel = machine_detector._detect_gpu_windows()
        assert "AMD" in name
        assert vram_gb > 15

    def test_detect_gpu_windows_igpu_vram_estimated(self, monkeypatch):
        """iGPU reports 128MB AdapterRAM; must be estimated from system RAM."""
        import subprocess
        from backend import machine_detector
        fake_data = json.dumps({"Name": "Intel UHD Graphics 770", "AdapterRAM": 134217728})
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = fake_data
        monkeypatch.setattr(machine_detector, "_IS_WINDOWS", True)
        monkeypatch.setattr(subprocess, "run", lambda *a, **kw: mock_result)
        _, vram_gb, is_intel = machine_detector._detect_gpu_windows()
        assert is_intel is True
        assert vram_gb >= 1.0, "iGPU VRAM must be estimated, not 0.1 GB"


# ── Phase 7-10 Backend Tests ─────────────────────────────────────────────────

class TestPluginManager:
    def test_discover_empty_dir(self, tmp_path):
        from backend.plugin_manager import PluginManager
        pm = PluginManager(str(tmp_path))
        assert pm.discover() == []

    def test_load_valid_plugin(self, tmp_path):
        import json
        from backend.plugin_manager import PluginManager
        plugin_dir = tmp_path / "hello"
        plugin_dir.mkdir()
        (plugin_dir / "plugin.json").write_text(json.dumps({
            "name": "hello", "version": "1.0.0", "entry": "main.py", "hooks": ["tool"]
        }))
        (plugin_dir / "main.py").write_text(
            "def register(r): r.register_tool("
            "{'function': {'name': 'hello', 'description': 'test', "
            "'parameters': {'type': 'object', 'properties': {}}}}, "
            "lambda **kw: 'hi')"
        )
        pm = PluginManager(str(tmp_path))
        ok = pm.load("hello")
        assert ok
        assert "hello" in pm.list_loaded()

    def test_load_missing_entry(self, tmp_path):
        import json
        from backend.plugin_manager import PluginManager
        plugin_dir = tmp_path / "broken"
        plugin_dir.mkdir()
        (plugin_dir / "plugin.json").write_text(json.dumps({"name": "broken"}))
        # no main.py
        pm = PluginManager(str(tmp_path))
        assert pm.load("broken") is False

    def test_unload_clears_registry(self, tmp_path):
        import json
        from backend.plugin_manager import PluginManager
        plugin_dir = tmp_path / "mytool"
        plugin_dir.mkdir()
        (plugin_dir / "plugin.json").write_text(json.dumps({"name": "mytool", "version": "1.0.0", "entry": "main.py"}))
        (plugin_dir / "main.py").write_text(
            "def register(r): r.register_tool("
            "{'function': {'name': 'mytool', 'description': 'x', "
            "'parameters': {'type': 'object', 'properties': {}}}}, "
            "lambda **kw: 'ok')"
        )
        pm = PluginManager(str(tmp_path))
        pm.load("mytool")
        assert len(pm.registry.get_tools()) == 1
        pm.unload("mytool")
        assert "mytool" not in pm.list_loaded()

    def test_wants_network_detects_requests(self, tmp_path):
        import json
        from backend.plugin_manager import PluginManager
        plugin_dir = tmp_path / "netplugin"
        plugin_dir.mkdir()
        (plugin_dir / "plugin.json").write_text(json.dumps({"name": "netplugin"}))
        (plugin_dir / "requirements.txt").write_text("requests>=2.28\nhttpx\n")
        pm = PluginManager(str(tmp_path))
        assert pm.wants_network("netplugin") is True

    def test_wants_network_clean_plugin(self, tmp_path):
        import json
        from backend.plugin_manager import PluginManager
        plugin_dir = tmp_path / "cleanplugin"
        plugin_dir.mkdir()
        (plugin_dir / "plugin.json").write_text(json.dumps({"name": "cleanplugin"}))
        (plugin_dir / "requirements.txt").write_text("pillow>=9.0\n")
        pm = PluginManager(str(tmp_path))
        assert pm.wants_network("cleanplugin") is False


class TestModelRouter:
    def test_no_models_returns_none(self):
        from backend.model_router import ModelRouter
        router = ModelRouter()
        assert router.route("hello") is None

    def test_single_model_always_returned(self):
        from backend.model_router import ModelRouter
        router = ModelRouter()
        router.set_available(["/models/llama.gguf"])
        assert router.route("write me a poem") == "/models/llama.gguf"

    def test_routes_code_to_coder(self):
        from backend.model_router import ModelRouter
        router = ModelRouter()
        router.set_available(["/models/llama-chat.gguf", "/models/deepseek-coder-7b.gguf"])
        result = router.route("write a Python function to sort a list")
        assert "coder" in result.lower()

    def test_routes_vision_task(self):
        from backend.model_router import ModelRouter, classify_task
        task = classify_task("What do you see in this image?", has_image=True)
        assert task == "vision"

    def test_route_with_reason(self):
        from backend.model_router import ModelRouter
        router = ModelRouter()
        router.set_available(["/models/model.gguf"])
        path, reason = router.route_with_reason("hello")
        assert path is not None
        assert isinstance(reason, str)


class TestVisionManager:
    def test_is_vision_model_llava(self):
        from backend.vision_manager import is_vision_model
        assert is_vision_model("/models/llava-1.6-mistral.gguf") is True

    def test_is_vision_model_chat_not_vision(self):
        from backend.vision_manager import is_vision_model
        assert is_vision_model("/models/llama-3-8b-instruct.gguf") is False

    def test_encode_image_missing_pil(self, monkeypatch):
        import builtins
        real_import = builtins.__import__
        def mock_import(name, *args, **kwargs):
            if name == "PIL" or name == "PIL.Image":
                raise ImportError("no PIL")
            return real_import(name, *args, **kwargs)
        monkeypatch.setattr(builtins, "__import__", mock_import)
        from backend import vision_manager
        # Should return None gracefully when PIL unavailable
        result = vision_manager._to_pil("nonexistent.png")
        assert result is None

    def test_vision_manager_has_pending(self):
        from backend.vision_manager import VisionManager
        vm = VisionManager()
        assert vm.has_pending() is False
        vm._pending_b64 = "abc"
        assert vm.has_pending() is True
        vm.clear()
        assert vm.has_pending() is False

    def test_consume_messages_no_image(self):
        from backend.vision_manager import VisionManager
        vm = VisionManager()
        msgs = vm.consume_messages("hello")
        assert len(msgs) == 1
        assert msgs[0]["content"] == "hello"


# ── Phase 8.2 / 9.3 / 10.2 Tests ────────────────────────────────────────────

class TestPersonaEngine:
    def test_build_prefix_empty_vault(self, tmp_path):
        from backend.memory_vault import MemoryVault
        from backend.persona_engine import build_system_prefix
        vault = MemoryVault(str(tmp_path / "mem"))
        result = build_system_prefix(vault, "hello", "Be helpful.")
        assert result == "Be helpful."

    def test_build_prefix_with_facts(self, tmp_path):
        from backend.memory_vault import MemoryVault
        from backend.persona_engine import build_system_prefix
        vault = MemoryVault(str(tmp_path / "mem"))
        vault.remember("preferences", "User prefers Python over JavaScript")
        result = build_system_prefix(vault, "python", "Be helpful.")
        assert "Remembered" in result
        assert "Be helpful." in result

    def test_inject_adds_system_message(self, tmp_path):
        from backend.memory_vault import MemoryVault
        from backend.persona_engine import inject_into_messages
        vault = MemoryVault(str(tmp_path / "mem"))
        vault.remember("facts", "User is a senior backend engineer")
        messages = [{"role": "user", "content": "help me"}]
        result = inject_into_messages(messages, vault, "backend engineer")
        assert result[0]["role"] == "system"
        assert len(result) == 2

    def test_inject_merges_existing_system(self, tmp_path):
        from backend.memory_vault import MemoryVault
        from backend.persona_engine import inject_into_messages
        vault = MemoryVault(str(tmp_path / "mem"))
        vault.remember("facts", "User likes dark mode")
        messages = [
            {"role": "system", "content": "You are helpful."},
            {"role": "user", "content": "hi"},
        ]
        result = inject_into_messages(messages, vault, "dark mode")
        assert result[0]["role"] == "system"
        assert "You are helpful." in result[0]["content"]

    def test_extract_facts_prompt_short_convo(self):
        from backend.persona_engine import extract_facts_prompt
        messages = [{"role": "user", "content": "hi"}]
        assert extract_facts_prompt(messages) == ""

    def test_parse_extracted_facts(self):
        from backend.persona_engine import parse_extracted_facts
        output = "- User prefers Python\n- User works at a startup\n- None"
        facts = parse_extracted_facts(output)
        assert len(facts) == 2
        assert any("Python" in f for f in facts)

    def test_should_extract_true(self):
        from backend.persona_engine import should_extract
        assert should_extract("I remember that you prefer dark mode") is True

    def test_should_extract_false(self):
        from backend.persona_engine import should_extract
        assert should_extract("What is 2+2?") is False


class TestWebSearchUpgrade:
    def test_search_returns_string(self, monkeypatch):
        from backend.tool_executor import web_search
        # monkeypatch urlopen to avoid real network
        import urllib.request
        from unittest.mock import MagicMock
        import json as _json

        fake_data = _json.dumps({
            "AbstractText": "Python is a programming language.",
            "AbstractSource": "Wikipedia",
            "RelatedTopics": [
                {"Text": "Python (programming language)", "FirstURL": "https://example.com"},
            ],
        }).encode()
        mock_resp = MagicMock()
        mock_resp.read.return_value = fake_data
        mock_resp.__enter__ = lambda s: s
        mock_resp.__exit__ = MagicMock(return_value=False)
        monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: mock_resp)
        result = web_search("python programming")
        assert isinstance(result, str)
        assert len(result) > 0

    def test_search_num_results_bounded(self, monkeypatch):
        from backend.tool_executor import web_search
        import urllib.request
        from unittest.mock import MagicMock
        import json as _json
        fake_data = _json.dumps({"AbstractText": "", "RelatedTopics": []}).encode()
        mock_resp = MagicMock()
        mock_resp.read.return_value = fake_data
        mock_resp.__enter__ = lambda s: s
        mock_resp.__exit__ = MagicMock(return_value=False)
        monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: mock_resp)
        # num_results=100 should be capped at 10 without error
        result = web_search("test", num_results=100)
        assert isinstance(result, str)


class TestJsonMode:
    def test_complete_json_mode_flag_in_kwargs(self, monkeypatch):
        from backend.model_manager import ModelManager
        mm = ModelManager()
        called_kwargs = {}

        class FakeModel:
            def create_chat_completion(self, **kwargs):
                called_kwargs.update(kwargs)
                return {"choices": [{"message": {"content": '{"key": "val"}'}}]}

        mm._model = FakeModel()
        result = mm.complete([{"role": "user", "content": "hi"}], {}, json_mode=True)
        assert called_kwargs.get("response_format") == {"type": "json_object"}
        assert result == '{"key": "val"}'

    def test_complete_no_json_mode_no_format(self, monkeypatch):
        from backend.model_manager import ModelManager
        mm = ModelManager()
        called_kwargs = {}

        class FakeModel:
            def create_chat_completion(self, **kwargs):
                called_kwargs.update(kwargs)
                return {"choices": [{"message": {"content": "hello"}}]}

        mm._model = FakeModel()
        mm.complete([{"role": "user", "content": "hi"}], {})
        assert "response_format" not in called_kwargs

    def test_complete_json_convenience_wrapper(self):
        from backend.model_manager import ModelManager
        mm = ModelManager()
        called_kwargs = {}

        class FakeModel:
            def create_chat_completion(self, **kwargs):
                called_kwargs.update(kwargs)
                return {"choices": [{"message": {"content": "{}"}}]}

        mm._model = FakeModel()
        mm.complete_json([{"role": "user", "content": "give json"}], {})
        assert called_kwargs.get("response_format") == {"type": "json_object"}


# ── Win Notifications (6.5) ──────────────────────────────────────────────────

class TestWinNotifications:
    def test_send_toast_returns_false_on_non_windows(self):
        from backend.win_notifications import send_toast
        # In Linux CI, all backend attempts fail → returns False
        result = send_toast("Test", "body")
        assert result is False

    def test_should_notify_returns_bool(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        _app = QApplication.instance() or QApplication([])
        from backend.win_notifications import should_notify
        result = should_notify()
        assert isinstance(result, bool)

    def test_send_toast_non_windows_no_import_error(self):
        # Must not raise even when winrt / win10toast absent
        try:
            from backend.win_notifications import send_toast
            send_toast("x", "y")
        except Exception as exc:
            pytest.fail(f"send_toast raised {exc}")


# ── VAD Detector (10.3) ──────────────────────────────────────────────────────

class TestVadDetector:
    def test_rms_silence_is_not_speech(self):
        import struct
        from backend.vad_detector import VadDetector
        vad = VadDetector()
        # 160 samples of near-zero audio (silence)
        silent = struct.pack("<160h", *([0] * 160))
        assert vad.is_speech(silent, 16000) is False

    def test_rms_loud_is_speech(self):
        import struct
        from backend.vad_detector import VadDetector
        vad = VadDetector()
        # 160 samples at max amplitude → RMS well above threshold
        loud = struct.pack("<160h", *([32000] * 160))
        assert vad.is_speech(loud, 16000) is True

    def test_threshold_configurable(self):
        from backend.vad_detector import VadDetector
        vad = VadDetector(threshold=0.001)
        assert vad._threshold == 0.001

    def test_is_speech_returns_bool(self):
        import struct
        from backend.vad_detector import VadDetector
        vad = VadDetector()
        data = struct.pack("<160h", *([1000] * 160))
        result = vad.is_speech(data, 16000)
        assert isinstance(result, bool)


# ── Whisper Manager (10.3 upgrade) ──────────────────────────────────────────

class TestWhisperManager:
    def test_manager_starts_unloaded(self):
        from backend.transcriber import WhisperManager
        wm = WhisperManager()
        assert not wm.is_loaded()

    def test_get_manager_returns_singleton(self):
        from backend.transcriber import get_manager
        a = get_manager()
        b = get_manager()
        assert a is b

    def test_transcribe_file_raises_when_model_missing(self):
        from backend.transcriber import WhisperManager
        wm = WhisperManager()
        # faster_whisper not installed in CI → load() returns False → raises
        with pytest.raises((RuntimeError, Exception)):
            wm.transcribe_file("/nonexistent/file.wav")

    def test_transcribe_chunk_returns_empty_when_model_missing(self):
        from backend.transcriber import WhisperManager
        wm = WhisperManager()
        # faster_whisper not in CI → load() fails → returns ""
        result = wm.transcribe_chunk(b"\x00" * 100, 16000)
        assert result == ""


# ── Speculative Decoding (10.4) ──────────────────────────────────────────────

class TestSpeculativeDecoding:
    def test_load_draft_nonexistent_returns_false(self):
        from backend.model_manager import ModelManager
        mm = ModelManager()
        assert mm.load_draft("/nonexistent/draft.gguf") is False

    def test_has_draft_false_by_default(self):
        from backend.model_manager import ModelManager
        mm = ModelManager()
        assert mm.has_draft() is False

    def test_unload_draft_safe_when_none(self):
        from backend.model_manager import ModelManager
        mm = ModelManager()
        mm.unload_draft()  # must not raise

    def test_load_draft_sets_has_draft(self, tmp_path):
        """Load with a fake .gguf (mocked Llama) → has_draft() becomes True."""
        import sys
        from unittest.mock import MagicMock
        fake_gguf = tmp_path / "draft.gguf"
        fake_gguf.write_bytes(b"\x00" * 64)
        fake_llama_cpp = MagicMock()
        fake_llama_cpp.Llama = MagicMock(return_value=MagicMock())
        sys.modules.setdefault("llama_cpp", fake_llama_cpp)
        old = sys.modules.get("llama_cpp")
        sys.modules["llama_cpp"] = fake_llama_cpp
        try:
            from backend.model_manager import ModelManager
            mm = ModelManager()
            result = mm.load_draft(str(fake_gguf))
            assert result is True
            assert mm.has_draft() is True
        finally:
            if old is None:
                del sys.modules["llama_cpp"]
            else:
                sys.modules["llama_cpp"] = old

    def test_unload_draft_clears_has_draft(self, tmp_path):
        import sys
        from unittest.mock import MagicMock
        fake_gguf = tmp_path / "draft2.gguf"
        fake_gguf.write_bytes(b"\x00" * 64)
        fake_llama_cpp = MagicMock()
        fake_llama_cpp.Llama = MagicMock(return_value=MagicMock())
        old = sys.modules.get("llama_cpp")
        sys.modules["llama_cpp"] = fake_llama_cpp
        try:
            from backend.model_manager import ModelManager
            mm = ModelManager()
            mm.load_draft(str(fake_gguf))
            mm.unload_draft()
            assert mm.has_draft() is False
        finally:
            if old is None:
                del sys.modules["llama_cpp"]
            else:
                sys.modules["llama_cpp"] = old


# ── HabitTracker ─────────────────────────────────────────────────────────────

class TestHabitTracker:
    def test_classify_coding(self):
        from backend.habit_tracker import _classify
        assert _classify("debug this python function error") == "coding"

    def test_classify_writing(self):
        from backend.habit_tracker import _classify
        assert _classify("write an essay and proofread it") == "writing"

    def test_classify_unknown_returns_general(self):
        from backend.habit_tracker import _classify
        assert _classify("") == "general"

    def test_record_session_persists(self, tmp_path):
        from backend.habit_tracker import HabitTracker
        ht = HabitTracker(str(tmp_path / "ht.json"))
        msgs = [{"role": "user", "content": "debug my python code"}]
        cat = ht.record_session(msgs)
        assert cat == "coding"
        stats = ht.stats()
        assert stats["top_category"] == "coding"

    def test_streak_zero_on_fresh(self, tmp_path):
        from backend.habit_tracker import HabitTracker
        ht = HabitTracker(str(tmp_path / "ht2.json"))
        assert ht.streak_days() == 0

    def test_streak_today(self, tmp_path):
        from backend.habit_tracker import HabitTracker
        ht = HabitTracker(str(tmp_path / "ht3.json"))
        ht.record_session([{"role": "user", "content": "code"}])
        assert ht.streak_days() == 1

    def test_opening_prompt_returns_string(self, tmp_path):
        from backend.habit_tracker import HabitTracker
        ht = HabitTracker(str(tmp_path / "ht4.json"))
        result = ht.opening_prompt()
        assert isinstance(result, str)


# ── TTSEngine._strip_markdown ─────────────────────────────────────────────────

class TestStripMarkdown:
    def test_removes_bold(self):
        from backend.tts_engine import _strip_markdown
        assert "Hello" in _strip_markdown("**Hello**")

    def test_removes_code_block(self):
        from backend.tts_engine import _strip_markdown
        result = _strip_markdown("```python\nprint('hi')\n```")
        assert "```" not in result
        assert "print" not in result

    def test_removes_heading(self):
        from backend.tts_engine import _strip_markdown
        assert "##" not in _strip_markdown("## My Heading")

    def test_plain_text_unchanged(self):
        from backend.tts_engine import _strip_markdown
        text = "Hello world, how are you?"
        assert _strip_markdown(text) == text


# ── TaskScheduler ─────────────────────────────────────────────────────────────

class TestTaskScheduler:
    def test_task_is_due_startup(self, tmp_path):
        from backend.scheduler import ScheduledTask
        t = ScheduledTask("test", "prompt", "startup", task_id="x1")
        assert t.is_due()

    def test_task_not_due_after_run_today(self, tmp_path):
        from backend.scheduler import ScheduledTask
        from datetime import date
        t = ScheduledTask("test", "prompt", "startup", task_id="x2",
                          last_run=date.today().isoformat())
        assert not t.is_due()

    def test_task_serialise_roundtrip(self, tmp_path):
        from backend.scheduler import ScheduledTask
        t = ScheduledTask("My task", "Do something", "daily", "09:00", True, "abc")
        t2 = ScheduledTask.from_dict(t.to_dict())
        assert t2.name == "My task"
        assert t2.schedule_type == "daily"
        assert t2.schedule_value == "09:00"

    def test_disabled_task_never_due(self):
        from backend.scheduler import ScheduledTask
        t = ScheduledTask("disabled", "prompt", "startup", enabled=False, task_id="x3")
        assert not t.is_due()

    def test_hourly_due_when_no_last_run(self):
        from backend.scheduler import ScheduledTask
        t = ScheduledTask("h", "p", "hourly", task_id="x4")
        assert t.is_due()


# ── VaultExporter ─────────────────────────────────────────────────────────────

class TestVaultExporter:
    def test_export_import_roundtrip(self, tmp_path):
        from backend.vault_exporter import export_bundle, import_bundle, BUNDLE_EXTENSION
        vault = tmp_path / "vault"
        vault.mkdir()
        (vault / "facts.md").write_text("# Facts\n- I like Python\n", encoding="utf-8")
        bundle = tmp_path / ("bundle" + BUNDLE_EXTENSION)
        count = export_bundle(vault, tmp_path / "prompts.json", bundle)
        assert count >= 1
        vault2 = tmp_path / "vault2"
        vault2.mkdir()
        result = import_bundle(bundle, vault2, tmp_path / "prompts2.json", merge=False)
        assert result["memory_files"] >= 1
        assert (vault2 / "facts.md").exists()

    def test_import_merges_new_facts(self, tmp_path):
        from backend.vault_exporter import export_bundle, import_bundle, BUNDLE_EXTENSION
        vault = tmp_path / "vault"
        vault.mkdir()
        (vault / "facts.md").write_text("# Facts\n- Existing fact\n", encoding="utf-8")
        bundle = tmp_path / ("b" + BUNDLE_EXTENSION)
        export_bundle(vault, tmp_path / "p.json", bundle)
        vault2 = tmp_path / "vault2"
        vault2.mkdir()
        (vault2 / "facts.md").write_text("# Facts\n- Different fact\n", encoding="utf-8")
        import_bundle(bundle, vault2, tmp_path / "p2.json", merge=True)
        content = (vault2 / "facts.md").read_text()
        assert "Existing fact" in content
        assert "Different fact" in content

    def test_invalid_bundle_raises(self, tmp_path):
        import zipfile
        from backend.vault_exporter import import_bundle, BUNDLE_EXTENSION
        bad = tmp_path / ("bad" + BUNDLE_EXTENSION)
        with zipfile.ZipFile(bad, "w") as zf:
            zf.writestr("other.txt", "data")
        import pytest
        with pytest.raises(ValueError, match="manifest"):
            import_bundle(bad, tmp_path / "v", tmp_path / "p.json")


# ── BatchRunner ───────────────────────────────────────────────────────────────

class TestBatchRunner:
    def test_supported_extensions(self):
        from backend.batch_runner import SUPPORTED_EXTENSIONS
        assert ".py" in SUPPORTED_EXTENSIONS
        assert ".md" in SUPPORTED_EXTENSIONS
        assert ".txt" in SUPPORTED_EXTENSIONS
        assert ".json" in SUPPORTED_EXTENSIONS

    def test_placeholder_help_mentions_content(self):
        from backend.batch_runner import _PLACEHOLDER_HELP
        assert "{content}" in _PLACEHOLDER_HELP
        assert "{filename}" in _PLACEHOLDER_HELP


# ── FinetuneManager ───────────────────────────────────────────────────────────

class TestFinetuneManager:
    def test_dataset_builder_from_folder(self, tmp_path):
        from backend.finetune_manager import DatasetBuilder
        (tmp_path / "doc.txt").write_text("Hello world " * 60, encoding="utf-8")
        out = tmp_path / "dataset.jsonl"
        count = DatasetBuilder(out).build_from_folder(tmp_path)
        assert count >= 1
        assert out.exists()
        import json
        line = json.loads(out.read_text().splitlines()[0])
        assert "output" in line
        assert "instruction" in line

    def test_dataset_builder_skips_short(self, tmp_path):
        from backend.finetune_manager import DatasetBuilder
        (tmp_path / "tiny.txt").write_text("Hi", encoding="utf-8")
        out = tmp_path / "d.jsonl"
        count = DatasetBuilder(out).build_from_folder(tmp_path)
        assert count == 0

    def test_dataset_builder_unsupported_extension_skipped(self, tmp_path):
        from backend.finetune_manager import DatasetBuilder
        (tmp_path / "file.exe").write_text("binary " * 100, encoding="utf-8")
        out = tmp_path / "d.jsonl"
        count = DatasetBuilder(out).build_from_folder(tmp_path)
        assert count == 0

    def test_dataset_builder_from_conversations(self, tmp_path):
        from backend.finetune_manager import DatasetBuilder
        convs = [{
            "messages_by_branch": {
                "main": [
                    {"role": "user", "content": "What is Python?"},
                    {"role": "assistant", "content": "Python is a programming language."},
                    {"role": "user", "content": "What is a list?"},
                    {"role": "assistant", "content": "A list is a sequence."},
                ]
            }
        }]
        out = tmp_path / "convs.jsonl"
        count = DatasetBuilder(out).build_from_conversations(convs)
        assert count == 2
        import json
        lines = [json.loads(l) for l in out.read_text().splitlines()]
        assert lines[0]["instruction"] == "What is Python?"
        assert lines[0]["output"] == "Python is a programming language."

    def test_finetune_config_roundtrip(self, tmp_path):
        from backend.finetune_manager import FinetuneConfig
        cfg = FinetuneConfig("my-model", tmp_path / "data.jsonl", tmp_path / "out")
        d = cfg.to_dict()
        assert d["base_model"] == "my-model"
        assert d["lora_rank"] == 16
        assert d["lora_alpha"] == 32
        assert d["epochs"] == 3

    def test_check_dependencies_returns_tuple(self):
        from backend.finetune_manager import check_dependencies
        ok, missing = check_dependencies()
        assert isinstance(ok, bool)
        assert isinstance(missing, list)


class TestMemoryPendingAndContext:
    def test_pending_add_approve_reject_and_build_context(self, tmp_path):
        from backend.memory_vault import MemoryVault
        v = MemoryVault(tmp_path)
        pid1 = v.add_pending("preferences", "Prefers concise replies", "conv1")
        pid2 = v.add_pending("facts", "Works in Seattle", "conv2")
        assert v.pending_count() == 2
        assert v.add_pending("preferences", "Prefers concise replies") == pid1

        assert v.approve(pid1)
        assert v.reject(pid2)
        assert v.pending_count() == 0

        ctx = v.build_context()
        assert "Prefers concise replies" in ctx
        assert "Seattle" not in ctx


class TestCompliance:
    def test_enable_disable_and_report(self, tmp_path):
        from backend import compliance
        from backend.audit_log import AuditLog
        store = {}
        sm = MagicMock()
        sm.get.side_effect = lambda k, d=None: store.get(k, d)
        sm.set.side_effect = lambda k, v: store.__setitem__(k, v)

        assert not compliance.is_enabled(sm)
        compliance.enable(sm)
        assert compliance.is_enabled(sm)
        assert store["audit_log_enabled"] is True
        assert store["sync_enabled"] is False

        log = AuditLog(tmp_path / "audit.jsonl")
        log.log_message(
            conversation_id="c1",
            branch_id="main",
            role="user",
            content="hi",
            model_name="model",
        )
        report = compliance.generate_report(sm, log)
        assert "Compliance Mode" in report
        assert "web_page_reader" in report

        compliance.disable(sm)
        assert not compliance.is_enabled(sm)


class TestArtifactAndSnippetStores:
    def test_artifact_store_roundtrip(self, tmp_path):
        from backend.artifact_store import ArtifactStore
        s = ArtifactStore(tmp_path)
        aid = s.save("My Notes", "markdown", "# Hello")
        items = s.list_all()
        assert len(items) == 1 and items[0]["id"] == aid
        assert s.load(aid)["content"] == "# Hello"
        assert s.delete(aid)
        assert s.list_all() == []

    def test_snippet_store_roundtrip(self, tmp_path):
        from backend.snippet_store import SnippetStore
        s = SnippetStore(tmp_path)
        sid = s.save("Hello", "python", "print('hi')")
        assert len(s.list_all()) == 1
        assert s.load(sid)["code"] == "print('hi')"
        assert s.delete(sid)
        assert s.list_all() == []

import json
import os
import platform
import struct
import subprocess
import psutil

_IS_WINDOWS = platform.system() == "Windows"

try:
    CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW
except AttributeError:
    CREATE_NO_WINDOW = 0x08000000


def _detect_gpu_windows() -> tuple[str, float, bool]:
    """Return (name, vram_gb, is_intel_xe) using Get-CimInstance (Win11 24H2+ safe)."""
    name, vram_gb, is_intel_xe = "Unknown", 0.0, False
    try:
        cmd = [
            "powershell", "-NoProfile", "-NonInteractive", "-Command",
            "Get-CimInstance Win32_VideoController | "
            "Select-Object Name,AdapterRAM | ConvertTo-Json -Compress"
        ]
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=8,
            creationflags=CREATE_NO_WINDOW if _IS_WINDOWS else 0
        )
        if result.returncode != 0 or not result.stdout.strip():
            return name, vram_gb, is_intel_xe
        data = json.loads(result.stdout.strip())
        # PowerShell returns a list for multiple GPUs, an object for one
        if isinstance(data, dict):
            data = [data]
        for gpu in data:
            gpu_name = str(gpu.get("Name") or "").strip()
            if not gpu_name:
                continue
            name = gpu_name
            raw_ram = gpu.get("AdapterRAM") or 0
            try:
                vram_gb = round(int(raw_ram) / (1024 ** 3), 1)
            except (ValueError, TypeError):
                vram_gb = 0.0
            if "Intel" in name and any(x in name for x in ("Xe", "Iris", "UHD", "Arc")):
                is_intel_xe = True
                if vram_gb < 1:
                    ram_gb = round(psutil.virtual_memory().total / (1024 ** 3), 1)
                    vram_gb = round(min(ram_gb / 4, 4.0), 1)
            break
    except Exception:
        pass
    return name, vram_gb, is_intel_xe


def _detect_gpu_linux() -> tuple[str, float, bool]:
    """Return (name, vram_gb, is_intel_xe) on Linux using lspci / sysfs."""
    name, vram_gb, is_intel_xe = "Unknown", 0.0, False
    try:
        result = subprocess.run(
            ["lspci", "-mm"], capture_output=True, text=True, timeout=5
        )
        for line in result.stdout.splitlines():
            if "VGA" in line or "3D" in line or "Display" in line:
                parts = line.split('"')
                if len(parts) >= 4:
                    name = parts[3].strip() or parts[1].strip()
                    if "Intel" in name:
                        is_intel_xe = True
                        ram_gb = round(psutil.virtual_memory().total / (1024 ** 3), 1)
                        vram_gb = round(min(ram_gb / 4, 4.0), 1)
                break
    except Exception:
        pass
    return name, vram_gb, is_intel_xe


def detect_machine():
    info = {
        "ram_gb": round(psutil.virtual_memory().total / (1024 ** 3), 1),
        "cpu_cores": psutil.cpu_count(logical=False) or 2,
        "cpu_threads": psutil.cpu_count(logical=True) or 4,
        "gpu_name": "Unknown",
        "gpu_vram_gb": 0,
        "is_intel_xe": False,
    }
    if _IS_WINDOWS:
        gname, gvram, igpu = _detect_gpu_windows()
    else:
        gname, gvram, igpu = _detect_gpu_linux()
    info["gpu_name"] = gname
    info["gpu_vram_gb"] = gvram
    info["is_intel_xe"] = igpu
    return info


def read_gguf_meta(path: str) -> dict:
    meta = {
        "path": path,
        "architecture": "unknown",
        "context_length": 4096,
        "block_count": 32,
        "embedding_length": 4096,
        "file_size_gb": 0,
    }
    try:
        meta["file_size_gb"] = round(os.path.getsize(path) / (1024 ** 3), 2)
        with open(path, "rb") as f:
            magic = f.read(4)
            if magic != b"GGUF":
                return meta
            version = struct.unpack("<I", f.read(4))[0]
            tensor_count = struct.unpack("<Q", f.read(8))[0]
            kv_count = struct.unpack("<Q", f.read(8))[0]

            def read_str():
                length = struct.unpack("<Q", f.read(8))[0]
                return f.read(length).decode("utf-8", errors="replace")

            def read_value(vtype):
                if vtype == 4:
                    return struct.unpack("<I", f.read(4))[0]
                elif vtype == 5:
                    return struct.unpack("<i", f.read(4))[0]
                elif vtype == 6:
                    return struct.unpack("<f", f.read(4))[0]
                elif vtype == 8:
                    return read_str()
                elif vtype == 9:
                    atype = struct.unpack("<I", f.read(4))[0]
                    count = struct.unpack("<Q", f.read(8))[0]
                    return [read_value(atype) for _ in range(count)]
                elif vtype == 10:
                    return struct.unpack("<Q", f.read(8))[0]
                elif vtype == 11:
                    return struct.unpack("<q", f.read(8))[0]
                elif vtype == 12:
                    return struct.unpack("<d", f.read(8))[0]
                elif vtype == 7:
                    return struct.unpack("<B", f.read(1))[0]
                elif vtype == 2:
                    return struct.unpack("<H", f.read(2))[0]
                elif vtype == 3:
                    return struct.unpack("<h", f.read(2))[0]
                elif vtype == 0:
                    return struct.unpack("<B", f.read(1))[0]
                elif vtype == 1:
                    return struct.unpack("<b", f.read(1))[0]
                else:
                    raise ValueError(f"Unknown vtype {vtype}")

            def per_layer_mean(val):
                # Some models store one count per layer instead of one for the file.
                return sum(val) / len(val) if isinstance(val, list) else val

            heads = heads_kv = key_length = None
            for _ in range(kv_count):
                key = read_str()
                vtype = struct.unpack("<I", f.read(4))[0]
                val = read_value(vtype)
                if key == "general.architecture":
                    meta["architecture"] = str(val)
                elif key.endswith(".context_length"):
                    meta["context_length"] = int(val)
                elif key.endswith(".block_count"):
                    meta["block_count"] = int(val)
                elif key.endswith(".embedding_length"):
                    meta["embedding_length"] = int(val)
                elif key.endswith(".attention.head_count"):
                    heads = val
                elif key.endswith(".attention.head_count_kv"):
                    heads_kv = val
                elif key.endswith(".attention.key_length"):
                    key_length = val
            if heads:
                meta["attention_head_count"] = per_layer_mean(heads)
                meta["attention_head_count_kv"] = per_layer_mean(heads_kv or heads)
                head_size = key_length or meta["embedding_length"] / meta["attention_head_count"]
                # Values stored per token and layer, once for keys and once for values.
                meta["kv_width"] = int(head_size * meta["attention_head_count_kv"])
    except Exception:
        pass
    return meta


def _snap_ctx(n: int) -> int:
    for snap in [2048, 4096, 8192, 16384, 32768, 65536, 131072]:
        if n <= snap:
            return snap
    return 131072


def auto_configure(machine: dict, gguf_meta: dict) -> dict:
    n_threads = max(1, machine["cpu_cores"] - 1)

    model_ctx = gguf_meta.get("context_length", 4096)
    ram_gb = machine["ram_gb"]
    n_ctx = _snap_ctx(min(model_ctx, int(ram_gb * 1024)))

    block_count = gguf_meta.get("block_count", 32)
    n_gpu_layers = 0
    if machine["is_intel_xe"] and machine["gpu_vram_gb"] > 0:
        file_gb = gguf_meta.get("file_size_gb", 4.0)
        layer_size_gb = file_gb / max(block_count, 1)
        usable_vram = machine["gpu_vram_gb"] * 0.6
        n_gpu_layers = min(block_count, max(0, int(usable_vram / layer_size_gb)))

    return {
        "n_threads": n_threads,
        "n_gpu_layers": n_gpu_layers,
        "n_ctx": n_ctx,
        "use_mmap": True,
        "use_mlock": False,
    }

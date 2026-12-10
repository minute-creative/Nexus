import os
import struct
import subprocess
import psutil


def detect_machine():
    info = {
        "ram_gb": round(psutil.virtual_memory().total / (1024 ** 3), 1),
        "cpu_cores": psutil.cpu_count(logical=False) or 2,
        "cpu_threads": psutil.cpu_count(logical=True) or 4,
        "gpu_name": "Unknown",
        "gpu_vram_gb": 0,
        "is_intel_xe": False,
    }
    try:
        result = subprocess.run(
            ["wmic", "path", "win32_VideoController", "get", "Name,AdapterRAM", "/format:csv"],
            capture_output=True, text=True, timeout=5
        )
        for line in result.stdout.splitlines():
            parts = line.strip().split(",")
            if len(parts) >= 3:
                name = parts[2].strip()
                ram_str = parts[1].strip()
                if name and name != "Name":
                    info["gpu_name"] = name
                    try:
                        info["gpu_vram_gb"] = round(int(ram_str) / (1024 ** 3), 1)
                    except (ValueError, TypeError):
                        pass
                    if "Intel" in name and ("Xe" in name or "Iris" in name or "UHD" in name):
                        info["is_intel_xe"] = True
                        if info["gpu_vram_gb"] < 1:
                            info["gpu_vram_gb"] = 2.0
                    break
    except Exception:
        pass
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
                    return struct.unpack("<d", f.read(8))[0]
                elif vtype == 12:
                    return struct.unpack("<?", f.read(1))[0]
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

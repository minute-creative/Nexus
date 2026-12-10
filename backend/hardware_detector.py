"""Detect CPU, GPU, RAM and recommend optimal inference settings."""
import os
import platform
import subprocess
import re
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class CPUInfo:
    name: str = "Unknown"
    vendor: str = "unknown"  # "intel", "amd", "other"
    cores_physical: int = 4
    cores_logical: int = 8
    has_avx: bool = False
    has_avx2: bool = False
    has_avx512: bool = False
    has_f16c: bool = False


@dataclass
class GPUInfo:
    name: str = "Unknown"
    vendor: str = "unknown"  # "nvidia", "intel", "amd", "other"
    vram_mb: int = 0
    is_integrated: bool = False
    cuda_available: bool = False
    vulkan_available: bool = False


@dataclass
class SystemInfo:
    cpu: CPUInfo = field(default_factory=CPUInfo)
    gpus: list = field(default_factory=list)
    ram_total_mb: int = 0
    ram_available_mb: int = 0
    os_name: str = ""
    recommended_backend: str = "cpu"  # "cpu", "vulkan", "cuda"
    recommended_gpu_index: int = -1


def _run(cmd: list[str], timeout: int = 5) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.stdout + r.stderr
    except Exception:
        return ""


def detect_cpu() -> CPUInfo:
    info = CPUInfo()
    info.cores_physical = os.cpu_count() or 4
    info.cores_logical = info.cores_physical

    if platform.system() == "Windows":
        out = _run(["wmic", "cpu", "get", "Name,Manufacturer,NumberOfCores,NumberOfLogicalProcessors", "/format:list"])
        for line in out.splitlines():
            line = line.strip()
            if line.startswith("Name="):
                info.name = line.split("=", 1)[1].strip()
            elif line.startswith("Manufacturer="):
                mfg = line.split("=", 1)[1].strip().lower()
                if "intel" in mfg:
                    info.vendor = "intel"
                elif "amd" in mfg or "advanced micro" in mfg:
                    info.vendor = "amd"
            elif line.startswith("NumberOfCores="):
                try:
                    info.cores_physical = int(line.split("=")[1])
                except ValueError:
                    pass
            elif line.startswith("NumberOfLogicalProcessors="):
                try:
                    info.cores_logical = int(line.split("=")[1])
                except ValueError:
                    pass

        # Check instruction set support via registry or cpuid
        if info.vendor == "unknown" and info.name:
            n = info.name.lower()
            if "intel" in n:
                info.vendor = "intel"
            elif "amd" in n or "ryzen" in n or "epyc" in n:
                info.vendor = "amd"

        # Heuristic: modern Intel/AMD CPUs have AVX2
        if info.vendor in ("intel", "amd"):
            info.has_avx = True
            info.has_avx2 = True
            info.has_f16c = True
            # AVX-512: Intel 10th+ server, some 11th-12th desktop, AMD Zen 4+
            n = info.name.lower()
            if "avx512" in n or "zen 4" in n or "zen 5" in n or "9" in n.split("ryzen")[-1][:3]:
                info.has_avx512 = True

    else:
        # Linux fallback
        try:
            with open("/proc/cpuinfo") as f:
                cpuinfo = f.read()
            m = re.search(r"model name\s*:\s*(.+)", cpuinfo)
            if m:
                info.name = m.group(1).strip()
            if "intel" in info.name.lower():
                info.vendor = "intel"
            elif "amd" in info.name.lower():
                info.vendor = "amd"
            flags = ""
            m = re.search(r"flags\s*:\s*(.+)", cpuinfo)
            if m:
                flags = m.group(1)
            info.has_avx = "avx " in flags or "avx\t" in flags
            info.has_avx2 = "avx2" in flags
            info.has_avx512 = "avx512f" in flags
            info.has_f16c = "f16c" in flags
        except Exception:
            pass

    return info


def detect_gpus() -> list[GPUInfo]:
    gpus = []

    if platform.system() == "Windows":
        # Use wmic to get GPU info
        out = _run(["wmic", "path", "win32_VideoController", "get",
                     "Name,AdapterRAM,AdapterCompatibility", "/format:list"])
        entries = out.split("AdapterCompatibility=")
        for entry in entries[1:]:
            gpu = GPUInfo()
            lines = entry.strip().splitlines()
            for line in lines:
                line = line.strip()
                if not line:
                    continue
                if not "=" in line:
                    # First line is the compatibility value
                    compat = line.lower()
                    if "nvidia" in compat:
                        gpu.vendor = "nvidia"
                    elif "intel" in compat:
                        gpu.vendor = "intel"
                    elif "amd" in compat or "ati" in compat or "advanced micro" in compat:
                        gpu.vendor = "amd"
                elif line.startswith("AdapterRAM="):
                    try:
                        gpu.vram_mb = int(line.split("=")[1]) // (1024 * 1024)
                    except (ValueError, ZeroDivisionError):
                        pass
                elif line.startswith("Name="):
                    gpu.name = line.split("=", 1)[1].strip()

            if gpu.name and gpu.name != "Unknown":
                n = gpu.name.lower()
                # Re-detect vendor from name if needed
                if gpu.vendor == "unknown":
                    if "nvidia" in n or "geforce" in n or "rtx" in n or "gtx" in n:
                        gpu.vendor = "nvidia"
                    elif "intel" in n or "iris" in n or "uhd" in n or "arc" in n:
                        gpu.vendor = "intel"
                    elif "radeon" in n or "amd" in n or "rx " in n:
                        gpu.vendor = "amd"

                gpu.is_integrated = gpu.vendor == "intel" and ("iris" in n or "uhd" in n or "hd graphics" in n)
                if gpu.vendor == "amd" and ("vega" in n and "radeon" in n and "graphics" in n):
                    gpu.is_integrated = True

                gpus.append(gpu)

        # Check NVIDIA CUDA availability
        nvidia_smi = _run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"])
        if nvidia_smi.strip():
            for i, gpu in enumerate(gpus):
                if gpu.vendor == "nvidia":
                    gpu.cuda_available = True
                    # Update VRAM from nvidia-smi (more accurate)
                    lines = nvidia_smi.strip().splitlines()
                    if i < len(lines):
                        try:
                            gpu.vram_mb = int(lines[i].strip())
                        except ValueError:
                            pass

        # Vulkan: check if vulkaninfo exists
        vulkan_out = _run(["vulkaninfo", "--summary"])
        has_vulkan = "vulkan" in vulkan_out.lower() or "gpu" in vulkan_out.lower()
        if has_vulkan:
            for gpu in gpus:
                gpu.vulkan_available = True

    else:
        # Linux: try lspci + nvidia-smi
        lspci = _run(["lspci"])
        for line in lspci.splitlines():
            if "VGA" in line or "3D controller" in line or "Display controller" in line:
                gpu = GPUInfo()
                gpu.name = line.split(":")[-1].strip() if ":" in line else line
                n = gpu.name.lower()
                if "nvidia" in n:
                    gpu.vendor = "nvidia"
                elif "intel" in n:
                    gpu.vendor = "intel"
                    gpu.is_integrated = True
                elif "amd" in n or "radeon" in n:
                    gpu.vendor = "amd"
                gpus.append(gpu)

    return gpus


def detect_ram() -> tuple[int, int]:
    if platform.system() == "Windows":
        out = _run(["wmic", "OS", "get", "TotalVisibleMemorySize,FreePhysicalMemory", "/format:list"])
        total = avail = 0
        for line in out.splitlines():
            line = line.strip()
            if line.startswith("TotalVisibleMemorySize="):
                try:
                    total = int(line.split("=")[1]) // 1024
                except ValueError:
                    pass
            elif line.startswith("FreePhysicalMemory="):
                try:
                    avail = int(line.split("=")[1]) // 1024
                except ValueError:
                    pass
        return total, avail
    else:
        try:
            with open("/proc/meminfo") as f:
                meminfo = f.read()
            total = avail = 0
            m = re.search(r"MemTotal:\s+(\d+)", meminfo)
            if m:
                total = int(m.group(1)) // 1024
            m = re.search(r"MemAvailable:\s+(\d+)", meminfo)
            if m:
                avail = int(m.group(1)) // 1024
            return total, avail
        except Exception:
            return 0, 0


def detect_system() -> SystemInfo:
    info = SystemInfo()
    info.os_name = f"{platform.system()} {platform.release()}"
    info.cpu = detect_cpu()
    info.gpus = detect_gpus()
    info.ram_total_mb, info.ram_available_mb = detect_ram()

    # Determine recommended backend
    nvidia_gpus = [g for g in info.gpus if g.vendor == "nvidia" and g.cuda_available]
    vulkan_gpus = [g for g in info.gpus if g.vulkan_available and g.vram_mb > 256]
    discrete_gpus = [g for g in info.gpus if not g.is_integrated]

    if nvidia_gpus:
        # Prefer CUDA for NVIDIA
        info.recommended_backend = "cuda"
        best = max(nvidia_gpus, key=lambda g: g.vram_mb)
        info.recommended_gpu_index = info.gpus.index(best)
    elif vulkan_gpus:
        info.recommended_backend = "vulkan"
        # Prefer discrete over integrated
        if discrete_gpus and any(g.vulkan_available for g in discrete_gpus):
            best = max((g for g in discrete_gpus if g.vulkan_available), key=lambda g: g.vram_mb)
        else:
            best = max(vulkan_gpus, key=lambda g: g.vram_mb)
        info.recommended_gpu_index = info.gpus.index(best)
    else:
        info.recommended_backend = "cpu"

    return info


def system_summary(info: SystemInfo) -> str:
    lines = [
        f"CPU: {info.cpu.name} ({info.cpu.vendor})",
        f"  Cores: {info.cpu.cores_physical}P / {info.cpu.cores_logical}L",
        f"  AVX: {info.cpu.has_avx}  AVX2: {info.cpu.has_avx2}  AVX-512: {info.cpu.has_avx512}",
        f"RAM: {info.ram_total_mb} MB total, {info.ram_available_mb} MB available",
    ]
    for i, gpu in enumerate(info.gpus):
        tag = " [recommended]" if i == info.recommended_gpu_index else ""
        lines.append(f"GPU {i}: {gpu.name} ({gpu.vendor}, {gpu.vram_mb} MB VRAM){tag}")
        lines.append(f"  Integrated: {gpu.is_integrated}  CUDA: {gpu.cuda_available}  Vulkan: {gpu.vulkan_available}")
    lines.append(f"Recommended backend: {info.recommended_backend}")
    return "\n".join(lines)

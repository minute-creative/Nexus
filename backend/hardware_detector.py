"""Detect CPU, GPU, RAM with accurate methods for Windows and Linux."""
import os
import platform
import re
import struct
import subprocess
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
    is_hybrid: bool = False  # Intel 12th+ gen P-core/E-core
    p_cores: int = 0
    e_cores: int = 0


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
    recommended_backend: str = "cpu"
    recommended_gpu_index: int = -1


def _run(cmd: list[str], timeout: int = 5) -> str:
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           creationflags=flags)
        return r.stdout + r.stderr
    except Exception:
        return ""


def _ps(script: str, timeout: int = 8) -> str:
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            capture_output=True, text=True, timeout=timeout, creationflags=flags,
        )
        return r.stdout.strip()
    except Exception:
        return ""


def _detect_cpu_flags_windows() -> dict:
    """Read CPU feature flags via Windows kernel API (accurate, no guessing)."""
    flags = {"avx": False, "avx2": False, "avx512": False, "f16c": False}
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        flags["avx"] = bool(k32.IsProcessorFeaturePresent(17))
        flags["avx2"] = bool(k32.IsProcessorFeaturePresent(39))
        flags["avx512"] = bool(k32.IsProcessorFeaturePresent(44))
        flags["f16c"] = flags["avx"]
    except Exception:
        pass
    return flags


def _detect_hybrid_windows():
    """Detect the P/E core split via GetLogicalProcessorInformationEx.

    Returns (is_hybrid, p_cores, e_cores), or None if the query fails. This is
    the authoritative source and, unlike the logical-vs-physical heuristic, it
    works on HT-less hybrids (Intel Core Ultra 200 / Arrow Lake, Lunar Lake)
    where logical == physical and the old heuristic misses the hybrid layout.
    """
    try:
        import ctypes
        from ctypes import wintypes
        RelationProcessorCore = 0
        GetLPIEx = ctypes.windll.kernel32.GetLogicalProcessorInformationEx
        GetLPIEx.restype = wintypes.BOOL

        length = wintypes.DWORD(0)
        GetLPIEx(RelationProcessorCore, None, ctypes.byref(length))
        if length.value == 0:
            return None
        buf = (ctypes.c_byte * length.value)()
        if not GetLPIEx(RelationProcessorCore, buf, ctypes.byref(length)):
            return None

        raw = bytes(buf)
        offset = 0
        n = length.value
        eff_classes = []
        while offset + 8 <= n:
            relationship = int.from_bytes(raw[offset:offset + 4], "little")
            size = int.from_bytes(raw[offset + 4:offset + 8], "little")
            if size <= 0 or offset + size > n:
                break
            if relationship == RelationProcessorCore:
                # PROCESSOR_RELATIONSHIP: Flags at +8, EfficiencyClass at +9
                eff_classes.append(raw[offset + 9])
            offset += size

        if not eff_classes:
            return None
        phys = len(eff_classes)
        hi = max(eff_classes)
        lo = min(eff_classes)
        if hi == lo:
            return (False, 0, 0)  # one class → not hybrid
        p = sum(1 for e in eff_classes if e == hi)
        return (True, p, phys - p)
    except Exception:
        return None


def detect_cpu() -> CPUInfo:
    info = CPUInfo()

    try:
        import psutil
        info.cores_physical = psutil.cpu_count(logical=False) or 4
        info.cores_logical = psutil.cpu_count(logical=True) or 8
    except ImportError:
        info.cores_physical = os.cpu_count() or 4
        info.cores_logical = info.cores_physical

    if platform.system() == "Windows":
        # Use PowerShell Get-CimInstance (replaces deprecated wmic)
        out = _ps(
            "$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1; "
            "$cpu.Name; $cpu.Manufacturer; $cpu.NumberOfCores; $cpu.NumberOfLogicalProcessors"
        )
        lines = [l.strip() for l in out.splitlines() if l.strip()]
        if len(lines) >= 1:
            info.name = lines[0]
        if len(lines) >= 2:
            mfg = lines[1].lower()
            if "intel" in mfg:
                info.vendor = "intel"
            elif "amd" in mfg or "advanced micro" in mfg:
                info.vendor = "amd"
        if len(lines) >= 3:
            try:
                info.cores_physical = int(lines[2])
            except ValueError:
                pass
        if len(lines) >= 4:
            try:
                info.cores_logical = int(lines[3])
            except ValueError:
                pass

        # Detect vendor from name if manufacturer didn't work
        if info.vendor == "unknown":
            n = info.name.lower()
            if "intel" in n:
                info.vendor = "intel"
            elif "amd" in n or "ryzen" in n or "epyc" in n:
                info.vendor = "amd"

        # Accurate CPU flag detection via Windows API
        cpu_flags = _detect_cpu_flags_windows()
        info.has_avx = cpu_flags["avx"]
        info.has_avx2 = cpu_flags["avx2"]
        info.has_avx512 = cpu_flags["avx512"]
        info.has_f16c = cpu_flags["f16c"]

        # Detect hybrid architecture. Prefer the authoritative efficiency-class
        # API (handles HT-less hybrids like Core Ultra 200 / Arrow Lake); fall
        # back to the logical-vs-physical heuristic for older Intel if it fails.
        hybrid = _detect_hybrid_windows() if info.vendor == "intel" else None
        if hybrid is not None:
            info.is_hybrid, info.p_cores, info.e_cores = hybrid
        elif info.vendor == "intel" and info.cores_logical > info.cores_physical:
            n = info.name.lower()
            # 12th gen+ markers: i*-12***, i*-13***, i*-14***, Core Ultra
            if re.search(r"(1[2-9]\d{2,3}|core ultra)", n):
                info.is_hybrid = True
                # P-cores have HT (2 threads each), E-cores don't
                # Total logical = P*2 + E*1, Total physical = P + E
                # Solve: p + e = phys, 2p + e = logical → p = logical - phys
                info.p_cores = info.cores_logical - info.cores_physical
                info.e_cores = info.cores_physical - info.p_cores
                if info.p_cores < 0:
                    info.is_hybrid = False
                    info.p_cores = 0
                    info.e_cores = 0
    else:
        # Linux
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
            flags_line = ""
            m = re.search(r"flags\s*:\s*(.+)", cpuinfo)
            if m:
                flags_line = " " + m.group(1) + " "
            info.has_avx = " avx " in flags_line
            info.has_avx2 = " avx2 " in flags_line
            info.has_avx512 = " avx512f " in flags_line
            info.has_f16c = " f16c " in flags_line
        except Exception:
            pass

    return info


def shares_system_ram(vendor: str, name: str) -> bool:
    """True for graphics built into the processor, which use the computer's own RAM."""
    n = name.lower()
    if vendor == "intel":
        # Only Arc A and B cards (A770, B580) and the Iris Xe MAX have their own memory.
        return not re.search(r"\barc\b.*\b[ab]\d{2,3}m?\b|xe max", n)
    if vendor == "amd":
        # "Radeon Graphics" or a three-digit mobile name such as 780M.
        return "radeon" in n and not re.search(r"\b(rx|pro)\b", n) and bool(
            re.search(r"graphics|\b\d{3}m\b", n))
    return False


def detect_gpus() -> list[GPUInfo]:
    gpus = []

    if platform.system() == "Windows":
        # PowerShell: Get-CimInstance (replaces deprecated wmic)
        out = _ps(
            "Get-CimInstance Win32_VideoController | "
            "ForEach-Object { $_.Name + '|' + $_.AdapterRAM + '|' + $_.AdapterCompatibility }"
        )
        for line in out.splitlines():
            line = line.strip()
            if not line or "|" not in line:
                continue
            parts = line.split("|")
            gpu = GPUInfo()
            gpu.name = parts[0].strip() if len(parts) > 0 else ""
            if len(parts) > 1:
                try:
                    gpu.vram_mb = int(parts[1].strip()) // (1024 * 1024)
                except (ValueError, TypeError):
                    pass
            if len(parts) > 2:
                compat = parts[2].strip().lower()
                if "nvidia" in compat:
                    gpu.vendor = "nvidia"
                elif "intel" in compat:
                    gpu.vendor = "intel"
                elif "amd" in compat or "ati" in compat or "advanced micro" in compat:
                    gpu.vendor = "amd"

            if gpu.name:
                n = gpu.name.lower()
                if gpu.vendor == "unknown":
                    if "nvidia" in n or "geforce" in n or "rtx" in n or "gtx" in n:
                        gpu.vendor = "nvidia"
                    elif "intel" in n or "iris" in n or "uhd" in n or "arc" in n:
                        gpu.vendor = "intel"
                    elif "radeon" in n or "amd" in n or "rx " in n:
                        gpu.vendor = "amd"

                gpu.is_integrated = shares_system_ram(gpu.vendor, n)
                gpus.append(gpu)

        # NVIDIA: get accurate VRAM from nvidia-smi
        nvidia_smi = _run(["nvidia-smi", "--query-gpu=memory.total",
                           "--format=csv,noheader,nounits"])
        if nvidia_smi.strip():
            vram_lines = [l.strip() for l in nvidia_smi.strip().splitlines() if l.strip()]
            nvidia_idx = 0
            for gpu in gpus:
                if gpu.vendor == "nvidia":
                    gpu.cuda_available = True
                    if nvidia_idx < len(vram_lines):
                        try:
                            gpu.vram_mb = int(vram_lines[nvidia_idx])
                        except ValueError:
                            pass
                    nvidia_idx += 1

        # Vulkan: check vulkaninfo
        vulkan_out = _run(["vulkaninfo", "--summary"])
        has_vulkan = "devicename" in vulkan_out.lower() or "gpu" in vulkan_out.lower()
        if has_vulkan:
            for gpu in gpus:
                gpu.vulkan_available = True

        # Intel integrated GPUs: estimate shared VRAM from system RAM
        for gpu in gpus:
            if gpu.is_integrated:
                # Windows reports a small or capped figure, but lets these GPUs use up
                # to half of the system RAM. auto_tuner limits this to what is free.
                ram_total, _ = detect_ram()
                gpu.vram_mb = ram_total // 2

    else:
        # Linux
        lspci = _run(["lspci", "-v"])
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

        # Check nvidia-smi for CUDA
        nvidia_smi = _run(["nvidia-smi", "--query-gpu=memory.total",
                           "--format=csv,noheader,nounits"])
        if nvidia_smi.strip():
            vram_lines = nvidia_smi.strip().splitlines()
            nvidia_idx = 0
            for gpu in gpus:
                if gpu.vendor == "nvidia":
                    gpu.cuda_available = True
                    if nvidia_idx < len(vram_lines):
                        try:
                            gpu.vram_mb = int(vram_lines[nvidia_idx].strip())
                        except ValueError:
                            pass
                        nvidia_idx += 1

    return gpus


def detect_ram() -> tuple[int, int]:
    try:
        import psutil
        vm = psutil.virtual_memory()
        return vm.total // (1024 * 1024), vm.available // (1024 * 1024)
    except ImportError:
        pass

    if platform.system() == "Windows":
        out = _ps(
            "$os = Get-CimInstance Win32_OperatingSystem; "
            "[math]::Round($os.TotalVisibleMemorySize/1024); "
            "[math]::Round($os.FreePhysicalMemory/1024)"
        )
        lines = out.splitlines()
        try:
            total = int(lines[0]) if len(lines) > 0 else 0
            avail = int(lines[1]) if len(lines) > 1 else 0
            return total, avail
        except ValueError:
            return 0, 0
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

    nvidia_gpus = [g for g in info.gpus if g.vendor == "nvidia" and g.cuda_available]
    vulkan_gpus = [g for g in info.gpus if g.vulkan_available and g.vram_mb > 256]
    discrete_gpus = [g for g in info.gpus if not g.is_integrated]

    if nvidia_gpus:
        info.recommended_backend = "cuda"
        best = max(nvidia_gpus, key=lambda g: g.vram_mb)
        info.recommended_gpu_index = info.gpus.index(best)
    elif vulkan_gpus:
        info.recommended_backend = "vulkan"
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
    ]
    if info.cpu.is_hybrid:
        lines.append(f"  Hybrid: {info.cpu.p_cores} P-cores + {info.cpu.e_cores} E-cores")
    flags = []
    if info.cpu.has_avx:
        flags.append("AVX")
    if info.cpu.has_avx2:
        flags.append("AVX2")
    if info.cpu.has_avx512:
        flags.append("AVX-512")
    if info.cpu.has_f16c:
        flags.append("F16C")
    lines.append(f"  Instruction sets: {', '.join(flags) if flags else 'baseline'}")
    lines.append(f"RAM: {info.ram_total_mb} MB total, {info.ram_available_mb} MB available")
    for i, gpu in enumerate(info.gpus):
        tag = " [recommended]" if i == info.recommended_gpu_index else ""
        lines.append(f"GPU {i}: {gpu.name} ({gpu.vendor}, {gpu.vram_mb} MB){tag}")
        caps = []
        if gpu.is_integrated:
            caps.append("integrated")
        if gpu.cuda_available:
            caps.append("CUDA")
        if gpu.vulkan_available:
            caps.append("Vulkan")
        if caps:
            lines.append(f"  Capabilities: {', '.join(caps)}")
    lines.append(f"Recommended backend: {info.recommended_backend}")
    return "\n".join(lines)

"""Machine capacity before heavy stages.

Transcription needs several gigabytes. On a 16 GB Mac
the difference between a finished job and a swap storm is what else is running
at the time, so the pipeline asks the operating system first and refuses to
start work the machine cannot afford.

The checks read the kernel's own signals: the memory pressure level, the
reclaimable page count, and swap usage.
"""

import re
import subprocess
from dataclasses import dataclass

# A transcription window peaks near 1.3 GB; below this the machine is already
# short of memory before the model is loaded.
TRANSCRIBE_HEADROOM_GB = 2.5
# Pressure levels reported by kern.memorystatus_vm_pressure_level.
PRESSURE_NORMAL = 1
PRESSURE_WARNING = 2
PRESSURE_CRITICAL = 4

_PRESSURE_NAMES = {
    PRESSURE_NORMAL: "normal",
    PRESSURE_WARNING: "warning",
    PRESSURE_CRITICAL: "critical",
}


class CapacityError(RuntimeError):
    """The machine cannot afford a stage right now."""


@dataclass(frozen=True)
class Capacity:
    pressure: int
    headroom_gb: float
    swap_used_gb: float

    @property
    def pressure_name(self) -> str:
        return _PRESSURE_NAMES.get(self.pressure, f"level {self.pressure}")

    def describe(self) -> str:
        headroom = "unlimited" if self.headroom_gb == float("inf") else f"{self.headroom_gb:.1f} GB"
        return (
            f"memory pressure {self.pressure_name}, "
            f"{headroom} reclaimable, "
            f"swap {self.swap_used_gb:.1f} GB used"
        )


def _sysctl(name: str) -> str:
    # Absolute path, so no PATH entry can shadow the macOS tool.
    result = subprocess.run(  # noqa: S603
        ["/usr/sbin/sysctl", "-n", name], capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


def _pressure_level() -> int:
    return int(_sysctl("kern.memorystatus_vm_pressure_level"))


def _page_headroom_gb() -> float:
    """Free plus reclaimable memory, in gigabytes, from vm_stat."""
    result = subprocess.run(
        ["/usr/bin/vm_stat"], capture_output=True, text=True, check=True
    )
    text = result.stdout
    page_size_match = re.search(r"page size of (\d+) bytes", text)
    if not page_size_match:
        raise RuntimeError("vm_stat output format changed; cannot measure memory headroom")
    page_size = int(page_size_match.group(1))
    pages = 0
    for label in ("Pages free", "Pages inactive", "Pages purgeable"):
        match = re.search(rf"^{label}:\s+(\d+)", text, re.MULTILINE)
        if match:
            pages += int(match.group(1))
    return pages * page_size / 1024**3



def _swap_used_gb() -> float:
    match = re.search(r"used = ([\d.]+)M", _sysctl("vm.swapusage"))
    return float(match.group(1)) / 1024 if match else 0.0


def measure() -> Capacity:
    # macOS-only probes, by absolute path (see _sysctl).
    return Capacity(
        pressure=_pressure_level(),
        headroom_gb=_page_headroom_gb(),
        swap_used_gb=_swap_used_gb(),
    )


def shortfall(capacity: Capacity, need_gb: float) -> str | None:
    """Returns why the machine cannot afford `need_gb`, or None when it can."""
    if capacity.pressure >= PRESSURE_WARNING:
        return f"memory pressure is {capacity.pressure_name}"
    if capacity.headroom_gb < need_gb:
        return (
            f"only {capacity.headroom_gb:.1f} GB of memory is reclaimable "
            f"and this step needs about {need_gb:g} GB"
        )
    return None


def require(need_gb: float, stage: str, force: bool = False) -> Capacity:
    """Measures capacity and raises unless the stage can afford to run."""
    capacity = measure()
    reason = shortfall(capacity, need_gb)
    if reason and not force:
        raise CapacityError(
            f"Not starting {stage}: {reason}. {capacity.describe()}. "
            "Close applications, then retry; or pass --force to run anyway."
        )
    return capacity


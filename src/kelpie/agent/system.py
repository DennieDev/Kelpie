# SPDX-License-Identifier: AGPL-3.0-or-later
"""CPU, memory, and filesystem usage of the host, read from procfs and statvfs."""

import os
import time
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

# Filesystems that hold data. Everything else in the mount table (tmpfs, overlay, proc, snap
# squashfs images, the EFI partition) either can't fill up or isn't worth an alert.
DATA_FILESYSTEMS = {
    "ext2",
    "ext3",
    "ext4",
    "xfs",
    "btrfs",
    "zfs",
    "f2fs",
    "bcachefs",
    "jfs",
    "reiserfs",
    "fuseblk",
    "nfs",
    "nfs4",
    "cifs",
    "smb3",
}


class Memory(BaseModel):
    total: int
    used: int
    available: int
    swap_total: int
    swap_used: int


class FilesystemUsage(BaseModel):
    path: str
    type: str
    total: int
    used: int
    free: int
    # Used space as df shows it: the share of the space ordinary users can fill.
    percent: float
    # Holds Docker's data root, where images, containers, and volumes live.
    docker: bool = False


class SystemStats(BaseModel):
    cpus: int
    # Average since the previous call, or over a short sample on the first one.
    cpu_percent: float
    load: tuple[float, float, float]
    memory: Memory
    uptime: float
    filesystems: list[FilesystemUsage]


@dataclass(frozen=True)
class CpuTimes:
    busy: int
    total: int
    at: float


@dataclass(frozen=True)
class Mount:
    device: str
    path: str
    type: str
    source: str


def proc_dir(root: Path) -> Path:
    # /proc/stat and /proc/meminfo aren't namespaced, so the agent's own /proc shows the host
    # too; the host's procfs under the root mount is only preferred when it's there.
    host = root / "proc"
    return host if (host / "stat").exists() else Path("/proc")


def cpu_times(proc: Path) -> tuple[int, CpuTimes]:
    lines = (proc / "stat").read_text().splitlines()
    fields = [int(v) for v in lines[0].split()[1:9]]
    idle = fields[3] + fields[4]
    total = sum(fields)
    cpus = sum(1 for line in lines if line.startswith("cpu") and line[3:4].isdigit())
    return cpus, CpuTimes(total - idle, total, time.monotonic())


def cpu_percent(before: CpuTimes, after: CpuTimes) -> float:
    elapsed = after.total - before.total
    if elapsed <= 0:
        return 0.0
    return round(100 * (after.busy - before.busy) / elapsed, 1)


def memory(proc: Path) -> Memory:
    values: dict[str, int] = {}
    for line in (proc / "meminfo").read_text().splitlines():
        key, _, rest = line.partition(":")
        number = rest.split()
        if number:
            values[key] = int(number[0]) * 1024
    total = values.get("MemTotal", 0)
    available = values.get("MemAvailable", values.get("MemFree", 0))
    swap_total = values.get("SwapTotal", 0)
    return Memory(
        total=total,
        used=total - available,
        available=available,
        swap_total=swap_total,
        swap_used=swap_total - values.get("SwapFree", 0),
    )


def load(proc: Path) -> tuple[float, float, float]:
    one, five, fifteen = (proc / "loadavg").read_text().split()[:3]
    return float(one), float(five), float(fifteen)


def uptime(proc: Path) -> float:
    return float((proc / "uptime").read_text().split()[0])


def _unescape(value: str) -> str:
    # mountinfo writes spaces, tabs, newlines, and backslashes as octal escapes.
    for code, char in (("\\040", " "), ("\\011", "\t"), ("\\012", "\n"), ("\\134", "\\")):
        value = value.replace(code, char)
    return value


def data_mounts(mountinfo: str, root: Path, docker_root: str | None) -> list[Mount]:
    """The host's data filesystems as the agent sees them under `root`, one per device."""
    prefix = str(root).rstrip("/")
    skip_below = f"{prefix}{docker_root.rstrip('/')}/" if docker_root else None
    found: dict[str, Mount] = {}
    for line in mountinfo.splitlines():
        before, _, after = line.partition(" - ")
        head, tail = before.split(), after.split()
        if len(head) < 5 or len(tail) < 2:
            continue
        path, fstype, source = _unescape(head[4]), tail[0], _unescape(tail[1])
        if fstype not in DATA_FILESYSTEMS:
            continue
        if path != prefix and not path.startswith(prefix + "/"):
            continue
        # Storage drivers mount a filesystem per container below the data root.
        if skip_below and path.startswith(skip_below):
            continue
        # Btrfs subvolumes get a device number each, but share their space with the others.
        device = source if source.startswith("/dev/") else head[2]
        current = found.get(device)
        if current is None or len(path) < len(current.path):
            found[device] = Mount(device, path, fstype, source)
    return sorted(found.values(), key=lambda m: m.path)


def usage(mount: Mount, root: Path) -> FilesystemUsage | None:
    try:
        st = os.statvfs(mount.path)
    except OSError:
        return None
    total = st.f_blocks * st.f_frsize
    if total == 0:
        return None
    free = st.f_bavail * st.f_frsize
    used = total - st.f_bfree * st.f_frsize
    host_path = mount.path.removeprefix(str(root).rstrip("/")) or "/"
    return FilesystemUsage(
        path=host_path,
        type=mount.type,
        total=total,
        used=used,
        free=free,
        percent=round(100 * used / (used + free), 1) if used + free else 0.0,
    )


def mark_docker(filesystems: list[FilesystemUsage], docker_root: str | None) -> None:
    if not docker_root:
        return
    holders = [
        fs
        for fs in filesystems
        if docker_root == fs.path or docker_root.startswith(fs.path.rstrip("/") + "/")
    ]
    if holders:
        max(holders, key=lambda fs: len(fs.path)).docker = True

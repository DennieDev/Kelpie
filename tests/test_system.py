# SPDX-License-Identifier: AGPL-3.0-or-later
from pathlib import Path

import pytest

from swarmer.agent import system

STAT = """cpu  100 0 50 800 50 0 0 0 0 0
cpu0 50 0 25 400 25 0 0 0 0 0
cpu1 50 0 25 400 25 0 0 0 0 0
intr 12345
"""

MEMINFO = """MemTotal:        8000000 kB
MemFree:          500000 kB
MemAvailable:    2000000 kB
SwapTotal:       1000000 kB
SwapFree:         750000 kB
"""

MOUNTINFO = """\
24 1 259:2 / / rw - ext4 /dev/nvme0n1p2 rw
30 24 0:26 / /proc rw - proc proc rw
200 190 259:2 / /host rw,relatime master:1 - ext4 /dev/nvme0n1p2 ro
201 200 259:1 / /host/boot rw - ext4 /dev/nvme0n1p1 ro
202 200 259:3 / /host/boot/efi rw - vfat /dev/nvme0n1p3 ro
203 200 0:25 / /host/run rw - tmpfs tmpfs rw
204 200 0:40 /@home /host/home rw - btrfs /dev/sda1 rw
205 200 0:41 /@data /host/srv/my\\040data rw - btrfs /dev/sda1 rw
206 200 0:42 / /host/data rw - btrfs /dev/sda1 rw
207 200 0:60 / /host/var/lib/docker/overlay2/abc/merged rw - overlay overlay rw
208 200 0:61 / /host/var/lib/docker/zfs/graph/abc rw - zfs tank/docker/abc rw
209 200 0:62 / /host/mnt/nas rw - nfs4 nas:/export rw
210 200 7:3 / /host/snap/core/1 ro - squashfs /dev/loop3 ro
"""


@pytest.fixture
def proc(tmp_path: Path) -> Path:
    directory = tmp_path / "proc"
    directory.mkdir()
    (directory / "stat").write_text(STAT)
    (directory / "meminfo").write_text(MEMINFO)
    (directory / "loadavg").write_text("0.52 0.31 0.20 2/431 1234\n")
    (directory / "uptime").write_text("3600.25 7000.00\n")
    return directory


def test_proc_files(proc: Path) -> None:
    cpus, times = system.cpu_times(proc)
    assert cpus == 2
    assert (times.busy, times.total) == (150, 1000)
    assert system.load(proc) == (0.52, 0.31, 0.2)
    assert system.uptime(proc) == 3600.25
    memory = system.memory(proc)
    assert memory.total == 8_000_000 * 1024
    assert memory.used == 6_000_000 * 1024
    assert memory.swap_used == 250_000 * 1024


def test_cpu_percent() -> None:
    before = system.CpuTimes(busy=100, total=1000, at=0)
    after = system.CpuTimes(busy=400, total=2000, at=30)
    assert system.cpu_percent(before, after) == 30.0
    assert system.cpu_percent(after, after) == 0.0


def test_proc_dir_prefers_the_host(tmp_path: Path, proc: Path) -> None:
    assert system.proc_dir(tmp_path) == proc
    assert system.proc_dir(tmp_path / "nothing") == Path("/proc")


def test_data_mounts() -> None:
    mounts = system.data_mounts(MOUNTINFO, Path("/host"), "/var/lib/docker")
    assert [(m.path, m.type) for m in mounts] == [
        ("/host", "ext4"),
        ("/host/boot", "ext4"),
        # The btrfs subvolumes on /dev/sda1 share one pool: the shortest path stands for it.
        ("/host/home", "btrfs"),
        ("/host/mnt/nas", "nfs4"),
    ]


def test_data_mounts_unescape_paths() -> None:
    line = "205 200 0:41 / /host/srv/my\\040data rw - ext4 /dev/sdb1 rw\n"
    assert system.data_mounts(line, Path("/host"), None)[0].path == "/host/srv/my data"


def test_usage_and_docker_marker(tmp_path: Path) -> None:
    mount = system.Mount("259:2", str(tmp_path), "ext4", "/dev/sda1")
    found = system.usage(mount, tmp_path)
    assert found is not None
    assert found.path == "/"
    assert found.total > 0
    assert 0 <= found.percent <= 100
    assert found.percent == round(100 * found.used / (found.used + found.free), 1)
    other = found.model_copy(update={"path": "/var/lib/docker", "docker": False})
    filesystems = [found, other]
    system.mark_docker(filesystems, "/var/lib/docker")
    assert [fs.docker for fs in filesystems] == [False, True]
    filesystems = [found.model_copy()]
    system.mark_docker(filesystems, "/var/lib/docker")
    assert filesystems[0].docker
    assert system.usage(system.Mount("x", str(tmp_path / "gone"), "ext4", "x"), tmp_path) is None

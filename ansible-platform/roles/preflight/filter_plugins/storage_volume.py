"""Decide whether a directory is a persistent mount outside the container, from /proc/self/mountinfo."""

from __future__ import annotations

import posixpath
import re
from typing import Any

# A mount of these types disappears with the container or the node.
EPHEMERAL_FILESYSTEMS = frozenset(
    {"tmpfs", "ramfs", "overlay", "devtmpfs", "squashfs", "aufs"}
)
# Local disks: they may be a persistent volume, but nothing says it is shared between containers.
LOCAL_FILESYSTEMS = frozenset(
    {"ext2", "ext3", "ext4", "xfs", "btrfs", "zfs", "vfat", "f2fs"}
)

SHARED_FILESYSTEMS = frozenset(
    {
        "nfs",
        "nfs4",
        "ceph",
        "cephfs",
        "glusterfs",
        "fuse.glusterfs",
        "lustre",
        "smb3",
        "cifs",
        "ocfs2",
        "gfs2",
        "beegfs",
        "gpfs",
    }
)

_OCTAL = re.compile(r"\\([0-7]{3})")


def _unescape(value: str) -> str:
    """Undo the octal escapes of mountinfo (space is \\040)."""
    return _OCTAL.sub(lambda m: chr(int(m.group(1), 8)), value)


def parse_mountinfo(text: str) -> list[tuple[str, str]]:
    """Return (mount point, filesystem type) for every line of /proc/self/mountinfo."""
    mounts: list[tuple[str, str]] = []
    for line in text.splitlines():
        fields = line.split()
        if "-" not in fields[6:]:
            continue
        sep = fields.index("-", 6)
        if len(fields) <= sep + 1:
            continue
        mounts.append((_unescape(fields[4]), fields[sep + 1]))
    return mounts


def mount_of(path: str, mountinfo: str) -> tuple[str, str]:
    """Return the mount point and filesystem type that hold a path (the longest matching mount point)."""
    best = ("/", "")
    for mount_point, fstype in parse_mountinfo(mountinfo):
        inside = (
            mount_point == "/"
            or path == mount_point
            or path.startswith(mount_point.rstrip("/") + "/")
        )
        # Later lines of the same mount point (stacked mounts) win, as in the kernel.
        if inside and len(mount_point) >= len(best[0]):
            best = (mount_point, fstype)
    return best


def is_under(path: str, base: str) -> bool:
    """Return whether path is base or lies inside it."""
    base = base.rstrip("/") or "/"
    return path == base or path.startswith(base + "/")


def volume_check(
    path: str,
    mountinfo: str,
    ephemeral_paths: list[str],
    shared_confirmed: bool = False,
) -> dict[str, Any]:
    """Check one resolved path against the rules for persistent, shared directories.

    Returns the problems (the preflight fails when there is any), warnings, and the mount found.
    """
    problems: list[str] = []
    warnings: list[str] = []
    if not isinstance(path, str) or not path.startswith("/"):
        return {
            "problems": [f"La ruta {path} debe ser absoluta."],
            "warnings": [],
            "mount_point": "",
            "fstype": "",
        }
    clean = posixpath.normpath(path)
    mount_point, fstype = mount_of(clean, mountinfo)
    for base in ephemeral_paths:
        base = posixpath.normpath(base)
        mounted_below_runner = (
            base in ("/runner", "/home/runner")
            and sum(posixpath.normpath(item) == base for item in ephemeral_paths) == 1
            and mount_point != base
            and is_under(mount_point, base)
        )
        if is_under(clean, base) and not mounted_below_runner:
            problems.append(
                f"{clean} es una ruta efímera (está dentro de {base}): desaparece con el contenedor."
            )
    if mount_point == "/":
        problems.append(
            f"{clean} no está en un punto de montaje: pertenece a la raíz del contenedor y desaparece con él."
        )
    elif fstype in EPHEMERAL_FILESYSTEMS:
        problems.append(
            f"{clean} está en un montaje efímero ({fstype} en {mount_point})."
        )
    elif fstype not in SHARED_FILESYSTEMS and not shared_confirmed:
        problems.append(
            f"{clean} está en un sistema de archivos no reconocido como compartido ({fstype} en {mount_point}): "
            "confirme explícitamente que el volumen es compartido y persistente."
        )
    return {
        "problems": problems,
        "warnings": warnings,
        "mount_point": mount_point,
        "fstype": fstype,
    }


def volume_problems(
    path: str,
    mountinfo: str,
    ephemeral_paths: list[str],
    shared_confirmed: bool = False,
) -> list[str]:
    """Return only the problems of volume_check."""
    return list(
        volume_check(path, mountinfo, ephemeral_paths, shared_confirmed)["problems"]
    )


def volume_warnings(path: str, mountinfo: str, ephemeral_paths: list[str]) -> list[str]:
    """Return only the warnings of volume_check."""
    return list(volume_check(path, mountinfo, ephemeral_paths)["warnings"])


class FilterModule:
    """Ansible filter registration."""

    def filters(self) -> dict[str, Any]:
        return {
            "volume_problems": volume_problems,
            "volume_warnings": volume_warnings,
        }

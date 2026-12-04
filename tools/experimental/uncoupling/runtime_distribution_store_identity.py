"""Held-directory identity for the authorized test-only state store."""

from dataclasses import dataclass
import os
import stat


@dataclass(frozen=True, slots=True)
class InstallStorePin:
    """Existing store identity supplied by the already authenticated installer.

    This lab pin never proves rollback protection or authorization by itself.
    """
    device: int
    inode: int
    owner: int

    def matches(self, fd):
        status = os.fstat(fd)
        return (stat.S_ISDIR(status.st_mode) and stat.S_IMODE(status.st_mode) == 0o700
                and (status.st_dev, status.st_ino, status.st_uid) ==
                (self.device, self.inode, self.owner))

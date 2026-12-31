"""The bytes of a P6 XML export: held in memory, or a file of the disk read where asked."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

from ..parser import XerError


def is_pmxml(data: bytes | DiskFile) -> bool:
    """Tell whether ``data`` is a P6 XML export: its root element is APIBusinessObjects (the first kilobytes say)."""
    head = data[:4096].lstrip(b"\xef\xbb\xbf").lstrip()
    return head.startswith(b"<") and b"APIBusinessObjects" in head


def open_read_only(path: Path) -> BinaryIO:
    """Open a file of the disk to read."""
    return path.open("rb")


class DiskFile:
    """A file of the disk read where asked, never whole: ``file[first:end]`` reads those bytes alone.

    Its length is the one it had when it was opened here: a file cut since gives fewer bytes than
    asked, and ``read_pmxml_baseline`` then says the file changed. A file that cannot be read raises
    ``OSError``, as any file does; ``index_pmxml`` and ``read_pmxml_baseline`` report it as a
    ``XerError``.
    """

    def __init__(self, path: Path, opener: Callable[[Path], BinaryIO] = open_read_only) -> None:
        """Note the length of the file; nothing of it is read yet. ``opener`` opens it at each read."""
        self.path = path
        self.opener = opener
        self.size = path.stat().st_size

    def __len__(self) -> int:
        """Return the length the file had when it was opened here."""
        return self.size

    def __getitem__(self, span: slice) -> bytes:
        """Read the bytes of ``span`` from the disk."""
        first_byte, end_byte, _ = span.indices(self.size)
        with self.opener(self.path) as file:
            file.seek(first_byte)
            return file.read(max(end_byte - first_byte, 0))


def has_changed(data: bytes | DiskFile) -> bool:
    """Tell whether the file of the disk no longer has the length it had when it was opened."""
    return isinstance(data, DiskFile) and data.path.stat().st_size != data.size


def unreadable_file_error(source: str, error: OSError) -> XerError:
    """Return the error of a file of the disk that could not be read: its reason, never its path."""
    return XerError(f"{source}: cannot be read ({error.strerror})")

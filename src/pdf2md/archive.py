"""One zip per document, for storage where thousands of small files are slow or counted.

On a network drive, 135 crops took 5.8 s to read and the same bytes in one file 0.3 s.
Members keep the paths they have in the document directory, so one image can be read by
name without unpacking the rest. A packed document is for keeping: the Markdown, the
offline view and `find` work on the directory that `unpack` gives back.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import zipfile
import zlib
from pathlib import Path, PurePosixPath

from pdf2md.cache import _versions, is_document_dir, live_claim

# Already compressed: deflating a book's crops again saved 5%.
_STORED = {".webp", ".png", ".jpg", ".jpeg", ".pdf"}
_DOCUMENT_NAME = re.compile(r"(?:.+-)?[0-9a-f]{8,64}")


def _files(document: Path) -> dict[str, Path]:
    """Every file of a document directory by its member name."""
    files = {}
    for path in sorted(document.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"cannot pack a symbolic link: {path}")
        if path.is_file():
            files[path.relative_to(document.parent).as_posix()] = path
    return files


def _crc(path: Path) -> int:
    value = 0
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            value = zlib.crc32(chunk, value)
    return value


def _holds(archive: Path, document: Path) -> bool:
    """Whether the archive reads back whole and holds exactly this directory's files."""
    files = _files(document)
    with zipfile.ZipFile(archive) as packed:
        members = {info.filename: info for info in packed.infolist()}
        return (
            members.keys() == files.keys()
            and packed.testzip() is None
            and all(
                info.file_size == files[name].stat().st_size and info.CRC == _crc(files[name])
                for name, info in members.items()
            )
        )


def pack(document: Path, output: Path | None = None, *, remove: bool = False) -> Path:
    """Write `<document>.zip` and compare it with the directory, byte for byte by CRC.

    With `remove`, the directory is deleted once that comparison has passed. An archive
    already there is kept if it matches and refused if it does not."""
    document = Path(document).expanduser().resolve()
    if not is_document_dir(document):
        raise ValueError(f"not a converted document: {document}")
    if any(live_claim(document / f"v{version}") for version in _versions(document)):
        raise ValueError(f"a conversion is still writing in {document}")
    folder = Path(output).expanduser().resolve() if output else document.parent
    if folder.is_relative_to(document):
        raise ValueError(f"cannot write the archive inside the document: {folder}")
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder / f"{document.name}.zip"
    if archive.exists():
        if not _holds(archive, document):
            raise ValueError(f"{archive} differs from the directory; move it away first")
    else:
        pending = folder / f".{archive.name}.{os.getpid()}"
        try:
            with zipfile.ZipFile(pending, "x", strict_timestamps=False) as packed:
                for name, path in _files(document).items():
                    stored = path.suffix.casefold() in _STORED
                    packed.write(path, name, zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED)
            if not _holds(pending, document):
                raise ValueError(f"{document} changed while it was packed; nothing was kept")
            pending.replace(archive)
        finally:
            pending.unlink(missing_ok=True)
    if remove:
        shutil.rmtree(document)
    return archive


def unpack(archive: Path, output: Path | None = None) -> Path:
    """Restore a packed document beside its archive, or under `output`."""
    archive = Path(archive).expanduser().resolve()
    folder = Path(output).expanduser().resolve() if output else archive.parent
    try:
        packed = zipfile.ZipFile(archive)
    except zipfile.BadZipFile as exc:
        raise ValueError(f"not a zip file: {archive}") from exc
    with packed:
        paths = [PurePosixPath(name) for name in packed.namelist()]
        roots = {path.parts[0] for path in paths if path.parts}
        if len(roots) != 1 or any(
            path.is_absolute() or ".." in path.parts or len(path.parts) < 2 for path in paths
        ):
            raise ValueError(f"not a packed document: {archive}")
        document = folder / roots.pop()
        if document.exists():
            raise ValueError(f"already there: {document}")
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder, prefix=".unpack-") as pending:
            try:
                packed.extractall(pending)
            except (zipfile.BadZipFile, zlib.error) as exc:
                raise ValueError(f"damaged archive {archive}: {exc}") from exc
            restored = Path(pending) / document.name
            if not is_document_dir(restored):
                raise ValueError(f"not a packed document: {archive}")
            restored.rename(document)
    return document


def packed_documents(library: Path) -> list[Path]:
    """Archives in a library, or one folder down, whose document is not there unpacked."""
    found = [*library.glob("*.zip"), *library.glob("*/*.zip")]
    return sorted(
        path for path in found
        if _DOCUMENT_NAME.fullmatch(path.stem) and not path.with_suffix("").is_dir()
    )

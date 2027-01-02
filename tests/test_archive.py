"""Packing a document into one zip, and getting the same directory back."""

from __future__ import annotations

import hashlib
import json
import os
import socket
import zipfile

import pytest
from typer.testing import CliRunner

from pdf2md.archive import pack, packed_documents, unpack
from pdf2md.cli import app

_SOURCE = b"%PDF-1.7 invented"
_NAME = f"paper-{hashlib.sha256(_SOURCE).hexdigest()[:8]}"


def _document(library, name=_NAME):
    document = library / name
    (document / "v1" / "assets").mkdir(parents=True)
    (document / "source.pdf").write_bytes(_SOURCE)
    (document / "v1" / "document.md").write_text("![t](assets/t_p1.webp)\n" * 50)
    (document / "v1" / "assets" / "t_p1.webp").write_bytes(bytes(range(256)) * 4)
    (document / "v1" / "provenance.json").write_text("{}")
    return document


def _contents(document):
    return {p.relative_to(document).as_posix(): p.read_bytes()
            for p in document.rglob("*") if p.is_file()}


def test_a_document_comes_back_as_it_was(tmp_path):
    document = _document(tmp_path / "lib")
    before = _contents(document)
    archive = pack(document, tmp_path / "nas")
    assert archive == tmp_path / "nas" / f"{_NAME}.zip"
    assert _contents(document) == before
    restored = unpack(archive, tmp_path / "back")
    assert restored == tmp_path / "back" / _NAME
    assert _contents(restored) == before
    assert [p.name for p in (tmp_path / "back").iterdir()] == [_NAME]


def test_one_image_can_be_read_without_unpacking(tmp_path):
    archive = pack(_document(tmp_path))
    with zipfile.ZipFile(archive) as packed:
        kinds = {i.filename.split("/", 1)[1]: i.compress_type for i in packed.infolist()}
        assert packed.read(f"{_NAME}/v1/assets/t_p1.webp") == bytes(range(256)) * 4
    assert kinds == {
        "source.pdf": zipfile.ZIP_STORED, "v1/assets/t_p1.webp": zipfile.ZIP_STORED,
        "v1/document.md": zipfile.ZIP_DEFLATED, "v1/provenance.json": zipfile.ZIP_DEFLATED,
    }


def test_remove_deletes_only_what_the_archive_holds(tmp_path):
    document = _document(tmp_path)
    archive = pack(document)
    (document / "v1" / "review.md").write_text("written after packing")
    with pytest.raises(ValueError, match="differs from the directory"):
        pack(document, remove=True)
    assert (document / "v1" / "review.md").is_file()
    (document / "v1" / "review.md").unlink()
    assert pack(document, remove=True) == archive
    assert [p.name for p in tmp_path.iterdir()] == [f"{_NAME}.zip"]


def test_a_file_of_the_same_size_but_other_content_is_a_difference(tmp_path):
    document = _document(tmp_path)
    pack(document)
    (document / "v1" / "provenance.json").write_text("[]")
    with pytest.raises(ValueError, match="differs from the directory"):
        pack(document, remove=True)
    assert document.is_dir()


def test_a_damaged_archive_is_neither_trusted_nor_restored(tmp_path):
    document = _document(tmp_path)
    archive = pack(document)
    data = bytearray(archive.read_bytes())
    data[data.index(bytes(range(256))) + 7] ^= 0xFF
    archive.write_bytes(data)
    with pytest.raises(ValueError, match="differs from the directory"):
        pack(document, remove=True)
    with pytest.raises(ValueError, match="damaged archive"):
        unpack(archive, tmp_path / "back")
    assert document.is_dir()
    assert list((tmp_path / "back").iterdir()) == []


def test_a_running_conversion_is_not_packed(tmp_path):
    document = _document(tmp_path)
    (document / "v2").mkdir()
    (document / "v2" / "claim.json").write_text(
        json.dumps({"host": socket.gethostname(), "pid": os.getpid()}))
    with pytest.raises(ValueError, match="still writing"):
        pack(document)
    assert [p.name for p in tmp_path.iterdir()] == [_NAME]


@pytest.mark.parametrize("member", ["../outside.txt", "/abs/outside.txt", "loose.txt"])
def test_unpack_refuses_a_zip_that_is_not_one_document(tmp_path, member):
    archive = tmp_path / "other.zip"
    with zipfile.ZipFile(archive, "w") as packed:
        packed.writestr(member, "x")
    with pytest.raises(ValueError, match="not a packed document"):
        unpack(archive, tmp_path / "back")
    assert [p.name for p in tmp_path.iterdir()] == ["other.zip"]


def test_unpack_checks_the_source_and_never_overwrites(tmp_path):
    document = _document(tmp_path)
    archive = pack(document)
    with pytest.raises(ValueError, match="already there"):
        unpack(archive)
    forged = tmp_path / "forged.zip"
    with zipfile.ZipFile(forged, "w") as packed:
        packed.writestr(f"{_NAME}/source.pdf", "another paper")
    with pytest.raises(ValueError, match="not a packed document"):
        unpack(forged, tmp_path / "back")
    assert list((tmp_path / "back").iterdir()) == []


def test_the_commands_pack_a_library_and_find_says_what_it_skipped(tmp_path):
    library = tmp_path / "lib"
    _document(library)
    (library / "notes").mkdir()
    (library / "notes" / "raw-data.zip").write_bytes(b"not ours")
    runner = CliRunner()
    result = runner.invoke(app, ["pack", str(library), "--remove"])
    assert result.exit_code == 0, result.output
    assert "packed 1 of 1 document(s)" in result.output
    assert packed_documents(library) == [library / f"{_NAME}.zip"]
    assert sorted(p.name for p in library.iterdir()) == ["notes", f"{_NAME}.zip"]
    found = runner.invoke(app, ["find", str(library), "anything"])
    assert found.exit_code != 0
    assert "not searched: 1 packed document(s)" in found.output
    result = runner.invoke(app, ["unpack", str(library / f"{_NAME}.zip")])
    assert result.exit_code == 0, result.output
    assert packed_documents(library) == []

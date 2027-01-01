"""Encoding of text files, for connectors given ``encoding="auto"``."""

from __future__ import annotations

import codecs
import os
from pathlib import Path

__all__ = ["detect_encoding", "resolve_encoding"]


def detect_encoding(path: str | os.PathLike[str]) -> str:
    """Return the encoding of a text file: its BOM, else UTF-8, else Windows-1252."""
    with Path(path).open("rb") as file:
        chunk = file.read(1 << 20)
        if chunk.startswith(codecs.BOM_UTF8):
            return "utf-8-sig"
        if chunk.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            return "utf-16"
        decoder = codecs.getincrementaldecoder("utf-8")()
        try:
            while chunk:
                decoder.decode(chunk)
                chunk = file.read(1 << 20)
            decoder.decode(b"", final=True)
        except UnicodeDecodeError:
            return "cp1252"
    return "utf-8"


def resolve_encoding(path: str | os.PathLike[str], encoding: str) -> str:
    """Return ``encoding``, or the one detected in the file when it is ``"auto"``.

    A missing file gives ``"utf-8"``: the connector reports it when it reads.
    """
    if encoding != "auto":
        return encoding
    try:
        return detect_encoding(path)
    except OSError:
        return "utf-8"

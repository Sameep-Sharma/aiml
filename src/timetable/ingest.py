"""Input-file boundaries for Stage 0."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


class SourceIngestionError(RuntimeError):
    """Raised when a source cannot be safely converted or read."""


def require_docx_source(path: Path) -> Path:
    """Require a DOCX source and reject legacy DOC files explicitly."""
    if path.suffix.casefold() == ".doc":
        raise SourceIngestionError(
            f"Legacy Word file must be converted before XML parsing: {path}"
        )
    if path.suffix.casefold() != ".docx":
        raise SourceIngestionError(f"Unsupported timetable format: {path}")
    if not path.is_file():
        raise SourceIngestionError(f"Timetable source does not exist: {path}")
    return path


def convert_legacy_doc(path: Path, output_dir: Path) -> Path:
    """Convert a legacy DOC file with LibreOffice and return the DOCX path."""
    if path.suffix.casefold() != ".doc":
        raise SourceIngestionError(f"Expected a legacy .doc file: {path}")
    soffice = shutil.which("soffice")
    if soffice is None:
        raise SourceIngestionError(
            "LibreOffice (soffice) is required to convert legacy .doc files"
        )
    if not path.is_file():
        raise SourceIngestionError(f"Timetable source does not exist: {path}")
    output_dir.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            soffice,
            "--headless",
            "--convert-to",
            "docx",
            "--outdir",
            str(output_dir),
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    output_path = output_dir / f"{path.stem}.docx"
    if result.returncode != 0 or not output_path.is_file():
        detail = (result.stderr or result.stdout).strip()
        raise SourceIngestionError(
            f"LibreOffice failed to convert {path}: {detail or 'unknown error'}"
        )
    return output_path

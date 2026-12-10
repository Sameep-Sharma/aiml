"""Low-level DOCX table extraction for merged timetable grids."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree

from .ingest import SourceIngestionError, require_docx_source

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W_NS}


@dataclass(frozen=True)
class TableCell:
    text: str
    grid_span: int = 1
    vertical_merge: str | None = None


def _attribute(element: ElementTree.Element, name: str) -> str | None:
    return element.get(f"{{{W_NS}}}{name}")


def read_docx_tables(path: Path) -> list[list[list[TableCell]]]:
    """Read tables while preserving horizontal and vertical merge metadata."""
    source = require_docx_source(path)
    with ZipFile(source) as archive:
        try:
            document = ElementTree.fromstring(archive.read("word/document.xml"))
        except KeyError as exc:
            raise SourceIngestionError(f"DOCX has no word/document.xml: {source}") from exc

    tables: list[list[list[TableCell]]] = []
    for table in document.findall(".//w:tbl", NS):
        rows: list[list[TableCell]] = []
        for row in table.findall("./w:tr", NS):
            cells: list[TableCell] = []
            for cell in row.findall("./w:tc", NS):
                properties = cell.find("./w:tcPr", NS)
                span = 1
                merge: str | None = None
                if properties is not None:
                    grid_span = properties.find("./w:gridSpan", NS)
                    if grid_span is not None:
                        span = int(_attribute(grid_span, "val") or "1")
                    vertical = properties.find("./w:vMerge", NS)
                    if vertical is not None:
                        merge = _attribute(vertical, "val") or "continue"
                text = "".join(node.text or "" for node in cell.findall(".//w:t", NS))
                cells.append(TableCell(text=text, grid_span=span, vertical_merge=merge))
            rows.append(cells)
        tables.append(rows)
    return tables

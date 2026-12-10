"""Pure HTML, PDF, and Excel (.xlsx) renderers for validated TimetableDocuments."""

from __future__ import annotations

import base64
import html
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter

from .render_schema import (
    ORDERED_DAYS,
    ORDERED_SLOTS,
    SLOT_TIME_LABELS,
    GridBlock,
    GridEntry,
    SlotName,
    TimetableDocument,
    covered_slots,
    validate_timetable,
)

DEFAULT_LOGO_PATH = Path(__file__).resolve().parent / "assets" / "sit_logo.jpg"

# 10-column grid layout: DAYS, P1, P2, BREAK, P3, P4, LUNCH, P5, P6, P7
GRID_COLUMNS: tuple[tuple[str, str], ...] = (
    ("DAY", "DAYS"),
    ("P1", SLOT_TIME_LABELS["P1"]),
    ("P2", SLOT_TIME_LABELS["P2"]),
    ("BREAK", ""),
    ("P3", SLOT_TIME_LABELS["P3"]),
    ("P4", SLOT_TIME_LABELS["P4"]),
    ("LUNCH", ""),
    ("P5", SLOT_TIME_LABELS["P5"]),
    ("P6", SLOT_TIME_LABELS["P6"]),
    ("P7", SLOT_TIME_LABELS["P7"]),
)
SLOT_TO_COL: dict[SlotName, int] = {
    "P1": 1,
    "P2": 2,
    "P3": 4,
    "P4": 5,
    "P5": 7,
    "P6": 8,
    "P7": 9,
}


@dataclass(frozen=True)
class PlacedCell:
    row: int
    col: int
    rowspan: int
    colspan: int
    text: str
    sub_text: str | None = None
    bold: bool = False
    kind: str = "cell"  # "day", "cell", "gap", "sat_empty"


def _coerce_doc(schedule: TimetableDocument | dict) -> TimetableDocument:
    doc = (
        schedule
        if isinstance(schedule, TimetableDocument)
        else TimetableDocument.model_validate(schedule)
    )
    validate_timetable(doc)
    return doc


def _resolve_logo_path(doc: TimetableDocument) -> Path | None:
    if doc.header.logo_path:
        custom = Path(doc.header.logo_path)
        if custom.is_file():
            return custom
    if DEFAULT_LOGO_PATH.is_file():
        return DEFAULT_LOGO_PATH
    return None


def _logo_data_uri(doc: TimetableDocument) -> str | None:
    path = _resolve_logo_path(doc)
    if path is None:
        return None
    suffix = path.suffix.lstrip(".").lower() or "jpeg"
    mime = "jpeg" if suffix in ("jpg", "jpeg") else suffix
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/{mime};base64,{encoded}"


def build_grid_cells(doc: TimetableDocument) -> tuple[list[PlacedCell], int]:
    """Compute exact row/col/rowspan/colspan placements shared by HTML and XLSX."""
    cells: list[PlacedCell] = []
    current_row = 0

    for day in ORDERED_DAYS:
        day_blocks = [b for b in doc.grid if b.day == day]
        day_subrows = max((len(b.entries) for b in day_blocks), default=1)
        block_by_start: dict[SlotName, GridBlock] = {b.start_slot: b for b in day_blocks}
        skip_slots: set[SlotName] = set()
        for block in day_blocks:
            skip_slots.update(covered_slots(block)[1:])

        for sub_idx in range(day_subrows):
            row_idx = current_row + sub_idx
            if sub_idx == 0:
                cells.append(
                    PlacedCell(
                        row=row_idx,
                        col=0,
                        rowspan=day_subrows,
                        colspan=1,
                        text=day,
                        bold=True,
                        kind="day",
                    )
                )

            for col_idx, (col_key, _) in enumerate(GRID_COLUMNS):
                if col_key == "DAY":
                    continue
                if col_key == "BREAK":
                    if sub_idx == 0:
                        cells.append(
                            PlacedCell(
                                row=row_idx,
                                col=col_idx,
                                rowspan=day_subrows,
                                colspan=1,
                                text="",
                                kind="gap",
                            )
                        )
                    continue
                if col_key == "LUNCH":
                    if sub_idx == 0:
                        cells.append(
                            PlacedCell(
                                row=row_idx,
                                col=col_idx,
                                rowspan=day_subrows,
                                colspan=1,
                                text="",
                                kind="sat_empty" if day == "SATURDAY" else "gap",
                            )
                        )
                    continue

                slot: SlotName = col_key  # type: ignore[assignment]
                if slot in skip_slots:
                    continue

                if day == "SATURDAY" and slot in ("P5", "P6", "P7"):
                    if sub_idx == 0:
                        cells.append(
                            PlacedCell(
                                row=row_idx,
                                col=col_idx,
                                rowspan=day_subrows,
                                colspan=1,
                                text="",
                                kind="sat_empty",
                            )
                        )
                    continue

                block = block_by_start.get(slot)
                if block is None:
                    if sub_idx == 0:
                        cells.append(
                            PlacedCell(
                                row=row_idx,
                                col=col_idx,
                                rowspan=day_subrows,
                                colspan=1,
                                text="-",
                                kind="cell",
                            )
                        )
                    continue

                if len(block.entries) == 1:
                    if sub_idx == 0:
                        entry: GridEntry = block.entries[0]
                        cells.append(
                            PlacedCell(
                                row=row_idx,
                                col=col_idx,
                                rowspan=day_subrows,
                                colspan=block.span,
                                text=entry.label,
                                sub_text=entry.sub_label,
                                bold=entry.bold,
                                kind="cell",
                            )
                        )
                else:
                    if sub_idx < len(block.entries):
                        entry = block.entries[sub_idx]
                        cells.append(
                            PlacedCell(
                                row=row_idx,
                                col=col_idx,
                                rowspan=1,
                                colspan=block.span,
                                text=entry.label,
                                sub_text=entry.sub_label,
                                bold=entry.bold,
                                kind="cell",
                            )
                        )
                    else:
                        cells.append(
                            PlacedCell(
                                row=row_idx,
                                col=col_idx,
                                rowspan=1,
                                colspan=block.span,
                                text="",
                                kind="cell",
                            )
                        )

        current_row += day_subrows

    return cells, current_row


_BASE_CSS = """
@page { size: A4 landscape; margin: 10mm; }
body { font-family: "Times New Roman", Times, serif; color: #000; margin: 0; padding: 12px; }
.tt-sheet { width: 100%; max-width: 1040px; margin: 0 auto 24px auto; page-break-after: always; }
.tt-sheet:last-child { page-break-after: auto; }
.tt-header { width: 100%; border-collapse: collapse; margin-bottom: 6px; }
.tt-header td { border: 1px solid #000; padding: 6px 10px; vertical-align: middle; }
.tt-logo-cell { width: 96px; text-align: center; }
.tt-logo-cell img { width: 74px; height: auto; display: block; margin: 0 auto; }
.tt-title-cell { text-align: center; font-weight: bold; line-height: 1.25; }
.tt-inst { font-size: 20px; }
.tt-dept { font-size: 16px; }
.tt-term { font-size: 14px; }
.tt-info { display: flex; justify-content: space-between; font-weight: bold; font-size: 13px; margin: 4px 2px 6px 2px; }
.tt-grid { width: 100%; border-collapse: collapse; table-layout: fixed; font-size: 11px; margin-bottom: 12px; }
.tt-grid th, .tt-grid td { border: 1px solid #000; text-align: center; vertical-align: middle; padding: 4px 3px; word-wrap: break-word; }
.tt-grid th { font-weight: bold; font-size: 10.5px; }
.tt-grid .col-day { width: 9%; font-weight: bold; }
.tt-grid .col-slot { width: 12.2%; }
.tt-grid .col-gap { width: 1.8%; border-left: 1px solid #000; border-right: 1px solid #000; }
.tt-grid td.gap { padding: 0; }
.tt-grid th.gap-hdr { border-top: 1px solid #000; border-bottom: 1px solid #000; padding: 0; }
.tt-grid td.sat-empty { border: none !important; background: transparent; }
.tt-courses { width: 100%; border-collapse: collapse; font-size: 11px; margin-bottom: 8px; }
.tt-courses th, .tt-courses td { border: 1px solid #000; padding: 3px 6px; vertical-align: middle; }
.tt-courses th { text-align: center; font-weight: bold; }
.tt-courses td.num { text-align: center; }
.tt-particulars { width: 38%; margin: 14px 0 0 auto; border-collapse: collapse; font-size: 11px; }
.tt-particulars th, .tt-particulars td { border: 1px solid #000; padding: 3px 6px; }
.tt-particulars th { text-align: left; }
.tt-particulars td:last-child { text-align: center; width: 25%; }
.tt-venues { font-size: 10.5px; margin: 6px 0 18px 0; }
.tt-sigs { display: flex; justify-content: space-between; font-weight: bold; font-size: 12px; margin-top: 22px; padding: 0 24px; }
"""


def render_html(
    schedule: TimetableDocument | dict,
    *,
    full_document: bool = True,
) -> str:
    """Pure renderer: convert a validated TimetableDocument (or JSON dict) to HTML."""
    doc = _coerce_doc(schedule)
    cells, total_rows = build_grid_cells(doc)
    cells_by_row: dict[int, list[PlacedCell]] = {r: [] for r in range(total_rows)}
    for cell in cells:
        cells_by_row[cell.row].append(cell)

    logo_uri = _logo_data_uri(doc)
    logo_html = f'<img src="{logo_uri}" alt="SIT Logo">' if logo_uri else ""

    header_html = (
        '<table class="tt-header"><tr>'
        f'<td class="tt-logo-cell">{logo_html}</td>'
        '<td class="tt-title-cell">'
        f'<div class="tt-inst">{html.escape(doc.header.institution)}</div>'
        f'<div class="tt-dept">{html.escape(doc.header.department)}</div>'
        f'<div class="tt-term">TIME TABLE FOR {html.escape(doc.header.term)} {html.escape(doc.header.academic_year)}</div>'
        '</td></tr></table>'
    )

    secondary_html = (
        f'<span>{html.escape(doc.header.secondary_label)}</span>'
        if doc.header.secondary_label
        else "<span></span>"
    )
    info_html = (
        f'<div class="tt-info"><span>{html.escape(doc.header.primary_label)}</span>'
        f"{secondary_html}</div>"
    )

    # Colgroup + Header row
    colgroup = ['<colgroup>']
    grid_hdr = ["<tr>"]
    for key, label in GRID_COLUMNS:
        if key == "DAY":
            colgroup.append('<col class="col-day">')
            grid_hdr.append(f"<th>{html.escape(label)}</th>")
        elif key in ("BREAK", "LUNCH"):
            colgroup.append('<col class="col-gap">')
            grid_hdr.append('<th class="gap-hdr"></th>')
        else:
            colgroup.append('<col class="col-slot">')
            grid_hdr.append(f"<th>{html.escape(label)}</th>")
    colgroup.append("</colgroup>")
    grid_hdr.append("</tr>")

    grid_rows_html: list[str] = []
    for row_idx in range(total_rows):
        row_cells = sorted(cells_by_row[row_idx], key=lambda c: c.col)
        parts = ["<tr>"]
        for cell in row_cells:
            attrs = ""
            if cell.rowspan > 1:
                attrs += f' rowspan="{cell.rowspan}"'
            if cell.colspan > 1:
                attrs += f' colspan="{cell.colspan}"'

            if cell.kind == "gap":
                parts.append(f'<td class="gap"{attrs}></td>')
            elif cell.kind == "sat_empty":
                parts.append(f'<td class="sat-empty"{attrs}></td>')
            elif cell.kind == "day":
                parts.append(f'<th{attrs}>{html.escape(cell.text)}</th>')
            else:
                main_text = html.escape(cell.text)
                if cell.bold:
                    main_text = f"<b>{main_text}</b>"
                if cell.sub_text:
                    main_text += f"<br>{html.escape(cell.sub_text)}"
                parts.append(f"<td{attrs}>{main_text}</td>")
        parts.append("</tr>")
        grid_rows_html.append("".join(parts))

    grid_html = (
        '<table class="tt-grid">'
        + "".join(colgroup)
        + "<thead>"
        + "".join(grid_hdr)
        + "</thead><tbody>"
        + "".join(grid_rows_html)
        + "</tbody></table>"
    )

    course_rows_html: list[str] = []
    for course in doc.courses:
        l_val = "-" if course.l_hours is None else str(course.l_hours)
        tlp_val = "-" if course.tlp_hours is None else str(course.tlp_hours)
        fac_val = course.faculty or "-"
        course_rows_html.append(
            "<tr>"
            f'<td class="num">{course.sl_no}</td>'
            f'<td class="num">{html.escape(course.code)}</td>'
            f"<td>{html.escape(course.name)}</td>"
            f'<td class="num">{l_val}</td>'
            f'<td class="num">{tlp_val}</td>'
            f"<td>{html.escape(fac_val)}</td>"
            "</tr>"
        )

    courses_html = ""
    if doc.courses:
        courses_html = (
            '<table class="tt-courses"><thead>'
            "<tr>"
            '<th rowspan="2" style="width:6%">Sl. No.</th>'
            '<th rowspan="2" style="width:14%">Course and CourseCode</th>'
            '<th rowspan="2" style="width:38%">Subject Name</th>'
            '<th colspan="2" style="width:14%">Teaching hours/week</th>'
            '<th rowspan="2" style="width:28%">Faculty in charge</th>'
            "</tr>"
            "<tr><th>L</th><th>T/L/P</th></tr>"
            "</thead><tbody>"
            + "".join(course_rows_html)
            + "</tbody></table>"
        )

    particulars_html = ""
    if doc.header.kind == "faculty" and doc.particulars:
        particulars_html = (
            '<table class="tt-particulars"><thead><tr>'
            "<th>PARTICULARS</th><th>UNITS</th>"
            "</tr></thead><tbody>"
            + "".join(
                "<tr>"
                f"<td>{html.escape(row.particular)}</td>"
                f"<td>{html.escape(row.units)}</td>"
                "</tr>"
                for row in doc.particulars
            )
            + "</tbody></table>"
        )

    venues_html = (
        f'<div class="tt-venues"><b>LAB Venue:</b> {html.escape(doc.lab_venues_note.removeprefix("LAB Venue:").strip())}</div>'
        if doc.lab_venues_note
        else ""
    )
    sigs_html = (
        '<div class="tt-sigs">'
        + "".join(f"<span>{html.escape(sig)}</span>" for sig in doc.signatures)
        + "</div>"
    )

    sheet_html = f'<section class="tt-sheet">{header_html}{info_html}{grid_html}{courses_html}{particulars_html}{venues_html}{sigs_html}</section>'
    if not full_document:
        return sheet_html

    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        f"<title>{html.escape(doc.header.primary_label)}</title>"
        f"<style>{_BASE_CSS}</style></head><body>{sheet_html}</body></html>"
    )


def render_combined_html(docs: Iterable[TimetableDocument | dict]) -> str:
    """Render multiple TimetableDocuments into one print-ready A4 landscape HTML file."""
    sheets = [render_html(doc, full_document=False) for doc in docs]
    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<title>ISE Timetables</title>"
        f"<style>{_BASE_CSS}</style></head><body>{''.join(sheets)}</body></html>"
    )


def _find_pdf_browser() -> str:
    for name in ("msedge", "chrome", "google-chrome", "chromium"):
        found = shutil.which(name)
        if found:
            return found
    for candidate in (
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    ):
        if candidate.is_file():
            return str(candidate)
    raise RuntimeError("PDF export requires Microsoft Edge or Google Chrome installed locally.")


def export_pdf(schedule: TimetableDocument | dict, output_path: Path) -> Path:
    """Render a validated TimetableDocument to an A4 landscape PDF file."""
    html_text = render_html(schedule, full_document=True)
    browser = _find_pdf_browser()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        html_file = tmp_path / "timetable.html"
        profile_dir = tmp_path / "profile"
        html_file.write_text(html_text, encoding="utf-8")
        cmd = [
            browser,
            "--headless",
            "--disable-gpu",
            "--no-sandbox",
            "--no-pdf-header-footer",
            f"--user-data-dir={profile_dir}",
            f"--print-to-pdf={output_path.resolve()}",
            html_file.resolve().as_uri(),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=45)
        if proc.returncode != 0 or not output_path.is_file() or output_path.stat().st_size == 0:
            detail = (proc.stderr or proc.stdout).strip()
            raise RuntimeError(f"Headless PDF export failed: {detail or 'no output produced'}")
    return output_path


def export_xlsx(schedule: TimetableDocument | dict, output_path: Path) -> Path:
    """Export a validated TimetableDocument to Excel (.xlsx) with matching merged cells."""
    doc = _coerce_doc(schedule)
    cells, total_rows = build_grid_cells(doc)

    wb = Workbook()
    ws = wb.active
    ws.title = "Timetable"
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True

    thin = Side(style="thin", color="000000")
    border_all = Border(left=thin, right=thin, top=thin, bottom=thin)
    border_none = Border()
    font_regular = Font(name="Times New Roman", size=10)
    font_bold = Font(name="Times New Roman", size=10, bold=True)
    align_center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    align_left = Alignment(horizontal="left", vertical="center", wrap_text=True)

    col_widths = {
        1: 13,  # DAYS
        2: 15,  # P1
        3: 15,  # P2
        4: 2.8, # BREAK gap
        5: 15,  # P3
        6: 15,  # P4
        7: 5.5, # LUNCH gap / L column in course table
        8: 15,  # P5
        9: 15,  # P6
        10: 15, # P7
    }
    for col_idx, width in col_widths.items():
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    # 1. Header box (rows 1..3)
    ws.merge_cells("A1:A3")
    ws.merge_cells("B1:J1")
    ws.merge_cells("B2:J2")
    ws.merge_cells("B3:J3")
    ws["B1"] = doc.header.institution
    ws["B2"] = doc.header.department
    ws["B3"] = f"TIME TABLE FOR {doc.header.term} {doc.header.academic_year}"
    for cell_ref, sz in (("B1", 15), ("B2", 12), ("B3", 11)):
        ws[cell_ref].font = Font(name="Times New Roman", size=sz, bold=True)
        ws[cell_ref].alignment = align_center
    for r in range(1, 4):
        ws.row_dimensions[r].height = 20
        for c in range(1, 11):
            ws.cell(r, c).border = border_all

    logo_path = _resolve_logo_path(doc)
    if logo_path is not None:
        img = XLImage(str(logo_path))
        img.width = 58
        img.height = 60
        ws.add_image(img, "A1")

    # 2. Info line (row 5)
    ws.merge_cells("A5:E5")
    ws.merge_cells("F5:J5")
    ws["A5"] = doc.header.primary_label
    ws["A5"].font = Font(name="Times New Roman", size=11, bold=True)
    ws["A5"].alignment = align_left
    ws["F5"] = doc.header.secondary_label or ""
    ws["F5"].font = Font(name="Times New Roman", size=11, bold=True)
    ws["F5"].alignment = Alignment(horizontal="right", vertical="center")
    ws.row_dimensions[5].height = 20

    # 3. Weekly Grid (header at row 6, body at row 7..)
    grid_hdr_row = 6
    ws.row_dimensions[grid_hdr_row].height = 22
    for col_offset, (_, label) in enumerate(GRID_COLUMNS):
        cell = ws.cell(grid_hdr_row, col_offset + 1, label)
        cell.font = font_bold
        cell.alignment = align_center
        cell.border = border_all

    grid_start_row = 7
    for r in range(total_rows):
        ws.row_dimensions[grid_start_row + r].height = 26

    for placed in cells:
        top_row = grid_start_row + placed.row
        left_col = placed.col + 1
        bottom_row = top_row + placed.rowspan - 1
        right_col = left_col + placed.colspan - 1

        text = placed.text
        if placed.sub_text:
            text = f"{text}\n{placed.sub_text}"

        target = ws.cell(top_row, left_col, text)
        target.font = font_bold if placed.bold else font_regular
        target.alignment = align_center

        if placed.rowspan > 1 or placed.colspan > 1:
            ws.merge_cells(
                start_row=top_row,
                start_column=left_col,
                end_row=bottom_row,
                end_column=right_col,
            )

        cell_border = border_none if placed.kind == "sat_empty" else border_all
        for r in range(top_row, bottom_row + 1):
            for c in range(left_col, right_col + 1):
                ws.cell(r, c).border = cell_border

    # 4. Course Table
    next_row = grid_start_row + total_rows + 1
    if doc.courses:
        hdr1 = next_row
        hdr2 = next_row + 1
        ws.row_dimensions[hdr1].height = 18
        ws.row_dimensions[hdr2].height = 18

        merges = [
            (hdr1, 1, hdr2, 1, "Sl. No."),
            (hdr1, 2, hdr2, 2, "Course and CourseCode"),
            (hdr1, 3, hdr2, 6, "Subject Name"),
            (hdr1, 7, hdr1, 8, "Teaching hours/week"),
            (hdr1, 9, hdr2, 10, "Faculty in charge"),
        ]
        for r1, c1, r2, c2, title in merges:
            ws.cell(r1, c1, title)
            ws.merge_cells(start_row=r1, start_column=c1, end_row=r2, end_column=c2)
        ws.cell(hdr2, 7, "L")
        ws.cell(hdr2, 8, "T/L/P")

        for r in (hdr1, hdr2):
            for c in range(1, 11):
                cell = ws.cell(r, c)
                cell.font = font_bold
                cell.alignment = align_center
                cell.border = border_all

        data_row = hdr2 + 1
        for course in doc.courses:
            ws.row_dimensions[data_row].height = 18
            ws.cell(data_row, 1, course.sl_no).alignment = align_center
            ws.cell(data_row, 2, course.code).alignment = align_center
            ws.cell(data_row, 3, course.name).alignment = align_left
            ws.merge_cells(start_row=data_row, start_column=3, end_row=data_row, end_column=6)
            ws.cell(data_row, 7, "-" if course.l_hours is None else course.l_hours).alignment = align_center
            ws.cell(data_row, 8, "-" if course.tlp_hours is None else course.tlp_hours).alignment = align_center
            ws.cell(data_row, 9, course.faculty or "-").alignment = align_left
            ws.merge_cells(start_row=data_row, start_column=9, end_row=data_row, end_column=10)
            for c in range(1, 11):
                ws.cell(data_row, c).font = font_regular
                ws.cell(data_row, c).border = border_all
            data_row += 1
        next_row = data_row + 1

    if doc.lab_venues_note:
        ws.merge_cells(start_row=next_row, start_column=1, end_row=next_row, end_column=10)
        vcell = ws.cell(next_row, 1, doc.lab_venues_note)
        vcell.font = Font(name="Times New Roman", size=9.5)
        vcell.alignment = align_left
        next_row += 2

    if doc.header.kind == "faculty" and doc.particulars:
        for column, width in ((7, 18), (8, 18), (9, 12), (10, 12)):
            ws.column_dimensions[get_column_letter(column)].width = width
        particulars_rows = [
            ("PARTICULARS", "UNITS"),
            *((row.particular, row.units) for row in doc.particulars),
        ]
        for row_offset, (particular, units) in enumerate(particulars_rows):
            row = next_row + row_offset
            ws.merge_cells(start_row=row, start_column=7, end_row=row, end_column=8)
            ws.merge_cells(start_row=row, start_column=9, end_row=row, end_column=10)
            ws.cell(row, 7, particular)
            ws.cell(row, 9, units)
            for column in range(7, 11):
                cell = ws.cell(row, column)
                cell.border = border_all
                cell.font = font_bold if row_offset == 0 else font_regular
                cell.alignment = align_left if column < 9 else align_center
        next_row += len(particulars_rows) + 1

    if doc.signatures:
        sig_spans = ((1, 3), (4, 7), (8, 10))
        for sig, (c1, c2) in zip(doc.signatures, sig_spans):
            ws.merge_cells(start_row=next_row, start_column=c1, end_row=next_row, end_column=c2)
            scell = ws.cell(next_row, c1, sig)
            scell.font = font_bold
            scell.alignment = align_center

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)
    return output_path


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.casefold()).strip("_")


def export_all(
    docs: Iterable[TimetableDocument | dict],
    output_dir: Path,
    *,
    formats: tuple[str, ...] = ("html", "pdf", "xlsx"),
) -> dict[str, list[Path]]:
    """Export each TimetableDocument to the requested formats in output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, list[Path]] = {fmt: [] for fmt in formats}

    for raw in docs:
        doc = _coerce_doc(raw)
        stem = _slug(doc.header.primary_label)
        if "html" in formats:
            html_path = output_dir / f"{stem}.html"
            html_path.write_text(render_html(doc), encoding="utf-8")
            results["html"].append(html_path)
        if "xlsx" in formats:
            xlsx_path = output_dir / f"{stem}.xlsx"
            results["xlsx"].append(export_xlsx(doc, xlsx_path))
        if "pdf" in formats:
            pdf_path = output_dir / f"{stem}.pdf"
            results["pdf"].append(export_pdf(doc, pdf_path))

    return results

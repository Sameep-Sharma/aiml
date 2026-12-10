import json
from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from openpyxl import load_workbook

from timetable.models import SectionInput, Subject, TimetableData
from timetable.render_schema import (
    CourseRow,
    GridBlock,
    GridEntry,
    ParticularRow,
    TimetableDocument,
    TimetableHeader,
    TimetableValidationError,
    build_faculty_documents,
    build_section_documents,
    validate_schedule_collection,
    validate_timetable,
)
from timetable.renderer import export_all, export_pdf, export_xlsx, render_html
from timetable.solver import generate_timetables

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "iii_sem_g.json"


def _load_fixture() -> TimetableDocument:
    return TimetableDocument.model_validate_json(FIXTURE_PATH.read_text(encoding="utf-8"))


def test_iii_sem_g_fixture_renders_exact_html_skeleton():
    doc = _load_fixture()
    output = render_html(doc)
    soup = BeautifulSoup(output, "html.parser")

    assert "Siddaganga Institute of Technology, Tumakuru" in output
    assert "Department of Information Science and Engineering" in output
    assert "TIME TABLE FOR ODD SEMESTER 2026-2027" in output
    assert "CLASS: III SEMESTER (G Section)" in output
    assert "LECTURE HALL NO: ISE 201" in output
    assert "data:image/jpeg;base64," in output

    grid = soup.select_one("table.tt-grid")
    assert grid is not None
    hdr_cells = [th.get_text(strip=True) for th in grid.select("thead tr th")]
    assert hdr_cells == [
        "DAYS",
        "8.00 -9.00 AM",
        "9.00-10.00 AM",
        "",
        "10.30-11.30 AM",
        "11.30-12.30 PM",
        "",
        "2.00-3.00 PM",
        "3.00-4.00 PM",
        "4.00-5.00 PM",
    ]

    rows = grid.select("tbody tr")
    # MONDAY(2) + TUESDAY(2) + WEDNESDAY(2) + THURSDAY(2) + FRIDAY(1) + SATURDAY(1) = 10 rows
    assert len(rows) == 10

    # MONDAY row 0: Community Project (colspan=2, rowspan=2, bold)
    mon_r0 = rows[0]
    assert mon_r0.find("th").get("rowspan") == "2"
    mon_cells = mon_r0.find_all("td")
    assert mon_cells[0].get("colspan") == "2"
    assert mon_cells[0].get("rowspan") == "2"
    assert mon_cells[0].find("b").get_text(strip=True) == "Community Project"
    assert mon_cells[5].get_text(strip=True) == "DS LAB (B1) (RA+GBU+RGN)"
    assert mon_cells[5].get("colspan") == "2"
    assert mon_cells[6].get_text(strip=True) == "FMAT"
    assert mon_cells[6].get("rowspan") == "2"

    # MONDAY sub-row 1: only stacked lab
    mon_r1_cells = rows[1].find_all("td")
    assert len(mon_r1_cells) == 1
    assert mon_r1_cells[0].get("colspan") == "2"
    assert mon_r1_cells[0].get_text(strip=True) == "OOPS-JAVA LAB (B2) (SSA+VNS)"

    # WEDNESDAY row 0: DS LAB (B2) with Vasudha LAB + Placement training
    wed_r0_cells = rows[4].find_all("td")
    assert "DS LAB (B2) (RR+RBS)" in wed_r0_cells[0].get_text()
    assert "Vasudha LAB" in wed_r0_cells[0].get_text()
    assert wed_r0_cells[2].get("colspan") == "2"
    assert "Logic Building and Problem Solving using C++" in wed_r0_cells[2].get_text()

    # SATURDAY row (index 9): afternoon cells are borderless sat-empty
    sat_cells = rows[9].find_all("td")
    sat_empty = [c for c in sat_cells if "sat-empty" in (c.get("class") or [])]
    assert len(sat_empty) == 4  # LUNCH gap + P5 + P6 + P7

    # Course table has 8 rows (Sl. No. 1..6, 8, 9)
    course_rows = soup.select("table.tt-courses tbody tr")
    assert len(course_rows) == 8
    assert "Dr. NAVEEN KUMAR R T (MATHS)" in course_rows[0].get_text()
    assert "LAB Venue:" in output


def test_iii_sem_g_xlsx_and_pdf_exports(tmp_path):
    doc = _load_fixture()
    xlsx_path = export_xlsx(doc, tmp_path / "iii_sem_g.xlsx")
    assert xlsx_path.is_file()

    wb = load_workbook(xlsx_path)
    ws = wb.active
    merged = {str(r) for r in ws.merged_cells.ranges}
    # Monday Community Project merges B7:C8 (cols B..C, rows 7..8)
    assert "B7:C8" in merged
    # Monday DS LAB merges H7:I7
    assert "H7:I7" in merged
    # Saturday afternoon cells (row 16, cols G..J) have no border
    for col in range(7, 11):
        assert ws.cell(16, col).border.top is None or ws.cell(16, col).border.top.style is None

    pdf_path = export_pdf(doc, tmp_path / "iii_sem_g.pdf")
    assert pdf_path.is_file()
    assert pdf_path.read_bytes().startswith(b"%PDF-")


def test_faculty_particulars_table_renders_in_html_and_xlsx(tmp_path):
    doc = TimetableDocument(
        header=TimetableHeader(
            kind="faculty",
            primary_label="FACULTY: Dr. H S JAYANNA (Professor)",
        ),
        faculty_designation="Professor",
        particulars=[
            ParticularRow(particular="THEORY", units="7"),
            ParticularRow(particular="Ph.D. GUIDE", units="3"),
            ParticularRow(particular="TOTAL", units="16"),
        ],
    )

    soup = BeautifulSoup(render_html(doc), "html.parser")
    particulars = soup.select_one("table.tt-particulars")
    assert particulars is not None
    assert [cell.get_text(strip=True) for cell in particulars.select("thead th")] == [
        "PARTICULARS",
        "UNITS",
    ]
    assert "Ph.D. GUIDE" in particulars.get_text()

    workbook_path = export_xlsx(doc, tmp_path / "faculty.xlsx")
    worksheet = load_workbook(workbook_path).active
    values = {cell.value for row in worksheet.iter_rows() for cell in row}
    assert "PARTICULARS" in values
    assert "Ph.D. GUIDE" in values
    assert "16" in values


def test_validation_fails_loudly_on_violations():
    base_header = TimetableHeader(primary_label="CLASS: III SEMESTER (G Section)")

    # 1. Crossing break (P2 span 2)
    with pytest.raises(TimetableValidationError, match="break/lunch"):
        validate_timetable(
            TimetableDocument(
                header=base_header,
                grid=[
                    GridBlock(
                        day="MONDAY",
                        start_slot="P2",
                        span=2,
                        entries=[GridEntry(label="LAB", kind="lab")],
                    )
                ],
            )
        )

    # 2. Adjacent unmerged lab blocks
    with pytest.raises(TimetableValidationError, match="merged"):
        validate_timetable(
            TimetableDocument(
                header=base_header,
                grid=[
                    GridBlock(
                        day="MONDAY",
                        start_slot="P5",
                        span=1,
                        entries=[GridEntry(subject_code="L1", label="DS LAB", kind="lab")],
                    ),
                    GridBlock(
                        day="MONDAY",
                        start_slot="P6",
                        span=1,
                        entries=[GridEntry(subject_code="L1", label="DS LAB", kind="lab")],
                    ),
                ],
            )
        )

    # 3. Saturday afternoon block
    with pytest.raises(TimetableValidationError, match="12:30"):
        validate_timetable(
            TimetableDocument(
                header=base_header,
                grid=[
                    GridBlock(
                        day="SATURDAY",
                        start_slot="P5",
                        span=1,
                        entries=[GridEntry(label="OS", kind="theory")],
                    )
                ],
            )
        )

    # 4. Duplicate batch in same slot
    with pytest.raises(TimetableValidationError, match="Batch B1"):
        validate_timetable(
            TimetableDocument(
                header=base_header,
                grid=[
                    GridBlock(
                        day="MONDAY",
                        start_slot="P5",
                        span=2,
                        entries=[
                            GridEntry(label="L1", kind="lab", batch="B1"),
                            GridEntry(label="L2", kind="lab", batch="B1"),
                        ],
                    )
                ],
            )
        )

    # 5. Duplicate faculty in same slot
    with pytest.raises(TimetableValidationError, match="Faculty 'RA'"):
        validate_timetable(
            TimetableDocument(
                header=base_header,
                grid=[
                    GridBlock(
                        day="MONDAY",
                        start_slot="P5",
                        span=2,
                        entries=[
                            GridEntry(label="L1", kind="lab", batch="B1", faculty=["RA"]),
                            GridEntry(label="L2", kind="lab", batch="B2", faculty=["RA"]),
                        ],
                    )
                ],
            )
        )

    # 6. Subject cannot have both (SH) and (T)
    with pytest.raises(TimetableValidationError, match="both"):
        validate_timetable(
            TimetableDocument(
                header=base_header,
                grid=[
                    GridBlock(
                        day="MONDAY",
                        start_slot="P1",
                        span=1,
                        entries=[GridEntry(subject_code="P3IS1", label="DC-CO(SH)", kind="study_hour")],
                    ),
                    GridBlock(
                        day="TUESDAY",
                        start_slot="P1",
                        span=1,
                        entries=[GridEntry(subject_code="P3IS1", label="DC-CO(T)", kind="tutorial")],
                    ),
                ],
            )
        )

    # 7. Course hours mismatch
    with pytest.raises(TimetableValidationError, match="weekly hours mismatch"):
        validate_timetable(
            TimetableDocument(
                header=base_header,
                grid=[
                    GridBlock(
                        day="MONDAY",
                        start_slot="P1",
                        span=1,
                        entries=[GridEntry(subject_code="P3IS2", label="OS", kind="theory")],
                    )
                ],
                courses=[
                    CourseRow(sl_no=1, code="P3IS2", name="OPERATING SYSTEMS", l_hours=3, tlp_hours=0)
                ],
            )
        )

    # 8. Lab span exceeds per-subject lab_hours config
    with pytest.raises(TimetableValidationError, match="lab_hours=2"):
        validate_timetable(
            TimetableDocument(
                header=base_header,
                grid=[
                    GridBlock(
                        day="MONDAY",
                        start_slot="P5",
                        span=3,
                        entries=[GridEntry(subject_code="L1", label="DS LAB", kind="lab")],
                    )
                ],
                courses=[
                    CourseRow(sl_no=1, code="L1", name="DS LAB", l_hours=0, tlp_hours=3, lab_hours=2)
                ],
            )
        )

    # 9. Faculty workload cap exceeded (Professor cap = 22 hr)
    prof_blocks = [
        GridBlock(
            day=day,
            start_slot=slot,
            span=span,
            entries=[GridEntry(label="III-G OS", kind="theory")],
        )
        for day, slot, span in [
            ("MONDAY", "P1", 2), ("MONDAY", "P3", 2), ("MONDAY", "P5", 3),
            ("TUESDAY", "P1", 2), ("TUESDAY", "P3", 2), ("TUESDAY", "P5", 3),
            ("WEDNESDAY", "P1", 2), ("WEDNESDAY", "P3", 2), ("WEDNESDAY", "P5", 3),
            ("THURSDAY", "P1", 2),  # 23 hours total > 22
        ]
    ]
    with pytest.raises(TimetableValidationError, match="Professor cap of 22"):
        validate_timetable(
            TimetableDocument(
                header=TimetableHeader(kind="faculty", primary_label="FACULTY: Dr. R APARNA (Professor)"),
                grid=prof_blocks,
                faculty_designation="Professor",
            )
        )


def test_solver_documents_and_faculty_view_export(tmp_path):
    inputs = [
        SectionInput(
            semester=3,
            section=section,
            subjects=[
                Subject(
                    code="P3IS2",
                    name="Operating Systems",
                    lecture_hours=2,
                    practical_hours=2,
                    faculty=["R Aparna"],
                )
            ],
        )
        for section in ("G", "H")
    ]
    data = TimetableData(inputs=inputs)
    result = generate_timetables(data)
    assert result.status == "OK"

    sec_docs = build_section_documents(data, result)
    fac_docs = build_faculty_documents(data, result)
    assert len(sec_docs) == 2
    assert len(fac_docs) == 1
    validate_schedule_collection(sec_docs)

    # Faculty timetable shows section + subject, never faculty initials
    fac_html = render_html(fac_docs[0])
    assert "III-G" in fac_html
    assert "(RA)" not in fac_html

    exported = export_all(sec_docs + fac_docs, tmp_path, formats=("html", "xlsx"))
    assert len(exported["html"]) == 3
    assert len(exported["xlsx"]) == 3


def test_study_hour_is_rendered_without_a_faculty_assignment():
    data = TimetableData(
        inputs=[
            SectionInput(
                semester=3,
                section="G",
                subjects=[
                    Subject(
                        code="P3IS1",
                        name="Digital Circuits",
                        lecture_hours=1,
                        faculty=["R Aparna"],
                        fixed_slots=["Monday P1"],
                        study_slots=["Monday P2"],
                    )
                ],
            )
        ]
    )
    result = generate_timetables(data)

    doc = build_section_documents(data, result)[0]
    study = next(
        entry
        for block in doc.grid
        for entry in block.entries
        if entry.kind == "study_hour"
    )
    assert study.label == "DC-CO(SH)"
    assert study.faculty == []

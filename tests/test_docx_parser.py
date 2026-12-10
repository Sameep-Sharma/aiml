from pathlib import Path

from timetable.docx_parser import read_docx_tables


def test_constraints_docx_is_read_as_tables():
    path = Path("Timetable Constraints Document v1 (ISE, Odd Sem 2026-27).docx")
    tables = read_docx_tables(path)
    assert tables
    assert any(
        cell.text == "Period"
        for table in tables
        for row in table
        for cell in row
    )

from pathlib import Path

from timetable.faculty_parser import parse_faculty_registry


def test_faculty_registry_uses_only_sixteen_ise_sheets():
    faculty = parse_faculty_registry(Path("INDIVIDUAL_TIMETABLE_Updated1.docx"))
    assert len(faculty) == 16
    assert all(member.department == "ISE" for member in faculty)
    assert not any("Anupama" in member.canonical_name for member in faculty)

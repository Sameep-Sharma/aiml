"""Build the initial, reviewable Stage 0 dataset."""

from __future__ import annotations

from pathlib import Path

from .faculty_parser import parse_faculty_registry
from .models import Section, TimetableData, WorkloadCaps


SECTION_HALLS = {
    (3, "G"): "ISE-201",
    (3, "H"): "ISE-306",
    (5, "G"): None,
    (5, "H"): "ISE-305",
    (7, "G"): "ISE-302",
    (7, "H"): "ISE-303",
}


def build_stage0_dataset(root: Path) -> TimetableData:
    """Create the Stage 0 registry and section scope from supplied documents."""
    faculty_path = root / "INDIVIDUAL_TIMETABLE_Updated1.docx"
    faculty = parse_faculty_registry(faculty_path)
    sections = [
        Section(semester=semester, section=section, home_hall=hall)
        for (semester, section), hall in SECTION_HALLS.items()
    ]
    return TimetableData(
        source_files=[
            str(root / "Third_Semester_class_TT_Updated.doc"),
            str(root / "Fifth_Semester_class_TT_Updated1.doc"),
            str(root / "Seventh_Semester_class_TT_Updated1.doc"),
            str(faculty_path),
        ],
        sections=sections,
        faculty=faculty,
        workload_caps=WorkloadCaps(),
        excluded_faculty=[
            "visiting faculty (Mathematics, EVS, Nano, Mechanical)",
            "I Semester faculty/cohorts",
            "VII Semester Online and Working Professional cohorts",
        ],
        discrepancies=[
            "Legacy .doc grids require DOCX conversion before XML gridSpan parsing.",
            "S&P is retained without faculty assignment.",
            "Subjects assigned only to excluded visiting faculty are retained, blocked, and unassigned.",
        ],
    )

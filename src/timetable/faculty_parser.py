"""Extraction of the in-scope faculty registry from the faculty DOCX."""

from __future__ import annotations

import re
from pathlib import Path

from docx import Document

from .models import Designation, Faculty
from .names import ISE_FACULTY_DESIGNATIONS, normalize_name

FACULTY_LINE = re.compile(r"FACULTY\s+NAME:\s*(?:Dr\.|Mrs\.|Mr\.|Ms\.)?\s*(.+)", re.I)
FACULTY_ALIASES = {
    normalize_name("Purohit Shrinivasacharya"): normalize_name(
        "Purohit Srinivasacharya"
    ),
    normalize_name("Nagaratna B. Chittaragi"): normalize_name("Nagaratna B C"),
    normalize_name("Gangutai Urmanatti"): normalize_name("Gangutai B U"),
    normalize_name("R B Sowmya"): normalize_name("Sowmya R B"),
    normalize_name("Rajarajeswari"): normalize_name("Rajarajeshwari"),
}


def parse_faculty_registry(path: Path) -> list[Faculty]:
    """Read faculty names from sheet headings and retain only ISE faculty."""
    document = Document(path)
    canonical_by_normalized = {
        normalize_name(name): (name, designation)
        for name, designation in ISE_FACULTY_DESIGNATIONS.items()
    }
    faculty: list[Faculty] = []
    seen: set[str] = set()
    for paragraph in document.paragraphs:
        match = FACULTY_LINE.search(paragraph.text.strip())
        if not match:
            continue
        source_name = match.group(1).strip()
        normalized = normalize_name(source_name)
        normalized = FACULTY_ALIASES.get(normalized, normalized)
        match_data = canonical_by_normalized.get(normalized)
        if match_data is None:
            continue
        canonical_name, designation = match_data
        if canonical_name in seen:
            continue
        seen.add(canonical_name)
        initials = {
            "".join(part[0] for part in canonical_name.split() if part),
            *re.findall(r"\b[A-Z]{2,4}\b", source_name.upper()),
        }
        faculty.append(
            Faculty(
                id=f"ise-{len(faculty) + 1:02d}",
                canonical_name=canonical_name,
                initials=initials,
                designation=Designation(designation),
                source_sheet=source_name,
            )
        )
    return faculty

"""Faculty-name normalization and the in-scope faculty registry."""

from __future__ import annotations

import re
import unicodedata


def normalize_name(value: str) -> str:
    """Normalize titles, punctuation, case, and whitespace for matching."""
    value = unicodedata.normalize("NFKC", value).casefold()
    value = re.sub(r"\b(dr|mr|mrs|ms|miss|prof)\.?\b", " ", value)
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


ISE_FACULTY_MASTER = {
    "R Aparna": ("Dr. R APARNA", "RA", "Professor"),
    "H S Jayanna": ("Dr. H S JAYANNA", "HSJ", "Professor"),
    "M S Rudramurthy": ("Dr. M S RUDRAMURTHY", "MSR", "Associate Professor"),
    "Purohit Srinivasacharya": ("Dr. PUROHIT SRINIVASACHARYA", "PS", "Associate Professor"),
    "H Kavitha": ("Dr. H KAVITHA", "HK", "Associate Professor"),
    "Nagaratna B C": ("Dr. NAGARATNA B C", "NBC", "Associate Professor"),
    "Sharmila S P": ("Dr. SHARMILA S P", "SSP", "Assistant Professor"),
    "Sharath Kumar S": ("Dr. SHARATH KUMAR S", "SKS", "Assistant Professor"),
    "Ramu S": ("Dr. RAMU S", "RS", "Assistant Professor"),
    "Keerthan Kumar T G": ("Dr. KEERTHAN KUMAR T G", "KK", "Assistant Professor"),
    "Sushma S A": ("Mrs. SUSHMA S A", "SSA", "Assistant Professor"),
    "Vidyashree N S": ("Mrs. VIDYASHREE N S", "VNS", "Assistant Professor"),
    "Sowmya R B": ("Mrs. SOWMYA R B", "RBS", "Assistant Professor"),
    "Gangutai B U": ("Mrs. GANGUTAI B U", "GBU", "Assistant Professor"),
    "Rajani G N": ("Mrs. RAJANI G N", "RGN", "Assistant Professor"),
    "Rajarajeshwari": ("Mrs. RAJARAJESHWARI", "RR", "Assistant Professor"),
}

ISE_FACULTY_DESIGNATIONS = {
    name: info[2] for name, info in ISE_FACULTY_MASTER.items()
}

ISE_FACULTY_INITIALS = {
    name: info[1] for name, info in ISE_FACULTY_MASTER.items()
}

ISE_FACULTY_TITLED_NAMES = {
    name: info[0] for name, info in ISE_FACULTY_MASTER.items()
}

FACULTY_BY_INITIALS = {
    info[1]: (name, info[0], info[2]) for name, info in ISE_FACULTY_MASTER.items()
}

EXCLUDED_VISITING_FACULTY = {
    normalize_name(name)
    for name in (
        "Naveen Kumar R T",
        "S Suresh Kumar",
        "Akhila U",
        "Anupama C",
        "Nirankar Mishra",
        "C Shashishekar",
    )
}

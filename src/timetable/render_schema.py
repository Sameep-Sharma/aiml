"""Structured schedule JSON schema, validation, and solver-to-render adapters."""

from __future__ import annotations

from collections import defaultdict
from typing import Iterable, Literal

from pydantic import BaseModel, ConfigDict, Field

from .models import TimetableData
from .faculty_profiles import FACULTY_PARTICULARS
from .names import (
    FACULTY_BY_INITIALS,
    ISE_FACULTY_INITIALS,
    ISE_FACULTY_MASTER,
    ISE_FACULTY_TITLED_NAMES,
    normalize_name,
)
from .solver import GenerateResult

DayName = Literal["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY"]
SlotName = Literal["P1", "P2", "P3", "P4", "P5", "P6", "P7"]
EntryKind = Literal["theory", "tutorial", "study_hour", "lab", "activity", "free"]

ORDERED_DAYS: tuple[DayName, ...] = (
    "MONDAY",
    "TUESDAY",
    "WEDNESDAY",
    "THURSDAY",
    "FRIDAY",
    "SATURDAY",
)
ORDERED_SLOTS: tuple[SlotName, ...] = ("P1", "P2", "P3", "P4", "P5", "P6", "P7")
SLOT_TIME_LABELS: dict[SlotName, str] = {
    "P1": "8.00 -9.00 AM",
    "P2": "9.00-10.00 AM",
    "P3": "10.30-11.30 AM",
    "P4": "11.30-12.30 PM",
    "P5": "2.00-3.00 PM",
    "P6": "3.00-4.00 PM",
    "P7": "4.00-5.00 PM",
}

# Valid contiguous slot sequences inside a single session window (no crossing break/lunch).
VALID_WINDOWS: dict[tuple[SlotName, int], tuple[SlotName, ...]] = {
    ("P1", 1): ("P1",),
    ("P1", 2): ("P1", "P2"),
    ("P2", 1): ("P2",),
    ("P3", 1): ("P3",),
    ("P3", 2): ("P3", "P4"),
    ("P4", 1): ("P4",),
    ("P5", 1): ("P5",),
    ("P5", 2): ("P5", "P6"),
    ("P5", 3): ("P5", "P6", "P7"),
    ("P6", 1): ("P6",),
    ("P6", 2): ("P6", "P7"),
    ("P7", 1): ("P7",),
}

RENDER_WORKLOAD_CAPS: dict[str, int] = {
    "Professor": 22,
    "Associate Professor": 28,
    "Assistant Professor": 32,
}

SEMESTER_ROMAN: dict[int, str] = {1: "I", 3: "III", 5: "V", 7: "VII"}
SECTION_HALLS: dict[tuple[int, str], str] = {
    (1, "G"): "ISE 301",
    (1, "H"): "ISE 304",
    (3, "G"): "ISE 201",
    (3, "H"): "ISE 306",
    (5, "G"): "ISE 302",
    (5, "H"): "ISE 305",
    (7, "G"): "ISE 302",
    (7, "H"): "ISE 303",
}


class TimetableValidationError(ValueError):
    """Raised when a timetable document violates layout or scheduling rules."""


class TimetableHeader(BaseModel):
    model_config = ConfigDict(extra="forbid")

    institution: str = "Siddaganga Institute of Technology, Tumakuru"
    department: str = "Department of Information Science and Engineering"
    term: str = "ODD SEMESTER"
    academic_year: str = "2026-2027"
    kind: Literal["section", "faculty"] = "section"
    primary_label: str
    secondary_label: str | None = None
    logo_path: str | None = None


class GridEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject_code: str | None = None
    label: str
    sub_label: str | None = None
    kind: EntryKind
    batch: str | None = None
    faculty: list[str] = Field(default_factory=list)
    section: str | None = None
    venue: str | None = None
    bold: bool = False


class GridBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: DayName
    start_slot: SlotName
    span: int = Field(default=1, ge=1, le=3)
    entries: list[GridEntry] = Field(min_length=1)


class CourseRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sl_no: int
    code: str
    name: str
    l_hours: int | None = None
    tlp_hours: int | None = None
    weekly_l_hours: int | None = None
    weekly_tlp_hours: int | None = None
    lab_hours: Literal[2, 3] = 2
    faculty: str | None = None


class ParticularRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    particular: str
    units: str


class TimetableDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    header: TimetableHeader
    grid: list[GridBlock] = Field(default_factory=list)
    courses: list[CourseRow] = Field(default_factory=list)
    particulars: list[ParticularRow] = Field(default_factory=list)
    lab_venues_note: str | None = None
    signatures: list[str] = Field(
        default_factory=lambda: ["Time Table Coordinator", "HOD ISE", "Principal"]
    )
    faculty_designation: str | None = None


def _resolve_faculty_key(token: str) -> str:
    cleaned = token.strip()
    if cleaned.upper() in FACULTY_BY_INITIALS:
        return normalize_name(FACULTY_BY_INITIALS[cleaned.upper()][0])
    return normalize_name(cleaned)


def _resolve_designation(name_or_label: str) -> str | None:
    norm = normalize_name(name_or_label)
    for canonical, info in ISE_FACULTY_MASTER.items():
        if normalize_name(canonical) in norm:
            return info[2]
    return None


def covered_slots(block: GridBlock) -> tuple[SlotName, ...]:
    """Return the contiguous slots covered by a block, or fail if it crosses break/lunch."""
    slots = VALID_WINDOWS.get((block.start_slot, block.span))
    if slots is None:
        raise TimetableValidationError(
            f"Block on {block.day} starting at {block.start_slot} (span={block.span}) "
            "crosses a break/lunch boundary or exceeds window size."
        )
    return slots


def validate_timetable(doc: TimetableDocument) -> None:
    """Validate structural, clash, course-hour, and workload rules; raise on violation."""
    courses_by_code = {course.code: course for course in doc.courses}
    occupied_by_day_slot: dict[tuple[DayName, SlotName], GridBlock] = {}
    slot_faculty: dict[tuple[DayName, SlotName], set[str]] = defaultdict(set)
    slot_batches: dict[tuple[DayName, SlotName], set[str]] = defaultdict(set)
    subject_kinds: dict[str, set[EntryKind]] = defaultdict(set)
    theory_hours: dict[str, int] = defaultdict(int)
    tutorial_hours: dict[str, int] = defaultdict(int)
    batched_lab_hours: dict[tuple[str, str], int] = defaultdict(int)
    unbatched_lab_hours: dict[str, int] = defaultdict(int)

    # Track adjacent single-hour blocks of the same lab/activity to catch unmerged blocks.
    day_slot_blocks: dict[tuple[DayName, SlotName], GridBlock] = {}

    for block in doc.grid:
        slots = covered_slots(block)
        if block.day == "SATURDAY" and any(slot in ("P5", "P6", "P7") for slot in slots):
            raise TimetableValidationError(
                f"Saturday block '{block.entries[0].label}' at {block.start_slot} violates 12:30 PM cutoff."
            )

        for slot in slots:
            key = (block.day, slot)
            if key in occupied_by_day_slot:
                raise TimetableValidationError(
                    f"Overlapping blocks on {block.day} at {slot}. Parallel labs must share one GridBlock."
                )
            occupied_by_day_slot[key] = block
            day_slot_blocks[key] = block

        for entry in block.entries:
            if entry.subject_code:
                subject_kinds[entry.subject_code].add(entry.kind)
                course = courses_by_code.get(entry.subject_code)
                if entry.kind == "lab" and course and block.span > course.lab_hours:
                    raise TimetableValidationError(
                        f"Lab block '{entry.label}' span {block.span} exceeds configured lab_hours={course.lab_hours}."
                    )

            for slot in slots:
                if entry.batch:
                    if entry.batch in slot_batches[(block.day, slot)]:
                        raise TimetableValidationError(
                            f"Batch {entry.batch} appears twice on {block.day} at {slot}."
                        )
                    slot_batches[(block.day, slot)].add(entry.batch)

                for fac in entry.faculty:
                    fac_key = _resolve_faculty_key(fac)
                    if fac_key in slot_faculty[(block.day, slot)]:
                        raise TimetableValidationError(
                            f"Faculty '{fac}' appears twice on {block.day} at {slot}."
                        )
                    slot_faculty[(block.day, slot)].add(fac_key)

            if entry.subject_code:
                if entry.kind == "theory":
                    theory_hours[entry.subject_code] += block.span
                elif entry.kind == "tutorial":
                    tutorial_hours[entry.subject_code] += block.span
                elif entry.kind == "lab":
                    if entry.batch:
                        batched_lab_hours[(entry.subject_code, entry.batch)] += block.span
                    else:
                        unbatched_lab_hours[entry.subject_code] += block.span

    # Check adjacent unmerged lab/activity blocks inside the same continuous window.
    window_pairs = (("P1", "P2"), ("P3", "P4"), ("P5", "P6"), ("P6", "P7"))
    for day in ORDERED_DAYS:
        for left_slot, right_slot in window_pairs:
            left = day_slot_blocks.get((day, left_slot))
            right = day_slot_blocks.get((day, right_slot))
            if left and right and left is not right and len(left.entries) == 1 and len(right.entries) == 1:
                le, re_ = left.entries[0], right.entries[0]
                if (
                    le.kind in ("lab", "activity")
                    and le.kind == re_.kind
                    and le.label == re_.label
                    and le.batch == re_.batch
                    and le.subject_code == re_.subject_code
                ):
                    raise TimetableValidationError(
                        f"Adjacent {le.kind} blocks '{le.label}' on {day} ({left_slot}, {right_slot}) must be merged."
                    )

    for code, kinds in subject_kinds.items():
        if "study_hour" in kinds and "tutorial" in kinds:
            raise TimetableValidationError(
                f"Subject {code} cannot have both (SH) study hour and (T) tutorial."
            )

    if doc.header.kind == "section" and doc.courses:
        for course in doc.courses:
            expected_l = (
                course.weekly_l_hours
                if course.weekly_l_hours is not None
                else (course.l_hours or 0)
            )
            expected_tlp = (
                course.weekly_tlp_hours
                if course.weekly_tlp_hours is not None
                else (course.tlp_hours or 0)
            )
            actual_l = theory_hours.get(course.code, 0)
            batch_totals = [
                hrs for (code, _), hrs in batched_lab_hours.items() if code == course.code
            ]
            lab_hrs = max(batch_totals) if batch_totals else unbatched_lab_hours.get(course.code, 0)
            actual_tlp = tutorial_hours.get(course.code, 0) + lab_hrs
            if actual_l != expected_l or actual_tlp != expected_tlp:
                raise TimetableValidationError(
                    f"Subject {course.code} weekly hours mismatch: grid has L={actual_l}, T/L/P={actual_tlp}; "
                    f"course table expects L={expected_l}, T/L/P={expected_tlp}."
                )

    if doc.header.kind == "faculty":
        designation = doc.faculty_designation or _resolve_designation(doc.header.primary_label)
        if designation in RENDER_WORKLOAD_CAPS:
            total_hours = sum(
                block.span
                for block in doc.grid
                for entry in block.entries
                if entry.kind != "free"
            )
            cap = RENDER_WORKLOAD_CAPS[designation]
            if total_hours > cap:
                raise TimetableValidationError(
                    f"Faculty workload {total_hours} hr exceeds {designation} cap of {cap} hr."
                )


def validate_schedule_collection(docs: Iterable[TimetableDocument]) -> None:
    """Validate each document and check cross-section faculty clashes & workload caps."""
    faculty_slot_seen: dict[tuple[str, DayName, SlotName], str] = {}
    faculty_hours: dict[str, int] = defaultdict(int)

    for doc in docs:
        validate_timetable(doc)
        if doc.header.kind != "section":
            continue
        for block in doc.grid:
            slots = covered_slots(block)
            for entry in block.entries:
                for fac in entry.faculty:
                    fac_key = _resolve_faculty_key(fac)
                    faculty_hours[fac_key] += block.span
                    for slot in slots:
                        seen_key = (fac_key, block.day, slot)
                        if seen_key in faculty_slot_seen:
                            raise TimetableValidationError(
                                f"Faculty '{fac}' is double-booked on {block.day} at {slot} "
                                f"({faculty_slot_seen[seen_key]} and {doc.header.primary_label})."
                            )
                        faculty_slot_seen[seen_key] = doc.header.primary_label

    for canonical, (_, _, designation) in ISE_FACULTY_MASTER.items():
        fac_key = normalize_name(canonical)
        cap = RENDER_WORKLOAD_CAPS[designation]
        if faculty_hours.get(fac_key, 0) > cap:
            raise TimetableValidationError(
                f"Faculty {canonical} workload {faculty_hours[fac_key]} hr exceeds {designation} cap of {cap} hr."
            )


def _short_subject_label(code: str, name: str) -> str:
    upper_code = code.upper()
    source_labels = {
        "P3MAT1": "S&P",
        "P3IS1": "DC-CO",
        "P3IS2": "OS",
        "P3IS3": "DS",
        "P3ISL1": "DS",
        "P3ISI1": "OOPS-JAVA",
        "P3ISA3": "UNIX",
        "P3ISA1": "DV",
        "HSIS01": "SEPM",
        "S5ISI01": "AIML",
        "S5ISI02": "DBMS",
        "S5ISL01": "DESIGN THINKING",
        "S5ISPEC011": "DC",
        "S5ISPEC01": "DC",
        "S6ISMP": "MINI PROJECT",
        "SHS04": "RM-IPR",
        "SHS05": "EVS",
        "S7ISI01": "FULL STACK",
        "S7ISI02": "ST",
        "S7IS01": "CS&DF",
        "OEC": "OE",
        "S7ISPEC033": "SDN",
        "S7ISPEC034": "AGILE",
        "S7ISMP2": "MAJOR PROJECT",
    }
    if upper_code in source_labels:
        return source_labels[upper_code]
    words = [w for w in name.replace("&", " ").split() if w.lower() not in {"and", "of", "the", "with", "in", "for"}]
    if len(words) == 1:
        return words[0][:10].upper()
    if len(code) <= 8:
        return code
    return "".join(word[0] for word in words[:4]).upper()


def build_section_documents(
    data: TimetableData,
    result: GenerateResult,
    *,
    term: str = "ODD SEMESTER",
    academic_year: str = "2026-2027",
) -> list[TimetableDocument]:
    """Convert solver output and input data into validated per-section TimetableDocuments."""
    entries_by_section: dict[tuple[int, str], list] = defaultdict(list)
    for entry in result.entries:
        entries_by_section[(entry.semester, entry.section)].append(entry)

    docs: list[TimetableDocument] = []
    for section_input in sorted(data.inputs, key=lambda s: (s.semester, s.section)):
        sem = section_input.semester
        sec = section_input.section
        sem_roman = SEMESTER_ROMAN.get(sem, str(sem))
        hall = SECTION_HALLS.get((sem, sec), "-")
        subjects_by_code = {s.code: s for s in section_input.subjects}

        courses: list[CourseRow] = []
        for idx, subject in enumerate(section_input.subjects, 1):
            faculty_names = list(dict.fromkeys(
                subject.faculty
                + [name for team in subject.lab_teams for name in team]
            ))
            faculty_display = (
                " / ".join(ISE_FACULTY_TITLED_NAMES.get(f, f) for f in faculty_names)
                if faculty_names
                else "-"
            )
            courses.append(
                CourseRow(
                    sl_no=idx,
                    code=subject.code,
                    name=subject.name.upper(),
                    l_hours=subject.lecture_hours,
                    tlp_hours=subject.tutorial_hours + subject.practical_hours,
                    lab_hours=3 if subject.code.upper().startswith("S7ISMP") else 2,
                    faculty=faculty_display,
                )
            )

        # Group solver entries by (day, start_slot, span) in case multiple entries land together.
        grouped: dict[tuple[DayName, SlotName, int], list[GridEntry]] = defaultdict(list)
        # Track remaining hours to distinguish lecture vs tutorial when duration == 1.
        tutorial_remaining = {s.code: s.tutorial_hours for s in section_input.subjects}

        for entry in entries_by_section.get((sem, sec), []):
            day_upper = entry.slot.day.upper()
            start_slot = entry.slot.period
            fac_list = (
                list(entry.faculty)
                if isinstance(entry.faculty, (tuple, list))
                else ([entry.faculty] if entry.faculty else [])
            )
            initials = [ISE_FACULTY_INITIALS.get(f, f) for f in fac_list]
            subj = subjects_by_code.get(entry.subject_code)
            short_name = _short_subject_label(entry.subject_code, entry.subject_name)

            if entry.kind == "study_hour":
                kind = "study_hour"
                label = f"{short_name}(SH)"
            elif entry.kind == "lab":
                kind: EntryKind = "lab"
                batch_label = f" ({entry.batch})" if entry.batch else ""
                faculty_label = f" ({'+'.join(initials)})" if initials else ""
                label = f"{short_name} LAB{batch_label}{faculty_label}"
            elif tutorial_remaining.get(entry.subject_code, 0) > 0 and (
                subj is None or subj.lecture_hours == 0 or entry.duration == 1
            ):
                # Allocate tutorials after lectures or directly if no lecture hours exist.
                if subj and subj.lecture_hours > 0:
                    # Wait until lecture slots are filled: check total lecture entries seen
                    kind = "theory"
                    label = short_name
                else:
                    tutorial_remaining[entry.subject_code] -= 1
                    kind = "tutorial"
                    label = f"{short_name}(T)"
            else:
                kind = "theory"
                label = short_name

            grouped[(day_upper, start_slot, entry.duration)].append(
                GridEntry(
                    subject_code=entry.subject_code,
                    label=label,
                    kind=kind,
                    batch=entry.batch,
                    faculty=initials,
                    bold=entry.kind == "lab",
                )
            )

        # Re-tag exact tutorial count for subjects having both lecture_hours and tutorial_hours.
        lecture_seen: dict[str, int] = defaultdict(int)
        for (day_upper, start_slot, span), cell_entries in sorted(
            grouped.items(),
            key=lambda kv: (ORDERED_DAYS.index(kv[0][0]), ORDERED_SLOTS.index(kv[0][1])),
        ):
            for ge in cell_entries:
                if ge.kind == "theory" and ge.subject_code:
                    subj = subjects_by_code.get(ge.subject_code)
                    if subj and subj.tutorial_hours > 0:
                        if lecture_seen[ge.subject_code] < subj.lecture_hours:
                            lecture_seen[ge.subject_code] += span
                        else:
                            ge.kind = "tutorial"
                            ge.label = f"{ge.label}(T)"

        grid = [
            GridBlock(day=day, start_slot=slot, span=span, entries=entries)
            for (day, slot, span), entries in sorted(
                grouped.items(),
                key=lambda kv: (ORDERED_DAYS.index(kv[0][0]), ORDERED_SLOTS.index(kv[0][1])),
            )
        ]

        doc = TimetableDocument(
            header=TimetableHeader(
                term=term,
                academic_year=academic_year,
                kind="section",
                primary_label=f"CLASS: {sem_roman} SEMESTER ({sec} Section)",
                secondary_label=f"LECTURE HALL NO: {hall}",
            ),
            grid=grid,
            courses=courses,
        )
        validate_timetable(doc)
        docs.append(doc)

    return docs


def build_faculty_documents(
    data: TimetableData,
    result: GenerateResult,
    *,
    term: str = "ODD SEMESTER",
    academic_year: str = "2026-2027",
) -> list[TimetableDocument]:
    """Convert solver output into validated per-faculty TimetableDocuments."""
    entries_by_faculty: dict[str, list] = defaultdict(list)
    for entry in result.entries:
        fac_list = (
            list(entry.faculty)
            if isinstance(entry.faculty, (tuple, list))
            else ([entry.faculty] if entry.faculty else [])
        )
        for fac in fac_list:
            entries_by_faculty[fac].append(entry)

    docs: list[TimetableDocument] = []
    for fac_name in sorted(entries_by_faculty):
        titled_name, _, designation = ISE_FACULTY_MASTER.get(
            fac_name, (fac_name, "", "Assistant Professor")
        )
        seen_courses: dict[tuple[int, str, str], tuple[str, int, int]] = {}
        grid_blocks: list[GridBlock] = []

        for entry in entries_by_faculty[fac_name]:
            sec_tag = f"{SEMESTER_ROMAN.get(entry.semester, entry.semester)}-{entry.section}"
            short_name = _short_subject_label(entry.subject_code, entry.subject_name)
            kind: EntryKind = entry.kind
            if kind == "study_hour":
                label = f"{sec_tag} {short_name}(SH)"
            else:
                label = f"{sec_tag} {short_name}" + (" LAB" if kind == "lab" else "")
            if entry.batch:
                label += f" ({entry.batch})"
            grid_blocks.append(
                GridBlock(
                    day=entry.slot.day.upper(),
                    start_slot=entry.slot.period,
                    span=entry.duration,
                    entries=[
                        GridEntry(
                            subject_code=entry.subject_code,
                            label=label,
                            kind=kind,
                            batch=entry.batch,
                            section=sec_tag,
                            bold=kind == "lab",
                        )
                    ],
                )
            )
            c_key = (entry.semester, entry.section, entry.subject_code)
            prev_name, prev_l, prev_tlp = seen_courses.get(c_key, (entry.subject_name, 0, 0))
            if entry.kind == "lab":
                seen_courses[c_key] = (prev_name, prev_l, prev_tlp + entry.duration)
            else:
                seen_courses[c_key] = (prev_name, prev_l + entry.duration, prev_tlp)

        courses = [
            CourseRow(
                sl_no=idx,
                code=f"{code} ({SEMESTER_ROMAN.get(sem, sem)}-{sec})",
                name=name.upper(),
                l_hours=l_hrs,
                tlp_hours=tlp_hrs,
                faculty=titled_name,
            )
            for idx, ((sem, sec, code), (name, l_hrs, tlp_hrs)) in enumerate(
                sorted(seen_courses.items()), 1
            )
        ]

        doc = TimetableDocument(
            header=TimetableHeader(
                term=term,
                academic_year=academic_year,
                kind="faculty",
                primary_label=f"FACULTY: {titled_name} ({designation})",
                secondary_label=None,
            ),
            grid=sorted(
                grid_blocks,
                key=lambda b: (ORDERED_DAYS.index(b.day), ORDERED_SLOTS.index(b.start_slot)),
            ),
            courses=courses,
            faculty_designation=designation,
            particulars=[
                ParticularRow(particular=particular, units=units)
                for particular, units in FACULTY_PARTICULARS.get(fac_name, ())
            ],
        )
        validate_timetable(doc)
        docs.append(doc)

    return docs

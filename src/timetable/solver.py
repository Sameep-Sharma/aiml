"""CP-SAT timetable solver for the browser-entered ISE sections."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Literal

from ortools.sat.python import cp_model

from .models import TimetableData, Subject
from .names import FACULTY_BY_INITIALS, ISE_FACULTY_DESIGNATIONS, normalize_name
from .slots import DAYS, PERIODS, Slot, daytime_slots


@dataclass(frozen=True)
class TimetableEntry:
    semester: int
    section: str
    subject_code: str
    subject_name: str
    faculty: tuple[str, ...] | str | None
    slot: Slot
    duration: int
    kind: Literal["theory", "tutorial", "study_hour", "lab", "activity"] = "theory"
    batch: str | None = None
    parallel_group: str | None = None


@dataclass(frozen=True)
class _SessionVariable:
    variable: object
    duration: int
    subject: Subject
    faculty: tuple[str, ...]
    semester: int
    section: str
    indices: tuple[int, ...]
    kind: Literal["theory", "tutorial", "study_hour", "lab", "activity"]
    batch: str | None = None
    parallel_group: str | None = None


def _is_joint_parallel_delivery(first: _SessionVariable, second: _SessionVariable) -> bool:
    return (
        first.semester == second.semester
        and first.section != second.section
        and first.subject.code == second.subject.code
        and first.parallel_group is not None
        and first.parallel_group == second.parallel_group
        and first.faculty == second.faculty
        and first.indices == second.indices
        and first.kind == second.kind
        and first.kind in ("theory", "tutorial")
    )


def _parse_fixed_block(value: str) -> tuple[str, str, int] | None:
    value = value.strip()
    if ":" in value:
        value = value.split(":", 1)[1].strip()
    parts = value.split()
    parsed = _parse_fixed_slot(value)
    if not parsed or len(parts) < 2:
        return None
    period_range = parts[1].upper().split("-", 1)
    end_period = period_range[-1]
    ordered_periods = tuple(PERIODS)
    if end_period not in PERIODS:
        return None
    duration = ordered_periods.index(end_period) - ordered_periods.index(parsed[1]) + 1
    if duration < 1:
        return None
    return parsed[0], parsed[1], duration


@dataclass(frozen=True)
class GenerateResult:
    entries: tuple[TimetableEntry, ...]
    status: str
    warnings: tuple[str, ...]


def _slot_index(slot: Slot) -> int:
    for index, candidate in enumerate(daytime_slots()):
        if candidate.day == slot.day and candidate.period == slot.period:
            return index
    raise KeyError((slot.day, slot.period))


def _block_slots(slot: Slot, duration: int) -> list[Slot]:
    slots = daytime_slots()
    start_index = _slot_index(slot)
    result: list[Slot] = []
    for offset in range(duration):
        candidate = slots[start_index + offset] if start_index + offset < len(slots) else None
        if candidate is None or candidate.day != slot.day:
            return []
        result.append(candidate)
    return result


def _block_start_slots(duration: int) -> list[Slot]:
    if duration == 1:
        return list(daytime_slots())
    if duration == 4:
        return [
            slot
            for slot in daytime_slots()
            if slot.day == "Saturday" and slot.period == "P1"
        ]
    allowed = ("P1", "P3", "P5", "P6") if duration == 2 else ("P5",)
    if duration == 3:
        allowed = ("P5",)
    return [
        slot
        for slot in daytime_slots()
        if slot.period in allowed
        and (slot.day != "Saturday" or slot.period in ("P1", "P3"))
    ]


def _parse_fixed_slot(value: str) -> tuple[str, str] | None:
    value = value.strip()
    if ":" in value:
        value = value.split(":", 1)[1].strip()
    parts = value.split()
    if len(parts) < 2:
        return None
    day = parts[0]
    raw_period = parts[1].upper()
    period = raw_period.split("-", 1)[0] if "-" in raw_period else raw_period
    if day not in DAYS or period not in PERIODS:
        return None
    return day, period


def _canonical_faculty(name: str) -> str | None:
    normalized = normalize_name(name)
    initials = name.strip().upper()
    if initials in FACULTY_BY_INITIALS and normalize_name(initials) == normalized:
        return FACULTY_BY_INITIALS[initials][0]
    for canonical in ISE_FACULTY_DESIGNATIONS:
        if normalize_name(canonical) == normalized:
            return canonical
    return None


def generate_timetables(data: TimetableData) -> GenerateResult:
    if not data.inputs:
        return GenerateResult(
            entries=(),
            status="INCOMPLETE",
            warnings=("No section entries found.",),
        )

    model = cp_model.CpModel()
    slots = daytime_slots()
    section_occupancy: dict[tuple[int, str, int], list[_SessionVariable]] = defaultdict(list)
    faculty_occupancy: dict[tuple[str, int], list[_SessionVariable]] = defaultdict(list)
    variables: list[_SessionVariable] = []

    def add_session(
        semester: int,
        section: str,
        subject: Subject,
        duration: int,
        count: int,
        fixed_slots: list[str] = (),
        assigned_faculty: tuple[str, ...] | None = None,
        kind: Literal["theory", "tutorial", "study_hour", "lab", "activity"] = "theory",
        batch: str | None = None,
        parallel_group: str | None = None,
    ) -> None:
        if assigned_faculty is None:
            assigned_faculty = tuple(
                canonical
                for name in subject.faculty
                if (canonical := _canonical_faculty(name)) is not None
            )
        starts = _block_start_slots(duration)
        for session_number in range(count):
            possible_starts = starts
            if fixed_slots and session_number < len(fixed_slots):
                parsed = _parse_fixed_slot(fixed_slots[session_number])
                fixed_starts = [
                    slot
                    for slot in starts
                    if parsed and slot.day == parsed[0] and slot.period == parsed[1]
                ]
                if not fixed_starts:
                    model.add(0 == 1)
                    continue
                possible_starts = fixed_starts

            choices: list[object] = []
            for slot in possible_starts:
                occupied = _block_slots(slot, duration)
                if not occupied:
                    continue
                indices = tuple(_slot_index(item) for item in occupied)
                variable = model.new_bool_var(
                    f"{semester}-{section}-{subject.code}-{duration}-{session_number}-{slot.day}-{slot.period}"
                )
                choices.append(variable)
                variables.append(
                    _SessionVariable(
                        variable=variable,
                        duration=duration,
                        subject=subject,
                        faculty=assigned_faculty,
                        semester=semester,
                        section=section,
                        indices=indices,
                        kind=kind,
                        batch=batch,
                        parallel_group=parallel_group,
                    )
                )
            if not choices:
                model.add(0 == 1)
                continue
            model.add_exactly_one(choices)

    for section_input in data.inputs:
        for subject in section_input.subjects:
            remaining_fixed = list(subject.fixed_slots)

            lecture_count = subject.lecture_hours
            lecture_fixed = remaining_fixed[:lecture_count]
            remaining_fixed = remaining_fixed[lecture_count:]
            add_session(
                section_input.semester,
                section_input.section,
                subject,
                1,
                lecture_count,
                lecture_fixed,
                kind="theory",
                parallel_group=subject.parallel_group,
            )

            tutorial_count = subject.tutorial_hours
            tutorial_fixed = remaining_fixed[:tutorial_count]
            remaining_fixed = remaining_fixed[tutorial_count:]
            add_session(
                section_input.semester,
                section_input.section,
                subject,
                1,
                tutorial_count,
                tutorial_fixed,
                kind="tutorial",
                parallel_group=subject.parallel_group,
            )

            for study_slot in subject.study_slots:
                add_session(
                    section_input.semester,
                    section_input.section,
                    subject,
                    1,
                    1,
                    [study_slot],
                    assigned_faculty=(),
                    kind="study_hour",
                )

            for activity_slot in subject.activity_slots:
                parsed_block = _parse_fixed_block(activity_slot)
                if not parsed_block:
                    model.add(0 == 1)
                    continue
                add_session(
                    section_input.semester,
                    section_input.section,
                    subject,
                    parsed_block[2],
                    1,
                    [activity_slot],
                    assigned_faculty=(),
                    kind="activity",
                )

            if subject.practical_hours and not subject.activity_slots:
                if subject.code.upper().startswith("S7ISMP") and subject.practical_hours >= 12:
                    add_session(
                        section_input.semester,
                        section_input.section,
                        subject,
                        3,
                        4,
                        remaining_fixed,
                        assigned_faculty=(),
                        kind="activity",
                    )
                elif subject.code.upper() == "S6ISMP":
                    block_count = (subject.practical_hours + 1) // 2
                    add_session(
                        section_input.semester,
                        section_input.section,
                        subject,
                        2,
                        block_count,
                        remaining_fixed,
                        assigned_faculty=(),
                        kind="activity",
                    )
                elif subject.lab_teams:
                    batches = subject.lab_batches or [
                        f"B{index + 1}" for index in range(len(subject.lab_teams))
                    ]
                    if len(batches) != len(subject.lab_teams):
                        model.add(0 == 1)
                        continue
                    duration = min(2, subject.practical_hours)
                    for index, team in enumerate(subject.lab_teams):
                        team_faculty = tuple(
                            canonical
                            for name in team
                            if (canonical := _canonical_faculty(name)) is not None
                        )
                        lab_slot = (
                            [subject.lab_slots[index]]
                            if index < len(subject.lab_slots) and subject.lab_slots[index]
                            else (
                                [remaining_fixed[index]]
                                if index < len(remaining_fixed)
                                else []
                            )
                        )
                        batch = batches[index]
                        add_session(
                            section_input.semester,
                            section_input.section,
                            subject,
                            duration,
                            1,
                            lab_slot,
                            assigned_faculty=team_faculty,
                            kind="lab",
                            batch=None if batch.upper() == "ALL" else batch,
                        )
                else:
                    block_count = subject.practical_hours // 2
                    remainder = subject.practical_hours % 2
                    if remainder:
                        block_count += 1
                    add_session(
                        section_input.semester,
                        section_input.section,
                        subject,
                        2,
                        block_count,
                        remaining_fixed,
                        kind="lab",
                    )

    for session in variables:
        for slot_index in session.indices:
            key = (session.semester, session.section, slot_index)
            section_occupancy[key].append(session)
            for fac in session.faculty:
                faculty_occupancy[(normalize_name(fac), slot_index)].append(session)

    for sessions_at_slot in section_occupancy.values():
        for index, first in enumerate(sessions_at_slot):
            for second in sessions_at_slot[index + 1 :]:
                can_overlap = (
                    first.parallel_group
                    and first.parallel_group == second.parallel_group
                    and first.subject.code != second.subject.code
                ) or (
                    first.kind == second.kind == "lab"
                    and first.subject.code != second.subject.code
                    and (
                        first.batch is None
                        or second.batch is None
                        or first.batch != second.batch
                    )
                ) or (
                    first.kind == second.kind == "lab"
                    and first.subject.code == second.subject.code
                    and first.batch is not None
                    and second.batch is not None
                    and first.batch != second.batch
                )
                if not can_overlap:
                    model.add(first.variable + second.variable <= 1)
    for sessions_at_slot in faculty_occupancy.values():
        if not any(
            _is_joint_parallel_delivery(first, second)
            for index, first in enumerate(sessions_at_slot)
            for second in sessions_at_slot[index + 1 :]
        ):
            model.add_at_most_one(
                [session.variable for session in sessions_at_slot]
            )
            continue
        for index, first in enumerate(sessions_at_slot):
            for second in sessions_at_slot[index + 1 :]:
                if not _is_joint_parallel_delivery(first, second):
                    model.add(first.variable + second.variable <= 1)

    faculty_workload: dict[str, list[object]] = defaultdict(list)
    joint_workload_keys: set[tuple[object, ...]] = set()
    for session in variables:
        for fac in session.faculty:
            if session.parallel_group and session.kind in ("theory", "tutorial"):
                joint_key = (
                    session.semester,
                    session.parallel_group,
                    session.subject.code,
                    session.faculty,
                    session.duration,
                    session.indices,
                    session.kind,
                )
                if joint_key in joint_workload_keys:
                    continue
                joint_workload_keys.add(joint_key)
            faculty_workload[normalize_name(fac)].append(
                session.variable * session.duration
            )

    for faculty_name, workload_terms in faculty_workload.items():
        designation = None
        canonical = next(
            (
                name
                for name in ISE_FACULTY_DESIGNATIONS
                if normalize_name(name) == faculty_name
            ),
            None,
        )
        if canonical:
            designation = ISE_FACULTY_DESIGNATIONS[canonical]
        if designation == "Professor":
            cap = data.workload_caps.professor
        elif designation == "Associate Professor":
            cap = data.workload_caps.associate_professor
        else:
            cap = data.workload_caps.assistant_professor
        model.add(sum(workload_terms) <= cap)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 30
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    status = solver.solve(model)
    if status not in (cp_model.FEASIBLE, cp_model.OPTIMAL):
        return GenerateResult(
            entries=(),
            status="INFEASIBLE",
            warnings=("No timetable could satisfy the current constraints.",),
        )

    entries: list[TimetableEntry] = []
    for session in variables:
        if solver.value(session.variable):
            slot = slots[session.indices[0]]
            entries.append(
                TimetableEntry(
                    semester=session.semester,
                    section=session.section,
                    subject_code=session.subject.code,
                    subject_name=session.subject.name,
                    faculty=session.faculty,
                    slot=slot,
                    duration=session.duration,
                    kind=session.kind,
                    batch=session.batch,
                    parallel_group=session.parallel_group,
                )
            )

    warnings: list[str] = []
    for section_input in data.inputs:
        for subject in section_input.subjects:
            assigned = [
                f for f in subject.faculty if _canonical_faculty(f) is not None
            ] + [
                f
                for team in subject.lab_teams
                for f in team
                if _canonical_faculty(f) is not None
            ]
            if subject.unassigned or not assigned:
                warnings.append(
                    f"{section_input.semester}-{section_input.section}: "
                    f"{subject.code} {subject.name} has no assigned active ISE faculty"
                )
    return GenerateResult(entries=tuple(entries), status="OK", warnings=tuple(warnings))

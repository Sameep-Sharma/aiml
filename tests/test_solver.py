from timetable.models import SectionInput, Subject, TimetableData
from timetable.solver import generate_timetables


def test_solver_generates_all_six_saved_sections():
    inputs = [
        SectionInput(
            semester=semester,
            section=section,
            subjects=[
                Subject(
                    code=f"P{semester}{section}",
                    name="Test Subject",
                    lecture_hours=3,
                    faculty=["Ramu S"],
                )
            ],
        )
        for semester in (3, 5, 7)
        for section in ("G", "H")
    ]
    result = generate_timetables(TimetableData(inputs=inputs))
    assert result.status == "OK"
    assert len({(entry.semester, entry.section) for entry in result.entries}) == 6


def test_new_workload_caps_are_used():
    from timetable.models import TimetableData
    data = TimetableData()
    assert data.workload_caps.professor == 22
    assert data.workload_caps.associate_professor == 28
    assert data.workload_caps.assistant_professor == 32


def test_major_project_is_scheduled_as_four_three_hour_blocks():
    section_input = SectionInput(
        semester=7,
        section="H",
        subjects=[
            Subject(
                code="S7ISMP2",
                name="Major Project Phase II",
                practical_hours=12,
                faculty=["Ramu S"],
            )
        ],
    )
    result = generate_timetables(TimetableData(inputs=[
        section_input,
        *[
            SectionInput(
                semester=semester,
                section=section,
                subjects=[Subject(code=f"X{semester}{section}", name="Fill", lecture_hours=1)],
            )
            for semester, section in ((3, "G"), (3, "H"), (5, "G"), (5, "H"), (7, "G"))
        ],
    ]))
    project_entries = [entry for entry in result.entries if entry.subject_code == "S7ISMP2"]
    assert len(project_entries) == 4
    assert all(entry.duration == 3 for entry in project_entries)


def test_fixed_slots_with_multi_hour_subject():
    inputs = [
        SectionInput(
            semester=3,
            section="G",
            subjects=[
                Subject(
                    code="FIXED2",
                    name="Fixed Two Hours",
                    lecture_hours=2,
                    faculty=["Ramu S"],
                    fixed_slots=["Monday P1", "Wednesday P1"],
                ),
                Subject(
                    code="FIXED3",
                    name="Fixed One of Three",
                    lecture_hours=3,
                    faculty=["H S Jayanna"],
                    fixed_slots=["Friday P7"],
                ),
            ],
        ),
        *[
            SectionInput(
                semester=semester,
                section=section,
                subjects=[Subject(code=f"X{semester}{section}", name="Fill", lecture_hours=1)],
            )
            for semester, section in ((3, "H"), (5, "G"), (5, "H"), (7, "G"), (7, "H"))
        ],
    ]
    result = generate_timetables(TimetableData(inputs=inputs))
    assert result.status == "OK"
    fixed_entries = [e for e in result.entries if e.subject_code == "FIXED2"]
    assert len(fixed_entries) == 2
    assigned_slots = {(e.slot.day, e.slot.period) for e in fixed_entries}
    assert ("Monday", "P1") in assigned_slots
    assert ("Wednesday", "P1") in assigned_slots


def test_co_teachers_prevent_double_booking():
    inputs = [
        SectionInput(
            semester=3,
            section="G",
            subjects=[
                Subject(
                    code="CO_TEACH",
                    name="Lab Co-teaching",
                    lecture_hours=1,
                    faculty=["Ramu S", "Keerthan Kumar T G"],
                    fixed_slots=["Monday P1"],
                )
            ],
        ),
        SectionInput(
            semester=3,
            section="H",
            subjects=[
                Subject(
                    code="CLASH",
                    name="Conflicting Class",
                    lecture_hours=1,
                    faculty=["Keerthan Kumar T G"],
                    fixed_slots=["Monday P1"],
                )
            ],
        ),
        *[
            SectionInput(
                semester=semester,
                section=section,
                subjects=[Subject(code=f"X{semester}{section}", name="Fill", lecture_hours=1)],
            )
            for semester, section in ((5, "G"), (5, "H"), (7, "G"), (7, "H"))
        ],
    ]
    result = generate_timetables(TimetableData(inputs=inputs))
    # Must fail because Keerthan Kumar T G is assigned to both at Monday P1
    assert result.status == "INFEASIBLE"


def test_joint_parallel_lectures_share_faculty_slot_and_count_workload_once():
    from timetable.models import WorkloadCaps

    subject = Subject(
        code="S7ISPEC033",
        name="Software Defined Networks",
        lecture_hours=1,
        faculty=["Ramu S"],
        fixed_slots=["Tuesday P3"],
        parallel_group="SDN_AGILE",
    )
    result = generate_timetables(
        TimetableData(
            workload_caps=WorkloadCaps(assistant_professor=1),
            inputs=[
                SectionInput(semester=7, section=section, subjects=[subject])
                for section in ("G", "H")
            ],
        )
    )

    assert result.status == "OK"
    assert len(result.entries) == 2
    assert {(entry.slot.day, entry.slot.period) for entry in result.entries} == {
        ("Tuesday", "P3")
    }


def test_parallel_group_does_not_allow_different_courses_to_share_faculty():
    inputs = [
        SectionInput(
            semester=7,
            section=section,
            subjects=[
                Subject(
                    code=code,
                    name=code,
                    lecture_hours=1,
                    faculty=["Ramu S"],
                    fixed_slots=["Tuesday P3"],
                    parallel_group="SDN_AGILE",
                )
            ],
        )
        for section, code in (("G", "S7ISPEC033"), ("H", "S7ISPEC034"))
    ]

    result = generate_timetables(TimetableData(inputs=inputs))

    assert result.status == "INFEASIBLE"


def test_parallel_lab_batches_keep_teams_and_fixed_slots():
    result = generate_timetables(
        TimetableData(
            inputs=[
                SectionInput(
                    semester=3,
                    section="G",
                    subjects=[
                        Subject(
                            code="P3ISL1",
                            name="Data Structures Laboratory",
                            practical_hours=2,
                            lab_batches=["B1", "B2"],
                            lab_teams=[
                                ["R Aparna"],
                                ["Ramu S"],
                            ],
                            lab_slots=["B1:Monday P5", "B2:Monday P5"],
                        )
                    ],
                )
            ]
        )
    )
    assert result.status == "OK"
    assert [(entry.batch, entry.slot.day, entry.slot.period) for entry in result.entries] == [
        ("B1", "Monday", "P5"),
        ("B2", "Monday", "P5"),
    ]


def test_parallel_lab_batches_cannot_double_book_a_team_member():
    result = generate_timetables(
        TimetableData(
            inputs=[
                SectionInput(
                    semester=3,
                    section="G",
                    subjects=[
                        Subject(
                            code="P3ISL1",
                            name="Data Structures Laboratory",
                            practical_hours=2,
                            lab_batches=["B1", "B2"],
                            lab_teams=[
                                ["Ramu S"],
                                ["Ramu S"],
                            ],
                            lab_slots=["Monday P5", "Monday P5"],
                        )
                    ],
                )
            ]
        )
    )
    assert result.status == "INFEASIBLE"


def test_fixed_study_hours_are_unassigned_and_preserve_their_kind():
    result = generate_timetables(
        TimetableData(
            inputs=[
                SectionInput(
                    semester=3,
                    section="G",
                    subjects=[
                        Subject(
                            code="P3IS1",
                            name="Digital Circuits",
                            lecture_hours=1,
                            faculty=["Ramu S"],
                            fixed_slots=["Monday P1"],
                            study_slots=["Monday P2"],
                        )
                    ],
                )
            ]
        )
    )
    study_entry = next(entry for entry in result.entries if entry.kind == "study_hour")
    assert result.status == "OK"
    assert (study_entry.slot.day, study_entry.slot.period) == ("Monday", "P2")
    assert study_entry.faculty == ()

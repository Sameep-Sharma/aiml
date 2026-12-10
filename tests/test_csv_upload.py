from timetable.web import _parse_csv_subjects


def test_csv_subject_parser_reads_faculty_and_fixed_slots():
    subjects = _parse_csv_subjects(
        b"code,name,lecture_hours,tutorial_hours,practical_hours,faculty,fixed_slots\n"
        b"P3IS2,Operating Systems,3,0,0,H S Jayanna,Friday P7\n"
    )
    assert subjects[0].faculty == ["H S Jayanna"]
    assert subjects[0].fixed_slots == ["Friday P7"]


def test_csv_subject_parser_reads_batch_lab_teams_and_times():
    subjects = _parse_csv_subjects(
        b"code,name,lecture_hours,tutorial_hours,practical_hours,faculty,fixed_slots,lab_teams,lab_slots\n"
        b"P3ISL1,Data Structures Lab,0,0,2,,,"
        b"B1:RA+GBU;B2:RR+RBS,B1:Monday P5;B2:Wednesday P1\n"
    )
    assert subjects[0].lab_batches == ["B1", "B2"]
    assert subjects[0].lab_teams == [["RA", "GBU"], ["RR", "RBS"]]
    assert subjects[0].lab_slots == ["Monday P5", "Wednesday P1"]


def test_csv_subject_parser_reads_study_hour_slots():
    subjects = _parse_csv_subjects(
        b"code,name,lecture_hours,tutorial_hours,practical_hours,faculty,fixed_slots,study_slots\n"
        b"P3IS1,Digital Circuits,3,0,0,,,Wednesday P6;Thursday P5\n"
    )
    assert subjects[0].study_slots == ["Wednesday P6", "Thursday P5"]


def test_csv_subject_parser_rejects_lab_slot_for_unknown_batch():
    try:
        _parse_csv_subjects(
            b"code,name,lecture_hours,tutorial_hours,practical_hours,faculty,fixed_slots,lab_teams,lab_slots\n"
            b"P3ISL1,Data Structures Lab,0,0,2,,,B1:RA,B2:Monday P5\n"
        )
    except ValueError as exc:
        assert "batch without a lab team" in str(exc)
    else:
        raise AssertionError("Expected an invalid lab batch reference")


def test_csv_subject_parser_accepts_semester_as_first_column():
    subjects = _parse_csv_subjects(
        b"semester,code,name,lecture_hours,tutorial_hours,practical_hours,faculty,fixed_slots\n"
        b"5,P5IS1,Databases,3,0,0,H S Jayanna,Friday P7\n",
        expected_semester=5,
    )
    assert subjects[0].code == "P5IS1"


def test_csv_subject_parser_rejects_mismatched_semester():
    try:
        _parse_csv_subjects(
            b"semester,code,name,lecture_hours,tutorial_hours,practical_hours,faculty,fixed_slots\n"
            b"3,P3IS1,Databases,3,0,0,H S Jayanna,\n",
            expected_semester=5,
        )
    except ValueError as exc:
        assert "semester must be 5" in str(exc)
    else:
        raise AssertionError("Expected a semester mismatch error")

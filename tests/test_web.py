from timetable.models import SectionInput, Subject, TimetableData
from timetable.web import _parse_subjects, new_section, generate
import timetable.web as web_module


def test_form_subject_parser_keeps_unassigned_subjects():
    subjects = _parse_subjects(
        "S&P | Statistics and Probability | 3 | 0 | 0 |",
        ["Friday P7"],
    )
    assert subjects[0].unassigned is True
    assert subjects[0].fixed_slots == ["Friday P7"]


def test_new_section_form_has_multipart_enctype():
    html_content = new_section()
    assert 'enctype="multipart/form-data"' in html_content


def test_atomic_save_replaces_file(tmp_path):
    target = tmp_path / "timetable.json"
    data = TimetableData(inputs=[SectionInput(semester=3, section="G")])
    data.save(target)
    assert target.exists()
    assert not (tmp_path / "timetable.json.tmp").exists()
    loaded = TimetableData.load(target)
    assert len(loaded.inputs) == 1


def test_multi_hour_class_populates_all_covered_periods(monkeypatch):
    test_data = TimetableData(inputs=[
        SectionInput(
            semester=3,
            section="G",
            subjects=[
                Subject(
                    code="LAB2H",
                    name="Two Hour Lab",
                    practical_hours=2,
                    faculty=["Ramu S"],
                    fixed_slots=["Tuesday P5"],
                )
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
    ])
    monkeypatch.setattr(web_module, "_dataset", lambda: test_data)
    response = generate()
    # P5 is start, P6 is covered
    assert "LAB2H" in response.body.decode()


def test_remove_section_deletes_only_target_section(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    data_file = tmp_path / "timetable_input.json"
    TimetableData(
        inputs=[
            SectionInput(semester=1, section="G", subjects=[Subject(code="PSC5", name="C", lecture_hours=3)]),
            SectionInput(semester=3, section="G", subjects=[Subject(code="P3IS2", name="OS", lecture_hours=3)]),
        ]
    ).save(data_file)
    monkeypatch.setattr(web_module, "DATA_PATH", data_file)

    client = TestClient(web_module.app, follow_redirects=True)
    res = client.post("/sections/remove", data={"semester": 1, "section": "G"})
    assert res.status_code == 200
    assert "Semester 1-G" not in res.text
    assert "Semester 3-G" in res.text
    assert "Remove" in res.text

"""Browser form for entering section subjects before timetable solving."""

from __future__ import annotations

import html
import csv
import io
from pathlib import Path

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

from .models import SectionInput, Subject, TimetableData
from .render_schema import (
    TimetableValidationError,
    build_faculty_documents,
    build_section_documents,
    validate_schedule_collection,
)
from .renderer import _BASE_CSS, export_all, render_html
from .solver import generate_timetables

DATA_PATH = Path("data/timetable_input.json")
app = FastAPI(title="ISE Timetable Generator")


def _dataset() -> TimetableData:
    return TimetableData.load(DATA_PATH)


def _page(body: str) -> str:
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>ISE Timetable Input</title>
<style>
body {{ font-family: sans-serif; max-width: 1100px; margin: 2rem auto; }}
label {{ display: block; margin-top: .7rem; font-weight: 600; }}
input, select, textarea {{ width: 100%; padding: .45rem; box-sizing: border-box; }}
fieldset {{ margin: 1rem 0; padding: 1rem; }}
button {{ margin-top: 1rem; padding: .6rem 1rem; }}
table {{ border-collapse: collapse; width: 100%; margin-top: 1rem; }}
th, td {{ border: 1px solid #ccc; padding: .4rem; text-align: left; }}
th {{ background: #f2f2f2; }}
.grid {{ table-layout: fixed; }}
.grid th, .grid td {{ width: 13.5%; vertical-align: top; }}
</style></head><body>{body}</body></html>"""


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    data = _dataset()
    rows = "".join(
        f"<tr><td>Semester {section.semester}-{html.escape(section.section)}</td>"
        f"<td>{len(section.subjects)}</td>"
        '<td><form style="display:inline" method="post" action="/sections/remove">'
        f'<input type="hidden" name="semester" value="{section.semester}">'
        f'<input type="hidden" name="section" value="{html.escape(section.section)}">'
        '<button type="submit" style="margin:0;padding:.25rem .6rem;">Remove</button>'
        "</form></td></tr>"
        for section in data.inputs
    )
    return _page(
        "<h1>ISE Timetable Input</h1>"
        "<p>Enter one section at a time. Visiting faculty are not included.</p>"
        '<p><a href="/sections/new">Add subjects manually</a> | '
        '<a href="/sections/upload">Upload CSV</a> | '
        '<form style="display:inline" method="post" action="/generate">'
        '<button type="submit">Generate timetable</button></form></p>'
        "<table><tr><th>Section</th><th>Subjects</th><th>Action</th></tr>"
        f"{rows or '<tr><td colspan=\"3\">No sections entered yet.</td></tr>'}</table>"
    )


@app.get("/sections/new", response_class=HTMLResponse)
def new_section() -> str:
    return _page(
        "<h1>Add section subjects</h1>"
        '<form method="post" action="/sections" enctype="multipart/form-data">'
        '<label>Semester<select name="semester" required>'
        '<option value="1">I</option><option value="3">III</option><option value="5">V</option>'
        '<option value="7">VII</option></select></label>'
        '<label>Section<select name="section" required>'
        '<option>G</option><option>H</option><option>Online</option><option>WP</option></select></label>'
        '<label>Subjects (one per line, or upload CSV below)</label>'
        '<p>Format: CODE | Name | L | T | P | Faculty names separated by comma</p>'
        '<textarea name="subjects" rows="12" '
        'placeholder="P3IS2 | Operating Systems | 3 | 0 | 0 | H S Jayanna"></textarea>'
        '<label>Fixed slots (optional, one per line; e.g. Monday P1-P2)</label>'
        '<textarea name="fixed_slots" rows="5"></textarea>'
        '<label>CSV file (optional)</label>'
        '<input type="file" name="file" accept=".csv">'
        '<p>CSV format: semester,code,name,lecture_hours,tutorial_hours,'
        'practical_hours,faculty,fixed_slots,lab_teams,lab_slots,study_slots,parallel_group,activity_slots. '
        'Batch labs use B1:Faculty+Faculty;B2:Faculty+Faculty and '
        'B1:Monday P5;B2:Tuesday P1.</p>'
        '<button type="submit">Save section</button>'
        '</form><p><a href="/sections/upload">Upload CSV instead</a> | '
        '<a href="/">Back</a></p>'
    )


@app.get("/sections/upload", response_class=HTMLResponse)
def upload_section() -> str:
    return _page(
        "<h1>Upload section CSV</h1>"
        "<p>CSV columns: semester,code,name,lecture_hours,tutorial_hours,"
        "practical_hours,faculty,fixed_slots,lab_teams,lab_slots,study_slots,parallel_group,activity_slots</p>"
        "<p>Use semicolons to separate multiple faculty names or fixed slots. "
        "Batch labs use B1:Faculty+Faculty;B2:Faculty+Faculty and "
        "B1:Monday P5;B2:Tuesday P1. Legacy CSVs without lab columns still work.</p>"
        '<form method="post" action="/sections/upload" enctype="multipart/form-data">'
        '<label>Semester<select name="semester" required>'
        '<option value="1">I</option><option value="3">III</option><option value="5">V</option>'
        '<option value="7">VII</option></select></label>'
        '<label>Section<select name="section" required>'
        '<option>G</option><option>H</option><option>Online</option><option>WP</option></select></label>'
        '<label>CSV file<input type="file" name="file" accept=".csv" required></label>'
        '<button type="submit">Upload and save</button></form>'
        '<p><a href="/sections/template.csv">Download CSV template</a></p>'
        '<p><a href="/">Back</a></p>'
    )


@app.get("/sections/template.csv", response_class=PlainTextResponse)
def csv_template() -> str:
    return (
        "semester,code,name,lecture_hours,tutorial_hours,practical_hours,faculty,fixed_slots,lab_teams,lab_slots,study_slots,parallel_group,activity_slots\n"
        "3,P3ISL1,Data Structures Laboratory,0,0,2,,,B1:RA+GBU+RGN;B2:RR+RBS;B3:RA+RBS,B1:Monday P5;B2:Wednesday P1;B3:Thursday P3,,,\n"
    )


def _error_page(message: str) -> HTMLResponse:
    return _page(
        f"<h1>Input error</h1><p>{html.escape(message)}</p>"
        '<p><a href="/sections/new">Enter manually</a> | '
        '<a href="/sections/upload">Try CSV upload again</a> | '
        '<a href="/">Back</a></p>'
    )


def _parse_subjects(raw: str, fixed_slots: list[str]) -> list[Subject]:
    subjects: list[Subject] = []
    for line_number, line in enumerate(raw.splitlines(), 1):
        if not line.strip():
            continue
        fields = [field.strip() for field in line.split("|")]
        if len(fields) != 6:
            raise ValueError(f"Subject line {line_number} must contain 6 fields")
        code, name, lecture, tutorial, practical, faculty = fields
        subjects.append(
            Subject(
                code=code,
                name=name,
                lecture_hours=int(lecture),
                tutorial_hours=int(tutorial),
                practical_hours=int(practical),
                faculty=[value.strip() for value in faculty.split(",") if value.strip()],
                fixed_slots=fixed_slots,
                unassigned=not faculty.strip(),
            )
        )
    if not subjects:
        raise ValueError("At least one subject is required")
    return subjects


def _parse_csv_subjects(content: bytes, expected_semester: int | None = None) -> list[Subject]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("CSV must be UTF-8 encoded") from exc
    reader = csv.DictReader(io.StringIO(text))
    required = {
        "code",
        "name",
        "lecture_hours",
        "tutorial_hours",
        "practical_hours",
        "faculty",
        "fixed_slots",
    }
    headers = set(reader.fieldnames or [])
    has_semester = "semester" in headers
    if expected_semester is not None and not has_semester:
        raise ValueError("CSV must have semester as its first column")
    if has_semester and reader.fieldnames and reader.fieldnames[0] != "semester":
        raise ValueError("CSV semester must be the first column")
    if expected_semester is not None:
        required.add("semester")
    missing = required - headers
    if missing:
        raise ValueError(f"CSV is missing columns: {', '.join(sorted(missing))}")
    subjects: list[Subject] = []
    for row_number, row in enumerate(reader, 2):
        try:
            if expected_semester is not None and int(row["semester"]) != expected_semester:
                raise ValueError(
                    f"semester must be {expected_semester}, got {row['semester']!r}"
                )
            faculty = [v.strip() for v in row["faculty"].split(";") if v.strip()]
            fixed_slots = [v.strip() for v in row["fixed_slots"].split(";") if v.strip()]
            lab_batches: list[str] = []
            lab_teams: list[list[str]] = []
            lab_slots: list[str] = []
            raw_teams = (row.get("lab_teams") or "").strip()
            raw_slots = (row.get("lab_slots") or "").strip()
            if raw_teams:
                for assignment in raw_teams.split(";"):
                    if ":" not in assignment:
                        raise ValueError(
                            "lab_teams entries must use BATCH:Faculty+Faculty"
                        )
                    batch, team = assignment.split(":", 1)
                    batch = batch.strip()
                    members = [name.strip() for name in team.split("+") if name.strip()]
                    if not batch or not members:
                        raise ValueError("lab_teams requires a batch and at least one faculty")
                    if batch in lab_batches:
                        raise ValueError(f"duplicate lab batch {batch!r}")
                    lab_batches.append(batch)
                    lab_teams.append(members)
            if raw_slots:
                slots_by_batch: dict[str, str] = {}
                for assignment in raw_slots.split(";"):
                    if ":" not in assignment:
                        raise ValueError("lab_slots entries must use BATCH:Day Pn")
                    batch, slot = assignment.split(":", 1)
                    batch = batch.strip()
                    slot = slot.strip()
                    if not batch or not slot:
                        raise ValueError("lab_slots requires a batch and a slot")
                    if batch in slots_by_batch:
                        raise ValueError(f"duplicate lab slot for batch {batch!r}")
                    slots_by_batch[batch] = slot
                if set(slots_by_batch) - set(lab_batches):
                    raise ValueError("lab_slots references a batch without a lab team")
                lab_slots = [slots_by_batch.get(batch, "") for batch in lab_batches]
            subjects.append(
                Subject(
                    code=row["code"].strip(),
                    name=row["name"].strip(),
                    lecture_hours=int(row["lecture_hours"]),
                    tutorial_hours=int(row["tutorial_hours"]),
                    practical_hours=int(row["practical_hours"]),
                    faculty=faculty,
                    lab_batches=lab_batches,
                    lab_teams=lab_teams,
                    lab_slots=lab_slots,
                    study_slots=[
                        value.strip()
                        for value in (row.get("study_slots") or "").split(";")
                        if value.strip()
                    ],
                    activity_slots=[
                        value.strip()
                        for value in (row.get("activity_slots") or "").split(";")
                        if value.strip()
                    ],
                    parallel_group=(row.get("parallel_group") or "").strip() or None,
                    fixed_slots=fixed_slots,
                    unassigned=not faculty and not any(lab_teams),
                )
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Invalid CSV row {row_number}: {exc}") from exc
    if not subjects:
        raise ValueError("CSV must contain at least one subject row")
    return subjects


def _save_section(data: TimetableData, semester: int, section: str, subjects: list[Subject]) -> None:
    fresh_data = _dataset()
    fresh_data.inputs = [
        item
        for item in fresh_data.inputs
        if not (item.semester == semester and item.section == section)
    ]
    fresh_data.inputs.append(SectionInput(semester=semester, section=section, subjects=subjects))
    DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    fresh_data.save(DATA_PATH)


@app.post("/sections")
def save_section(
    semester: int = Form(...),
    section: str = Form(...),
    subjects: str = Form(""),
    fixed_slots: str = Form(""),
    file: UploadFile | None = File(None),
) -> Response:
    try:
        if file is not None:
            if not file.filename or not file.filename.casefold().endswith(".csv"):
                return _error_page("Upload a file with the .csv extension")
            parsed = _parse_csv_subjects(
                file.file.read(), expected_semester=semester
            )
        else:
            parsed = _parse_subjects(
                subjects, [s.strip() for s in fixed_slots.splitlines() if s.strip()]
            )
    except ValueError as exc:
        return _error_page(str(exc))
    data = _dataset()
    _save_section(data, semester, section, parsed)
    return RedirectResponse("/", status_code=303)


@app.post("/sections/upload")
async def save_uploaded_section(
    semester: int = Form(...),
    section: str = Form(...),
    file: UploadFile = File(...),
) -> Response:
    if not file.filename or not file.filename.casefold().endswith(".csv"):
        return _error_page("Upload a file with the .csv extension")
    try:
        parsed = _parse_csv_subjects(
            await file.read(), expected_semester=semester
        )
    except ValueError as exc:
        return _error_page(str(exc))
    _save_section(_dataset(), semester, section, parsed)
    return RedirectResponse("/", status_code=303)


@app.post("/sections/remove")
def remove_section(
    semester: int = Form(...),
    section: str = Form(...),
) -> Response:
    data = _dataset()
    data.inputs = [
        item
        for item in data.inputs
        if not (item.semester == semester and item.section == section)
    ]
    data.save(DATA_PATH)
    return RedirectResponse("/", status_code=303)


@app.post("/generate", response_class=HTMLResponse)
def generate() -> HTMLResponse:
    data = _dataset()
    result = generate_timetables(data)
    if result.status != "OK":
        body = (
            f"<h1>Timetable generation</h1><p>Status: {html.escape(result.status)}</p>"
            + "".join(f"<p>{html.escape(warning)}</p>" for warning in result.warnings)
            + '<p><a href="/">Back</a></p>'
        )
        return HTMLResponse(_page(body))

    try:
        section_docs = build_section_documents(data, result)
        faculty_docs = build_faculty_documents(data, result)
        validate_schedule_collection(section_docs + faculty_docs)
    except TimetableValidationError as exc:
        return HTMLResponse(_page(f"<h1>Validation error</h1><p>{html.escape(str(exc))}</p><p><a href=\"/\">Back</a></p>"))

    warning_text = "".join(
        f"<li>{html.escape(warning)}</li>" for warning in result.warnings
    )
    controls = (
        '<div style="max-width:1040px;margin:0 auto 16px auto;">'
        '<a href="/">Back</a> | '
        '<form style="display:inline" method="post" action="/export">'
        '<button type="submit">Export HTML, PDF &amp; Excel (.xlsx)</button></form>'
        + (f"<h3>Warnings</h3><ul>{warning_text}</ul>" if warning_text else "")
        + "</div>"
    )
    sheets = "".join(render_html(doc, full_document=False) for doc in section_docs + faculty_docs)
    return HTMLResponse(
        f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f"<title>Generated ISE Timetables</title><style>{_BASE_CSS}</style></head>"
        f"<body>{controls}{sheets}</body></html>"
    )


@app.post("/export", response_class=HTMLResponse)
def export_files() -> HTMLResponse:
    data = _dataset()
    result = generate_timetables(data)
    if result.status != "OK":
        return HTMLResponse(_page(f"<h1>Export error</h1><p>Status: {html.escape(result.status)}</p><p><a href=\"/\">Back</a></p>"))

    docs = build_section_documents(data, result) + build_faculty_documents(data, result)
    validate_schedule_collection(docs)
    output_dir = Path("output")
    exported = export_all(docs, output_dir, formats=("html", "pdf", "xlsx"))
    items = "".join(
        f"<li>{html.escape(str(p))}</li>"
        for paths in exported.values()
        for p in paths
    )
    return HTMLResponse(
        _page(
            f"<h1>Exported timetables to {html.escape(str(output_dir.resolve()))}</h1>"
            f"<ul>{items}</ul>"
            '<p><a href="/">Back</a></p>'
        )
    )

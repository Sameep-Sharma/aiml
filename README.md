# ISE Timetable Generator

This project is being built in stages. The current implementation is Stage 0:
source ingestion, normalization, and validation for the six ISE sections:

- III-G, III-H
- V-G, V-H
- VII-G, VII-H

I Semester, VII evening cohorts, and visiting faculty are excluded.

## Current decisions

- S&P is retained as a subject but has no faculty assignment.
- Subjects whose faculty is not one of the 16 ISE faculty are retained, reported,
  and their source slots are blocked.
- Home lecture halls are fixed.
- Workload caps are 22 units for Professors, 28 for Associate Professors, and
  32 for Assistant Professors.
- No daily teaching-hour limit is applied.

Legacy `.doc` inputs must be converted to `.docx` before XML span parsing. The
parser reports a clear error if LibreOffice conversion is unavailable rather
than silently treating extracted text as a validated grid.

## Browser input

Install the project and start the local form with:

```powershell
python -m pip install -e ".[test]"
uvicorn timetable.web:app --reload
```

Open `http://127.0.0.1:8000`. Enter one semester section at a time. Subjects
without a faculty value are retained as unassigned records.

After uploading III-G, III-H, V-G, V-H, VII-G, and VII-H, click
**Generate timetable** on the home page. The result shows section timetables,
individual faculty timetables with the screenshot-based **Particulars / Units**
breakdown, and unassigned-subject warnings. The printed particulars are shown
separately from designation workload caps.

CSV uploads use this header:

```csv
semester,code,name,lecture_hours,tutorial_hours,practical_hours,faculty,fixed_slots,lab_teams,lab_slots,study_slots,parallel_group,activity_slots
```

Use semicolons inside list-valued columns for multiple values. Matching
`parallel_group` values allow distinct elective courses to occupy the same
section slot. The same course with the same faculty and group can also be
scheduled jointly for multiple sections at the same time and counts once toward
that faculty member's workload. `activity_slots` accepts blocks such as
`Monday P5-P7` or `Saturday P1-P4`; activities are shown in section timetables
without assigning a faculty time slot.
The semester must be the first column and must match the semester selected in
the form. CSV files can be uploaded directly from the Add subjects page.

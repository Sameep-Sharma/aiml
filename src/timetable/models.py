"""Typed Stage 0 data model."""

from __future__ import annotations

from enum import Enum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class Designation(str, Enum):
    PROFESSOR = "Professor"
    ASSOCIATE_PROFESSOR = "Associate Professor"
    ASSISTANT_PROFESSOR = "Assistant Professor"


class WorkloadCaps(BaseModel):
    model_config = ConfigDict(frozen=True)

    professor: int = Field(default=22, ge=0)
    associate_professor: int = Field(default=28, ge=0)
    assistant_professor: int = Field(default=32, ge=0)

    def for_designation(self, designation: Designation) -> int:
        return {
            Designation.PROFESSOR: self.professor,
            Designation.ASSOCIATE_PROFESSOR: self.associate_professor,
            Designation.ASSISTANT_PROFESSOR: self.assistant_professor,
        }[designation]


class Faculty(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    canonical_name: str
    initials: set[str] = Field(default_factory=set)
    department: str = "ISE"
    designation: Designation | None = None
    source_sheet: str | None = None
    workload_units: float | None = Field(default=None, ge=0)


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid")

    semester: int
    section: str
    home_hall: str | None = None


class Subject(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    name: str
    lecture_hours: int = Field(default=0, ge=0)
    tutorial_hours: int = Field(default=0, ge=0)
    practical_hours: int = Field(default=0, ge=0)
    faculty: list[str] = Field(default_factory=list)
    lab_batches: list[str] = Field(default_factory=list)
    lab_teams: list[list[str]] = Field(default_factory=list)
    lab_slots: list[str] = Field(default_factory=list)
    study_slots: list[str] = Field(default_factory=list)
    activity_slots: list[str] = Field(default_factory=list)
    parallel_group: str | None = None
    venue: str | None = None
    fixed_slots: list[str] = Field(default_factory=list)
    unassigned: bool = False


class SectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    semester: int
    section: str
    subjects: list[Subject] = Field(default_factory=list)


class TimetableData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_files: list[str] = Field(default_factory=list)
    sections: list[Section] = Field(default_factory=list)
    faculty: list[Faculty] = Field(default_factory=list)
    workload_caps: WorkloadCaps = Field(default_factory=WorkloadCaps)
    excluded_faculty: list[str] = Field(default_factory=list)
    discrepancies: list[str] = Field(default_factory=list)
    unassigned_subjects: list[str] = Field(default_factory=list)
    inputs: list[SectionInput] = Field(default_factory=list)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_name(f"{path.name}.tmp")
        temp_path.write_text(self.model_dump_json(indent=2), encoding="utf-8")
        temp_path.replace(path)

    @classmethod
    def load(cls, path: Path) -> "TimetableData":
        if not path.exists():
            return cls()
        data = cls.model_validate_json(path.read_text(encoding="utf-8"))
        return data.model_copy(
            update={
                "workload_caps": WorkloadCaps(
                    professor=22,
                    associate_professor=28,
                    assistant_professor=32,
                )
            }
        )

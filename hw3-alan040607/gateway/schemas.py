"""Public response contracts, also displayed in Swagger."""
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class CheckResult(BaseModel):
    name: str
    passed: bool
    message: str


class Report(BaseModel):
    id: str
    submission_id: str
    artifact_id: str
    success: bool
    checks: list[CheckResult]
    created_at: str

    @model_validator(mode="after")
    def consistent_result(self):
        if not self.checks or self.success != all(check.passed for check in self.checks):
            raise ValueError("Report verdict must agree with nonempty checks")
        return self


class Submission(BaseModel):
    id: str
    student: str
    assignment_id: str
    artifact_id: str | None
    report_id: str | None
    status: Literal["processing", "passed", "failed", "error"]
    error_message: str | None
    created_at: str


class SubmissionResult(BaseModel):
    submission: Submission
    report: Report


class SubmissionWithReport(Submission):
    report: Report | None
    report_error: str | None = None


class Summary(BaseModel):
    total: int
    passed: int
    failed: int
    error: int
    processing: int


class AssignmentReports(BaseModel):
    assignment_id: str
    summary: Summary
    submissions: list[SubmissionWithReport]
    warnings: list[str] = Field(default_factory=list)

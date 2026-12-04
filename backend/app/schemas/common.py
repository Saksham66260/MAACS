from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Role = Literal["admin", "clinician", "sonographer"]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: "UserOut"


class UserOut(ORMModel):
    id: int
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None = None


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=8, max_length=200)
    role: Role = "sonographer"


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    role: Role | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=200)


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=200)


class PatientBase(BaseModel):
    full_name: str | None = Field(default=None, max_length=200)
    date_of_birth: date | None = None
    blood_group: str | None = Field(default=None, max_length=8)
    gravida: int | None = Field(default=None, ge=0, le=30)
    para: int | None = Field(default=None, ge=0, le=30)
    notes: str | None = Field(default=None, max_length=5000)


class PatientCreate(PatientBase):
    mrn: str = Field(min_length=1, max_length=64)

    @field_validator("mrn")
    @classmethod
    def strip_mrn(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("MRN is required")
        return value


class PatientUpdate(PatientBase):
    mrn: str | None = Field(default=None, min_length=1, max_length=64)


class PatientOut(ORMModel):
    id: int
    mrn: str
    full_name: str | None
    date_of_birth: date | None
    blood_group: str | None
    gravida: int | None
    para: int | None
    notes: str | None
    created_at: datetime
    updated_at: datetime | None = None
    study_count: int = 0
    last_study_date: date | None = None


class StudyCreate(BaseModel):
    patient_id: int
    study_date: date | None = None
    gestational_age_weeks: float | None = Field(default=None, ge=8, le=44)
    lmp_date: date | None = None
    indication: str | None = Field(default=None, max_length=2000)
    referring_clinician: str | None = Field(default=None, max_length=200)


class StudyUpdate(BaseModel):
    study_date: date | None = None
    gestational_age_weeks: float | None = Field(default=None, ge=8, le=44)
    lmp_date: date | None = None
    indication: str | None = Field(default=None, max_length=2000)
    referring_clinician: str | None = Field(default=None, max_length=200)


class StudyOut(ORMModel):
    id: int
    patient_id: int
    study_date: date
    gestational_age_weeks: float | None
    lmp_date: date | None
    indication: str | None
    referring_clinician: str | None
    status: str
    created_at: datetime
    scan_count: int = 0
    patient_mrn: str | None = None
    patient_name: str | None = None
    report_status: str | None = None
    report_id: int | None = None


class ScanOut(ORMModel):
    id: int
    study_id: int
    original_filename: str
    file_format: str
    size_bytes: int
    width: int
    height: int
    pixel_spacing_mm: float | None
    spacing_source: str | None
    status: str
    created_at: datetime
    plane_label: str | None = None
    plane_confidence: float | None = None
    subplane_label: str | None = None
    latest_job_id: str | None = None
    latest_job_status: str | None = None
    latest_job_progress: int | None = None


class CalibrationUpdate(BaseModel):
    pixel_spacing_mm: float | None = Field(default=None, gt=0.001, lt=5.0)


class AnalyzeRequest(BaseModel):
    override_plane: Literal["abdomen", "head", "other"] | None = None
    override_subplane: Literal["transcerebellar", "transthalamic", "transventricular"] | None = None


class JobOut(ORMModel):
    id: str
    scan_id: int
    status: str
    progress: int
    stage: str | None
    error: str | None
    attempts: int
    max_attempts: int
    backend: str
    options: dict
    result_id: int | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class ClinicianFinding(BaseModel):
    condition: Literal["iugr", "microcephaly", "hydrocephalus", "other"]
    status: Literal["confirmed", "ruled_out", "uncertain", "not_assessed"]
    note: str | None = Field(default=None, max_length=2000)


class ReviewRequest(BaseModel):
    decision: Literal["approve", "reject", "request_rescan"]
    impression: str | None = Field(default=None, max_length=10000)
    notes: str | None = Field(default=None, max_length=10000)
    clinician_findings: list[ClinicianFinding] = Field(default_factory=list)
    measurement_overrides: dict[Literal["HC", "AC", "LVW", "BPD", "OFD"], float] = Field(default_factory=dict)

    @field_validator("measurement_overrides")
    @classmethod
    def positive(cls, value):
        for key, number in value.items():
            if number <= 0 or number > 600:
                raise ValueError(f"{key} override must be between 0 and 600 mm")
        return value


class DraftUpdate(BaseModel):
    impression: str | None = Field(default=None, max_length=10000)
    notes: str | None = Field(default=None, max_length=10000)
    clinician_findings: list[ClinicianFinding] | None = None
    measurement_overrides: dict[Literal["HC", "AC", "LVW", "BPD", "OFD"], float] | None = None


TokenResponse.model_rebuild()

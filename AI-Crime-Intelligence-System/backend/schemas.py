"""Pydantic schemas for request validation and API responses."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Role = Literal["citizen", "officer", "admin"]
Priority = Literal["Critical", "High", "Medium", "Low"]
Status = Literal[
    "Submitted", "AI Analysis", "Pending Review", "Assigned",
    "Under Investigation", "Resolved", "Closed",
]
CATEGORIES = [
    "Theft", "Cybercrime", "Financial Fraud", "Harassment", "Assault",
    "Missing Person", "Domestic Violence", "Vehicle Theft", "Robbery",
    "Traffic Incident", "Property Damage", "Other",
]


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=20, pattern=r"^\+?[0-9 \-]{7,20}$")
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class ProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=20, pattern=r"^\+?[0-9 \-]{7,20}$")


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: Role


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    full_name: str
    email: str
    phone: str | None
    role: Role
    is_active: bool
    created_at: datetime


class ComplaintCreate(BaseModel):
    contact_name: str | None = Field(default=None, max_length=120)
    contact_phone: str | None = Field(default=None, max_length=20)
    description: str = Field(min_length=10, max_length=5000)
    incident_datetime: datetime | None = None
    address: str | None = Field(default=None, max_length=300)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    source: Literal["text", "voice", "image"] = "text"
    extra_info: str | None = Field(default=None, max_length=2000)

    @field_validator("description", "address", "extra_info", mode="before")
    @classmethod
    def strip_text(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value


class StatusUpdate(BaseModel):
    status: Status
    remarks: str | None = Field(default=None, max_length=2000)


class AssignIn(BaseModel):
    officer_id: int


class PriorityUpdate(BaseModel):
    priority: Priority
    reason: str = Field(min_length=3, max_length=1000)


class RemarkIn(BaseModel):
    remarks: str = Field(min_length=1, max_length=2000)


class AnalysisOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    summary: str | None
    category: str
    priority: str
    priority_reason: str | None
    keywords: list[str] = []
    recommended_department: str | None
    missing_information: list[str] = []
    engine: str
    created_at: datetime


class HistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    previous_status: str | None
    new_status: str
    remarks: str | None
    updated_at: datetime


class EvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    file_type: str
    file_path: str | None
    extracted_text: str | None
    uploaded_at: datetime


class ComplaintOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    complaint_id: str
    user_id: int
    contact_name: str | None
    contact_phone: str | None
    description: str
    category: str
    priority: str
    address: str | None
    latitude: float | None
    longitude: float | None
    incident_datetime: datetime | None
    status: str
    assigned_officer_id: int | None
    created_at: datetime
    updated_at: datetime


class ComplaintDetailOut(ComplaintOut):
    analyses: list[AnalysisOut] = []
    history: list[HistoryOut] = []
    evidence: list[EvidenceOut] = []


class AnalyzeIn(BaseModel):
    description: str = Field(min_length=5, max_length=5000)
    address: str | None = Field(default=None, max_length=300)
    incident_datetime: datetime | None = None
    extra_info: str | None = Field(default=None, max_length=2000)


class AnalyzeOut(BaseModel):
    category: str
    priority: str
    urgency: str
    location: str | None
    incident_summary: str
    extracted_keywords: list[str]
    recommended_department: str
    priority_reason: str
    missing_information: list[str]
    status: str
    human_review_required: bool
    engine: str
    fallback_active: bool

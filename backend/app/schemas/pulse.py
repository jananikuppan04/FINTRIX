"""FINTRIX Pulse response schemas."""

from datetime import date
from typing import Literal, Optional
from pydantic import BaseModel, Field


class PulseAlert(BaseModel):
    alert_id: str
    kind: Literal["sip_due", "insurance_renewal", "callback", "commitment_review"]
    priority: Literal["high", "medium", "low"]
    client_id: str
    client_name: str
    town: Optional[str] = None
    record_id: str
    title: str
    description: str
    due_date: date
    days_until_due: int
    amount_inr: Optional[float] = None
    messaging_consent: bool = False
    evidence: list[str] = Field(default_factory=list)


class PulseSummary(BaseModel):
    total_alerts: int = 0
    needs_attention: int = 0
    upcoming_sips: int = 0
    upcoming_renewals: int = 0
    today_followups: int = 0
    overdue_followups: int = 0
    upcoming_followups: int = 0
    records_without_valid_date: int = 0
    commitment_reviews: int = 0


class PulseResponse(BaseModel):
    agent_id: str
    as_of: date
    window_days: int
    commitments_available: bool = False
    summary: PulseSummary
    alerts: list[PulseAlert] = Field(default_factory=list)

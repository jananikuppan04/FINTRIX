"""Client, SIP, and insurance policy schemas."""

from __future__ import annotations

from typing import List, Literal, Optional, Union

from pydantic import BaseModel, Field, field_validator

RiskPreference = Literal["low", "moderate", "high"]
SupportedLanguage = Literal["en", "te", "hi", "ta", "ur"]


class SIPRecord(BaseModel):
    """Systematic Investment Plan record belonging to a client."""

    sip_id: str
    client_id: str
    fund_name: str
    amount_inr: Optional[Union[int, float]] = None
    next_due: Optional[str] = None
    status: str = "active"
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class InsurancePolicyRecord(BaseModel):
    """Insurance policy record belonging to a client."""

    policy_id: str
    client_id: str
    policy_name: str
    premium_inr: Optional[Union[int, float]] = None
    renewal_date: Optional[str] = None
    status: str = "active"
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class ClientSummary(BaseModel):
    """Agent-scoped client summary returned by /api/clients."""

    client_id: str
    name: str
    town: Optional[str] = None
    risk_preference: str = "low"
    preferred_language: str = "en"
    messaging_consent: bool = False
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    sip_records: List[SIPRecord] = Field(default_factory=list)
    insurance_policies: List[InsurancePolicyRecord] = Field(default_factory=list)


class ClientListResponse(BaseModel):
    """List of clients assigned to the authenticated agent."""

    agent_id: str
    count: int
    clients: List[ClientSummary] = Field(default_factory=list)


class CreateClientRequest(BaseModel):
    """Payload to create a new client under the authenticated agent."""

    name: str = Field(..., min_length=2, max_length=100)
    town: str = Field(..., min_length=2, max_length=80)
    risk_preference: RiskPreference = "low"
    preferred_language: SupportedLanguage = "en"
    messaging_consent: bool = False
    agent_id: Optional[str] = Field(default=None, max_length=32)

    @field_validator("name", "town")
    @classmethod
    def strip_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Must contain at least 2 non-whitespace characters.")
        return cleaned


class UpdateClientRequest(BaseModel):
    """Payload to update an existing client owned by the authenticated agent."""

    name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    town: Optional[str] = Field(default=None, min_length=2, max_length=80)
    risk_preference: Optional[RiskPreference] = None
    preferred_language: Optional[SupportedLanguage] = None
    messaging_consent: Optional[bool] = None
    agent_id: Optional[str] = Field(default=None, max_length=32)

    @field_validator("name", "town")
    @classmethod
    def strip_optional_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Must contain at least 2 non-whitespace characters.")
        return cleaned


class SIPListResponse(BaseModel):
    """List of SIP records scoped to the authenticated agent."""

    agent_id: str
    count: int
    sip_records: List[SIPRecord] = Field(default_factory=list)


class InsuranceListResponse(BaseModel):
    """List of insurance policies scoped to the authenticated agent."""

    agent_id: str
    count: int
    insurance_policies: List[InsurancePolicyRecord] = Field(default_factory=list)

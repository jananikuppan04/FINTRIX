"""Promise-to-Proof API contracts."""

from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StrictBool


class CreateCommitmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: str = Field(min_length=1, max_length=32)
    product_type: Literal["sip", "insurance"]
    product_id: str = Field(min_length=1, max_length=64)
    amount_paise: int = Field(strict=True, gt=0, le=100_000_000_000)
    due_date: date
    request_id: str = Field(
        min_length=3,
        max_length=128,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{2,127}$",
    )
    confirmed: StrictBool = False


class VerifyPaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payment_id: str = Field(min_length=1, max_length=64)
    confirmed: StrictBool = False


class PaymentEvidence(BaseModel):
    payment_id: str
    amount_paise: int
    payment_date: date
    payment_status: Literal["PAID"]


class CommitmentItem(BaseModel):
    commitment_id: str
    agent_id: str
    client_id: str
    client_name: str
    town: Optional[str] = None
    product_type: Literal["sip", "insurance"]
    product_id: str
    amount_paise: int
    due_date: date
    confirmed_on: date
    status: Literal["OPEN", "COMPLETED", "CANCELLED"]
    verification_state: Literal[
        "awaiting_evidence",
        "candidate_found",
        "overdue_review",
        "verified",
        "proof_invalidated",
        "cancelled",
    ]
    is_overdue: bool
    payment_candidates: list[PaymentEvidence] = Field(default_factory=list)
    proof: Optional[PaymentEvidence] = None
    proof_payment_id: Optional[str] = None
    proof_confirmed_at: Optional[str] = None
    paid_on_time: Optional[bool] = None
    created_at: str


class CommitmentListResponse(BaseModel):
    agent_id: str
    as_of: date
    count: int
    commitments: list[CommitmentItem] = Field(default_factory=list)


class CommitmentMutationResponse(BaseModel):
    commitment: CommitmentItem
    duplicate_prevented: bool

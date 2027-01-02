
"""Read-only spoken payment commitment preview contracts."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CommitmentPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=1, max_length=1000)


class PreviewClient(BaseModel):
    client_id: str
    name: str
    town: str | None = None


class PreviewProduct(BaseModel):
    product_type: Literal["sip", "insurance"]
    product_id: str
    label: str
    amount_paise: int


class CommitmentDraft(BaseModel):
    client_id: str
    client_name: str
    town: str | None = None
    product_type: Literal["sip", "insurance"]
    product_id: str
    product_label: str
    amount_paise: int
    due_date: date
    confirmed: Literal[False] = False


class CommitmentPreviewResponse(BaseModel):
    agent_id: str
    as_of: date
    decision: Literal["ready", "clarify"]
    message: str
    draft: CommitmentDraft | None = None
    client_options: list[PreviewClient] = Field(default_factory=list)
    product_options: list[PreviewProduct] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)

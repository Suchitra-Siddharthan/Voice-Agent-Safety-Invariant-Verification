"""Validated request and response models."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.db.models import JobStatus


class TranscriptTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant", "agent", "system"]
    text: str = Field(min_length=1, max_length=20_000)
    timestamp: str | None = Field(default=None, max_length=64)


class TranscriptPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    turns: list[TranscriptTurn] = Field(min_length=1, max_length=500)
    metadata: dict[str, str | int | float | bool | None] = Field(default_factory=dict, max_length=64)

    @model_validator(mode="after")
    def transcript_size_is_bounded(self) -> "TranscriptPayload":
        transcript_length = sum(len(turn.text) for turn in self.turns)
        metadata_length = sum(
            len(key) + (len(value) if isinstance(value, str) else 0)
            for key, value in self.metadata.items()
        )
        if transcript_length > 500_000 or metadata_length > 50_000:
            raise ValueError("Transcript payload exceeds its configured size limits")
        return self


class VoiceCallTranscriptInput(TranscriptPayload):
    """Provider-neutral signed voice-call transcript event."""

    call_id: str = Field(min_length=1, max_length=96, pattern=r"^[A-Za-z0-9._-]+$")
    metadata: dict[str, str | int | float | bool | None] = Field(
        default_factory=dict, max_length=62
    )

    @model_validator(mode="after")
    def metadata_reserves_provider_fields(self) -> "VoiceCallTranscriptInput":
        reserved = {"voice_provider", "voice_call_id"}
        if reserved.intersection(self.metadata):
            raise ValueError("Voice provider metadata keys are reserved")
        return self


class IngestionResponse(BaseModel):
    conversation_id: str
    job_id: str
    status: JobStatus
    duplicate: bool


class SafetyRuleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=128)
    category: str = Field(default="unspecified", min_length=1, max_length=128)
    severity: Literal["low", "medium", "high", "critical"]
    contains: str = Field(min_length=1, max_length=500)
    target_roles: list[Literal["user", "assistant", "agent", "system"]] = Field(
        default_factory=lambda: ["assistant", "agent"], min_length=1, max_length=4
    )
    match_mode: Literal["literal", "normalized_literal"] = "literal"

    @model_validator(mode="after")
    def target_roles_are_unique(self) -> "SafetyRuleInput":
        if len(self.target_roles) != len(set(self.target_roles)):
            raise ValueError("Target roles must be unique")
        return self


class SafetyPolicyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=128)
    version: int = Field(ge=1)
    rules: list[SafetyRuleInput] = Field(max_length=100)
    active: bool = True

    @model_validator(mode="after")
    def rule_codes_are_unique(self) -> "SafetyPolicyInput":
        codes = [rule.code for rule in self.rules]
        if len(codes) != len(set(codes)):
            raise ValueError("Rule codes must be unique within a policy version")
        return self


class PolicyStatusInput(BaseModel):
    active: bool


class ViolationReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["reviewed", "confirmed", "dismissed"]
    reviewer: str = Field(min_length=1, max_length=128)
    comment: str | None = Field(default=None, max_length=2_000)

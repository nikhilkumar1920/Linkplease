import uuid
from datetime import datetime
from pydantic import BaseModel, Field, field_validator


class RuleCreate(BaseModel):
    keyword: str = Field(
        ...,
        min_length=1,
        max_length=255,
        description="Keyword to match in comment text (case-insensitive)",
    )
    dm_message: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Message to send as DM when keyword is matched",
    )
    instagram_account_id: uuid.UUID | None = Field(
        None,
        description="Linked Instagram account ID for this rule",
    )

    @field_validator("keyword")
    @classmethod
    def keyword_must_not_be_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("keyword must not be blank")
        return v.strip()

    @field_validator("dm_message")
    @classmethod
    def dm_message_must_not_be_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("dm_message must not be blank")
        return v.strip()


class RuleResponse(BaseModel):
    rule_id: uuid.UUID
    keyword: str
    dm_message: str

    model_config = {"from_attributes": True}


class RuleUpdate(BaseModel):
    keyword: str | None = Field(None, min_length=1, max_length=255)
    dm_message: str | None = Field(None, min_length=1, max_length=2000)
    is_active: bool | None = None

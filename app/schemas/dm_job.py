import uuid
from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class DmJobResponse(BaseModel):
    id: uuid.UUID
    rule_id: uuid.UUID
    user_id: str
    event_id: str
    status: str
    dm_id: Optional[str]
    attempt_count: int
    next_retry_at: Optional[datetime]
    error_message: Optional[str]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}

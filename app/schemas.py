import uuid
from typing import Optional
from datetime import datetime
from pydantic import BaseModel

from .models import JobStatus


class JobOut(BaseModel):
    id: uuid.UUID
    product_name: str
    description: str
    status: JobStatus
    generated_prompt: Optional[str] = None
    result_image_path: Optional[str] = None
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

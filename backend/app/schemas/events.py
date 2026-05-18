from datetime import datetime
from typing import Any

from pydantic import BaseModel


class RunEventRead(BaseModel):
    id: str
    run_id: str
    event: str
    sequence: int
    created_at: datetime
    data: dict[str, Any]

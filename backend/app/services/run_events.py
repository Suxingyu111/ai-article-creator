from __future__ import annotations

import asyncio
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.identifiers import new_prefixed_id
from app.models.events import RunEvent
from app.schemas.events import RunEventRead


class RunEventPublisher:
    def __init__(self, *, session: AsyncSession, auto_commit: bool = False) -> None:
        self.session = session
        self.auto_commit = auto_commit
        self._lock = asyncio.Lock()

    async def publish(self, *, run_id: str, event: str, data: dict[str, Any]) -> RunEvent:
        async with self._lock:
            result = await self.session.execute(
                select(func.max(RunEvent.sequence)).where(RunEvent.run_id == run_id)
            )
            next_sequence = (result.scalar_one_or_none() or 0) + 1
            run_event = RunEvent(
                id=new_prefixed_id("evt"),
                run_id=run_id,
                event=event,
                sequence=next_sequence,
                data_json=data,
            )
            self.session.add(run_event)
            await self.session.flush()
            if self.auto_commit:
                await self.session.commit()
            return run_event


def serialize_run_event(event: RunEvent) -> RunEventRead:
    return RunEventRead(
        id=event.id,
        run_id=event.run_id,
        event=event.event,
        sequence=event.sequence,
        created_at=event.created_at,
        data=event.data_json,
    )

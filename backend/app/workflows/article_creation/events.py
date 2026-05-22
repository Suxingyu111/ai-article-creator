from __future__ import annotations

from enum import StrEnum
from typing import Any

from app.models.events import RunEvent
from app.services.run_events import RunEventPublisher


class ArticleRunEventName(StrEnum):
    run_started = "run.started"
    run_completed = "run.completed"
    run_failed = "run.failed"
    run_status_changed = "run.status.changed"
    agent_started = "agent.started"
    agent_completed = "agent.completed"
    agent_failed = "agent.failed"
    body_delta = "body.delta"
    asset_completed = "asset.completed"
    asset_all_completed = "asset.all_completed"


class WorkflowEventContext:
    def __init__(self, *, run_id: str, publisher: RunEventPublisher) -> None:
        self.run_id = run_id
        self.publisher = publisher

    async def publish(self, event: str | ArticleRunEventName, data: dict[str, Any]) -> RunEvent:
        return await self.publisher.publish(
            run_id=self.run_id,
            event=str(event),
            data=data,
        )

    async def status_changed(self, *, from_status: str, to_status: str) -> RunEvent:
        return await self.publish(
            ArticleRunEventName.run_status_changed,
            {"run_id": self.run_id, "from_status": from_status, "to_status": to_status},
        )

    async def body_delta(self, *, section_id: str, delta: str) -> RunEvent:
        return await self.publish(
            ArticleRunEventName.body_delta,
            {"section_id": section_id, "delta": delta},
        )

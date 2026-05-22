from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

from app.ai.schemas import VisualSlotPlan


@dataclass(frozen=True)
class SlotGenerationOutcome:
    slot_index: int
    slot: VisualSlotPlan
    result: Any | None = None
    error: BaseException | None = None


class ParallelAssetGenerator:
    def __init__(self, *, concurrency_limit: int) -> None:
        self.concurrency_limit = max(1, concurrency_limit)
        self._semaphore = asyncio.Semaphore(self.concurrency_limit)

    async def generate_slots(
        self,
        *,
        slots: Sequence[VisualSlotPlan],
        generate_slot: Callable[[VisualSlotPlan], Awaitable[Any]],
    ) -> list[SlotGenerationOutcome]:
        async def run_one(index: int, slot: VisualSlotPlan) -> SlotGenerationOutcome:
            async with self._semaphore:
                try:
                    result = await generate_slot(slot)
                except Exception as exc:  # pragma: no cover - exercised by integration failures
                    return SlotGenerationOutcome(slot_index=index, slot=slot, error=exc)
                return SlotGenerationOutcome(slot_index=index, slot=slot, result=result)

        outcomes = await asyncio.gather(
            *(run_one(index, slot) for index, slot in enumerate(slots)),
        )
        return sorted(outcomes, key=lambda outcome: outcome.slot_index)

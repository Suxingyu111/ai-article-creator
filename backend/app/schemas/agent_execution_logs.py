from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

AgentExecutionStatus = Literal["RUNNING", "SUCCESS", "FAILED"]


class AgentExecutionLogRead(BaseModel):
    id: str
    run_id: str
    agent_name: str
    node_name: str
    attempt: int
    status: AgentExecutionStatus
    start_time: datetime
    end_time: datetime | None = None
    duration_ms: int | None = None
    model: str | None = None
    provider: str | None = None
    prompt_version: str | None = None
    prompt_hash: str | None = None
    input_summary: str | None = None
    output_summary: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cost_usd: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime
    prompt: str | None = None
    input_data: dict[str, Any] | list[Any] | None = None
    output_data: dict[str, Any] | list[Any] | None = None
    metadata_json: dict[str, Any] | None = None


class AgentExecutionLogSummary(BaseModel):
    total_agents: int
    running_count: int
    success_count: int
    failed_count: int
    total_duration_ms: int
    slowest_agent: str | None = None
    first_started_at: datetime | None = None
    last_finished_at: datetime | None = None


class AgentExecutionLogResponse(BaseModel):
    run_id: str
    summary: AgentExecutionLogSummary
    items: list[AgentExecutionLogRead]


class AgentMetricsWindow(BaseModel):
    from_time: datetime = Field(alias="from")
    to_time: datetime = Field(alias="to")
    cache_hit: bool
    cache_ttl_seconds: int | None = None
    cache_unavailable: bool = False


class AgentMetricsTotals(BaseModel):
    execution_count: int
    success_count: int
    failed_count: int
    success_rate: float
    failure_rate: float
    avg_duration_ms: int | None = None
    max_duration_ms: int | None = None
    total_duration_ms: int
    prompt_tokens: int
    completion_tokens: int
    cost_usd: str


class AgentMetricsByAgentItem(BaseModel):
    agent_name: str
    execution_count: int
    success_count: int
    failed_count: int
    success_rate: float
    avg_duration_ms: int | None = None
    max_duration_ms: int | None = None
    cost_usd: str


class AgentMetricsErrorItem(BaseModel):
    agent_name: str
    error_code: str
    count: int


class AgentMetricsResponse(BaseModel):
    window: AgentMetricsWindow
    overall: AgentMetricsTotals
    by_agent: list[AgentMetricsByAgentItem]
    errors: list[AgentMetricsErrorItem]

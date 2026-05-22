from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Protocol

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import CurrentUser
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.identifiers import new_prefixed_id
from app.models.articles import ArticleRun
from app.models.base import utc_now
from app.models.enums import UserRole
from app.models.observability import AgentExecutionLog
from app.schemas.agent_execution_logs import (
    AgentExecutionLogRead,
    AgentExecutionLogResponse,
    AgentExecutionLogSummary,
    AgentMetricsByAgentItem,
    AgentMetricsErrorItem,
    AgentMetricsResponse,
    AgentMetricsTotals,
    AgentMetricsWindow,
)
from app.services.run_events import RunEventPublisher

REDACTED = "[REDACTED]"
SENSITIVE_KEYS = {
    "api_key",
    "apikey",
    "access_key",
    "access_key_id",
    "authorization",
    "cookie",
    "cos_secret",
    "csrf",
    "password",
    "refresh_token",
    "secret",
    "session",
    "stripe",
    "token",
}
SECRET_PATTERNS = [
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]+", re.IGNORECASE),
    re.compile(r"([?&](?:token|api_key|secret|signature|X-Amz-Signature)=)[^&\s]+", re.IGNORECASE),
]


class AgentLogPayloadSanitizer:
    def __init__(self, *, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def sanitize_text(self, value: str | None, *, max_bytes: int | None = None) -> str | None:
        if value is None:
            return None
        sanitized = value
        for pattern in SECRET_PATTERNS:
            sanitized = pattern.sub(_redact_match, sanitized)
        limit = max_bytes or self.settings.agent_execution_log_max_prompt_bytes
        return _truncate_text(sanitized, limit)

    def prompt(self, value: str | None) -> str | None:
        if not self.settings.agent_execution_log_prompt_enabled:
            return None
        return self.sanitize_text(
            value,
            max_bytes=self.settings.agent_execution_log_max_prompt_bytes,
        )

    def payload(self, value: Any) -> dict[str, Any] | list[Any] | None:
        if not self.settings.agent_execution_log_payload_enabled:
            return None
        sanitized = self._sanitize_value(value)
        encoded = json.dumps(sanitized, ensure_ascii=False, default=str)
        max_bytes = self.settings.agent_execution_log_max_json_bytes
        if len(encoded.encode("utf-8")) <= max_bytes:
            return sanitized if isinstance(sanitized, dict | list) else {"value": sanitized}
        preview = _truncate_text(encoded, max_bytes)
        return {
            "_truncated": True,
            "original_size_bytes": len(encoded.encode("utf-8")),
            "preview": preview,
            "sha256": hashlib.sha256(encoded.encode("utf-8")).hexdigest(),
        }

    def summary(self, value: Any, *, max_bytes: int = 2048) -> str | None:
        if value is None:
            return None
        if isinstance(value, str):
            return self.sanitize_text(value, max_bytes=max_bytes)
        return self.sanitize_text(
            json.dumps(self._sanitize_value(value), ensure_ascii=False, default=str),
            max_bytes=max_bytes,
        )

    def _sanitize_value(self, value: Any) -> Any:
        if isinstance(value, BaseModel):
            value = value.model_dump(mode="json")
        if isinstance(value, dict):
            sanitized: dict[str, Any] = {}
            for key, item in value.items():
                key_text = str(key)
                if _is_sensitive_key(key_text):
                    sanitized[key_text] = REDACTED
                else:
                    sanitized[key_text] = self._sanitize_value(item)
            return sanitized
        if isinstance(value, list | tuple):
            return [self._sanitize_value(item) for item in value]
        if isinstance(value, str):
            return self.sanitize_text(value)
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, Decimal):
            return str(value)
        return value


class AgentExecution:
    def __init__(self) -> None:
        self.output_summary: str | None = None
        self.output_data: dict[str, Any] | list[Any] | None = None
        self.prompt_tokens: int | None = None
        self.completion_tokens: int | None = None
        self.cost_usd: Decimal | None = None

    def set_output(
        self,
        *,
        output_summary: str | None = None,
        output_data: Any = None,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        cost_usd: Decimal | str | float | None = None,
    ) -> None:
        self.output_summary = output_summary
        self.output_data = output_data
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens
        self.cost_usd = Decimal(str(cost_usd)) if cost_usd is not None else None


class AgentExecutionLogger:
    def __init__(
        self,
        *,
        session: AsyncSession,
        sessionmaker: async_sessionmaker[AsyncSession] | None = None,
        events: RunEventPublisher | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.session = session
        self.sessionmaker = sessionmaker
        self.events = events
        self.settings = settings or get_settings()
        self.sanitizer = AgentLogPayloadSanitizer(settings=self.settings)

    @asynccontextmanager
    async def observe_agent(
        self,
        *,
        run: ArticleRun,
        agent_name: str,
        node_name: str,
        model: str | None = None,
        provider: str | None = None,
        prompt_version: str | None = None,
        prompt: str | None = None,
        input_summary: str | None = None,
        input_data: Any = None,
        metadata: dict[str, Any] | None = None,
    ) -> AsyncIterator[AgentExecution]:
        if not self.settings.agent_execution_log_enabled:
            yield AgentExecution()
            return

        started_at = utc_now()
        monotonic_start = time.perf_counter()
        log_id = await self._create_running_log(
            run=run,
            agent_name=agent_name,
            node_name=node_name,
            model=model,
            provider=provider,
            prompt_version=prompt_version,
            prompt=prompt,
            input_summary=input_summary or (run.input_json or {}).get("topic"),
            input_data=input_data,
            metadata=metadata,
            started_at=started_at,
        )
        if self.events is not None:
            await self.events.publish(
                run_id=run.id,
                event="agent.started",
                data={
                    "agent_name": agent_name,
                    "agent_index": _agent_index(agent_name),
                    "log_id": log_id,
                    "status": "RUNNING",
                },
            )

        execution = AgentExecution()
        try:
            yield execution
        except Exception as exc:
            finished_at = utc_now()
            duration_ms = _duration_ms(monotonic_start)
            error_code = getattr(exc, "code", "agent_execution_failed")
            error_message = self.sanitizer.sanitize_text(str(exc), max_bytes=8192)
            await self._finish_log(
                log_id=log_id,
                status="FAILED",
                finished_at=finished_at,
                duration_ms=duration_ms,
                error_code=error_code,
                error_message=error_message,
            )
            if self.events is not None:
                await self.events.publish(
                    run_id=run.id,
                    event="agent.failed",
                    data={
                        "agent_name": agent_name,
                        "agent_index": _agent_index(agent_name),
                        "log_id": log_id,
                        "status": "FAILED",
                        "duration_ms": duration_ms,
                        "error_code": error_code,
                        "error_message": error_message,
                    },
                )
            raise
        else:
            finished_at = utc_now()
            duration_ms = _duration_ms(monotonic_start)
            await self._finish_log(
                log_id=log_id,
                status="SUCCESS",
                finished_at=finished_at,
                duration_ms=duration_ms,
                output_summary=execution.output_summary,
                output_data=execution.output_data,
                prompt_tokens=execution.prompt_tokens,
                completion_tokens=execution.completion_tokens,
                cost_usd=execution.cost_usd,
            )
            if self.events is not None:
                await self.events.publish(
                    run_id=run.id,
                    event="agent.completed",
                    data={
                        "agent_name": agent_name,
                        "agent_index": _agent_index(agent_name),
                        "log_id": log_id,
                        "status": "SUCCESS",
                        "duration_ms": duration_ms,
                    },
                )

    async def _create_running_log(
        self,
        *,
        run: ArticleRun,
        agent_name: str,
        node_name: str,
        model: str | None,
        provider: str | None,
        prompt_version: str | None,
        prompt: str | None,
        input_summary: str | None,
        input_data: Any,
        metadata: dict[str, Any] | None,
        started_at: datetime,
    ) -> str:
        async with self._log_session() as session:
            attempt = await self._next_attempt(session, run_id=run.id, agent_name=agent_name)
            sanitized_prompt = self.sanitizer.prompt(prompt)
            log = AgentExecutionLog(
                id=new_prefixed_id("aglog"),
                run_id=run.id,
                user_id=run.user_id,
                agent_name=agent_name,
                node_name=node_name,
                attempt=attempt,
                status="RUNNING",
                start_time=started_at,
                input_summary=self.sanitizer.summary(input_summary),
                model=model,
                provider=provider,
                prompt_version=prompt_version,
                prompt_hash=_hash_text(prompt),
                prompt=sanitized_prompt,
                input_data=self.sanitizer.payload(input_data),
                metadata_json=self.sanitizer.payload(metadata or {}) or {},
            )
            session.add(log)
            await session.flush()
            await self._commit_if_independent(session)
            return log.id

    async def _finish_log(
        self,
        *,
        log_id: str,
        status: str,
        finished_at: datetime,
        duration_ms: int,
        output_summary: str | None = None,
        output_data: Any = None,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        cost_usd: Decimal | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> None:
        async with self._log_session() as session:
            log = await session.get(AgentExecutionLog, log_id)
            if log is None:
                return
            log.status = status
            log.end_time = finished_at
            log.duration_ms = duration_ms
            log.output_summary = self.sanitizer.summary(output_summary)
            log.output_data = self.sanitizer.payload(output_data)
            log.prompt_tokens = prompt_tokens
            log.completion_tokens = completion_tokens
            log.cost_usd = cost_usd
            log.error_code = error_code
            log.error_message = error_message
            await session.flush()
            await self._commit_if_independent(session)

    @asynccontextmanager
    async def _log_session(self) -> AsyncIterator[AsyncSession]:
        if self.sessionmaker is None:
            yield self.session
            return
        async with self.sessionmaker() as session:
            yield session

    async def _commit_if_independent(self, session: AsyncSession) -> None:
        if self.sessionmaker is not None and session is not self.session:
            await session.commit()

    async def _next_attempt(self, session: AsyncSession, *, run_id: str, agent_name: str) -> int:
        value = await session.scalar(
            select(func.max(AgentExecutionLog.attempt)).where(
                AgentExecutionLog.run_id == run_id,
                AgentExecutionLog.agent_name == agent_name,
            )
        )
        return int(value or 0) + 1


class AgentExecutionLogQueryService:
    def __init__(self, *, session: AsyncSession, current_user: CurrentUser) -> None:
        self.session = session
        self.current_user = current_user

    async def list_for_run(
        self,
        *,
        run_id: str,
        include_payload: bool = False,
        status: str | None = None,
        agent_name: str | None = None,
    ) -> AgentExecutionLogResponse:
        await self._ensure_can_read_run(run_id)
        criteria = [AgentExecutionLog.run_id == run_id]
        if status:
            criteria.append(AgentExecutionLog.status == _normalize_status(status))
        if agent_name:
            criteria.append(AgentExecutionLog.agent_name == agent_name)
        result = await self.session.execute(
            select(AgentExecutionLog)
            .where(*criteria)
            .order_by(
                AgentExecutionLog.start_time.asc(),
                AgentExecutionLog.agent_name.asc(),
                AgentExecutionLog.attempt.asc(),
            )
        )
        logs = list(result.scalars())
        return AgentExecutionLogResponse(
            run_id=run_id,
            summary=_summarize_logs(logs),
            items=[
                _serialize_log(log, include_payload=include_payload and self._is_admin())
                for log in logs
            ],
        )

    async def _ensure_can_read_run(self, run_id: str) -> None:
        criteria = [ArticleRun.id == run_id]
        if not self._is_admin():
            criteria.append(ArticleRun.user_id == self.current_user.id)
        run = (await self.session.execute(select(ArticleRun).where(*criteria))).scalar_one_or_none()
        if run is None:
            raise AppError(
                status_code=404,
                code="run_not_found",
                detail="创作任务不存在或无权访问。",
            )

    def _is_admin(self) -> bool:
        return self.current_user.role == UserRole.admin.value


class MetricsCache(Protocol):
    async def get(self, key: str) -> str | None: ...

    async def setex(self, key: str, ttl_seconds: int, value: str) -> None: ...

    async def ttl(self, key: str) -> int | None: ...


class AgentMetricsService:
    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        cache: MetricsCache | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.cache = cache

    async def get_metrics(
        self,
        *,
        from_time: datetime | None,
        to_time: datetime | None,
        agent_name: str | None,
        status: str | None,
        granularity: str,
        refresh: bool,
    ) -> AgentMetricsResponse:
        to_time = _aware(to_time or utc_now())
        from_time = _aware(from_time or (to_time - timedelta(hours=24)))
        normalized_status = _normalize_status(status) if status else None
        key = _metrics_cache_key(
            from_time=from_time,
            to_time=to_time,
            agent_name=agent_name,
            status=normalized_status,
            granularity=granularity,
        )
        cache_unavailable = False
        if self.cache is not None and not refresh:
            try:
                cached = await self.cache.get(key)
                if cached:
                    ttl = await self.cache.ttl(key)
                    return _metrics_from_cache(cached, ttl_seconds=ttl)
            except Exception:
                cache_unavailable = True

        response = await self._query_metrics(
            from_time=from_time,
            to_time=to_time,
            agent_name=agent_name,
            status=normalized_status,
            cache_unavailable=cache_unavailable,
        )
        if self.cache is not None:
            try:
                await self.cache.setex(
                    key,
                    self.settings.agent_metrics_cache_ttl_seconds,
                    response.model_dump_json(by_alias=True),
                )
            except Exception:
                response.window.cache_unavailable = True
        return response

    async def _query_metrics(
        self,
        *,
        from_time: datetime,
        to_time: datetime,
        agent_name: str | None,
        status: str | None,
        cache_unavailable: bool,
    ) -> AgentMetricsResponse:
        criteria = [
            AgentExecutionLog.start_time >= from_time,
            AgentExecutionLog.start_time < to_time,
        ]
        if agent_name:
            criteria.append(AgentExecutionLog.agent_name == agent_name)
        if status:
            criteria.append(AgentExecutionLog.status == status)
        rows = (
            await self.session.execute(
                select(
                    AgentExecutionLog.agent_name,
                    AgentExecutionLog.status,
                    func.count(AgentExecutionLog.id),
                    func.sum(AgentExecutionLog.duration_ms),
                    func.max(AgentExecutionLog.duration_ms),
                    func.sum(AgentExecutionLog.prompt_tokens),
                    func.sum(AgentExecutionLog.completion_tokens),
                    func.sum(AgentExecutionLog.cost_usd),
                )
                .where(*criteria)
                .group_by(AgentExecutionLog.agent_name, AgentExecutionLog.status)
            )
        ).all()
        by_agent_map: dict[str, dict[str, Any]] = {}
        overall = _empty_metric_bucket()
        for row in rows:
            (
                agent,
                raw_status,
                count,
                duration_sum,
                duration_max,
                prompt_tokens,
                completion_tokens,
                cost,
            ) = row
            normalized = _normalize_status(raw_status)
            bucket = by_agent_map.setdefault(
                str(agent),
                _empty_metric_bucket(agent_name=str(agent)),
            )
            _accumulate_bucket(
                bucket,
                status=normalized,
                count=int(count or 0),
                duration_sum=int(duration_sum or 0),
                duration_max=int(duration_max or 0) if duration_max is not None else None,
                prompt_tokens=int(prompt_tokens or 0),
                completion_tokens=int(completion_tokens or 0),
                cost=Decimal(str(cost or 0)),
            )
            _accumulate_bucket(
                overall,
                status=normalized,
                count=int(count or 0),
                duration_sum=int(duration_sum or 0),
                duration_max=int(duration_max or 0) if duration_max is not None else None,
                prompt_tokens=int(prompt_tokens or 0),
                completion_tokens=int(completion_tokens or 0),
                cost=Decimal(str(cost or 0)),
            )

        error_criteria = [*criteria, AgentExecutionLog.status == "FAILED"]
        error_rows = (
            await self.session.execute(
                select(
                    AgentExecutionLog.agent_name,
                    AgentExecutionLog.error_code,
                    func.count(AgentExecutionLog.id),
                )
                .where(*error_criteria)
                .group_by(AgentExecutionLog.agent_name, AgentExecutionLog.error_code)
                .order_by(func.count(AgentExecutionLog.id).desc())
            )
        ).all()
        return AgentMetricsResponse(
            window=AgentMetricsWindow(
                **{
                    "from": from_time,
                    "to": to_time,
                    "cache_hit": False,
                    "cache_ttl_seconds": self.settings.agent_metrics_cache_ttl_seconds,
                    "cache_unavailable": cache_unavailable,
                }
            ),
            overall=_bucket_to_totals(overall),
            by_agent=[
                _bucket_to_agent_item(bucket)
                for bucket in sorted(by_agent_map.values(), key=lambda item: item["agent_name"])
            ],
            errors=[
                AgentMetricsErrorItem(
                    agent_name=str(agent),
                    error_code=str(error_code or "unknown_error"),
                    count=int(count or 0),
                )
                for agent, error_code, count in error_rows
            ],
        )


def _serialize_log(log: AgentExecutionLog, *, include_payload: bool) -> AgentExecutionLogRead:
    payload = {
        "id": log.id,
        "run_id": log.run_id,
        "agent_name": log.agent_name,
        "node_name": log.node_name,
        "attempt": log.attempt,
        "status": _normalize_status(log.status),
        "start_time": log.start_time,
        "end_time": log.end_time,
        "duration_ms": log.duration_ms,
        "model": log.model,
        "provider": log.provider,
        "prompt_version": log.prompt_version,
        "prompt_hash": log.prompt_hash,
        "input_summary": log.input_summary,
        "output_summary": log.output_summary,
        "prompt_tokens": log.prompt_tokens,
        "completion_tokens": log.completion_tokens,
        "cost_usd": _format_decimal(log.cost_usd) if log.cost_usd is not None else None,
        "error_code": log.error_code,
        "error_message": log.error_message,
        "created_at": log.created_at,
        "updated_at": log.updated_at,
    }
    if include_payload:
        payload.update(
            {
                "prompt": log.prompt,
                "input_data": log.input_data,
                "output_data": log.output_data,
                "metadata_json": log.metadata_json,
            }
        )
    return AgentExecutionLogRead.model_validate(payload)


def _summarize_logs(logs: list[AgentExecutionLog]) -> AgentExecutionLogSummary:
    total_duration = sum(int(log.duration_ms or 0) for log in logs)
    slowest = max(logs, key=lambda log: int(log.duration_ms or 0), default=None)
    finished = [log.end_time for log in logs if log.end_time is not None]
    started = [log.start_time for log in logs if log.start_time is not None]
    statuses = [_normalize_status(log.status) for log in logs]
    return AgentExecutionLogSummary(
        total_agents=len(logs),
        running_count=statuses.count("RUNNING"),
        success_count=statuses.count("SUCCESS"),
        failed_count=statuses.count("FAILED"),
        total_duration_ms=total_duration,
        slowest_agent=slowest.agent_name if slowest is not None else None,
        first_started_at=min(started) if started else None,
        last_finished_at=max(finished) if finished else None,
    )


def _empty_metric_bucket(agent_name: str | None = None) -> dict[str, Any]:
    return {
        "agent_name": agent_name,
        "execution_count": 0,
        "success_count": 0,
        "failed_count": 0,
        "total_duration_ms": 0,
        "max_duration_ms": None,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "cost_usd": Decimal("0"),
    }


def _accumulate_bucket(
    bucket: dict[str, Any],
    *,
    status: str,
    count: int,
    duration_sum: int,
    duration_max: int | None,
    prompt_tokens: int,
    completion_tokens: int,
    cost: Decimal,
) -> None:
    bucket["execution_count"] += count
    if status == "SUCCESS":
        bucket["success_count"] += count
    if status == "FAILED":
        bucket["failed_count"] += count
    bucket["total_duration_ms"] += duration_sum
    if duration_max is not None:
        bucket["max_duration_ms"] = max(bucket["max_duration_ms"] or 0, duration_max)
    bucket["prompt_tokens"] += prompt_tokens
    bucket["completion_tokens"] += completion_tokens
    bucket["cost_usd"] += cost


def _bucket_to_totals(bucket: dict[str, Any]) -> AgentMetricsTotals:
    execution_count = int(bucket["execution_count"])
    success_count = int(bucket["success_count"])
    failed_count = int(bucket["failed_count"])
    total_duration = int(bucket["total_duration_ms"])
    return AgentMetricsTotals(
        execution_count=execution_count,
        success_count=success_count,
        failed_count=failed_count,
        success_rate=_rate(success_count, execution_count),
        failure_rate=_rate(failed_count, execution_count),
        avg_duration_ms=round(total_duration / execution_count) if execution_count else None,
        max_duration_ms=bucket["max_duration_ms"],
        total_duration_ms=total_duration,
        prompt_tokens=int(bucket["prompt_tokens"]),
        completion_tokens=int(bucket["completion_tokens"]),
        cost_usd=_format_decimal(bucket["cost_usd"]),
    )


def _bucket_to_agent_item(bucket: dict[str, Any]) -> AgentMetricsByAgentItem:
    totals = _bucket_to_totals(bucket)
    return AgentMetricsByAgentItem(
        agent_name=str(bucket["agent_name"]),
        execution_count=totals.execution_count,
        success_count=totals.success_count,
        failed_count=totals.failed_count,
        success_rate=totals.success_rate,
        avg_duration_ms=totals.avg_duration_ms,
        max_duration_ms=totals.max_duration_ms,
        cost_usd=totals.cost_usd,
    )


def _metrics_from_cache(value: str, *, ttl_seconds: int | None) -> AgentMetricsResponse:
    payload = json.loads(value)
    payload["window"]["cache_hit"] = True
    payload["window"]["cache_ttl_seconds"] = ttl_seconds
    return AgentMetricsResponse.model_validate(payload)


def _metrics_cache_key(
    *,
    from_time: datetime,
    to_time: datetime,
    agent_name: str | None,
    status: str | None,
    granularity: str,
) -> str:
    return (
        "agent_metrics:v1:"
        f"{int(from_time.timestamp())}:"
        f"{int(to_time.timestamp())}:"
        f"{granularity}:"
        f"{agent_name or 'all'}:"
        f"{status or 'all'}"
    )


def _normalize_status(value: str | None) -> str:
    normalized = (value or "").upper()
    if normalized == "COMPLETED" or normalized == "SUCCEEDED":
        return "SUCCESS"
    if normalized == "RUNNING" or normalized == "STARTED":
        return "RUNNING"
    if normalized == "FAILED":
        return "FAILED"
    return normalized or "RUNNING"


def _agent_index(agent_name: str) -> int:
    order = {
        "title_agent": 1,
        "outline_agent": 2,
        "body_agent": 3,
        "asset_analysis_agent": 4,
        "asset_generation_agent": 5,
    }
    return order.get(agent_name, 0)


def _duration_ms(start: float) -> int:
    return max(0, round((time.perf_counter() - start) * 1000))


def _hash_text(value: str | None) -> str | None:
    if value is None:
        return None
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def _truncate_text(value: str, max_bytes: int) -> str:
    encoded = value.encode("utf-8")
    if len(encoded) <= max_bytes:
        return value
    truncated = encoded[:max_bytes].decode("utf-8", errors="ignore")
    return f"{truncated}...[TRUNCATED]"


def _redact_match(match: re.Match[str]) -> str:
    if match.lastindex:
        return match.group(1) + REDACTED
    return REDACTED


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(part in lowered for part in SENSITIVE_KEYS)


def _rate(part: int, total: int) -> float:
    if total <= 0:
        return 0.0
    return round(part / total, 4)


def _format_decimal(value: Decimal | int | float | str | None) -> str:
    return f"{Decimal(str(value or 0)):.6f}"


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value

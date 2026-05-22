from datetime import UTC, datetime

from app.schemas.events import RunEventRead
from app.workflows.article_creation.streaming import SSEEventFormatter


def test_sse_event_formatter_keeps_named_event_sequence_and_utf8_json() -> None:
    event = RunEventRead(
        id="evt_123",
        run_id="run_123",
        event="body.delta",
        sequence=7,
        created_at=datetime(2026, 5, 22, 12, 0, 0, tzinfo=UTC),
        data={"delta": "中文片段"},
    )

    frame = SSEEventFormatter().event(event)

    assert frame.startswith("id: 7\nevent: body.delta\n")
    assert '"delta": "中文片段"' in frame
    assert '"sequence": 7' in frame
    assert frame.endswith("\n\n")


def test_sse_event_formatter_supports_heartbeat_and_retry() -> None:
    formatter = SSEEventFormatter()

    assert formatter.heartbeat() == ": keep-alive\n\n"
    assert formatter.retry(1500) == "retry: 1500\n\n"

from types import SimpleNamespace

from app.ai.client import _stream_event_text


def test_stream_event_text_supports_content_and_delta_events() -> None:
    assert _stream_event_text(SimpleNamespace(type="content.delta", content="你")) == "你"
    assert _stream_event_text(SimpleNamespace(type="content.delta", delta="好")) == "好"
    assert _stream_event_text(SimpleNamespace(type="message.done", delta="忽略")) is None

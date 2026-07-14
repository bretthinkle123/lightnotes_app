"""Unit tests for the structlog logger facade (app/logging/__init__.py).

Covers T1 acceptance: the central redaction processor scrubs the sensitive
keys named in the plan (x-api-key, authorization, api_key, ANTHROPIC_API_KEY)
before a log line is rendered, regardless of key casing.
"""

import json

import structlog

from app.logging import get_logger


def _capture_last_log(monkeypatch, log_call):
    """Run log_call with structlog's processors but capture the final
    rendered event dict instead of writing to stdout."""
    captured = {}

    def _capture_processor(_, __, event_dict):
        captured.update(event_dict)
        # The final processor in a structlog chain must return a
        # renderable (str/bytes/tuple), matching JSONRenderer's contract —
        # return an empty string so the underlying PrintLogger is happy.
        return ""

    # Reconfigure with the same processor chain as the real logger, but swap
    # the final JSONRenderer for a capture step so the test can assert on
    # the dict the redaction processor actually produced.
    original_processors = structlog.get_config()["processors"]
    test_processors = original_processors[:-1] + [_capture_processor]
    structlog.configure(processors=test_processors)
    try:
        log_call()
    finally:
        structlog.configure(processors=original_processors)
    return captured


def test_redacts_api_key_header(monkeypatch):
    """x-api-key is scrubbed regardless of case."""
    logger = get_logger()
    captured = _capture_last_log(
        monkeypatch, lambda: logger.info("test event", **{"X-API-Key": "sk-live-123"})
    )
    assert captured["X-API-Key"] == "[REDACTED]"


def test_redacts_authorization_header(monkeypatch):
    """authorization is scrubbed regardless of case."""
    logger = get_logger()
    captured = _capture_last_log(
        monkeypatch, lambda: logger.info("test event", Authorization="Bearer abc123")
    )
    assert captured["Authorization"] == "[REDACTED]"


def test_redacts_api_key_field(monkeypatch):
    """api_key is scrubbed regardless of case."""
    logger = get_logger()
    captured = _capture_last_log(
        monkeypatch, lambda: logger.info("test event", api_key="sk-live-456")
    )
    assert captured["api_key"] == "[REDACTED]"


def test_redacts_anthropic_api_key_field(monkeypatch):
    """ANTHROPIC_API_KEY is scrubbed by name, matching the plan's redaction list."""
    logger = get_logger()
    captured = _capture_last_log(
        monkeypatch,
        lambda: logger.info("test event", ANTHROPIC_API_KEY="sk-ant-789"),
    )
    assert captured["ANTHROPIC_API_KEY"] == "[REDACTED]"


def test_non_sensitive_fields_pass_through(monkeypatch):
    """Redaction is scoped to the sensitive key set — ordinary fields survive."""
    logger = get_logger()
    captured = _capture_last_log(
        monkeypatch, lambda: logger.info("test event", operation="analyze.image", duration=42)
    )
    assert captured["operation"] == "analyze.image"
    assert captured["duration"] == 42

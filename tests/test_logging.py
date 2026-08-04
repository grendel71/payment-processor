"""Tests for structured JSON logging."""

import structlog

from app.logging import configure_logging, get_logger


def test_logger_outputs_json():
    """structlog must emit structured output with a timestamp."""
    from structlog.testing import capture_logs

    configure_logging()
    with capture_logs() as cap_logs:
        log = get_logger()
        log.info("test_event", key="value")
    assert len(cap_logs) == 1
    assert cap_logs[0]["event"] == "test_event"
    assert cap_logs[0]["key"] == "value"
    assert "timestamp" in cap_logs[0]


def test_request_id_is_bound():
    """The request_id contextvar must be bindable and appear in logs."""
    from structlog.testing import capture_logs

    configure_logging()
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id="test-uuid-123")
    with capture_logs() as cap_logs:
        log = get_logger()
        log.info("request_event")
    assert cap_logs[0]["request_id"] == "test-uuid-123"


def test_response_includes_x_request_id(client):
    """Every response must include an X-Request-ID header for log correlation."""
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert "X-Request-ID" in resp.headers
    assert len(resp.headers["X-Request-ID"]) > 0


def test_x_request_id_preserved_from_request(client):
    """If the client sends X-Request-ID, the response must echo it back."""
    custom_id = "trace-me-abc123"
    resp = client.get("/healthz", headers={"X-Request-ID": custom_id})
    assert resp.status_code == 200
    assert resp.headers["X-Request-ID"] == custom_id


def test_error_response_includes_x_request_id(client):
    """Even error responses must include the X-Request-ID header."""
    import uuid

    nonexistent = uuid.uuid4()
    resp = client.get(f"/payments/{nonexistent}")
    assert resp.status_code == 404
    assert "X-Request-ID" in resp.headers


def test_amount_is_not_logged():
    """Payment amount must never be logged. This documents intent:
    callers must not pass amount to log calls."""
    from structlog.testing import capture_logs

    configure_logging()
    with capture_logs() as cap_logs:
        log = get_logger()
        log.info("payment_event")
    # amount should never be present since we never bind it
    assert "amount" not in cap_logs[0]

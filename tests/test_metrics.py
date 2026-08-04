"""Tests for the /metrics Prometheus endpoint."""

from fastapi.testclient import TestClient

from app.main import app


def test_metrics_endpoint_returns_200():
    client = TestClient(app)
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "text/plain" in response.headers.get("content-type", "")


def test_metrics_contains_http_requests_total():
    client = TestClient(app)
    client.get("/healthz")
    response = client.get("/metrics")
    assert "http_requests" in response.text


def test_metrics_contains_payments_created_counter():
    client = TestClient(app)
    response = client.get("/metrics")
    assert "payments_created_total" in response.text


def test_payments_counters_exported_before_any_payment(client):
    """Labeled counters must be visible at 0 on a fresh scrape.

    Guards against the labeled-counter pitfall: children only export
    after .labels() is called, so we pre-register them at import.
    """
    resp = client.get("/metrics")
    assert resp.status_code == 200
    text = resp.text
    assert 'payments_created_total{status="pending"}' in text
    assert 'payments_settled_total{outcome="succeeded"}' in text
    assert 'payments_settled_total{outcome="idempotent_replay"}' in text

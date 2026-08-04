"""Tests for MaxBodySizeMiddleware request body size limit."""

import os

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def body_limit_client():
    """TestClient with a 16-byte body limit so tests don't need giant payloads."""
    old = os.environ.get("MAX_REQUEST_BODY_SIZE")
    os.environ["MAX_REQUEST_BODY_SIZE"] = "16"
    try:
        app = create_app()
        with TestClient(app) as c:
            yield c
    finally:
        if old is None:
            os.environ.pop("MAX_REQUEST_BODY_SIZE", None)
        else:
            os.environ["MAX_REQUEST_BODY_SIZE"] = old


def test_request_under_limit_succeeds(body_limit_client):
    """A small JSON body (under limit) passes through."""
    resp = body_limit_client.post(
        "/healthz",
        json={"key": "val"},
        headers={"Content-Type": "application/json"},
    )
    assert resp.status_code == 405  # GET-only, but not rejected for size


def test_request_over_limit_returns_413(body_limit_client):
    """A body exceeding the limit via Content-Length header gets 413."""
    body = "x" * 50  # 50 bytes, well over our 16-byte limit
    resp = body_limit_client.post(
        "/payments",
        content=body,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Content-Length": str(len(body)),
        },
    )
    assert resp.status_code == 413
    assert "too large" in resp.json()["detail"].lower()


def test_no_content_length_passes_through(body_limit_client):
    """Requests without a Content-Length header are not rejected."""
    resp = body_limit_client.get("/healthz")
    assert resp.status_code == 200


def test_content_length_within_limit_succeeds(body_limit_client):
    """A body with Content-Length within the limit passes through."""
    body = "hello"  # 5 bytes, under 16
    resp = body_limit_client.post(
        "/healthz",
        content=body,
        headers={
            "Content-Type": "text/plain",
            "Content-Length": str(len(body)),
        },
    )
    assert resp.status_code != 413


def test_disabled_limit_passes_large_body():
    """When MAX_REQUEST_BODY_SIZE=0, the limit is disabled entirely."""
    old = os.environ.get("MAX_REQUEST_BODY_SIZE")
    os.environ["MAX_REQUEST_BODY_SIZE"] = "0"
    try:
        app = create_app()
        with TestClient(app) as c:
            body = "x" * 1000
            resp = c.post(
                "/healthz",
                content=body,
                headers={
                    "Content-Type": "text/plain",
                    "Content-Length": str(len(body)),
                },
            )
            assert resp.status_code != 413
    finally:
        if old is None:
            os.environ.pop("MAX_REQUEST_BODY_SIZE", None)
        else:
            os.environ["MAX_REQUEST_BODY_SIZE"] = old

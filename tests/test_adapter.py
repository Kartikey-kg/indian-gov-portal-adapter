"""Offline pytest suite verifying sandbox mode, 501 guards, state persistence, and log redaction."""

from __future__ import annotations

import json
import logging

import pytest

from src.adapter_base import AdapterMode, PendingCaptureError
from src.ecourts_adapter import GovPortalAdapter
from src.lambda_handler import lambda_handler
from src.state_store import InMemorySessionStore


def test_sandbox_search_returns_parsed_cases() -> None:
    adapter = GovPortalAdapter(mode=AdapterMode.SANDBOX)
    result = adapter.search_cases(state_code="PB", query="1234/2026")

    assert result["mode"] == "sandbox"
    assert result["endpoint_status"] == "verified"
    assert result["csrf_token_used"] == "demo_csrf_9f8e7d6c5b"
    assert result["count"] == 2
    assert result["results"][0]["cnr_number"] == "PBPT010012342026"
    assert result["results"][1]["status"] == "Disposed"


def test_pending_capture_endpoint_raises_not_implemented() -> None:
    adapter = GovPortalAdapter(mode=AdapterMode.SANDBOX)
    with pytest.raises(PendingCaptureError):
        adapter.submit_efiling({"case_id": "123"})


def test_lambda_handler_returns_200_and_redacts_secrets_from_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    event = {
        "path": "/cases/search",
        "headers": {
            "Authorization": "Bearer super_secret_jwt_123",
            "Cookie": "PHPSESSID=secret_session_abc",
            "User-Agent": "pytest-client",
        },
        "queryStringParameters": {"state_code": "PB", "query": "1234/2026"},
    }

    response = lambda_handler(event)
    assert response["statusCode"] == 200
    body = json.loads(response["body"])
    assert body["count"] == 2

    # Verify secrets never appear in CloudWatch / Python logs
    assert "super_secret_jwt_123" not in caplog.text
    assert "secret_session_abc" not in caplog.text
    assert "***REDACTED***" in caplog.text


def test_lambda_handler_returns_501_for_pending_capture_endpoint() -> None:
    event = {"path": "/cases/submit-efiling", "queryStringParameters": {}}
    response = lambda_handler(event)

    assert response["statusCode"] == 501
    body = json.loads(response["body"])
    assert body["status"] == "pending_capture"
    assert body["endpoint"] == "submit_efiling"


def test_lambda_handler_returns_400_when_params_missing() -> None:
    event = {"path": "/cases/search", "queryStringParameters": {}}
    response = lambda_handler(event)
    assert response["statusCode"] == 400


def test_session_state_store_persists_across_adapter_instances() -> None:
    shared_store = InMemorySessionStore()
    shared_store.save_session("ecourts:PB", {"PHPSESSID": "persisted_cookie_value"})

    adapter_a = GovPortalAdapter(mode=AdapterMode.SANDBOX, state_store=shared_store)
    adapter_b = GovPortalAdapter(mode=AdapterMode.SANDBOX, state_store=shared_store)

    assert adapter_a.state_store.get_session("ecourts:PB") == {
        "PHPSESSID": "persisted_cookie_value"
    }
    assert adapter_b.state_store.get_session("ecourts:PB") == {
        "PHPSESSID": "persisted_cookie_value"
    }

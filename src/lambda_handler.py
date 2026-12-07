"""AWS Lambda + API Gateway proxy handler with stateless session store & safe logging."""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from src.adapter_base import AdapterMode, PendingCaptureError
from src.ecourts_adapter import GovPortalAdapter
from src.secrets_helper import get_portal_secret, redact_sensitive
from src.state_store import DynamoDBSessionStore, InMemorySessionStore, SessionStateStore

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

LAMBDA_MAX_PAYLOAD_BYTES = 6 * 1024 * 1024  # 6 MB synchronous Lambda limit


def _build_state_store() -> SessionStateStore:
    if os.environ.get("SESSION_TABLE_NAME"):
        return DynamoDBSessionStore()
    return InMemorySessionStore()


def _json_response(status_code: int, payload: dict[str, Any]) -> dict[str, Any]:
    body = json.dumps(payload)
    if len(body.encode("utf-8")) > LAMBDA_MAX_PAYLOAD_BYTES:
        return {
            "statusCode": 502,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps({"error": "Response exceeds AWS Lambda 6 MB payload limit."}),
        }
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": body,
    }


def lambda_handler(
    event: dict[str, Any],
    context: Any = None,
    adapter: GovPortalAdapter | None = None,
) -> dict[str, Any]:
    """API Gateway proxy integration entrypoint."""
    # Always redact headers/secrets before writing to CloudWatch Logs
    logger.info("Incoming Lambda event: %s", json.dumps(redact_sensitive(event)))

    # Secrets loaded dynamically from Secrets Manager / env, never logged
    _ = get_portal_secret()

    path = event.get("path", "/cases/search")
    params = event.get("queryStringParameters") or {}
    mode = os.environ.get("ADAPTER_MODE", AdapterMode.SANDBOX.value)
    portal = adapter or GovPortalAdapter(mode=mode, state_store=_build_state_store())

    try:
        if path == "/cases/submit-efiling":
            portal.submit_efiling(params)

        state_code = params.get("state_code", "").strip()
        query = params.get("query", "").strip()
        if not state_code or not query:
            return _json_response(
                400,
                {"error": "Missing required query parameters: 'state_code' and 'query'."},
            )

        result = portal.search_cases(state_code=state_code, query=query)
        return _json_response(200, result)

    except PendingCaptureError as exc:
        logger.warning("Blocked unverified endpoint call: %s", exc.endpoint_name)
        return _json_response(
            501,
            {
                "error": str(exc),
                "endpoint": exc.endpoint_name,
                "status": "pending_capture",
            },
        )
    except Exception as exc:
        logger.exception("Adapter execution failed: %s", type(exc).__name__)
        return _json_response(502, {"error": f"Upstream portal error: {type(exc).__name__}"})

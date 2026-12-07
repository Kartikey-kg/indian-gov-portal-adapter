"""Secrets retrieval and log-redaction helpers for AWS Lambda."""

from __future__ import annotations

import json
import os
from typing import Any

SENSITIVE_KEYS = frozenset(
    {
        "authorization",
        "cookie",
        "set-cookie",
        "x-api-key",
        "password",
        "token",
        "secret",
        "csrf_token",
    }
)


def redact_sensitive(data: Any) -> Any:
    """Recursively mask sensitive keys so secrets never leak into CloudWatch Logs."""
    if isinstance(data, dict):
        return {
            k: ("***REDACTED***" if str(k).lower() in SENSITIVE_KEYS else redact_sensitive(v))
            for k, v in data.items()
        }
    if isinstance(data, list):
        return [redact_sensitive(item) for item in data]
    return data


def get_portal_secret(secret_name: str | None = None, client: Any = None) -> dict[str, str]:
    """Load portal credentials from AWS Secrets Manager (or env fallback in local dev)."""
    local_override = os.environ.get("LOCAL_PORTAL_SECRET_JSON")
    if local_override:
        return json.loads(local_override)

    target_name = secret_name or os.environ.get("PORTAL_SECRET_NAME")
    if not target_name:
        return {}

    if client is None:
        import boto3

        client = boto3.client("secretsmanager")

    resp = client.get_secret_value(SecretId=target_name)
    return json.loads(resp["SecretString"])

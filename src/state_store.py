"""Stateless session persistence for AWS Lambda using DynamoDB (with local mock)."""

from __future__ import annotations

import os
import time
from typing import Any, Protocol


class SessionStateStore(Protocol):
    """Interface for persisting portal session cookies/tokens across Lambda calls."""

    def get_session(self, session_key: str) -> dict[str, str] | None:
        """Retrieve stored cookies/tokens for a portal session key."""

    def save_session(
        self, session_key: str, cookies: dict[str, str], ttl_seconds: int = 900
    ) -> None:
        """Persist cookies/tokens with an expiration TTL."""


class InMemorySessionStore:
    """Offline/test session store mirroring DynamoDB TTL behavior."""

    def __init__(self) -> None:
        self._store: dict[str, tuple[dict[str, str], float]] = {}

    def get_session(self, session_key: str) -> dict[str, str] | None:
        record = self._store.get(session_key)
        if record is None:
            return None
        cookies, expires_at = record
        if time.time() > expires_at:
            self._store.pop(session_key, None)
            return None
        return dict(cookies)

    def save_session(
        self, session_key: str, cookies: dict[str, str], ttl_seconds: int = 900
    ) -> None:
        self._store[session_key] = (dict(cookies), time.time() + ttl_seconds)


class DynamoDBSessionStore:
    """Production DynamoDB store so Lambda invocations do not lose session state."""

    def __init__(self, table_name: str | None = None, client: Any = None) -> None:
        self.table_name = table_name or os.environ["SESSION_TABLE_NAME"]
        if client is not None:
            self._client = client
        else:
            import boto3  # Imported lazily so offline tests don't require AWS config

            self._client = boto3.client("dynamodb")

    def get_session(self, session_key: str) -> dict[str, str] | None:
        resp = self._client.get_item(
            TableName=self.table_name,
            Key={"session_key": {"S": session_key}},
        )
        item = resp.get("Item")
        if not item:
            return None
        expires_at = int(item["expires_at"]["N"])
        if time.time() > expires_at:
            return None
        raw_cookies = item.get("cookies", {}).get("M", {})
        return {k: v["S"] for k, v in raw_cookies.items()}

    def save_session(
        self, session_key: str, cookies: dict[str, str], ttl_seconds: int = 900
    ) -> None:
        expires_at = int(time.time()) + ttl_seconds
        self._client.put_item(
            TableName=self.table_name,
            Item={
                "session_key": {"S": session_key},
                "cookies": {"M": {k: {"S": str(v)} for k, v in cookies.items()}},
                "expires_at": {"N": str(expires_at)},
            },
        )

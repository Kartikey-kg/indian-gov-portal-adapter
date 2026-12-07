"""Reverse-engineered public portal adapter using requests.Session and BeautifulSoup."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

from src.adapter_base import (
    AdapterMode,
    EndpointSpec,
    EndpointStatus,
    PortalAdapter,
)
from src.state_store import InMemorySessionStore, SessionStateStore

DEFAULT_FIXTURES_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
DEFAULT_TIMEOUT_SECONDS = 10


class GovPortalAdapter(PortalAdapter):
    """Adapter demonstrating DevTools/HAR-reconstructed HTTP flows + sandbox fixtures."""

    BASE_URL = "https://services.ecourts.gov.in/ecourtindia_v6"

    ENDPOINTS: dict[str, EndpointSpec] = {
        "init_session": EndpointSpec(
            name="init_session",
            method="GET",
            path="/?p=casestatus/index",
            status=EndpointStatus.VERIFIED,
            notes="Initial GET sets session cookie and hidden CSRF/app_token in HTML.",
        ),
        "search_cases": EndpointSpec(
            name="search_cases",
            method="POST",
            path="/?p=casestatus/submitCaseNo",
            status=EndpointStatus.VERIFIED,
            notes="Requires session cookie, CSRF token, and matching Referer/Origin headers.",
        ),
        "submit_efiling": EndpointSpec(
            name="submit_efiling",
            method="POST",
            path="/?p=efiling/submit",
            status=EndpointStatus.PENDING_CAPTURE,
            requires_auth=True,
            notes="Authenticated irreversible filing flow; never stubbed or auto-submitted.",
        ),
    }

    def __init__(
        self,
        mode: AdapterMode | str = AdapterMode.SANDBOX,
        state_store: SessionStateStore | None = None,
        fixtures_dir: Path | None = None,
        session: requests.Session | None = None,
    ) -> None:
        super().__init__(mode=mode)
        self.state_store = state_store or InMemorySessionStore()
        self.fixtures_dir = fixtures_dir or DEFAULT_FIXTURES_DIR
        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
                ),
                "Origin": "https://services.ecourts.gov.in",
                "Referer": f"{self.BASE_URL}/?p=casestatus/index",
            }
        )

    @staticmethod
    def extract_csrf_token(html: str) -> str:
        """Parse hidden CSRF/app_token from initial portal HTML."""
        soup = BeautifulSoup(html, "html.parser")
        token_input = soup.find("input", {"name": "app_token"})
        if token_input and token_input.get("value"):
            return str(token_input["value"])
        raise ValueError("Could not locate 'app_token' in portal HTML.")

    @staticmethod
    def parse_case_results(html: str) -> list[dict[str, str]]:
        """Parse structured case rows from portal HTML table."""
        soup = BeautifulSoup(html, "html.parser")
        rows: list[dict[str, str]] = []
        for tr in soup.select("table#case_results tbody tr"):
            cols = [td.get_text(strip=True) for td in tr.find_all("td")]
            if len(cols) >= 4:
                rows.append(
                    {
                        "cnr_number": cols[0],
                        "case_title": cols[1],
                        "filing_date": cols[2],
                        "status": cols[3],
                    }
                )
        return rows

    def _bootstrap_live_session(self, session_key: str) -> str:
        """Reuse DynamoDB-stored cookies or fetch a fresh session + CSRF token."""
        saved_cookies = self.state_store.get_session(session_key)
        if saved_cookies:
            self.session.cookies.update(saved_cookies)

        init_spec = self.require_verified("init_session")
        resp = self.session.get(
            f"{self.BASE_URL}{init_spec.path}",
            timeout=DEFAULT_TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
        self.state_store.save_session(session_key, self.session.cookies.get_dict())
        return self.extract_csrf_token(resp.text)

    def search_cases(self, state_code: str, query: str) -> dict[str, Any]:
        """Search case records in sandbox (offline fixture) or live mode."""
        spec = self.require_verified("search_cases")

        if self.mode == AdapterMode.SANDBOX:
            init_html = (self.fixtures_dir / "init_page.html").read_text(encoding="utf-8")
            csrf_token = self.extract_csrf_token(init_html)
            results_html = (self.fixtures_dir / "case_search_response.html").read_text(
                encoding="utf-8"
            )
            cases = self.parse_case_results(results_html)
            return {
                "mode": self.mode.value,
                "endpoint_status": spec.status.value,
                "csrf_token_used": csrf_token,
                "state_code": state_code,
                "query": query,
                "count": len(cases),
                "results": cases,
            }

        session_key = f"ecourts:{state_code}"
        csrf_token = self._bootstrap_live_session(session_key)
        resp = self.session.post(
            f"{self.BASE_URL}{spec.path}",
            data={
                "state_code": state_code,
                "case_no": query,
                "app_token": csrf_token,
            },
            headers={"X-Requested-With": "XMLHttpRequest"},
            timeout=DEFAULT_TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
        self.state_store.save_session(session_key, self.session.cookies.get_dict())
        cases = self.parse_case_results(resp.text)
        return {
            "mode": self.mode.value,
            "endpoint_status": spec.status.value,
            "state_code": state_code,
            "query": query,
            "count": len(cases),
            "results": cases,
        }

    def submit_efiling(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Refuses to run or stub an unverified, irreversible filing endpoint."""
        self.require_verified("submit_efiling")
        return {"unreachable": payload}

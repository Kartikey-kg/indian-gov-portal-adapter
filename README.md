# Indian Gov Portal Adapter (Python + AWS Lambda)

A modular, serverless portal-integration adapter built in Python (`requests.Session` + `BeautifulSoup`) and packaged for **AWS Lambda + API Gateway**.

## Key Engineering Principles

1. **Reverse-Engineered HTTP Flows (`src/ecourts_adapter.py`):**
   - Uses `requests.Session()` to preserve session cookies across multi-step flows (`GET` initial page -> extract CSRF `app_token` -> `POST` search payload with matching `Referer`/`Origin` headers).
2. **Sandbox vs. Live Mode (`ADAPTER_MODE`):**
   - `sandbox` (default): Runs 100% offline against captured HTML fixtures in `tests/fixtures/`.
   - `live`: Executes live HTTP requests with explicit timeouts (`10s`).
3. **Honesty in Code (`501 Not Implemented`):**
   - Every endpoint in `ENDPOINTS` is explicitly marked `"verified"` or `"pending_capture"`.
   - Unverified or irreversible endpoints (e.g., `submit_efiling`) raise `PendingCaptureError` and return **HTTP 501** rather than fabricating or stubbing responses.
4. **Stateless AWS Lambda Design (`src/lambda_handler.py`, `src/state_store.py`):**
   - Session cookies are persisted in **DynamoDB** (with TTL) instead of in-memory globals.
   - Credentials are loaded via **AWS Secrets Manager** (`src/secrets_helper.py`), and sensitive headers (`Cookie`, `Authorization`, tokens) are redacted before logging to CloudWatch.
   - Enforces the **6 MB AWS Lambda synchronous payload limit**.

## Project Structure

```text
indian-gov-portal-adapter/
├── .github/workflows/ci.yml
├── src/
│   ├── adapter_base.py      # PortalAdapter contract, EndpointStatus, PendingCaptureError
│   ├── ecourts_adapter.py   # requests.Session + CSRF + BeautifulSoup parser
│   ├── lambda_handler.py    # API Gateway proxy handler + 6 MB guard
│   ├── secrets_helper.py    # Secrets Manager + CloudWatch log redaction
│   └── state_store.py       # DynamoDB + InMemory session state stores
├── tests/
│   ├── fixtures/            # Offline HTML fixtures
│   └── test_adapter.py      # pytest suite
├── Dockerfile               # AWS Lambda container image (ECR ready)
└── requirements.txt
```

## Run Locally

```bash
pip install -r requirements.txt
pytest -v
```

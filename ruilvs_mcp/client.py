"""Async HTTP client for the RUILVS REST API.

The MCP tools call ONLY the public REST endpoints
(POST /api/ruilvs/ai/search-company and POST /api/ruilvs/ai/company-snapshot).
No matching/snapshot logic lives here: the backend response is passed through
unchanged (brand + deep/sample/order links included).

Every failure (backend 4xx/5xx, rate limit, timeout, network, local input
validation) is raised as RuilvsApiError with a stable JSON shape:

    {"ok": false, "status": <int|null>, "code": "<str>", "message": "<str>", "retry_after": <int, optional>}
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from . import config

USER_AGENT = "ruilvs-mcp/0.1.0 (+https://ruilvs.com)"


class RuilvsApiError(Exception):
    """Any failure talking to the RUILVS API, or a local input validation error."""

    def __init__(
        self,
        *,
        code: str,
        message: str,
        status: int | None = None,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.retry_after = retry_after

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "ok": False,
            "status": self.status,
            "code": self.code,
            "message": self.message,
        }
        if self.retry_after is not None:
            out["retry_after"] = self.retry_after
        return out

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)


def _int_or_none(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) and value >= 0:
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _handle_response(response: httpx.Response) -> dict[str, Any]:
    """Map an HTTP response to the backend JSON payload or a RuilvsApiError."""
    try:
        data = response.json()
    except Exception:  # noqa: BLE001 - non-JSON body
        data = None

    if response.status_code == 200 and isinstance(data, dict):
        return data

    code = ""
    message = ""
    retry_after: int | None = None
    if isinstance(data, dict):
        code = str(data.get("code") or "")
        message = str(data.get("message") or "")
        retry_after = _int_or_none(data.get("retry_after"))
    if retry_after is None:
        retry_after = _int_or_none(response.headers.get("retry-after"))

    if response.status_code == 429:
        raise RuilvsApiError(
            status=429,
            code=code or "rate_limited",
            message=message or "Rate limited by the RUILVS API. Wait for retry_after seconds and try again.",
            retry_after=retry_after,
        )
    if response.status_code == 400:
        raise RuilvsApiError(
            status=400,
            code=code or "invalid_input",
            message=message or "The RUILVS API rejected the request parameters.",
        )
    if response.status_code >= 500:
        raise RuilvsApiError(
            status=response.status_code,
            code=code or "upstream_error",
            message=message or "The RUILVS API is temporarily unavailable. Please retry later.",
        )
    if response.status_code == 200:
        raise RuilvsApiError(
            status=200,
            code="bad_response",
            message="The RUILVS API returned a non-JSON response.",
        )
    raise RuilvsApiError(
        status=response.status_code,
        code=code or f"http_{response.status_code}",
        message=message or f"Unexpected HTTP {response.status_code} from the RUILVS API.",
    )


def _validate_lang(lang: str) -> str:
    value = (lang or "").strip().lower()
    if value not in config.SUPPORTED_LANGS:
        raise RuilvsApiError(
            code="invalid_input",
            message=f"Unsupported lang '{lang}'. Use one of: {', '.join(config.SUPPORTED_LANGS)}.",
        )
    return value


class RuilvsClient:
    """Thin async client for the RUILVS AI REST API (one HTTP POST per call)."""

    def __init__(
        self,
        base_url: str | None = None,
        timeout: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = (base_url or config.api_base()).rstrip("/")
        self.timeout = float(timeout if timeout is not None else config.timeout_seconds())
        # Optional httpx transport injection (tests use httpx.MockTransport).
        self._transport = transport

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        try:
            async with httpx.AsyncClient(timeout=self.timeout, transport=self._transport) as http:
                response = await http.post(
                    url,
                    json=payload,
                    headers={"accept": "application/json", "user-agent": USER_AGENT},
                )
        except httpx.TimeoutException:
            raise RuilvsApiError(
                code="timeout",
                message=(
                    f"Request to the RUILVS API timed out after {self.timeout:g}s. "
                    "Please retry later (RUILVS_MCP_TIMEOUT controls the limit)."
                ),
            ) from None
        except httpx.HTTPError as exc:
            raise RuilvsApiError(
                code="network_error",
                message=(
                    f"Could not reach the RUILVS API ({type(exc).__name__}). "
                    "Check network access or the RUILVS_API_BASE setting."
                ),
            ) from None
        return _handle_response(response)

    async def search_company(self, query: str, lang: str = "en") -> dict[str, Any]:
        """search_company tool -> POST /api/ruilvs/ai/search-company."""
        text = (query or "").strip() if isinstance(query, str) else ""
        if len(text) < 2:
            raise RuilvsApiError(
                code="invalid_input",
                message=(
                    "query is required: pass an English name, Chinese name, unified social credit code, "
                    "domain, email or phone (at least 2 characters)."
                ),
            )
        language = _validate_lang(lang)
        return await self._post(config.SEARCH_PATH, {"query": text, "language": language})

    async def company_snapshot(
        self,
        *,
        candidate_id: str = "",
        uscc: str = "",
        cn_name: str = "",
        lang: str = "en",
    ) -> dict[str, Any]:
        """get_company_snapshot tool -> POST /api/ruilvs/ai/company-snapshot."""
        cid = (candidate_id or "").strip() if isinstance(candidate_id, str) else ""
        code = (uscc or "").strip() if isinstance(uscc, str) else ""
        name = (cn_name or "").strip() if isinstance(cn_name, str) else ""
        if not (cid or code or name):
            raise RuilvsApiError(
                code="missing_target",
                message=(
                    "Provide at least one of candidate_id, uscc or cn_name "
                    "(candidate_id comes from a previous search_company call)."
                ),
            )
        language = _validate_lang(lang)
        payload: dict[str, Any] = {"language": language}
        if cid:
            payload["candidate_id"] = cid
        if code:
            payload["uscc"] = code
        if name:
            payload["cn_name"] = name
        return await self._post(config.SNAPSHOT_PATH, payload)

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
import math
import re
from typing import Any
from urllib.parse import urlsplit

import httpx

from . import __version__, config

USER_AGENT = f"ruilvs-mcp/{__version__} (+https://ruilvs.com)"

# Local caps mirror the backend limits so oversized input never leaves the machine.
MAX_QUERY_CHARS = 200
MAX_SEARCH_ID_CHARS = 8192
MAX_CANDIDATE_ID_CHARS = 2048
MAX_USCC_CHARS = 32
MAX_CN_NAME_CHARS = 200

RATE_LIMIT_MESSAGE = "Rate limited by the RUILVS API. Slow down and retry later."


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


def _bad_input(message: str) -> RuilvsApiError:
    return RuilvsApiError(code="invalid_input", message=message)


def _int_or_none(value: Any) -> int | None:
    """Parse a retry_after value; anything non-finite, negative or non-numeric is ignored."""
    if isinstance(value, bool):
        return None
    if isinstance(value, float):
        # inf/nan would raise OverflowError/ValueError in int() and hide the real status.
        return int(value) if math.isfinite(value) and value >= 0 else None
    if isinstance(value, int):
        return value if value >= 0 else None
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
        if message:
            text = message
        elif retry_after is not None:
            text = f"Rate limited by the RUILVS API. Retry after {retry_after} seconds."
        else:
            text = RATE_LIMIT_MESSAGE
        raise RuilvsApiError(status=429, code=code or "rate_limited", message=text, retry_after=retry_after)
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
            message="The RUILVS API returned a non-JSON object.",
        )
    if 300 <= response.status_code < 400:
        raise RuilvsApiError(
            status=response.status_code,
            code=code or f"http_{response.status_code}",
            message=(
                f"The RUILVS API redirected (HTTP {response.status_code}) to "
                f"{response.headers.get('location') or 'another URL'}. Redirects are not followed "
                "on purpose (301/302/303 would resend this POST as a bodiless GET), so point "
                "RUILVS_API_BASE at the final URL, e.g. https://ruilvs.com rather than https://www.ruilvs.com."
            ),
        )
    raise RuilvsApiError(
        status=response.status_code,
        code=code or f"http_{response.status_code}",
        message=message or f"Unexpected HTTP {response.status_code} from the RUILVS API.",
    )


def validate_lang(lang: Any) -> str:
    value = lang.strip().lower() if isinstance(lang, str) else ""
    if value not in config.SUPPORTED_LANGS:
        raise _bad_input(
            f"Unsupported lang '{lang}'. Use one of: {', '.join(config.SUPPORTED_LANGS)}."
        )
    return value


def _text_arg(value: Any, field: str) -> str:
    """Coerce one tool argument to trimmed text; a non-string type is a local JSON error."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    raise _bad_input(f"{field} must be a string (got {type(value).__name__}).")


def _check_len(value: str, limit: int, field: str) -> None:
    if len(value) > limit:
        raise _bad_input(f"{field} must be at most {limit} characters (got {len(value)}).")


def normalize_base_url(raw: str) -> str:
    """Validate RUILVS_API_BASE / base_url: absolute http(s) URL, no query string or fragment."""
    candidate = (raw or "").strip().rstrip("/")
    if not candidate:
        raise RuilvsApiError(
            code="invalid_config",
            message="RUILVS_API_BASE is empty. Set it to an absolute http(s) URL, e.g. https://ruilvs.com.",
        )
    if "?" in candidate or "#" in candidate:
        raise RuilvsApiError(
            code="invalid_config",
            message=(
                "RUILVS_API_BASE must be a plain base URL: it may not contain a query string ('?')"
                " or a fragment ('#')."
            ),
        )
    parts = urlsplit(candidate)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise RuilvsApiError(
            code="invalid_config",
            message=(
                f"RUILVS_API_BASE must be an absolute http(s) URL with a host (got {candidate!r}). "
                "Use e.g. https://ruilvs.com or http://127.0.0.1:8000."
            ),
        )
    return candidate


class RuilvsClient:
    """Thin async client for the RUILVS AI REST API (one HTTP POST per call)."""

    def __init__(
        self,
        base_url: str | None = None,
        timeout: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = normalize_base_url(base_url if base_url is not None else config.api_base())
        self.timeout = float(timeout if timeout is not None else config.timeout_seconds())
        # Optional httpx transport injection (tests use httpx.MockTransport).
        self._transport = transport

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout,
                transport=self._transport,
                # Not following redirects: a 301/302/303 would replay this POST as a
                # bodiless GET (and a 307 would forward the query to another host).
                follow_redirects=False,
            ) as http:
                response = await http.post(
                    url,
                    json=payload,
                    headers={"accept": "application/json", "user-agent": USER_AGENT},
                )
        except httpx.TimeoutException:
            raise RuilvsApiError(
                code="timeout",
                message=(
                    f"Request to the RUILVS API timed out after {self.timeout:g}s "
                    "(connect/read/write/pool, RUILVS_MCP_TIMEOUT controls the limit). "
                    "Please retry later."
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

    async def search_company(self, query: Any = "", lang: Any = "en") -> dict[str, Any]:
        """search_company tool -> POST /api/ruilvs/ai/search-company."""
        text = _text_arg(query, "query")
        if not text:
            raise _bad_input(
                "query is required: pass an English name, Chinese name, unified social credit code, "
                "domain, email or phone (at least 2 characters)."
            )
        if len(text) < 2:
            raise _bad_input(f"query must be at least 2 characters (got {len(text)}).")
        _check_len(text, MAX_QUERY_CHARS, "query")
        language = validate_lang(lang)
        return await self._post(config.SEARCH_PATH, {"query": text, "language": language})

    async def company_snapshot(
        self,
        *,
        candidate_id: Any = "",
        uscc: Any = "",
        cn_name: Any = "",
        search_id: Any = "",
        choice: Any = "",
        lang: Any = "en",
    ) -> dict[str, Any]:
        """get_company_snapshot tool -> POST /api/ruilvs/ai/company-snapshot.

        Exactly one target: candidate_id, uscc, cn_name, or the pair search_id + choice
        (the number the user replied with from a previous search_company call).
        """
        cid = _text_arg(candidate_id, "candidate_id")
        code = _text_arg(uscc, "uscc")
        name = _text_arg(cn_name, "cn_name")
        sid = _text_arg(search_id, "search_id")
        pick = _text_arg(choice, "choice").strip()
        if pick and not sid:
            raise _bad_input("choice requires search_id from the same search_company call.")
        provided = [k for k, v in (("candidate_id", cid), ("uscc", code), ("cn_name", name), ("search_id+choice", sid)) if v]
        if not provided:
            raise RuilvsApiError(
                code="missing_target",
                message=(
                    "Provide one of search_id+choice (the number the user replied with), candidate_id, uscc or cn_name."
                ),
            )
        if len(provided) > 1:
            raise _bad_input(
                "Provide exactly one target, not several: got "
                + ", ".join(provided)
                + " (pass only one of search_id+choice, candidate_id, uscc or cn_name)."
            )
        _check_len(cid, MAX_CANDIDATE_ID_CHARS, "candidate_id")
        _check_len(code, MAX_USCC_CHARS, "uscc")
        _check_len(name, MAX_CN_NAME_CHARS, "cn_name")
        _check_len(sid, MAX_SEARCH_ID_CHARS, "search_id")
        if pick and not re.fullmatch(r"[1-9][0-9]{0,1}", pick):
            raise _bad_input("choice must be the number of a candidate from search_company (1, 2, 3 ...).")
        language = validate_lang(lang)
        payload: dict[str, Any] = {"language": language}
        if cid:
            payload["candidate_id"] = cid
        if code:
            payload["uscc"] = code
        if name:
            payload["cn_name"] = name
        if sid:
            payload["search_id"] = sid
            if pick:
                payload["choice"] = pick
        return await self._post(config.SNAPSHOT_PATH, payload)

"""Tests for the RUILVS MCP server.

All HTTP is mocked (httpx.MockTransport) — no network, no production calls,
no search quota burned.

The fixtures mirror the REAL backend payloads (see the accepted REST layer):
search puts brand/links at the top level, snapshot nests them under `hooks`.
That difference is asserted explicitly so the "hooks are preserved" test cannot
pass on an invented shape.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import mcp
import pytest

from ruilvs_mcp import config, http as http_entry
from ruilvs_mcp.client import RuilvsClient
from ruilvs_mcp.server import build_server

LINKS = {
    "deep_report": "https://ruilvs.com/products/pre_cooperation.html",
    "sample_report": "https://ruilvs.com/samples/full-dd-sample-mosaic.pdf",
    "order": "https://ruilvs.com/checkout.html",
}

# Shape of POST /api/ruilvs/ai/search-company (brand + links at top level).
# Every company name, credit code and identifier in these fixtures is fictional.
FICTIONAL_USCC = "91370202MA3LY0000X"
FICTIONAL_CN = "青岛临岳贸易有限公司"
FICTIONAL_QUERY = "linyue trading"

SAMPLE_SEARCH: dict[str, Any] = {
    "ok": True,
    "status": "ok",
    "language": "en",
    "query": FICTIONAL_QUERY,
    "search_id": "s.illustrative-search-id",
    "candidates": [
        {
            "choice": 1,
            "candidate_id": "cand_illustrative_0001",
            "name_cn": FICTIONAL_CN,
            "name_en": "Qingdao Linyue Trading Co., Ltd.",
            "uscc": FICTIONAL_USCC,
            "status": "在业",
            "established_year": "2016",
            "location": "Qingdao, Shandong",
            "match_dimensions": ["name"],
            "match_score": 1,
            "weak_dimensions": [],
            "source_count": 2,
        }
    ],
    "confident": True,
    "needs_more_info": False,
    "hint": "",
    "powered_by": "RUILVS",
    "brand": {"name": "RUILVS", "url": "https://ruilvs.com"},
    "links": dict(LINKS),
    "disclaimer": "Not a law firm.",
    "data_as_of": "2027-01-02",
    "cached": False,
}

# Shape of POST /api/ruilvs/ai/company-snapshot: brand/links live under `hooks`.
SAMPLE_SNAPSHOT: dict[str, Any] = {
    "ok": True,
    "status": "ok",
    "found": True,
    "language": "en",
    "query": {"kind": "candidate_id", "value": FICTIONAL_CN},
    "registration_status": {
        "conclusion": "active",
        "text": "Active (在业)",
        "raw": "在业",
        "verification": "verified",
        "reason": "",
    },
    "report_text": (
        "RUILVS — Free China Company Sheet\n────────────────────────────\n\n"
        "1. Registration status\n   Active (在业)\n\n2. Basic information\n"
        f"   Company name: {FICTIONAL_CN}\n       Qingdao Linyue Trading Co., Ltd.\n   …"
    ),
    "fields": {
        "registration_status": {
            "label": "Registration status", "value": "Active (在业)",
            "verification": "verified", "conclusion": "active", "raw": "在业", "reason": "",
        },
        "name_cn": {"label": "Company name", "value": FICTIONAL_CN, "verification": "verified"},
        "uscc": {"label": "Unified social credit code", "value": FICTIONAL_USCC, "verification": "single_source"},
        "capital_subscribed": {"label": "Registered capital (subscribed)", "value": "", "verification": "not_found"},
    },
    "gaps": ["capital_subscribed", "capital_paid"],
    "hooks": {
        "powered_by": "RUILVS",
        "brand": {"name": "RUILVS", "url": "https://ruilvs.com"},
        "links": dict(LINKS),
        "boundary": "Free tier covers basic public-record information only.",
        "error_policy": "Errors are reported as JSON, never as invented data.",
        "disclaimer": "Not a law firm and not legal advice.",
    },
    "data_as_of": "2027-01-02",
    "cached": False,
}


def _transport(
    recorded: list[httpx.Request],
    *,
    status: int = 200,
    body: Any = None,
    headers: dict[str, str] | None = None,
    exc: Exception | None = None,
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        recorded.append(request)
        if exc is not None:
            raise exc
        return httpx.Response(status, json=body, headers=headers or {})

    return httpx.MockTransport(handler)


def _server(transport: httpx.MockTransport, *, base_url: str = "https://api.test", timeout: float | None = None):
    return build_server(lambda: RuilvsClient(base_url=base_url, timeout=timeout, transport=transport))


def _payload(result) -> dict[str, Any]:  # noqa: ANN001 - CallToolResult
    return json.loads(result.content[0].text)


async def test_exposes_exactly_three_tools() -> None:
    srv = _server(_transport([]))
    async with mcp.Client(srv) as client:
        tools = await client.list_tools()
    names = {t.name for t in tools.tools}
    assert names == {"search_company", "get_company_snapshot", "get_deep_report_entry"}


async def test_every_argument_is_advertised_as_a_string() -> None:
    """The input schema must tell clients the arguments are strings (not untyped)."""
    expected = {
        "search_company": {"query", "lang"},
        "get_company_snapshot": {"candidate_id", "uscc", "cn_name", "search_id", "choice", "lang"},
        "get_deep_report_entry": {"lang"},
    }
    srv = _server(_transport([]))
    async with mcp.Client(srv) as client:
        tools = await client.list_tools()
    for tool in tools.tools:
        schema = tool.input_schema
        assert schema.get("type") == "object"
        props = schema.get("properties") or {}
        assert set(props) == expected[tool.name]
        for name, spec in props.items():
            assert spec.get("type") == "string", f"{tool.name}.{name} -> {spec}"


async def test_search_company_passes_backend_payload_through_unchanged() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, body=SAMPLE_SEARCH))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading", "lang": "en"})
    assert res.is_error is False
    assert _payload(res) == SAMPLE_SEARCH  # passthrough, hooks untouched
    assert _payload(res)["brand"]["name"] == "RUILVS"
    assert _payload(res)["links"] == LINKS
    # The public search payload carries a source count, never the list of source pages.
    assert "sources" not in _payload(res)["candidates"][0]
    assert _payload(res)["candidates"][0]["source_count"] == 2
    assert "needs_more_info" in _payload(res)
    assert len(recorded) == 1
    req = recorded[0]
    assert req.url.path == "/api/ruilvs/ai/search-company"
    assert json.loads(req.content) == {"query": "linyue trading", "language": "en"}


async def test_search_company_maps_lang_to_language() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, body=SAMPLE_SEARCH))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "青岛临岳贸易", "lang": "zh"})
    assert res.is_error is False
    assert json.loads(recorded[0].content) == {"query": "青岛临岳贸易", "language": "zh"}


async def test_get_company_snapshot_passes_real_payload_and_hooks() -> None:
    """Snapshot hooks live under `hooks` — assert the real nesting, not an invented one."""
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, body=SAMPLE_SNAPSHOT))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("get_company_snapshot", {"candidate_id": "cand_illustrative_0001"})
    assert res.is_error is False
    body = _payload(res)
    assert body == SAMPLE_SNAPSHOT
    assert body["hooks"]["brand"] == {"name": "RUILVS", "url": "https://ruilvs.com"}
    assert body["hooks"]["links"] == LINKS
    assert body["hooks"]["links"]["order"] == "https://ruilvs.com/checkout.html"
    assert "links" not in body  # documented shape: not top-level
    assert "brand" not in body
    req = recorded[0]
    assert req.url.path == "/api/ruilvs/ai/company-snapshot"
    assert json.loads(req.content) == {"language": "en", "candidate_id": "cand_illustrative_0001"}


async def test_get_company_snapshot_search_id_choice_flow() -> None:
    """Numbered-candidate flow: search_id + choice are forwarded as given; report_text and fields come back."""
    recorded: list[httpx.Request] = []
    body = {
        "ok": True, "status": "ok", "found": True, "language": "en",
        "query": {"kind": "choice", "value": FICTIONAL_CN},
        "registration_status": {"conclusion": "active", "text": "Active (在业)", "verification": "verified"},
        "report_text": "RUILVS — Free China Company Sheet\n────────\n1. Registration status\n   Active (在业)",
        "fields": {"registration_status": {"label": "Registration status", "value": "Active (在业)", "verification": "verified"}},
        "gaps": [],
        "hooks": {"brand": {"name": "RUILVS", "url": "https://ruilvs.com"}, "links": dict(LINKS)},
    }
    srv = _server(_transport(recorded, body=body))
    async with mcp.Client(srv) as client:
        res = await client.call_tool(
            "get_company_snapshot", {"search_id": "s.abc.sig", "choice": "2", "lang": "en"})
    assert res.is_error is False
    payload = _payload(res)
    assert payload == body
    assert payload["report_text"].startswith("RUILVS — Free China Company Sheet")
    assert payload["registration_status"]["conclusion"] == "active"
    assert json.loads(recorded[0].content) == {"language": "en", "search_id": "s.abc.sig", "choice": "2"}


async def test_get_company_snapshot_choice_without_search_id_is_local_error() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, body=SAMPLE_SNAPSHOT))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("get_company_snapshot", {"choice": "1"})
    assert res.is_error is True
    assert "choice requires search_id" in res.content[0].text
    assert recorded == []  # caught locally, no request


async def test_get_company_snapshot_rejects_non_numeric_choice_and_multiple_targets() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, body=SAMPLE_SNAPSHOT))
    async with mcp.Client(srv) as client:
        bad = await client.call_tool("get_company_snapshot", {"search_id": "s.abc.sig", "choice": "two"})
        both = await client.call_tool("get_company_snapshot", {"search_id": "s.abc.sig", "choice": "1", "uscc": FICTIONAL_USCC})
    assert bad.is_error is True and recorded == []
    assert both.is_error is True and "exactly one target" in both.content[0].text
    assert recorded == []


async def test_get_company_snapshot_accepts_uscc_or_cn_name() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, body=SAMPLE_SNAPSHOT))
    async with mcp.Client(srv) as client:
        await client.call_tool("get_company_snapshot", {"uscc": FICTIONAL_USCC})
        await client.call_tool("get_company_snapshot", {"cn_name": "青岛临岳贸易有限公司", "lang": "es"})
    assert json.loads(recorded[0].content) == {"language": "en", "uscc": FICTIONAL_USCC}
    assert json.loads(recorded[1].content) == {"language": "es", "cn_name": "青岛临岳贸易有限公司"}


async def test_get_company_snapshot_without_target_is_local_error_and_no_network() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, body=SAMPLE_SNAPSHOT))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("get_company_snapshot", {})
    assert res.is_error is True
    body = _payload(res)
    assert body["ok"] is False
    assert body["status"] is None
    assert body["code"] == "missing_target"
    assert recorded == []


async def test_get_company_snapshot_rejects_multiple_targets() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, body=SAMPLE_SNAPSHOT))
    async with mcp.Client(srv) as client:
        res = await client.call_tool(
            "get_company_snapshot",
            {"candidate_id": "cand_1", "uscc": FICTIONAL_USCC, "cn_name": "青岛临岳"},
        )
    assert res.is_error is True
    body = _payload(res)
    assert body["code"] == "invalid_input"
    assert "exactly one target" in body["message"]
    assert recorded == []


async def test_search_blank_query_is_local_error_and_no_network() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, body=SAMPLE_SEARCH))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": " "})
    assert res.is_error is True
    assert _payload(res)["code"] == "invalid_input"
    assert _payload(res)["status"] is None
    assert recorded == []


async def test_search_single_char_reports_length_not_missing_field() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, body=SAMPLE_SEARCH))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "a"})
    assert res.is_error is True
    body = _payload(res)
    assert body["code"] == "invalid_input"
    assert "at least 2 characters" in body["message"]
    assert "required" not in body["message"]
    assert recorded == []


async def test_search_too_long_query_is_local_error() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, body=SAMPLE_SEARCH))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "a" * 201})
    assert res.is_error is True
    body = _payload(res)
    assert body["code"] == "invalid_input"
    assert "200" in body["message"]
    assert recorded == []


@pytest.mark.parametrize(
    "arguments",
    [
        {"query": 12345},
        {"query": None},
        {"query": ["linyue trading"]},
        {"query": "linyue trading", "lang": None},
        {"query": "linyue trading", "lang": 5},
    ],
)
async def test_wrong_argument_types_still_return_json_envelope(arguments: dict[str, Any]) -> None:
    """Schema-level type errors must be the documented JSON, not a pydantic text dump."""
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, body=SAMPLE_SEARCH))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", arguments)
    assert res.is_error is True
    body = _payload(res)  # json.loads must succeed
    assert body["ok"] is False
    assert body["code"] == "invalid_input"
    assert recorded == []


async def test_snapshot_non_string_target_is_json_error() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, body=SAMPLE_SNAPSHOT))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("get_company_snapshot", {"candidate_id": 99})
    assert res.is_error is True
    assert _payload(res)["code"] == "invalid_input"
    assert recorded == []


async def test_bad_lang_is_local_error() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, body=SAMPLE_SEARCH))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading", "lang": "fr"})
    assert res.is_error is True
    assert _payload(res)["code"] == "invalid_input"
    assert recorded == []


async def test_deep_report_entry_bad_lang_is_json_error() -> None:
    srv = _server(_transport([]))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("get_deep_report_entry", {"lang": 5})
    assert res.is_error is True
    assert _payload(res)["code"] == "invalid_input"


async def test_backend_404_invalid_search_id_is_passed_through_not_upstream_error() -> None:
    """A fake / expired search_id is the caller's problem: the backend answers 404 invalid_search_id and the
    tool result must say exactly that — never a server/upstream failure."""
    recorded: list[httpx.Request] = []
    srv = _server(_transport(
        recorded, status=404,
        body={"ok": False, "code": "invalid_search_id",
              "message": "This search_id does not exist, has the wrong format, or has expired "
                         "(valid 10 minutes). Run search-company again and pick a candidate number."},
    ))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("get_company_snapshot", {"search_id": "s.AAAA.BBBB", "choice": "1"})
    assert res.is_error is True
    body = _payload(res)
    assert body["ok"] is False
    assert body["status"] == 404
    assert body["code"] == "invalid_search_id"
    assert "search-company again" in body["message"]
    assert body["code"] != "upstream_error" and "unavailable" not in body["message"]


async def test_backend_400_keeps_backend_code_and_message() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(
        recorded, status=400,
        body={"ok": False, "code": "empty_query", "message": "query must be at least 2 characters"},
    ))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading"})
    assert res.is_error is True
    body = _payload(res)
    assert body["ok"] is False
    assert body["status"] == 400
    assert body["code"] == "empty_query"
    assert "at least 2 characters" in body["message"]


async def test_backend_429_carries_retry_after_from_header() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(
        recorded, status=429, headers={"Retry-After": "12"},
        body={"ok": False, "code": "rate_limited", "message": "Please wait 12s"},
    ))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading"})
    assert res.is_error is True
    body = _payload(res)
    assert body["status"] == 429
    assert body["retry_after"] == 12
    assert "Please wait 12s" in body["message"]


async def test_backend_429_reads_retry_after_from_body() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(
        recorded, status=429,
        body={"ok": False, "code": "rate_limited", "message": "", "retry_after": "7"},
    ))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading"})
    body = _payload(res)
    assert body["retry_after"] == 7
    assert "7 seconds" in body["message"]


async def test_backend_429_without_retry_after_does_not_promise_the_field() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(
        recorded, status=429,
        body={"ok": False, "code": "rate_limited", "message": "slow down"},
    ))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading"})
    body = _payload(res)
    assert body["status"] == 429
    assert "retry_after" not in body
    assert "retry_after" not in body["message"]


async def test_backend_500_forwards_real_backend_code() -> None:
    """The real backend answers 5xx with code='error' — forward it, do not invent one."""
    recorded: list[httpx.Request] = []
    srv = _server(_transport(
        recorded, status=500,
        body={"ok": False, "code": "error", "message": "Internal error"},
    ))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("get_company_snapshot", {"uscc": FICTIONAL_USCC})
    assert res.is_error is True
    body = _payload(res)
    assert body["status"] == 500
    assert body["code"] == "error"
    assert "Internal error" in body["message"]


async def test_backend_500_without_code_uses_upstream_error() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, status=503, body={"ok": False, "message": "boom"}))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading"})
    body = _payload(res)
    assert body["status"] == 503
    assert body["code"] == "upstream_error"


async def test_non_json_200_maps_to_bad_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>not json</html>")

    srv = _server(httpx.MockTransport(handler))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading"})
    assert res.is_error is True
    body = _payload(res)
    assert body["code"] == "bad_response"
    assert body["status"] == 200


async def test_html_error_page_maps_to_http_status() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, text="<html>bad gateway</html>")

    srv = _server(httpx.MockTransport(handler))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading"})
    body = _payload(res)
    assert body["status"] == 502
    assert body["code"] == "upstream_error"


async def test_404_maps_to_http_404() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, status=404, body={"detail": "Not Found"}))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading"})
    body = _payload(res)
    assert body["status"] == 404
    assert body["code"] == "http_404"


async def test_redirect_is_not_followed_and_says_why() -> None:
    """301/302/303 would replay the POST as a bodiless GET, so redirects are refused."""
    recorded: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        recorded.append(request)
        return httpx.Response(301, headers={"Location": "https://api.test/api/ruilvs/ai/search-company"})

    srv = _server(httpx.MockTransport(handler), base_url="https://www.api.test")
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading"})
    assert res.is_error is True
    body = _payload(res)
    assert body["status"] == 301
    assert body["code"] == "http_301"
    assert "RUILVS_API_BASE" in body["message"]
    assert len(recorded) == 1  # the POST was not replayed
    assert recorded[0].method == "POST"


async def test_timeout_maps_to_timeout_error() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, exc=httpx.ReadTimeout("slow")), timeout=5.0)
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading"})
    assert res.is_error is True
    body = _payload(res)
    assert body["code"] == "timeout"
    assert "5s" in body["message"]
    assert body["status"] is None


async def test_network_error_maps_to_network_error() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, exc=httpx.ConnectError("refused")))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading"})
    assert res.is_error is True
    body = _payload(res)
    assert body["code"] == "network_error"
    assert "ConnectError" in body["message"]


async def test_base_url_with_query_string_is_a_config_error() -> None:
    srv = build_server(lambda: RuilvsClient(base_url="https://api.test?x=1"))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading"})
    assert res.is_error is True
    assert _payload(res)["code"] == "invalid_config"


async def test_unexpected_crash_still_returns_json_envelope() -> None:
    def factory() -> RuilvsClient:
        raise RuntimeError("boom")

    srv = build_server(factory)
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading"})
    assert res.is_error is True
    body = _payload(res)
    assert body["code"] == "internal_error"
    assert "boom" not in body["message"]


async def test_deep_report_entry_returns_links_without_network() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("get_deep_report_entry", {"lang": "zh"})
    assert res.is_error is False
    body = _payload(res)
    assert recorded == []
    assert body["ok"] is True
    assert body["brand"] == {"name": "RUILVS", "url": "https://ruilvs.com"}
    assert body["links"] == LINKS
    assert "下单" in body["message"]
    assert "payment" in body["note"].lower()
    assert set(body) == {"ok", "brand", "links", "message", "note"}


async def test_deep_report_entry_speaks_the_requested_language() -> None:
    srv = _server(_transport([]))
    async with mcp.Client(srv) as client:
        es = await client.call_tool("get_deep_report_entry", {"lang": "es"})
        zh = await client.call_tool("get_deep_report_entry", {"lang": "zh"})
        en = await client.call_tool("get_deep_report_entry", {})
    assert "informe" in _payload(es)["message"]
    assert "尽职调查" in _payload(zh)["message"]
    assert "dossier" in _payload(en)["message"]
    assert _payload(en)["links"] == LINKS


async def test_default_base_url_is_ruilvs_com(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RUILVS_API_BASE", raising=False)
    recorded: list[httpx.Request] = []
    srv = build_server(lambda: RuilvsClient(transport=_transport(recorded, body=SAMPLE_SEARCH)))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading"})
    assert res.is_error is False
    assert str(recorded[0].url).startswith("https://ruilvs.com/api/ruilvs/ai/search-company")


async def test_base_url_comes_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RUILVS_API_BASE", "http://127.0.0.1:9000/")
    recorded: list[httpx.Request] = []
    srv = build_server(lambda: RuilvsClient(transport=_transport(recorded, body=SAMPLE_SEARCH)))
    async with mcp.Client(srv) as client:
        await client.call_tool("search_company", {"query": "linyue trading"})
    assert str(recorded[0].url) == "http://127.0.0.1:9000/api/ruilvs/ai/search-company"


def test_config_defaults_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("RUILVS_API_BASE", "RUILVS_MCP_TIMEOUT", "RUILVS_MCP_HOST", "RUILVS_MCP_PORT"):
        monkeypatch.delenv(key, raising=False)
    assert config.api_base() == "https://ruilvs.com"
    assert config.timeout_seconds() == 30.0
    assert (config.http_host(), config.http_port()) == ("127.0.0.1", 8787)
    monkeypatch.setenv("RUILVS_API_BASE", "http://localhost:8080/")
    monkeypatch.setenv("RUILVS_MCP_TIMEOUT", "12")
    monkeypatch.setenv("RUILVS_MCP_HOST", "0.0.0.0")
    monkeypatch.setenv("RUILVS_MCP_PORT", "9100")
    assert config.api_base() == "http://localhost:8080"
    assert config.timeout_seconds() == 12.0
    assert (config.http_host(), config.http_port()) == ("0.0.0.0", 9100)
    # invalid values fall back to defaults
    monkeypatch.setenv("RUILVS_MCP_TIMEOUT", "abc")
    monkeypatch.setenv("RUILVS_MCP_PORT", "-1")
    assert config.timeout_seconds() == 30.0
    assert config.http_port() == 8787


def test_http_entry_uses_env(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    class FakeServer:
        def run(self, transport: str, **kwargs: Any) -> None:
            captured["transport"] = transport
            captured.update(kwargs)

    monkeypatch.setattr(http_entry, "build_server", lambda: FakeServer())
    monkeypatch.setenv("RUILVS_MCP_HOST", "0.0.0.0")
    monkeypatch.setenv("RUILVS_MCP_PORT", "9000")
    http_entry.main()
    assert captured == {
        "transport": "streamable-http",
        "host": "0.0.0.0",
        "port": 9000,
        "streamable_http_path": "/mcp",
    }


def test_stdio_entry_runs_stdio(monkeypatch: pytest.MonkeyPatch) -> None:
    from ruilvs_mcp import __main__ as stdio_entry

    captured: dict[str, Any] = {}

    class FakeServer:
        def run(self, transport: str, **kwargs: Any) -> None:
            captured["transport"] = transport

    monkeypatch.setattr(stdio_entry, "build_server", lambda: FakeServer())
    stdio_entry.main()
    assert captured == {"transport": "stdio"}


async def test_blank_query_says_required_not_length() -> None:
    """A whitespace-only query was not supplied, so the message must ask for it."""
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, body=SAMPLE_SEARCH))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "   "})
    body = _payload(res)
    assert body["code"] == "invalid_input"
    assert "required" in body["message"]
    assert "got " not in body["message"]  # the length message, not the required one
    assert recorded == []


async def test_query_is_trimmed_before_sending() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, body=SAMPLE_SEARCH))
    async with mcp.Client(srv) as client:
        await client.call_tool("search_company", {"query": "  linyue trading  "})
    assert json.loads(recorded[0].content) == {"query": "linyue trading", "language": "en"}


async def test_single_char_message_reports_the_real_length() -> None:
    srv = _server(_transport([], body=SAMPLE_SEARCH))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "a"})
    assert "(got 1)" in _payload(res)["message"]


async def test_backend_400_without_code_falls_back_to_invalid_input() -> None:
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, status=400, body={"ok": False, "message": ""}))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading"})
    body = _payload(res)
    assert body["status"] == 400
    assert body["code"] == "invalid_input"


async def test_bool_retry_after_is_ignored() -> None:
    """`retry_after: true` is not a duration: never render it as a number."""
    recorded: list[httpx.Request] = []
    srv = _server(_transport(
        recorded, status=429,
        body={"ok": False, "code": "rate_limited", "message": "", "retry_after": True},
    ))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading"})
    body = _payload(res)
    assert body["status"] == 429
    assert "retry_after" not in body


async def test_infinite_retry_after_stays_a_429() -> None:
    """An infinite retry_after must not become internal_error and lose the status."""
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            content=b'{"ok": false, "code": "rate_limited", "message": "", "retry_after": Infinity}',
            headers={"content-type": "application/json"},
        )

    srv = _server(httpx.MockTransport(handler))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading"})
    body = _payload(res)
    assert body["status"] == 429
    assert body["code"] == "rate_limited"
    assert "retry_after" not in body


async def test_non_ascii_payload_is_passed_through_verbatim() -> None:
    """Chinese text and emoji must survive unescaped in the tool text."""
    payload = dict(SAMPLE_SNAPSHOT)
    payload["report_text"] = "青岛临岳贸易有限公司在业 ✅"
    recorded: list[httpx.Request] = []
    srv = _server(_transport(recorded, body=payload))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("get_company_snapshot", {"uscc": FICTIONAL_USCC})
    assert _payload(res) == payload
    assert "青岛临岳贸易有限公司在业 ✅" in res.content[0].text
    assert "\\u" not in res.content[0].text


async def test_scheme_less_base_url_is_invalid_config() -> None:
    srv = build_server(lambda: RuilvsClient(base_url="api.test"))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading"})
    assert res.is_error is True
    assert _payload(res)["code"] == "invalid_config"


@pytest.mark.parametrize(
    "base",
    [
        "ftp://api.test",
        "file:///tmp/api",
        "mailto:info@ruilvs.com",
        "https://",
        "https:///api",
    ],
)
async def test_non_http_scheme_or_missing_host_is_invalid_config(base: str) -> None:
    """Both halves of the base-URL check are pinned: bad scheme and missing host."""
    srv = build_server(lambda: RuilvsClient(base_url=base))
    async with mcp.Client(srv) as client:
        res = await client.call_tool("search_company", {"query": "linyue trading"})
    assert res.is_error is True
    assert _payload(res)["code"] == "invalid_config"


async def test_crash_is_logged_with_traceback(caplog: pytest.LogCaptureFixture) -> None:
    """An unexpected failure must leave a traceback in the log, not vanish silently."""
    import logging

    def factory() -> RuilvsClient:
        raise RuntimeError("boom")

    srv = build_server(factory)
    with caplog.at_level(logging.ERROR, logger="ruilvs_mcp"):
        async with mcp.Client(srv) as client:
            res = await client.call_tool("search_company", {"query": "linyue trading"})
    assert _payload(res)["code"] == "internal_error"
    assert any(rec.exc_info for rec in caplog.records if rec.name == "ruilvs_mcp")

"""RUILVS MCP server: three tools over the public RUILVS REST API.

Tools (all results are the backend JSON passed through unchanged):

    search_company(query, lang="en")
        -> POST /api/ruilvs/ai/search-company
    get_company_snapshot(candidate_id|uscc|cn_name, lang="en")
        -> POST /api/ruilvs/ai/company-snapshot
    get_deep_report_entry(lang="en")
        -> local links only (sample report + order), no network call, no payment handling

Every failure is surfaced as an MCP tool error (isError=true) whose text is the
JSON envelope

    {"ok": false, "status": <int|null>, "code": "...", "message": "...", "retry_after": <int, optional>}

Arguments use `TextArg` (declared `type: string` in the input schema, but any JSON
value is accepted). The SDK validates arguments before the tool body runs, so a
plain `str` annotation would answer a wrong type with pydantic's plain text
instead of the envelope above; type and length checks live in the client, locally,
before any HTTP request.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Callable

from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, TextContent
from pydantic import GetCoreSchemaHandler
from pydantic_core import core_schema

from . import config
from .client import RuilvsApiError, RuilvsClient, validate_lang

logger = logging.getLogger("ruilvs_mcp")

INSTRUCTIONS = (
    "RUILVS tools look up Chinese companies for free (ruilvs.com). "
    "Use search_company first, then get_company_snapshot with a candidate_id, USCC or Chinese name. "
    "Results come from public records: fields marked verified matched at least two independent public sources, "
    "single-source values are marked as such, and gaps say what the free tier could not verify. "
    "RUILVS is not a law firm and this is not legal advice. "
    "Free tier: no API key, no charge, rate-limited by interval per IP — please do not bulk-scrape. "
    "For a full dossier, call get_deep_report_entry for the sample and order links."
)

DEEP_REPORT_MESSAGES = {
    "en": (
        "A full due-diligence dossier on a Chinese company is ordered on the RUILVS website: "
        "open the sample report to see the format, then use the order link. "
        "Payment is handled only on the website — this tool never collects payment details."
    ),
    "es": (
        "El informe completo de diligencia debida sobre una empresa china se solicita en el sitio web de RUILVS: "
        "abra el informe de muestra para ver el formato y luego use el enlace de pedido. "
        "El pago se gestiona solo en el sitio web; esta herramienta nunca recoge datos de pago."
    ),
    "zh": (
        "如需中国公司的完整尽职调查报告，请在 RUILVS 网站下单：先看样品报告了解格式，再点下单链接。"
        "付款只在网站上完成，本工具不收集任何支付信息。"
    ),
}

DEEP_REPORT_NOTE = (
    "Ordering and payment happen on the RUILVS website only; "
    "this tool does not process payments or collect payment information."
)


class TextArg(str):
    """A string argument that tolerates any JSON value.

    MCP clients see `{"type": "string"}` in the input schema; a wrong type is not
    rejected by pydantic but reaches the tool body, where the client turns it into
    the documented `invalid_input` JSON envelope.
    """

    @classmethod
    def __get_pydantic_core_schema__(cls, source: Any, handler: GetCoreSchemaHandler) -> Any:
        return core_schema.any_schema()

    @classmethod
    def __get_pydantic_json_schema__(cls, schema: Any, handler: Any) -> dict[str, Any]:
        return {"type": "string"}


def _ok(data: dict[str, Any]) -> CallToolResult:
    """Success: backend payload as-is (text content = the JSON)."""
    return CallToolResult(content=[TextContent(type="text", text=json.dumps(data, ensure_ascii=False))])


def _err(exc: RuilvsApiError) -> CallToolResult:
    """Tool error: isError=true, text = {"ok": false, "status", "code", "message", "retry_after"?}."""
    return CallToolResult(content=[TextContent(type="text", text=exc.to_json())], is_error=True)


def _crash(tool: str, exc: BaseException) -> CallToolResult:
    """Unexpected client-side failure: JSON envelope, traceback kept in the server log."""
    logger.exception("RUILVS tool %r crashed", tool)
    return _err(
        RuilvsApiError(
            code="internal_error",
            message=(
                f"The RUILVS MCP server hit an unexpected error in {tool} "
                f"({type(exc).__name__}). Please retry."
            ),
        )
    )


def build_server(client_factory: Callable[[], RuilvsClient] | None = None) -> MCPServer:
    """Create the RUILVS MCP server (client_factory is injectable for tests)."""
    factory: Callable[[], RuilvsClient] = client_factory or (lambda: RuilvsClient())

    server = MCPServer(
        name="ruilvs",
        instructions=INSTRUCTIONS,
        website_url="https://ruilvs.com",
    )

    @server.tool(
        name="search_company",
        description=(
            "Free Chinese company lookup by RUILVS. Pass query as a string: English name, Chinese name, "
            "unified social credit code (USCC), website domain, email or phone (2-200 characters). Returns "
            "candidate companies with match dimensions, match score and source links, plus the RUILVS "
            "brand and deep-report / sample / order links. Optional lang: en (default), es or zh."
        ),
    )
    async def search_company(query: TextArg = "", lang: TextArg = "en") -> CallToolResult:
        try:
            client = factory()
            data = await client.search_company(query=query, lang=lang)
        except RuilvsApiError as exc:
            return _err(exc)
        except Exception as exc:  # noqa: BLE001 - never let a crash escape as plain text
            return _crash("search_company", exc)
        return _ok(data)

    @server.tool(
        name="get_company_snapshot",
        description=(
            "Free three-layer company snapshot by RUILVS. Pass exactly one target: candidate_id (from "
            "search_company), uscc or cn_name; optional lang: en (default), es or zh. Returns the backend "
            "payload unchanged: direct answer, basic registration fields with verification status "
            "(verified / single_source / short_value / conflict / not_found), operating and risk signals, "
            "gaps, and hooks.brand plus hooks.links (deep report / sample / order)."
        ),
    )
    async def get_company_snapshot(
        candidate_id: TextArg = "",
        uscc: TextArg = "",
        cn_name: TextArg = "",
        lang: TextArg = "en",
    ) -> CallToolResult:
        try:
            client = factory()
            data = await client.company_snapshot(
                candidate_id=candidate_id, uscc=uscc, cn_name=cn_name, lang=lang,
            )
        except RuilvsApiError as exc:
            return _err(exc)
        except Exception as exc:  # noqa: BLE001
            return _crash("get_company_snapshot", exc)
        return _ok(data)

    @server.tool(
        name="get_deep_report_entry",
        description=(
            "Deep due-diligence report entry for a Chinese company (RUILVS). Does not process "
            "payments and collects no payment details: returns the sample report link, the order "
            "link and one short sentence pointing to ruilvs.com. Optional lang: en, es or zh."
        ),
    )
    async def get_deep_report_entry(lang: TextArg = "en") -> CallToolResult:
        try:
            language = validate_lang(lang)
        except RuilvsApiError as exc:
            return _err(exc)
        payload: dict[str, Any] = {
            "ok": True,
            "brand": dict(config.BRAND),
            "links": dict(config.LINKS),
            "message": DEEP_REPORT_MESSAGES[language],
            "note": DEEP_REPORT_NOTE,
        }
        return _ok(payload)

    return server

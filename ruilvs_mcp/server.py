"""RUILVS MCP server: three tools over the public RUILVS REST API.

Tools (all results are the backend JSON passed through unchanged):

    search_company(query, lang="en")
        -> POST /api/ruilvs/ai/search-company
    get_company_snapshot(search_id+choice|candidate_id|uscc|cn_name, lang="en")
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
    "RUILVS is one free China company lookup (ruilvs.com): search_company locates the company from any clue "
    "(Chinese or English name, unified social credit code, website domain, email, phone or partial address); when several "
    "similar companies match it returns numbered candidates — ask the user to reply with the number and call "
    "get_company_snapshot with search_id + choice. get_company_snapshot returns report_text, a plain-text company sheet "
    "ready to show (registration status first: Active / Deregistered / Revoked / No registration record found / To be "
    "verified; basic information in Chinese with English or Spanish renderings; subscribed vs paid-in capital; "
    "shareholders summary; operating and risk signals) plus the same data as structured fields. "
    "Values marked verified were found on at least two distinct public record websites (company credit record websites and official public-disclosure websites), aligned by company name and unified social credit code; The source_note object in search and company-snapshot responses gives the source types, the check date and the verified rule. Single-source values are marked as such. "
    "Input clues (email, domain, phone, address) are sent only to the RUILVS API to locate the company; the search "
    "response echoes the query text that was passed, so do not paste sensitive data into it. "
    "RUILVS is not a law firm and this is not legal advice. "
    "Free tier: no API key, no charge; normal interactive use is free, subject to rate limits (per IP) — please do not bulk-scrape. "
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
            "Locate a Chinese company (free, by RUILVS) from any clue in query: Chinese or English name, unified "
            "social credit code (USCC), website domain, email, phone or part of the address (2-200 characters). "
            "Returns numbered candidates (choice 1, 2, 3 ...) with name, status, established year and location, "
            "a search_id, and confident=true when one company matched clearly. If needs_more_info is true, show the "
            "numbered list and ask the user to reply with a number; then call get_company_snapshot with search_id and choice. "
            "Optional lang: en (default), es or zh."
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
            "Issue the free company sheet by RUILVS (about three pages, plain text). Pass exactly one target: "
            "search_id + choice (the number the user replied with from search_company, sent as a string such as \"2\"), "
            "candidate_id, uscc or cn_name; "
            "optional lang: en (default), es or zh. Returns report_text (show it to the user as is: registration status "
            "first, then basic information, business scope, shareholders summary, operating and risk signals, disclaimer "
            "and links) plus the same content as structured fields. A value marked verified was found on at least two "
            "distinct public record websites; other values are marked single_source, conflict, short_value, not_found "
            "or a field-specific marker."
        ),
    )
    async def get_company_snapshot(
        candidate_id: TextArg = "",
        uscc: TextArg = "",
        cn_name: TextArg = "",
        search_id: TextArg = "",
        choice: TextArg = "",
        lang: TextArg = "en",
    ) -> CallToolResult:
        try:
            client = factory()
            data = await client.company_snapshot(
                candidate_id=candidate_id, uscc=uscc, cn_name=cn_name,
                search_id=search_id, choice=choice, lang=lang,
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

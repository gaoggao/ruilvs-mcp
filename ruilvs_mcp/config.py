"""Configuration for the RUILVS MCP server.

Everything is env-driven so the same package works against production
(https://ruilvs.com) or a local backend during development:

    RUILVS_API_BASE      base URL of the RUILVS REST API (default: https://ruilvs.com)
    RUILVS_MCP_TIMEOUT   per-request timeout in seconds (default: 30)
    RUILVS_MCP_HOST      host for the streamable HTTP transport (default: 127.0.0.1)
    RUILVS_MCP_PORT      port for the streamable HTTP transport (default: 8787)
"""

from __future__ import annotations

import os

DEFAULT_API_BASE = "https://ruilvs.com"
DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8787
DEFAULT_HTTP_PATH = "/mcp"

SEARCH_PATH = "/api/ruilvs/ai/search-company"
SNAPSHOT_PATH = "/api/ruilvs/ai/company-snapshot"

SUPPORTED_LANGS = ("en", "es", "zh")

# Brand + outbound links (same values as the RUILVS REST API hooks).
BRAND = {"name": "RUILVS", "url": "https://ruilvs.com"}
CONTACT_EMAIL = "info@ruilvs.com"
LINKS = {
    "deep_report": "https://ruilvs.com/products/pre_cooperation.html",
    "sample_report": "https://ruilvs.com/samples/full-dd-sample-mosaic.pdf",
    "order": "https://ruilvs.com/checkout.html",
}


def api_base() -> str:
    """Base URL of the RUILVS REST API (no trailing slash)."""
    raw = (os.environ.get("RUILVS_API_BASE") or "").strip()
    return (raw or DEFAULT_API_BASE).rstrip("/")


def timeout_seconds() -> float:
    raw = (os.environ.get("RUILVS_MCP_TIMEOUT") or "").strip()
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_TIMEOUT_SECONDS
    return value if value > 0 else DEFAULT_TIMEOUT_SECONDS


def http_host() -> str:
    return (os.environ.get("RUILVS_MCP_HOST") or "").strip() or DEFAULT_HOST


def http_port() -> int:
    raw = (os.environ.get("RUILVS_MCP_PORT") or "").strip()
    try:
        port = int(raw)
    except ValueError:
        return DEFAULT_PORT
    return port if 0 < port < 65536 else DEFAULT_PORT

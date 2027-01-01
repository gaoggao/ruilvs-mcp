# ruilvs-mcp

China Supplier Verification MCP &amp; API for AI Agents — free Chinese company lookup by RUILVS

An MCP (Model Context Protocol) server that exposes three tools for looking up Chinese companies from public records, powered by the free RUILVS REST API at [ruilvs.com](https://ruilvs.com). Works with Claude Desktop, Claude Code and any MCP-capable client (stdio, or self-hosted streamable HTTP).

- **Free** — no API key, no signup, no charge. Normal interactive use only; requests are rate-limited per IP (a few seconds between calls). No bulk scraping.
- **Honest by design** — every field says how it was verified (`verified` = matched in at least two independent public sources, `single_source` = one source, `not_found` = the free tier could not verify it). RUILVS never invents company data.
- **Not a law firm** and nothing here is legal advice.

## Install (30 seconds)

Requires [uv](https://docs.astral.sh/uv/) (which provides `uvx`). Nothing is published to PyPI yet — run straight from this repository:

```bash
uvx --from git+https://github.com/gaoggao/ruilvs-mcp ruilvs-mcp          # stdio (Claude Desktop, etc.)
uvx --from git+https://github.com/gaoggao/ruilvs-mcp ruilvs-mcp-http     # streamable HTTP (self-hosted)
```

## Configure your MCP client (copy & paste)

### Claude Desktop (`claude_desktop_config.json`)

```json
{
  "mcpServers": {
    "ruilvs": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/gaoggao/ruilvs-mcp", "ruilvs-mcp"],
      "env": {
        "RUILVS_API_BASE": "https://ruilvs.com"
      }
    }
  }
}
```

### Any other MCP client (generic stdio entry)

```json
{
  "mcpServers": {
    "ruilvs": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/gaoggao/ruilvs-mcp", "ruilvs-mcp"]
    }
  }
}
```

### Self-hosted streamable HTTP (optional)

Start the server yourself (there is **no hosted RUILVS MCP endpoint** — you run this process):

```bash
uvx --from git+https://github.com/gaoggao/ruilvs-mcp ruilvs-mcp-http
# listens on http://127.0.0.1:8787/mcp by default
```

Then point an MCP client that supports streamable HTTP at `http://127.0.0.1:8787/mcp`.

## Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `RUILVS_API_BASE` | `https://ruilvs.com` | Base URL of the RUILVS REST API. Point it at a local backend (e.g. `http://127.0.0.1:8000`) while developing. |
| `RUILVS_MCP_TIMEOUT` | `30` | Per-request HTTP timeout in seconds. |
| `RUILVS_MCP_HOST` | `127.0.0.1` | Host for the streamable HTTP transport. |
| `RUILVS_MCP_PORT` | `8787` | Port for the streamable HTTP transport (path is `/mcp`). |

## Tools

These tools call only the public RUILVS REST API (`POST /api/ruilvs/ai/search-company` and `POST /api/ruilvs/ai/company-snapshot`) and pass the backend result through unchanged, including the RUILVS brand and the deep-report / sample / order links.

### 1. `search_company`

Find candidate Chinese companies from a name, credit code, domain, email or phone.

| Argument | Type | Required | Description |
| --- | --- | --- | --- |
| `query` | string | yes | English name, Chinese name, unified social credit code (USCC), website domain, email or phone (≥ 2 characters). |
| `lang` | string | no | `en` (default), `es` or `zh`. |

Example response (trimmed):

```json
{
  "ok": true,
  "candidates": [
    {
      "candidate_id": "cand_0001.…",
      "name_cn": "青岛海尔智家有限公司",
      "uscc": "91370200MA3C123456",
      "match_dimensions": ["name", "domain"],
      "match_score": 2,
      "source_count": 2,
      "sources": [{"url": "https://…", "title": "…"}]
    }
  ],
  "brand": {"name": "RUILVS", "url": "https://ruilvs.com"},
  "links": {
    "deep_report": "https://ruilvs.com/products/pre_cooperation.html",
    "sample_report": "https://ruilvs.com/samples/full-dd-sample-mosaic.pdf",
    "order": "https://ruilvs.com/checkout.html"
  }
}
```

### 2. `get_company_snapshot`

Three-layer snapshot: a direct answer, basic registration fields with verification status, operating and risk signals, and the gaps the free tier could not verify.

| Argument | Type | Required | Description |
| --- | --- | --- | --- |
| `candidate_id` | string | one of the three | Token from a previous `search_company` call. |
| `uscc` | string | one of the three | 18-character unified social credit code. |
| `cn_name` | string | one of the three | Chinese company name. |
| `lang` | string | no | `en` (default), `es` or `zh`. |

Example response (trimmed):

```json
{
  "ok": true,
  "status": "ok",
  "direct_answer": "…",
  "basic_snapshot": {
    "identity": {"official_name": "青岛海尔智家有限公司", "identity_confidence": "high"},
    "fields": {
      "uscc": {"value": "91370200MA3C123456", "verification": "verified", "sources": 2},
      "registered_capital": {"value": "", "verification": "not_found", "sources": 0}
    },
    "operations": [{"label": "Website / contact presence", "status": "found"}],
    "risks": [{"label": "Administrative penalties", "status": "checked_zero"}]
  },
  "gaps": ["Registered capital: not verified in the free tier — use the deep report to verify it."],
  "brand": {"name": "RUILVS", "url": "https://ruilvs.com"},
  "links": {"deep_report": "…", "sample_report": "…", "order": "…"}
}
```

### 3. `get_deep_report_entry`

No payment handling and no payment details are collected here — it only returns the sample report link, the order link and one sentence that points to the RUILVS website, where ordering and payment happen.

| Argument | Type | Required | Description |
| --- | --- | --- | --- |
| `lang` | string | no | `en` (default), `es` or `zh`. |

```json
{
  "ok": true,
  "brand": {"name": "RUILVS", "url": "https://ruilvs.com"},
  "links": {
    "deep_report": "https://ruilvs.com/products/pre_cooperation.html",
    "sample_report": "https://ruilvs.com/samples/full-dd-sample-mosaic.pdf",
    "order": "https://ruilvs.com/checkout.html"
  },
  "message": "A full due-diligence dossier on a Chinese company is ordered on the RUILVS website: …",
  "note": "Ordering and payment happen on the RUILVS website only; this tool does not process payments or collect payment information."
}
```

## Errors

Failures come back as MCP tool errors (`isError: true`) whose text is JSON — errors are never swallowed into an empty result:

```json
{"ok": false, "status": 429, "code": "rate_limited", "message": "…", "retry_after": 12}
```

| `code` | When |
| --- | --- |
| `missing_target` | `get_company_snapshot` was called without `candidate_id`, `uscc` or `cn_name` — caught locally before any request (`status: null`). |
| `invalid_input` (local) | Empty/too-short `query`, unsupported `lang` — caught locally before any request (`status: null`). |
| `rate_limited` | HTTP 429 from the API — wait `retry_after` seconds before retrying. |
| `invalid_input` (HTTP 400) | The API rejected the request — the backend message says which field. |
| `upstream_error` | HTTP 5xx — retry later. |
| `timeout` | No answer within `RUILVS_MCP_TIMEOUT` seconds (default 30). |
| `network_error` | Could not reach the API (DNS, TLS, connection refused). |
| `bad_response` | The API returned something that is not JSON. |

## Free tier rules

- Free, no API key, no signup. Normal interactive use is unlimited in count but rate-limited by interval per IP.
- Do not batch-scrape or fan out automated bulk queries — the API answers 429 with `retry_after` if you go too fast.
- The free tier says what it could not verify (see `gaps`); if a field is `not_found`, that means it was not confirmed from public sources at the free tier — not that it does not exist.

## Developing & tests

```bash
uv run --with pytest --with pytest-asyncio pytest -q
# or inside a venv: pip install -e . && pytest -q
```

All HTTP is mocked (`httpx.MockTransport`): the tests never hit production and never consume search quota.

## License

MIT — see [LICENSE](LICENSE).

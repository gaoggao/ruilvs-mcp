# ruilvs-mcp

China Supplier Verification MCP &amp; API for AI Agents — free Chinese company lookup by RUILVS

An MCP (Model Context Protocol) server that exposes three tools for looking up Chinese companies from public records, powered by the free RUILVS REST API at [ruilvs.com](https://ruilvs.com). Works with Claude Desktop, Claude Code and any MCP-capable client (stdio, or self-hosted streamable HTTP). It is a thin client: no matching or snapshot logic is duplicated here, the backend response is passed through unchanged.

- **Free** — no API key, no signup, no charge. Normal interactive use only: the API is rate-limited per IP by interval (15 seconds between search calls, 5 seconds between snapshot calls). No bulk scraping.
- **Honest by design** — every field says how it was verified (`verified` = matched in at least two independent public sources, `single_source` = one source, `not_found` = the free tier could not verify it, `short_value` = matched but the value was too short to be conclusive, `conflict` = sources disagreed). RUILVS never invents company data.
- **Not a law firm** and nothing here is legal advice.

## Install (30 seconds)

Requires [uv](https://docs.astral.sh/uv/) (which provides `uvx`) and Python 3.11+. Nothing is published to PyPI yet — run straight from this repository:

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

The default bind address is `127.0.0.1` on purpose: the MCP SDK's DNS-rebinding protection is only enabled for loopback hosts. If you bind `RUILVS_MCP_HOST=0.0.0.0`, the endpoint has **no authentication** and any client that can reach the port can call the tools.

## Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `RUILVS_API_BASE` | `https://ruilvs.com` | Base URL of the RUILVS REST API: an absolute `http(s)` URL with a host and no query string or fragment. Point it at a local backend (e.g. `http://127.0.0.1:8000`) while developing. Redirects are **not** followed (a 301/302/303 would resend the POST as a bodiless GET), so give the final URL — `https://ruilvs.com`, not `https://www.ruilvs.com`. |
| `RUILVS_MCP_TIMEOUT` | `30` | Per-phase HTTP timeout in seconds (connect / read / write / pool, as in `httpx` — not a wall-clock cap on the whole call). |
| `RUILVS_MCP_HOST` | `127.0.0.1` | Host for the streamable HTTP transport. |
| `RUILVS_MCP_PORT` | `8787` | Port for the streamable HTTP transport (path is `/mcp`). |

## Tools

These tools call only the public RUILVS REST API (`POST /api/ruilvs/ai/search-company` and `POST /api/ruilvs/ai/company-snapshot`) and pass the backend result through unchanged, including the RUILVS brand and the deep-report / sample / order links.

### 1. `search_company`

Find candidate Chinese companies from a name, credit code, domain, email or phone.

| Argument | Type | Required | Description |
| --- | --- | --- | --- |
| `query` | string | yes | English name, Chinese name, unified social credit code (USCC), website domain, email or phone (2–200 characters). |
| `lang` | string | no | `en` (default), `es` or `zh`. |

Example response (trimmed). `brand` and `links` sit at the **top level** for search:

```json
{
  "ok": true,
  "status": "ok",
  "language": "en",
  "query": "haier",
  "candidates": [
    {
      "candidate_id": "cand_0001.…",
      "name_cn": "青岛海尔智家有限公司",
      "name_en": "",
      "uscc": "91370200MA3C123456",
      "status": "在业",
      "established_year": "1984",
      "match_dimensions": ["name", "domain"],
      "match_score": 2,
      "weak_dimensions": ["domain"],
      "source_count": 2,
      "sources": [{"title": "…", "url": "https://…", "date": ""}]
    }
  ],
  "needs_more_info": false,
  "hint": "",
  "powered_by": "RUILVS",
  "brand": {"name": "RUILVS", "url": "https://ruilvs.com"},
  "links": {
    "deep_report": "https://ruilvs.com/products/pre_cooperation.html",
    "sample_report": "https://ruilvs.com/samples/full-dd-sample-mosaic.pdf",
    "order": "https://ruilvs.com/checkout.html"
  },
  "weak_signal_note": "…",
  "disclaimer": "…",
  "data_as_of": "2027-01-01",
  "chain_calls": {"primary_calls": 1, "fallback_calls": 0, "fallback_reason": ""},
  "cached": false
}
```

### 2. `get_company_snapshot`

Issues the free company sheet (plain text, about three pages): registration status first (Active / Deregistered / Revoked / No registration record found / To be verified), basic registration fields in Chinese with English or Spanish renderings, subscribed vs paid-in capital, business scope, shareholders summary, operating and risk signals, disclaimer and links — plus the same data as structured `fields` with verification status.

| Argument | Type | Required | Description |
| --- | --- | --- | --- |
| `search_id` + `choice` | string | exactly one of the four | The number the user replied with from a previous `search_company` call (e.g. `2`), plus its `search_id`. |
| `uscc` | string | exactly one of the three | 18-character unified social credit code. |
| `cn_name` | string | exactly one of the four | Chinese company name. |
| `candidate_id` | string | exactly one of the four | Token from a previous `search_company` call. |
| `lang` | string | no | `en` (default), `es` or `zh`. |

Pass exactly one target (the pair `search_id` + `choice` counts as one). Passing several is rejected locally with `invalid_input` before any request (the backend would otherwise mix them silently: an explicit `uscc` wins and the `candidate_id` token only fills the gaps, and when no `uscc` is given the snapshot resolver prefers `cn_name`).

Example response (trimmed). For snapshots the hooks are nested under **`hooks`** — `hooks.brand` and `hooks.links`, there is no top-level `brand`/`links`:

```json
{
  "ok": true,
  "status": "ok",
  "found": true,
  "language": "en",
  "query": {"kind": "uscc", "value": "91370200MA3C123456"},
  "direct_answer": "…",
  "basic_snapshot": {
    "identity": {
      "official_name": "青岛海尔智家有限公司",
      "identity_confidence": "high",
      "identity_reason": "…"
    },
    "fields": {
      "uscc": {"value": "91370200MA3C123456", "verification": "verified", "sources": 2, "label": "Unified social credit code"},
      "registered_capital": {"value": "", "verification": "not_found", "sources": 0, "label": "Registered capital"}
    },
    "operations": [{"label": "Website / contact presence", "status": "found", "value": "", "source_url": "", "source_date": "", "note": ""}],
    "risks": [{"label": "Administrative penalties", "status": "checked_zero", "value": "", "source_url": "", "source_date": "", "note": ""}]
  },
  "gaps": ["Registered capital: Not verified in the free tier — an in-depth report is recommended for review."],
  "hooks": {
    "powered_by": "RUILVS",
    "brand": {"name": "RUILVS", "url": "https://ruilvs.com"},
    "links": {
      "deep_report": "https://ruilvs.com/products/pre_cooperation.html",
      "sample_report": "https://ruilvs.com/samples/full-dd-sample-mosaic.pdf",
      "order": "https://ruilvs.com/checkout.html"
    },
    "boundary": "…",
    "error_policy": "…",
    "disclaimer": "…"
  },
  "data_as_of": "2027-01-01",
  "chain_calls": {"primary_calls": 1, "fallback_calls": 0, "fallback_reason": ""},
  "cached": false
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

Failures come back as MCP tool errors (`isError: true`) whose text is always the JSON envelope below — argument type or length mistakes included, never a plain-text validation dump and never an empty result:

```json
{"ok": false, "status": 429, "code": "rate_limited", "message": "…", "retry_after": 12}
```

`status` is `null` for errors caught locally (no request was made). `retry_after` (seconds) is present only when the API actually supplied it.

| `code` | `status` | When |
| --- | --- | --- |
| `missing_target` | `null` | `get_company_snapshot` without `search_id`+`choice`, `candidate_id`, `uscc` or `cn_name` — caught locally. |
| `invalid_input` | `null` | Local check failed: blank or single-character `query`, `query` over 200 characters, several targets at once, non-string argument, unsupported `lang`. No request is made. |
| `invalid_config` | `null` | `RUILVS_API_BASE` is not an absolute `http(s)` URL with a host, or it contains `?` or `#`. |
| `rate_limited` | `429` | The API asked you to slow down — wait `retry_after` seconds when present. |
| `empty_query`, `invalid_candidate_id`, `invalid_search_id`, `invalid_choice`, `ambiguous` (with numbered `candidates`), `missing_target`, `invalid_input` | `400` | The API rejected the request. The `code` and `message` are whatever the backend returned (`invalid_input` at 400 means a value was too long or of the wrong type). The backend never rejects `lang`: it silently falls back to `en`, while this MCP server rejects an unsupported `lang` locally instead. |
| `error` | `5xx` | The backend failed. It answers 5xx with `code: "error"`; `upstream_error` is used only when a proxy returns 5xx without a JSON `code`. Retry later. |
| `http_<status>` | other | Any other unexpected status (e.g. `http_404`, `http_405`), with the backend message when there is one. |
| `timeout` | `null` | No answer within `RUILVS_MCP_TIMEOUT` (per connect/read/write/pool phase, default 30s). |
| `network_error` | `null` | Could not reach the API (DNS, TLS, connection refused). |
| `bad_response` | `200` | The API answered 200 with something that is not a JSON object. |
| `internal_error` | `null` | Unexpected client-side failure in the MCP server itself. |

## Free tier rules

- Free, no API key, no signup. Normal interactive use is unlimited in count but rate-limited by interval per IP: 15 seconds between searches, 5 seconds between snapshots.
- Do not batch-scrape or fan out automated bulk queries — the API answers 429 (with `retry_after` when available) if you go too fast.
- The free tier says what it could not verify (see `gaps`); if a field is `not_found`, that means it was not confirmed from public sources at the free tier — not that it does not exist.

## Developing & tests

```bash
pip install -e ".[dev]" && pytest -q
# or without a checkout: uv run --with pytest --with pytest-asyncio pytest -q
```

The `dev` extra is declared in `pyproject.toml` (`pytest>=8`, `pytest-asyncio>=0.24`), so a fresh clone and `pip install -e ".[dev]"` is enough — no undeclared test plugins.

All HTTP is mocked (`httpx.MockTransport`): the tests never hit production and never consume search quota. The payload fixtures mirror the real backend shape (search: top-level `brand`/`links`; snapshot: nested `hooks`), and that difference is asserted so the passthrough test cannot pass on an invented structure.

## License

MIT — see [LICENSE](LICENSE).

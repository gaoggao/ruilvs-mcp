# ruilvs-mcp

China Supplier Verification MCP & API for AI Agents — free Chinese company lookup by RUILVS

An MCP (Model Context Protocol) server that exposes three tools for looking up Chinese companies from public records, powered by the free RUILVS REST API at [ruilvs.com](https://ruilvs.com). Works with Claude Desktop, Claude Code and any MCP-capable client (stdio, or self-hosted streamable HTTP). It is a thin client: no matching or snapshot logic is duplicated here, the backend response is passed through unchanged.

- **Free** — no API key, no signup, no charge. Normal interactive use is free, subject to rate limits: the API is rate-limited per IP by interval (15 seconds between search calls, 5 seconds between snapshot calls). No bulk scraping.
- **Honest by design** — every field says how it was verified (`verified` = the same value was found on at least two distinct public record websites (company credit record websites and official public-disclosure websites), with records aligned by company name and unified social credit code, `single_source` = found on one, `conflict` = the public records disagreed, `short_value` = matched but the value is too short to be conclusive, `not_found` = the free tier could not confirm it). RUILVS never invents company data.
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

The server binds to `127.0.0.1` by default so that only programs on your own machine can reach it. The streamable HTTP transport has no authentication of its own, so exposing it on a public interface (`RUILVS_MCP_HOST=0.0.0.0`) is not recommended: anyone who can reach the port could call the tools from your IP. If you need remote access, put the server behind a reverse proxy that adds authentication and transport encryption. See [SECURITY.md](SECURITY.md).

## Testing from ChatGPT / OpenAI (and other hosted assistants)

This package runs on your machine as a local stdio process, or as a self-hosted HTTP server you start yourself. Hosted assistants such as the ChatGPT web app cannot install a local MCP server, and there is no hosted RUILVS MCP endpoint to connect to.

To evaluate the same two lookups from a hosted assistant, use the public REST API that the MCP tools call — no key and no signup are needed:

| What the MCP tool does | Equivalent REST call |
| --- | --- |
| `search_company(query, lang)` | `POST https://ruilvs.com/api/ruilvs/ai/search-company` with `{"query": "<name, USCC, domain, email or phone>", "language": "en"}` |
| `get_company_snapshot(search_id, choice)` | `POST https://ruilvs.com/api/ruilvs/ai/company-snapshot` with `{"search_id": "<search_id from the search>", "choice": "1", "language": "en"}` |
| `get_deep_report_entry(lang)` | No request: it only returns the sample report link and the order link on ruilvs.com. |

Both endpoints accept JSON bodies, return JSON, and are rate-limited as described under [Free tier rules](#free-tier-rules). The request body field is named `language` (not `lang`, the name of the MCP tool argument); an unknown field such as `lang` is ignored and the response comes back in English. The field reference below documents the response shapes.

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
| `query` | string | yes | English name, Chinese name, unified social credit code (USCC), website domain, email, phone or part of the address (2–200 characters). |
| `lang` | string | no | `en` (default), `es` or `zh`. |

The response lists numbered `candidates` (each with a `choice` number and a `candidate_id`), a `search_id`, `confident` (one company matched clearly) and `needs_more_info` (several similar companies matched — show the list and ask which one).

Illustrative example (excerpt) — the company, the credit code and the identifiers below are fictional and only show the response shape. `source_count` is the number of public record pages a candidate was matched on (the page list itself is not part of the response); a few other fields may be present in a real response.

```json
{
  "ok": true,
  "status": "ok",
  "language": "en",
  "query": "linyue trading",
  "search_id": "s.illustrative-search-id",
  "candidates": [
    {
      "choice": 1,
      "candidate_id": "cand_illustrative_0001",
      "name_cn": "青岛临岳贸易有限公司",
      "name_en": "Qingdao Linyue Trading Co., Ltd.",
      "uscc": "91370202MA3LY0000X",
      "status": "在业",
      "established_year": "2016",
      "location": "Qingdao, Shandong",
      "match_dimensions": ["name"],
      "match_score": 1,
      "weak_dimensions": [],
      "source_count": 2
    }
  ],
  "confident": true,
  "needs_more_info": false,
  "hint": "",
  "powered_by": "RUILVS",
  "brand": {"name": "RUILVS", "url": "https://ruilvs.com"},
  "links": {
    "deep_report": "https://ruilvs.com/products/pre_cooperation.html",
    "sample_report": "https://ruilvs.com/samples/full-dd-sample-mosaic.pdf",
    "order": "https://ruilvs.com/checkout.html"
  },
  "disclaimer": "…",
  "source_note": {"basis": "public data only", "source_types": ["company credit record websites", "official public-disclosure websites"], "source_count": 2, "checked_on": "2027-01-02", "matched_on": ["company name", "unified social credit code"], "verified_rule": "A value is marked verified only when the same value is found on at least two distinct sources.", "note": "Public data only: company credit record websites and official public-disclosure websites. Every field is matched by company name and unified social credit code, and is marked verified only when the same value is found on at least two distinct sources. Sources checked: 2. Checked on: 2027-01-02."},
  "data_as_of": "2027-01-02",
  "cached": false
}
```

### 2. `get_company_snapshot`

Returns the free company sheet (plain text, about three pages): registration status first (Active / Deregistered / Revoked / No registration record found / To be verified), basic registration fields in Chinese with English or Spanish renderings, subscribed vs paid-in capital, business scope, shareholders summary, operating and risk signals, disclaimer and links — plus the same data as structured `fields` with verification status.

| Argument | Type | Required | Description |
| --- | --- | --- | --- |
| `search_id` + `choice` | string | one of the four targets | The pair from a previous `search_company` call: its `search_id`, and `choice` as a string holding the number the user replied with (e.g. `"2"`). `search_company` returns `choice` as an integer; send it back as a string. |
| `uscc` | string | one of the four targets | 18-character unified social credit code. |
| `cn_name` | string | one of the four targets | Chinese company name. |
| `candidate_id` | string | one of the four targets | Identifier of a candidate from a previous `search_company` call. |
| `lang` | string | no | `en` (default), `es` or `zh`. |

Pass exactly one target (the pair `search_id` + `choice` counts as one). Passing several is rejected locally with `invalid_input` before any request, so the target is never ambiguous. `search_id` on its own (without `choice`) is also accepted and forwarded as given.

Illustrative example (excerpt — same fictional company as above). For snapshots the links are nested under **`hooks`** (`hooks.brand` and `hooks.links`); there is no top-level `brand`/`links`.

```json
{
  "ok": true,
  "status": "ok",
  "found": true,
  "language": "en",
  "query": {"kind": "choice", "value": "青岛临岳贸易有限公司"},
  "registration_status": {
    "conclusion": "active",
    "text": "Active (在业)",
    "raw": "在业",
    "verification": "verified",
    "reason": ""
  },
  "report_text": "RUILVS — Free China Company Sheet\n────────────────────────────\n\n1. Registration status\n   Active (在业)\n\n2. Basic information\n   Company name: 青岛临岳贸易有限公司\n       Qingdao Linyue Trading Co., Ltd.\n   …",
  "fields": {
    "registration_status": {"label": "Registration status", "value": "Active (在业)", "verification": "verified", "conclusion": "active", "raw": "在业", "reason": ""},
    "name_cn": {"label": "Company name", "value": "青岛临岳贸易有限公司", "verification": "verified"},
    "uscc": {"label": "Unified social credit code", "value": "91370202MA3LY0000X", "verification": "single_source"},
    "established": {"label": "Established", "value": "2016-05-18", "verification": "verified"},
    "capital_subscribed": {"label": "Registered capital (subscribed)", "value": "", "verification": "not_found"}
  },
  "gaps": ["capital_subscribed", "capital_paid"],
  "hooks": {
    "powered_by": "RUILVS",
    "brand": {"name": "RUILVS", "url": "https://ruilvs.com"},
    "links": {
      "deep_report": "https://ruilvs.com/products/pre_cooperation.html",
      "sample_report": "https://ruilvs.com/samples/full-dd-sample-mosaic.pdf",
      "order": "https://ruilvs.com/checkout.html",
      "site": "https://ruilvs.com"
    },
    "boundary": "…",
    "error_policy": "…",
    "disclaimer": "…"
  },
  "data_as_of": "2027-01-02",
  "source_note": {"basis": "public data only", "source_types": ["company credit record websites", "official public-disclosure websites"], "checked_on": "2027-01-02", "matched_on": ["company name", "unified social credit code"], "verified_rule": "A value is marked verified only when the same value is found on at least two distinct sources.", "note": "Public data only: company credit record websites and official public-disclosure websites. Every field is matched by company name and unified social credit code, and is marked verified only when the same value is found on at least two distinct sources. Checked on: 2027-01-02."},
  "cached": false
}
```

A value marked `verified` was found on at least two distinct public record websites (company credit record websites and official public-disclosure websites); records are aligned by company name and unified social credit code, and the `source_note` object in search and company-snapshot responses states the source types, the check date and the rule (plus the number of sources checked where the backend has a reliable figure). Other values are marked `single_source`, `conflict`, `short_value` or `not_found` (see *Honest by design* above), or carry a field-specific marker. `gaps` lists the field names the free tier could not confirm. The response may also carry additional fields; this MCP server returns all of them unchanged.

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
| `invalid_input` | `null` | Local check failed: blank or single-character `query`, `query` over 200 characters, several targets at once, `choice` without `search_id`, a non-numeric `choice`, an over-length target value, a non-string argument, an unsupported `lang`. No request is made. |
| `invalid_config` | `null` | `RUILVS_API_BASE` is not an absolute `http(s)` URL with a host, or it contains `?` or `#`. |
| `rate_limited` | `429` | The API asked you to slow down — wait `retry_after` seconds when present. |
| `invalid_search_id` | `404` | The `search_id` does not exist, has the wrong format, or has expired (valid 10 minutes) — run `search_company` again and pick a candidate number. This is not a server failure: do not retry the same call. An overlong `search_id` is stopped earlier as 400 `invalid_input`. |
| `empty_query`, `invalid_candidate_id`, `invalid_choice`, `ambiguous` (with numbered `candidates`), `missing_target`, `invalid_input` | `400` | The API rejected the request. The `code` and `message` are whatever the backend returned (`invalid_input` at 400 means a value was too long or of the wrong type — including a `search_id` longer than 8 192 characters, which is rejected before the 404 check). This MCP server rejects an unsupported `lang` locally instead. |
| `error` | `5xx` | The backend failed. It answers 5xx with `code: "error"`; `upstream_error` is used only when a proxy returns 5xx without a JSON `code`. Retry later. |
| `http_<status>` | other | Any other unexpected status (e.g. `http_404`, `http_405`), with the backend message when there is one. |
| `timeout` | `null` | No answer within `RUILVS_MCP_TIMEOUT` (per connect/read/write/pool phase, default 30s). |
| `network_error` | `null` | Could not reach the API (DNS, TLS, connection refused). |
| `bad_response` | `200` | The API answered 200 with something that is not a JSON object. |
| `internal_error` | `null` | Unexpected client-side failure in the MCP server itself. |

## Free tier rules

- Free, no API key, no signup. Normal interactive use is free, subject to rate limits: 15 seconds between searches, 5 seconds between snapshots, enforced per IP.
- Do not batch-scrape or fan out automated bulk queries — the API answers 429 (with `retry_after` when available) if you go too fast.
- The free tier says what it could not verify (see `gaps`); if a field is `not_found`, that means it was not confirmed from public records at the free tier — not that it does not exist.

## Developing & tests

```bash
pip install -e ".[dev]" && pytest -q
# or without a checkout: uv run --with pytest --with pytest-asyncio pytest -q
```

The `dev` extra is declared in `pyproject.toml` (`pytest>=8`, `pytest-asyncio>=0.24`), so a fresh clone and `pip install -e ".[dev]"` is enough — no undeclared test plugins.

All HTTP is mocked (`httpx.MockTransport`): the tests never hit production and never consume search quota. The payload fixtures follow the real backend shape (search: top-level `brand`/`links`; snapshot: nested `hooks`), and that difference is asserted so the passthrough test cannot pass on an invented structure. All company names, credit codes and identifiers in the fixtures are fictional.

## Security

The server makes outbound requests only to `RUILVS_API_BASE`, does not log query text, and collects no payment details. Report a vulnerability privately as described in [SECURITY.md](SECURITY.md).

## License

MIT — see [LICENSE](LICENSE).

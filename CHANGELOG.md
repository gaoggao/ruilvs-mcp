# Changelog

All notable changes to this project are documented in this file. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.1.1] - 2027-01-02

Documentation and packaging cleanup, plus the numbered-candidate flow that was merged on the same day.

### Changed

- README examples now show the current response shapes: `search_company` returns `search_id`,
  `confident`, `needs_more_info` and numbered `candidates` with a `choice`; `get_company_snapshot`
  returns `registration_status`, `report_text`, `fields`, `gaps` and `hooks`.
- All example data is fictional and marked as an illustrative example; the sample `sources` list is
  omitted from the README (only `source_count` is shown).
- Wording on verification: `verified` means the same value was found on at least two distinct public
  record websites. The documented set of verification statuses now matches the API
  (`verified`, `single_source`, `conflict`, `short_value`, `not_found`).
- Free-tier wording: normal interactive use is free, subject to rate limits.
- The self-hosted HTTP section explains the default loopback binding and why exposing the endpoint
  without authentication is not recommended.
- Parameter table states that `choice` is sent as a string (for example `"2"`), and the server's tool
  description says the same.

### Added

- `get_company_snapshot` accepts `search_id` + `choice` (the number the user replied with from a
  `search_company` call), so a multi-candidate search can be followed up without copying a credit code.
- A section on testing the same lookups from hosted assistants such as ChatGPT through the public
  REST API (there is no hosted MCP endpoint).
- `SECURITY.md`, project URLs, keywords and trove classifiers in `pyproject.toml`.

## [0.1.0] - 2027-01-01

First public release.

### Added

- MCP server with three tools: `search_company`, `get_company_snapshot` and `get_deep_report_entry`.
- stdio entry point (`ruilvs-mcp`) and self-hosted streamable HTTP entry point (`ruilvs-mcp-http`).
- Local argument validation with a JSON error envelope for every failure.
- Test suite with mocked HTTP.

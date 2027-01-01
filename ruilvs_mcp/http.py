"""Streamable HTTP entry point: `ruilvs-mcp-http`.

Self-hosted by the user: listens on RUILVS_MCP_HOST:RUILVS_MCP_PORT (default
127.0.0.1:8787) at path /mcp. There is no hosted RUILVS MCP endpoint.
"""

from __future__ import annotations

from . import config
from .server import build_server


def main() -> None:
    build_server().run(
        "streamable-http",
        host=config.http_host(),
        port=config.http_port(),
        streamable_http_path=config.DEFAULT_HTTP_PATH,
    )


if __name__ == "__main__":
    main()

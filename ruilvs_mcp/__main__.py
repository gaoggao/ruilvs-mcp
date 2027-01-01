"""stdio entry point: `ruilvs-mcp` (or `python -m ruilvs_mcp`)."""

from __future__ import annotations

from .server import build_server


def main() -> None:
    build_server().run("stdio")


if __name__ == "__main__":
    main()

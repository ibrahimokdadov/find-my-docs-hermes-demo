#!/usr/bin/env python3
"""Find My Docs MCP server."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

try:
    from mcp.server.fastmcp import FastMCP
except ImportError as exc:  # pragma: no cover
    raise SystemExit(
        "Find My Docs MCP server requires the Hermes venv with mcp installed. "
        "Run with ~/.hermes/hermes-agent/venv/bin/python."
    ) from exc

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import doc_backend  # noqa: E402

mcp = FastMCP(
    "find_my_docs",
    instructions=(
        "Permissioned document recovery across approved local roots, Google "
        "Drive Desktop, and optional Google Drive metadata. Return cited answer "
        "packets, not uncited summaries."
    ),
)


def as_json(value: Any) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False)


@mcp.tool()
def configure_roots(add_roots: list[str] | None = None, set_roots: list[str] | None = None) -> str:
    """Add or replace approved local search roots.

    Args:
        add_roots: Roots to add to the allowlist.
        set_roots: If provided, replace the allowlist with these roots.
    """
    return as_json(doc_backend.configure_roots(add_roots=add_roots, set_roots=set_roots))


@mcp.tool()
def index_docs(max_files: int = 1000, roots: list[str] | None = None) -> str:
    """Index approved local roots into the Find My Docs SQLite/FTS index."""
    return as_json(doc_backend.index_roots(max_files=max_files, roots_override=roots))


@mcp.tool()
def find_docs(query: str, max_results: int = 5, include_drive: bool = True) -> str:
    """Find documents matching a fuzzy request.

    Searches the local FTS index and optionally Google Drive metadata. Use this
    first for natural language requests like "find the contract with the
    cancellation clause".
    """
    return as_json(doc_backend.search_all(query, max_results=max_results, include_drive=include_drive))


@mcp.tool()
def quote_doc(doc_id: int | None = None, path: str | None = None, query: str = "") -> str:
    """Quote the best passage from a document by indexed doc_id or direct path."""
    return as_json(doc_backend.quote_doc(doc_id=doc_id, path=path, query=query))


@mcp.tool()
def make_packet(query: str, max_results: int = 5) -> str:
    """Return a compact packet of the top files, snippets, paths, and confidence."""
    return as_json(doc_backend.make_packet(query, max_results=max_results))


@mcp.tool()
def draft_reply(query: str, recipient_context: str = "", max_results: int = 3) -> str:
    """Draft a short reply citing the best matching document."""
    return as_json(doc_backend.draft_reply(query, recipient_context=recipient_context, max_results=max_results))


if __name__ == "__main__":
    mcp.run()

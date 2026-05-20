---
name: find-my-docs
description: Use when the user asks Hermes to find, quote, cite, open, package, or act on documents across Google Drive, Drive Desktop, and approved local folders. Combines a Hermes instruction skill with a local MCP/search backend.
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [documents, search, drive, local-files, mcp, retrieval, productivity]
    related_skills: [google-workspace, ocr-and-documents, native-mcp]
---

# Find My Docs

## Overview

Find My Docs is a document-recovery operator for Hermes. The goal is not to
return a pile of maybe-files. The goal is to find the exact source, quote the
exact passage, explain why it matched, and prepare the next action.

Use this skill with the local MCP server `find_my_docs` when available. The MCP
server indexes approved local roots, Google Drive Desktop folders, and optional
Google Drive metadata. It exposes tools such as `find_docs`, `quote_doc`,
`make_packet`, `draft_reply`, and `index_docs`.

## When to Use

Use this skill when the user asks things like:

- "find the contract where we promised 30-day cancellation"
- "where is the latest client proposal?"
- "quote the clause about termination"
- "find the source for this claim in my docs"
- "make a packet of the right files for this client"
- "search Drive and my local drive"
- "draft a reply with the right document attached"

Do not use this skill for general web search, broad research, email search, or
documents outside the configured allowlist unless the user explicitly adds a new
approved root.

## Safety Rules

1. Only search configured roots. Never crawl the entire machine by default.
2. Preserve permissions: if a file is outside the allowlist, do not inspect it.
3. Return citations with path or Drive metadata, snippet, section/page if known,
   and confidence. If confidence is low, say so.
4. Never invent a quote. If the exact passage is not found, return candidates and
   ask for a narrower clue.
5. For actions like sending email, attaching a file, or updating a doc, draft the
   action first and wait for approval.

## Preferred Flow

1. Use `mcp_find_my_docs_find_docs` for the user's natural-language request.
2. If the user asks for proof, use `mcp_find_my_docs_quote_doc` on the best
   result.
3. If multiple files are needed, use `mcp_find_my_docs_make_packet`.
4. If the user needs a response, use `mcp_find_my_docs_draft_reply`.
5. If results are stale or missing, use `mcp_find_my_docs_index_docs` with the
   approved roots.

## Manual Commands

Set or inspect config:

```bash
python3 ~/.hermes/skills/productivity/find-my-docs/scripts/doc_backend.py config --show
python3 ~/.hermes/skills/productivity/find-my-docs/scripts/doc_backend.py config --add-root ~/Documents --add-root ~/Downloads
```

Index approved roots:

```bash
python3 ~/.hermes/skills/productivity/find-my-docs/scripts/doc_backend.py index --max-files 2000
```

Search:

```bash
python3 ~/.hermes/skills/productivity/find-my-docs/scripts/doc_backend.py search "30-day cancellation window" --max-results 5
```

Quote:

```bash
python3 ~/.hermes/skills/productivity/find-my-docs/scripts/doc_backend.py quote --doc-id 12 --query "30-day cancellation"
```

Run MCP server directly:

```bash
~/.hermes/hermes-agent/venv/bin/python ~/.hermes/skills/productivity/find-my-docs/scripts/mcp_server.py
```

## MCP Tools

The server name should be `find_my_docs`, so Hermes tool names are expected to be:

- `mcp_find_my_docs_index_docs`
- `mcp_find_my_docs_find_docs`
- `mcp_find_my_docs_quote_doc`
- `mcp_find_my_docs_make_packet`
- `mcp_find_my_docs_draft_reply`
- `mcp_find_my_docs_configure_roots`

## Output Style

Prefer compact, evidence-first responses:

```text
Found it: client-master-service-agreement.pdf
Why: exact match for "30 days written notice" on page 12.
Source: ~/Downloads/client-contracts/client-master-service-agreement.pdf
Quote: "Client may cancel with 30 days written notice before the renewal date."
Next action: I drafted a short reply citing the clause.
```

## Common Pitfalls

1. Treating this as generic RAG. The product is the answer packet and action,
   not the vector search.
2. Searching too broadly. Keep roots explicit and user-approved.
3. Returning uncited summaries. Always include the snippet or say none was found.
4. Forgetting local Drive Desktop. On macOS, Google Drive often lives under
   `~/Library/CloudStorage/GoogleDrive-*`.
5. Assuming Google Drive API auth works. If auth fails, fall back to Drive
   Desktop/local search and tell the user Drive API needs re-auth.

## Verification Checklist

- [ ] `doc_backend.py config --show` prints valid JSON.
- [ ] `doc_backend.py index --max-files 20` completes.
- [ ] `doc_backend.py search "test query"` returns JSON.
- [ ] MCP server imports with Hermes venv Python.
- [ ] `~/.hermes/config.yaml` has a `find_my_docs` entry under `mcp_servers`.

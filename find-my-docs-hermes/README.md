# Find My Docs for Hermes

A local Hermes skill plus MCP server that searches approved document roots, finds
the source file, quotes the matching passage, and drafts a reply from the cited
evidence.

## What is included

- `SKILL.md`: Hermes instructions for when and how to use Find My Docs.
- `scripts/doc_backend.py`: local SQLite/FTS document index and search backend.
- `scripts/mcp_server.py`: MCP tools for Hermes.
- `examples/demo-docs`: example documents used for local checks.

No runtime index, local config, tokens, private documents, or caches are included.

## Install locally

```bash
mkdir -p ~/.hermes/skills/productivity
cp -R find-my-docs-hermes ~/.hermes/skills/productivity/find-my-docs
```

Register the MCP server with Hermes:

```bash
hermes mcp add find_my_docs \
  --command ~/.hermes/hermes-agent/venv/bin/python \
  --args ~/.hermes/skills/productivity/find-my-docs/scripts/mcp_server.py
```

## Try the Usage Flow

```bash
python3 ~/.hermes/skills/productivity/find-my-docs/scripts/doc_backend.py \
  config --set-root ~/.hermes/skills/productivity/find-my-docs/examples/demo-docs

python3 ~/.hermes/skills/productivity/find-my-docs/scripts/doc_backend.py \
  index --max-files 20

python3 ~/.hermes/skills/productivity/find-my-docs/scripts/doc_backend.py \
  search "can Acme cancel with 30 days written notice before renewal" --max-results 3
```

Expected top result:

```text
acme-master-service-agreement.md
Quote: Client may cancel with 30 days written notice before the renewal date.
```

## MCP tools

- `configure_roots`
- `index_docs`
- `find_docs`
- `quote_doc`
- `make_packet`
- `draft_reply`

The intended product angle is not "another search bar." It is a document
recovery operator: find the source, quote the proof, and prepare the next action.

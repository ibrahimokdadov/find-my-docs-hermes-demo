# Find My Docs for Hermes

Find My Docs is a Hermes skill plus MCP server for document recovery across
approved local folders, Google Drive Desktop folders, and optional Google Drive
metadata.

The angle: it is not another search bar. It finds the source file, quotes the
proof, and prepares the next action.

## Contents

- `find-my-docs-hermes/SKILL.md`: Hermes instructions for the workflow.
- `find-my-docs-hermes/scripts/doc_backend.py`: local SQLite/FTS backend.
- `find-my-docs-hermes/scripts/mcp_server.py`: MCP tools for Hermes.
- `find-my-docs-hermes/examples/demo-docs`: example documents for local checks.

No runtime index, Hermes config, tokens, `.env` files, private documents, or
cache files are included.

## Install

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

## Try the Flow

```bash
python3 ~/.hermes/skills/productivity/find-my-docs/scripts/doc_backend.py \
  config --set-root ~/.hermes/skills/productivity/find-my-docs/examples/demo-docs

python3 ~/.hermes/skills/productivity/find-my-docs/scripts/doc_backend.py \
  index --max-files 20

python3 ~/.hermes/skills/productivity/find-my-docs/scripts/doc_backend.py \
  search "can Acme cancel with 30 days written notice before renewal" --max-results 3
```

Expected result:

```text
Top file: acme-master-service-agreement.md
Quote: Client may cancel with 30 days written notice before the renewal date.
```

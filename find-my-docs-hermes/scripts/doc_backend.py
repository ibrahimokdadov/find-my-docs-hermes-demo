#!/usr/bin/env python3
"""Find My Docs local backend.

Indexes approved local roots into SQLite/FTS5 and optionally queries Google
Drive metadata through the existing Hermes google-workspace skill.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree


HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes")).expanduser()
STATE_DIR = HERMES_HOME / "find-my-docs"
CONFIG_PATH = STATE_DIR / "config.json"
DB_PATH = STATE_DIR / "index.db"
GOOGLE_API = HERMES_HOME / "skills/productivity/google-workspace/scripts/google_api.py"

TEXT_EXTENSIONS = {
    ".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".jsonl", ".yaml",
    ".yml", ".html", ".htm", ".xml", ".rtf", ".log",
}
DOC_EXTENSIONS = {".pdf", ".docx", ".pptx", ".xlsx"}
DEFAULT_EXCLUDES = {
    "node_modules", ".git", ".next", ".cache", "Library", ".Trash",
    "__pycache__", "venv", ".venv",
}


def now() -> int:
    return int(time.time())


def ensure_state() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)


def expand_path(path: str) -> Path:
    return Path(path).expanduser().resolve()


def detect_google_drive_roots() -> list[str]:
    roots: list[str] = []
    cloud = Path.home() / "Library" / "CloudStorage"
    if cloud.exists():
        roots.extend(str(p) for p in cloud.glob("GoogleDrive-*") if p.is_dir())
    legacy = Path.home() / "Google Drive"
    if legacy.exists():
        roots.append(str(legacy))
    return roots


def default_config() -> dict[str, Any]:
    roots = []
    for candidate in [Path.home() / "Documents", Path.home() / "Desktop", Path.home() / "Downloads"]:
        if candidate.exists():
            roots.append(str(candidate))
    roots.extend(detect_google_drive_roots())
    return {
        "roots": sorted(dict.fromkeys(roots)),
        "exclude_dirs": sorted(DEFAULT_EXCLUDES),
        "max_file_mb": 25,
        "drive_api_enabled": True,
        "created_at": now(),
        "updated_at": now(),
    }


def load_config() -> dict[str, Any]:
    ensure_state()
    if not CONFIG_PATH.exists():
        cfg = default_config()
        CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        return cfg
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def save_config(cfg: dict[str, Any]) -> None:
    ensure_state()
    cfg["updated_at"] = now()
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def init_db() -> sqlite3.Connection:
    ensure_state()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS docs (
          id INTEGER PRIMARY KEY,
          source TEXT NOT NULL,
          path TEXT NOT NULL UNIQUE,
          title TEXT NOT NULL,
          extension TEXT,
          size INTEGER,
          mtime INTEGER,
          indexed_at INTEGER NOT NULL,
          metadata TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS chunks
        USING fts5(doc_id UNINDEXED, chunk_index UNINDEXED, page UNINDEXED, text)
        """
    )
    return conn


def is_allowed(path: Path, roots: list[str]) -> bool:
    resolved = path.expanduser().resolve()
    for root in roots:
        try:
            resolved.relative_to(expand_path(root))
            return True
        except ValueError:
            continue
    return False


def iter_files(roots: list[str], exclude_dirs: set[str], max_file_mb: int, max_files: int | None) -> list[Path]:
    files: list[Path] = []
    max_bytes = max_file_mb * 1024 * 1024
    for root_str in roots:
        root = Path(root_str).expanduser()
        if not root.exists():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in exclude_dirs and not d.startswith(".Spotlight")]
            for name in filenames:
                path = Path(dirpath) / name
                ext = path.suffix.lower()
                if ext not in TEXT_EXTENSIONS and ext not in DOC_EXTENSIONS:
                    continue
                try:
                    stat = path.stat()
                except OSError:
                    continue
                if stat.st_size > max_bytes:
                    continue
                files.append(path)
                if max_files and len(files) >= max_files:
                    return files
    return files


def clean_text(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def run_textutil(path: Path) -> str:
    if not shutil.which("textutil"):
        return ""
    try:
        proc = subprocess.run(
            ["textutil", "-convert", "txt", "-stdout", str(path)],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=20,
        )
        return proc.stdout or ""
    except Exception:
        return ""


def extract_pdf(path: Path) -> list[dict[str, Any]]:
    if shutil.which("pdftotext"):
        try:
            proc = subprocess.run(
                ["pdftotext", "-layout", str(path), "-"],
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=30,
            )
            text = clean_text(proc.stdout or "")
            if text:
                return split_chunks(text, page=None)
        except Exception:
            pass
    try:
        import fitz  # type: ignore
        chunks = []
        doc = fitz.open(str(path))
        for i, page in enumerate(doc, start=1):
            text = clean_text(page.get_text("text"))
            if text:
                chunks.extend(split_chunks(text, page=i))
        return chunks
    except Exception:
        return []


def xml_text_from_zip(path: Path, members: list[str]) -> str:
    out: list[str] = []
    try:
        with zipfile.ZipFile(path) as zf:
            for member in members:
                if member not in zf.namelist():
                    continue
                try:
                    root = ElementTree.fromstring(zf.read(member))
                except Exception:
                    continue
                for node in root.iter():
                    if node.text and node.tag.endswith("}t"):
                        out.append(node.text)
    except Exception:
        return ""
    return "\n".join(out)


def extract_docx(path: Path) -> list[dict[str, Any]]:
    text = xml_text_from_zip(path, ["word/document.xml"])
    if not text:
        text = run_textutil(path)
    return split_chunks(clean_text(text), page=None)


def extract_pptx(path: Path) -> list[dict[str, Any]]:
    members: list[str] = []
    try:
        with zipfile.ZipFile(path) as zf:
            members = sorted(m for m in zf.namelist() if m.startswith("ppt/slides/slide") and m.endswith(".xml"))
    except Exception:
        pass
    return split_chunks(clean_text(xml_text_from_zip(path, members)), page=None)


def extract_xlsx(path: Path) -> list[dict[str, Any]]:
    members = ["xl/sharedStrings.xml"]
    return split_chunks(clean_text(xml_text_from_zip(path, members)), page=None)


def extract_text(path: Path) -> list[dict[str, Any]]:
    ext = path.suffix.lower()
    if ext in TEXT_EXTENSIONS:
        try:
            return split_chunks(clean_text(path.read_text(encoding="utf-8", errors="ignore")), page=None)
        except Exception:
            return []
    if ext == ".pdf":
        return extract_pdf(path)
    if ext == ".docx":
        return extract_docx(path)
    if ext == ".pptx":
        return extract_pptx(path)
    if ext == ".xlsx":
        return extract_xlsx(path)
    return []


def split_chunks(text: str, page: int | None, chunk_chars: int = 1600, overlap: int = 180) -> list[dict[str, Any]]:
    if not text:
        return []
    chunks: list[dict[str, Any]] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + chunk_chars)
        chunk = text[start:end].strip()
        if chunk:
            chunks.append({"page": page, "text": chunk})
        if end == len(text):
            break
        start = max(0, end - overlap)
    return chunks


def upsert_doc(conn: sqlite3.Connection, path: Path, chunks: list[dict[str, Any]]) -> int:
    stat = path.stat()
    metadata = {"indexed_by": "find-my-docs", "chunk_count": len(chunks)}
    conn.execute(
        """
        INSERT INTO docs(source, path, title, extension, size, mtime, indexed_at, metadata)
        VALUES(?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(path) DO UPDATE SET
          title=excluded.title, extension=excluded.extension, size=excluded.size,
          mtime=excluded.mtime, indexed_at=excluded.indexed_at, metadata=excluded.metadata
        """,
        ("local", str(path), path.name, path.suffix.lower(), stat.st_size, int(stat.st_mtime), now(), json.dumps(metadata)),
    )
    doc_id = int(conn.execute("SELECT id FROM docs WHERE path=?", (str(path),)).fetchone()["id"])
    conn.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))
    for idx, chunk in enumerate(chunks):
        conn.execute(
            "INSERT INTO chunks(doc_id, chunk_index, page, text) VALUES(?, ?, ?, ?)",
            (doc_id, idx, chunk.get("page"), chunk["text"]),
        )
    return doc_id


def index_roots(max_files: int | None = None, roots_override: list[str] | None = None) -> dict[str, Any]:
    cfg = load_config()
    roots = roots_override or cfg.get("roots", [])
    conn = init_db()
    files = iter_files(
        roots=roots,
        exclude_dirs=set(cfg.get("exclude_dirs", [])),
        max_file_mb=int(cfg.get("max_file_mb", 25)),
        max_files=max_files,
    )
    indexed = 0
    skipped = 0
    errors: list[str] = []
    for path in files:
        try:
            chunks = extract_text(path)
            if not chunks:
                skipped += 1
                continue
            upsert_doc(conn, path, chunks)
            indexed += 1
        except Exception as exc:
            errors.append(f"{path}: {exc}")
    conn.commit()
    total_docs = conn.execute("SELECT count(*) AS c FROM docs").fetchone()["c"]
    return {"indexed": indexed, "skipped": skipped, "seen": len(files), "total_docs": total_docs, "errors": errors[:20], "db": str(DB_PATH)}


def highlight_snippet(text: str, query: str, limit: int = 420) -> str:
    terms = [t.lower() for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9_-]{2,}", query)]
    lower = text.lower()
    pos = -1
    for term in terms:
        pos = lower.find(term)
        if pos >= 0:
            break
    if pos < 0:
        return text[:limit].strip()
    start = max(0, pos - limit // 3)
    end = min(len(text), start + limit)
    return text[start:end].strip()


def search_local(query: str, max_results: int = 5) -> list[dict[str, Any]]:
    conn = init_db()
    terms = re.findall(r"[A-Za-z0-9][A-Za-z0-9_-]{1,}", query)
    quoted_terms = [f'"{term.replace(chr(34), chr(34) + chr(34))}"' for term in terms]
    fts_query = " OR ".join(quoted_terms) or f'"{query.replace(chr(34), chr(34) + chr(34))}"'
    rows = conn.execute(
        """
        SELECT docs.id, docs.source, docs.path, docs.title, docs.extension, docs.mtime,
               chunks.page, chunks.chunk_index, chunks.text, bm25(chunks) AS score
        FROM chunks
        JOIN docs ON docs.id = chunks.doc_id
        WHERE chunks MATCH ?
        ORDER BY score
        LIMIT ?
        """,
        (fts_query, max_results * 8),
    ).fetchall()
    query_terms = [t.lower() for t in terms]
    source_truth_terms = {"contract", "agreement", "msa", "clause", "cancel", "cancellation", "renewal", "notice"}
    best_by_doc: dict[int, dict[str, Any]] = {}
    for row in rows:
        snippet = highlight_snippet(row["text"], query)
        haystack = f"{row['title']} {row['text']}".lower()
        title = row["title"].lower()
        term_hits = sum(haystack.count(term.lower()) for term in query_terms)
        exact_bonus = 3 if query.lower() in haystack else 0
        title_bonus = 0
        if any(term in query.lower() for term in source_truth_terms):
            if any(marker in title for marker in ("agreement", "contract", "msa", "terms", "policy")):
                title_bonus += 3
            if any(marker in title for marker in ("notes", "meeting", "call")):
                title_bonus -= 1
        rank_score = term_hits + exact_bonus + title_bonus - (float(row["score"]) / 10.0)
        confidence = max(0.35, min(0.95, 0.48 + rank_score / 12.0))
        result = {
            "doc_id": row["id"],
            "source": row["source"],
            "title": row["title"],
            "path": row["path"],
            "extension": row["extension"],
            "page": row["page"],
            "chunk_index": row["chunk_index"],
            "snippet": snippet,
            "confidence": round(confidence, 2),
            "why": "full-text match in approved local index",
            "_rank_score": rank_score,
        }
        existing = best_by_doc.get(row["id"])
        if existing is None or result["_rank_score"] > existing["_rank_score"]:
            best_by_doc[row["id"]] = result
    results = sorted(best_by_doc.values(), key=lambda item: item["_rank_score"], reverse=True)[:max_results]
    for result in results:
        result.pop("_rank_score", None)
    return results


def search_drive_metadata(query: str, max_results: int = 5) -> dict[str, Any]:
    cfg = load_config()
    if not cfg.get("drive_api_enabled", True):
        return {"enabled": False, "results": [], "error": None}
    if not GOOGLE_API.exists():
        return {"enabled": False, "results": [], "error": "google-workspace skill not found"}
    try:
        proc = subprocess.run(
            [sys.executable, str(GOOGLE_API), "drive", "search", query, "--max", str(max_results)],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=25,
        )
        if proc.returncode != 0:
            return {"enabled": True, "results": [], "error": (proc.stderr or proc.stdout).strip()}
        try:
            parsed = json.loads(proc.stdout)
        except json.JSONDecodeError:
            parsed = proc.stdout.strip()
        return {"enabled": True, "results": parsed, "error": None}
    except Exception as exc:
        return {"enabled": True, "results": [], "error": str(exc)}


def search_all(query: str, max_results: int = 5, include_drive: bool = True) -> dict[str, Any]:
    local = search_local(query, max_results=max_results)
    out: dict[str, Any] = {"query": query, "local_results": local, "results": local[:max_results]}
    if include_drive:
        out["drive_metadata"] = search_drive_metadata(query, max_results=max_results)
    return out


def quote_doc(doc_id: int | None = None, path: str | None = None, query: str = "") -> dict[str, Any]:
    conn = init_db()
    row = None
    if doc_id is not None:
        row = conn.execute("SELECT * FROM docs WHERE id=?", (doc_id,)).fetchone()
    elif path:
        row = conn.execute("SELECT * FROM docs WHERE path=?", (str(expand_path(path)),)).fetchone()
        if row is None:
            p = expand_path(path)
            if not p.exists():
                return {"error": f"path not found: {p}"}
            chunks = extract_text(p)
            return {
                "doc_id": None,
                "title": p.name,
                "path": str(p),
                "quote": highlight_snippet("\n\n".join(c["text"] for c in chunks), query or p.name, limit=700),
                "page": None,
                "confidence": 0.65,
                "note": "quoted from direct path; file is not yet in index",
            }
    if row is None:
        return {"error": "document not found"}
    chunks = conn.execute("SELECT page, text FROM chunks WHERE doc_id=? ORDER BY chunk_index", (row["id"],)).fetchall()
    best = None
    best_score = -1
    terms = [t.lower() for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9_-]{2,}", query)]
    for chunk in chunks:
        text = chunk["text"]
        score = sum(text.lower().count(t) for t in terms) if terms else 0
        if score > best_score:
            best_score = score
            best = chunk
    if best is None:
        return {"error": "document has no indexed text"}
    return {
        "doc_id": row["id"],
        "title": row["title"],
        "path": row["path"],
        "page": best["page"],
        "quote": highlight_snippet(best["text"], query or row["title"], limit=700),
        "confidence": 0.9 if best_score > 0 else 0.55,
        "why": "best indexed chunk by query term overlap",
    }


def make_packet(query: str, max_results: int = 5) -> dict[str, Any]:
    results = search_local(query, max_results=max_results)
    return {
        "query": query,
        "packet": [
            {
                "title": r["title"],
                "path": r["path"],
                "snippet": r["snippet"],
                "page": r.get("page"),
                "confidence": r["confidence"],
            }
            for r in results
        ],
        "next_action": "Review the packet, then ask Hermes to draft a reply or create an update task.",
    }


def draft_reply(query: str, recipient_context: str = "", max_results: int = 3) -> dict[str, Any]:
    packet = make_packet(query, max_results=max_results)
    best = packet["packet"][0] if packet["packet"] else None
    if not best:
        return {"query": query, "draft": "", "error": "No matching document found. Index more roots or narrow the query."}
    draft = (
        "Hi,\n\n"
        "I found the relevant source. The matching document is "
        f"{best['title']}, and the relevant passage says:\n\n"
        f"\"{best['snippet']}\"\n\n"
        f"Source: {best['path']}\n\n"
        "I can send over the file or update the shared doc if helpful."
    )
    if recipient_context:
        draft = f"Context: {recipient_context}\n\n" + draft
    return {"query": query, "source": best, "draft": draft}


def configure_roots(add_roots: list[str] | None = None, set_roots: list[str] | None = None, show: bool = False) -> dict[str, Any]:
    cfg = load_config()
    if set_roots is not None:
        cfg["roots"] = sorted(dict.fromkeys(str(expand_path(r)) for r in set_roots))
    if add_roots:
        roots = list(cfg.get("roots", []))
        roots.extend(str(expand_path(r)) for r in add_roots)
        cfg["roots"] = sorted(dict.fromkeys(roots))
    save_config(cfg)
    return cfg


def main() -> None:
    parser = argparse.ArgumentParser(description="Find My Docs local search backend")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_config = sub.add_parser("config")
    p_config.add_argument("--show", action="store_true")
    p_config.add_argument("--add-root", action="append", default=[])
    p_config.add_argument("--set-root", action="append", default=[])

    p_index = sub.add_parser("index")
    p_index.add_argument("--max-files", type=int, default=None)
    p_index.add_argument("--root", action="append", default=[])

    p_search = sub.add_parser("search")
    p_search.add_argument("query")
    p_search.add_argument("--max-results", type=int, default=5)
    p_search.add_argument("--no-drive", action="store_true")

    p_quote = sub.add_parser("quote")
    p_quote.add_argument("--doc-id", type=int)
    p_quote.add_argument("--path")
    p_quote.add_argument("--query", default="")

    p_packet = sub.add_parser("packet")
    p_packet.add_argument("query")
    p_packet.add_argument("--max-results", type=int, default=5)

    p_draft = sub.add_parser("draft")
    p_draft.add_argument("query")
    p_draft.add_argument("--recipient-context", default="")

    args = parser.parse_args()

    if args.cmd == "config":
        set_roots = args.set_root if args.set_root else None
        result = configure_roots(add_roots=args.add_root, set_roots=set_roots, show=args.show)
    elif args.cmd == "index":
        result = index_roots(max_files=args.max_files, roots_override=args.root or None)
    elif args.cmd == "search":
        result = search_all(args.query, max_results=args.max_results, include_drive=not args.no_drive)
    elif args.cmd == "quote":
        result = quote_doc(doc_id=args.doc_id, path=args.path, query=args.query)
    elif args.cmd == "packet":
        result = make_packet(args.query, max_results=args.max_results)
    elif args.cmd == "draft":
        result = draft_reply(args.query, recipient_context=args.recipient_context)
    else:
        raise SystemExit(2)

    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

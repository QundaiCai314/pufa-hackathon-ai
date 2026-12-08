"""Small curated text library shared by the assistant modes."""
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3

LIBRARY_PATH = Path(os.getenv("SUPPORT_LIBRARY_PATH", "data/support_library.sqlite"))
KINDS = ("knowledge", "memory")
MODES = ("customer_service", "live")
SCOPES = ("shared", *MODES)
ENTRY_LIMITS = {"knowledge": 8000, "memory": 2000}
CONTEXT_LIMITS = {"knowledge": 18000, "memory": 4000}
MAX_IMPORT_BYTES = 192 * 1024

SCHEMA = """
CREATE TABLE IF NOT EXISTS library_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    digest TEXT UNIQUE NOT NULL,
    kind TEXT NOT NULL,
    scope TEXT NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    filename TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""


@contextmanager
def connection():
    LIBRARY_PATH.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(LIBRARY_PATH, timeout=3)) as conn, conn:
        conn.row_factory = sqlite3.Row
        conn.execute(SCHEMA)
        yield conn


def import_entries(filename, raw, kind, scope):
    if kind not in KINDS or scope not in SCOPES:
        raise ValueError("请选择有效的资料类型和使用范围。")
    if len(raw) > MAX_IMPORT_BYTES:
        raise ValueError("单次导入文件不得超过 192 KB。")
    filename = Path(filename.replace("\\", "/")).name[:200]
    extension = Path(filename).suffix.lower()
    if extension not in (".md", ".txt", ".json"):
        raise ValueError("请上传 Markdown、TXT 或 JSON 文件。")
    try:
        content = raw.decode("utf-8-sig").strip()
    except UnicodeDecodeError as exc:
        raise ValueError("请将文件保存为 UTF-8 编码。") from exc
    if extension == ".json":
        try:
            entries = json.loads(content)
        except (ValueError, RecursionError) as exc:
            raise ValueError("无法解析 JSON。请使用包含 title 和 content 的对象数组。") from exc
    else:
        entries = [{"title": Path(filename).stem, "content": content}]

    if not isinstance(entries, list) or not 1 <= len(entries) <= 30:
        raise ValueError("每次请导入 1 至 30 条记录。")
    rows = []
    for index, entry in enumerate(entries, 1):
        if not isinstance(entry, dict) or set(entry) != {"title", "content"} or not all(
            isinstance(value, str) and value.strip() and "\0" not in value for value in entry.values()
        ):
            raise ValueError(f"第 {index} 条记录需要填写标题和正文。")
        title, body = entry["title"].strip(), entry["content"].strip()
        if len(title) > 120 or len(body) > ENTRY_LIMITS[kind]:
            raise ValueError(f"第 {index} 条记录超出长度限制。标题最多 120 字，正文最多 {ENTRY_LIMITS[kind]} 字。")
        digest = hashlib.sha256(json.dumps([kind, scope, title, body], ensure_ascii=False).encode()).hexdigest()
        rows.append((digest, kind, scope, title, body, filename))

    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        inserted = conn.executemany(
            """INSERT INTO library_entries(digest, kind, scope, title, content, filename)
               VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(digest) DO NOTHING""",
            rows,
        ).rowcount
        for mode in MODES:
            size, count = conn.execute(
                """SELECT COALESCE(SUM(length(title) + length(content) + 4), 0), COUNT(*)
                   FROM library_entries WHERE kind = ? AND scope IN ('shared', ?)""",
                (kind, mode),
            ).fetchone()
            if size > CONTEXT_LIMITS[kind] or count > 80:
                raise ValueError("对应模式下的资料库已达容量上限。请精简资料后重新导入。")
    return {"imported": inserted, "duplicates": len(entries) - inserted}


def list_entries():
    with connection() as conn:
        return [dict(row) for row in conn.execute(
            """SELECT id, kind, scope, title, content, filename, created_at
               FROM library_entries ORDER BY id DESC"""
        )]


def delete_entry(entry_id):
    with connection() as conn:
        return conn.execute("DELETE FROM library_entries WHERE id = ?", (entry_id,)).rowcount == 1


def context_for(mode):
    with connection() as conn:
        rows = conn.execute(
            """SELECT kind, title, content FROM library_entries WHERE scope IN ('shared', ?)
               ORDER BY scope = 'shared' DESC, id""",
            (mode,),
        ).fetchall()
    return (
        [{"doc": row["title"], "page": 0, "text": row["content"]} for row in rows if row["kind"] == "knowledge"],
        [f"{row['title']}\n{row['content']}" for row in rows if row["kind"] == "memory"],
    )

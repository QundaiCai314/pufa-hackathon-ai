"""Administrator view of the stores used by the workspace."""
from contextlib import closing
import sqlite3

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api import douyin
from app.api.auth import db, require_admin
from app.services import library
from app.services.rag_service import rag_service

router = APIRouter(prefix="/api/v1/admin", tags=["databases"], dependencies=[Depends(require_admin)])


def postgres_overview():
    try:
        with db().connect() as conn:
            rows = conn.execute(text("""
                SELECT relname AS name, n_live_tup AS "rows", pg_total_relation_size(relid) AS bytes
                FROM pg_stat_user_tables
                WHERE schemaname = current_schema()
                ORDER BY relname
            """)).mappings().all()
        return {"status": "ready", "tables": [dict(row) for row in rows]}
    except (SQLAlchemyError, HTTPException):
        return {"status": "unavailable", "tables": []}


def sqlite_overview(path, statement):
    try:
        if not path.is_file():
            return {"status": "empty", "counts": {}}
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as conn:
            return {"status": "ready", "counts": dict(conn.execute(statement).fetchall())}
    except (OSError, sqlite3.Error):
        return {"status": "unavailable", "counts": {}}


@router.get("/databases")
def database_overview():
    vectors = rag_service.get_stats()
    return {
        "postgres": postgres_overview(),
        "qdrant": {
            "status": "unavailable" if "error" in vectors else
            "ready" if vectors.get("status") == "exists" else "empty",
            "collection": vectors.get("collection"),
        },
        "library": sqlite_overview(
            library.LIBRARY_PATH, "SELECT kind, COUNT(*) FROM library_entries GROUP BY kind"
        ),
        "douyin": sqlite_overview(
            douyin.QUEUE_PATH, "SELECT status, COUNT(*) FROM douyin_messages GROUP BY status"
        ) if douyin.configured() else {"status": "disabled", "counts": {}},
    }

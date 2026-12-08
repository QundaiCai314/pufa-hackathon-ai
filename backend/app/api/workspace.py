"""Administrator workspace for imports and live-answer drafts."""
import asyncio
import sqlite3

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.api.auth import require_admin
from app.services import library
from app.services.support import answer_customer

router = APIRouter(prefix="/api/v1", tags=["workspace"], dependencies=[Depends(require_admin)])


class DraftRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


@router.get("/library")
def entries():
    try:
        return {"entries": library.list_entries()}
    except (OSError, sqlite3.Error):
        raise HTTPException(503, "资料库暂时无法读取。")


@router.post("/library/import")
async def import_file(file: UploadFile = File(...), kind: str = Form(...), scope: str = Form(...)):
    raw = await file.read(library.MAX_IMPORT_BYTES + 1)
    try:
        return await asyncio.to_thread(library.import_entries, file.filename or "", raw, kind, scope)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (OSError, sqlite3.Error):
        raise HTTPException(503, "资料库暂时无法写入。")
    finally:
        await file.close()


@router.delete("/library/{entry_id}")
def remove_entry(entry_id: int):
    try:
        if not library.delete_entry(entry_id):
            raise HTTPException(404, "找不到这条资料。")
    except (OSError, sqlite3.Error):
        raise HTTPException(503, "资料库暂时无法写入。")
    return {"deleted": True}


@router.post("/live/draft")
async def live_draft(request: DraftRequest):
    question = request.question.strip()
    if not question:
        raise HTTPException(422, "请输入直播问题。")
    answer, sources, handoff = await answer_customer(question, mode="live", plain_text=True)
    return {
        "answer": answer,
        "sources": [{"doc": source["doc"], "page": source["page"]} for source in sources],
        "handoff": handoff,
    }

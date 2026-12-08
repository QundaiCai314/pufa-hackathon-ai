"""Search, chat and document indexing endpoints."""
import json
import os
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.api.auth import current_user, require_admin
from app.api.documents import _load_content_list
from app.services.rag_service import rag_service
from app.services.support import answer_customer
from app.services.vision_service import get_gpt_analysis, ANALYSIS_BASE

router = APIRouter(tags=["rag"])


class SearchRequest(BaseModel):
    query: str
    top_k: int = 5
    doc: Optional[str] = None
    type: Optional[str] = None


class IndexResponse(BaseModel):
    doc: str
    chunks_indexed: int
    status: str


class ChatRequest(BaseModel):
    query: str
    top_k: int = 5
    doc: Optional[str] = None
    history: Optional[list] = None
    session_id: Optional[str] = None


@router.post("/rag/search", dependencies=[Depends(current_user)])
async def search(request: SearchRequest):
    """语义搜索"""
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty")
    
    results = await rag_service.search(
        query=request.query,
        top_k=request.top_k,
        doc_filter=request.doc,
        type_filter=request.type,
    )
    return {"query": request.query, "results": results, "count": len(results)}


@router.post("/rag/chat")
async def chat(request: ChatRequest, user=Depends(current_user)):
    """RAG 问答（检索 + LLM 生成）"""
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty")

    answer, results, handoff = await answer_customer(
        request.query, request.history, top_k=request.top_k, doc=request.doc,
    )
    return {
        "query": request.query, "answer": answer, "results": results, "count": len(results),
        "followups": [], "web_sources": [], "mode": "knowledge", "web_available": False,
        "no_result": handoff, "handoff": handoff,
        "lead": {"score": 0, "level": "low", "signals": {}},
    }



@router.post("/rag/chat/stream")
async def chat_stream(request: ChatRequest, user=Depends(current_user)):
    """RAG 问答（流式输出）"""
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty")

    async def support_events():
        answer, _, handoff = await answer_customer(
            request.query, request.history, top_k=request.top_k, doc=request.doc,
        )
        yield f"data: {json.dumps({'content': answer}, ensure_ascii=False)}\n\n"
        yield f"data: {json.dumps({'done': True, 'handoff': handoff})}\n\n"

    return StreamingResponse(support_events(), media_type="text/event-stream")



@router.post("/rag/index/{filename}", dependencies=[Depends(require_admin)])
async def index_document(filename: str):
    """索引文档到 Qdrant"""
    if rag_service.is_indexed(filename):
        return IndexResponse(doc=filename, chunks_indexed=0, status="already_indexed")
    analysis = get_gpt_analysis(filename)
    if not analysis:
        pages = {}
        for item in _load_content_list(filename):
            if item.get("type") == "text" and item.get("text"):
                page = int(item.get("page_idx", 0)) + 1
                pages.setdefault(page, []).append(item["text"])
        analysis = {"pages": [
            {"page_num": page, "text_blocks": [{"content": "\n".join(blocks)}]} for page, blocks in pages.items()
        ]}
    
    crops_meta = {}
    crops_path = os.path.join(ANALYSIS_BASE, filename, "crops_metadata.json")
    if os.path.exists(crops_path):
        with open(crops_path, "r", encoding="utf-8") as f:
            crops_meta = json.load(f)
    
    chunks = await rag_service.index_document(filename, analysis, crops_meta)
    if not chunks:
        raise HTTPException(status_code=422, detail="文档没有可索引的内容")
    return IndexResponse(doc=filename, chunks_indexed=chunks, status="success")


@router.delete("/rag/index/{filename}", dependencies=[Depends(require_admin)])
async def delete_index(filename: str):
    """删除文档索引"""
    rag_service.delete_document(filename)
    return {"doc": filename, "status": "deleted"}


@router.get("/rag/stats")
def get_stats():
    """获取索引统计"""
    return rag_service.get_stats()

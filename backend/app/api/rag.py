"""
RAG API 路由 - 检索增强生成
"""
import os
import json
import re
import logging
from typing import Optional
from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.services.rag_service import rag_service
from app.services.llm_service import llm_service
from app.services.vision_service import get_gpt_analysis, ANALYSIS_BASE
from app.api.auth import current_user
from app.services.web_search_service import search_web
from app.services.lead_scoring import score_lead
from app.api.auth import db
from sqlalchemy import text

logger = logging.getLogger(__name__)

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
    mode: str = "knowledge"  # knowledge / competitor / industry
    context_query: Optional[str] = None
    role: str = "customer_service"
    session_id: Optional[str] = None
    force_web: bool = False


@router.post("/rag/search")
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


async def classify_intent(query: str, role: str) -> dict:
    """LLM 意图理解：在检索前判断问题类型，决定检索策略"""
    from openai import AsyncOpenAI
    client = AsyncOpenAI(
        api_key=os.getenv("OPENAI_API_KEY", ""),
        base_url=os.getenv("OPENAI_API_BASE", "https://4sapi.org/v1"),
    )
    model = os.getenv("OPENAI_VISION_MODEL", "gpt-5.6-luna")
    
    prompt = f"""分析用户问题，判断意图类型，决定如何检索。

用户问题：{query}
当前角色：{role}

意图类型（选一个）：
- product_list: 询问有哪些产品、产品线、产品列表
- product_detail: 询问具体产品参数、特点、技术规格
- contact: 询问地址、电话、邮箱、联系方式
- cooperation: 询问合作、代理、采购、商务对接
- technical: 询问技术原理、应用场景、技术问题
- comparison: 询问产品对比、竞品分析
- other: 其他

严格返回 JSON（不要其他文字）：
{{"intent": "类型", "keywords": ["检索关键词1", "检索关键词2"], "need_web": false, "description": "说明"}}"""

    resp = await client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": "你是意图分类助手，只返回 JSON。"},
            {"role": "user", "content": prompt},
        ],
        temperature=0,
        max_tokens=200,
    )
    
    raw = (resp.choices[0].message.content or "").strip()
    m = re.search(r'\{.*?\}', raw, re.DOTALL)
    if m:
        try:
            result = json.loads(m.group())
            result.setdefault("intent", "other")
            result.setdefault("keywords", [])
            result.setdefault("need_web", False)
            result.setdefault("description", "")
            return result
        except json.JSONDecodeError:
            pass
    return {"intent": "other", "keywords": [], "need_web": False, "description": "解析失败"}


COMPANY_CONTACT_INFO = """北京氢璞创能科技有限公司（NOWOGEN）
- 公司地址：北京市大兴区国际氢能示范区B区3号楼一层102室
- 联系电话：131-6105-9973
- 公司网址：www.nowogen.com
- 联系邮箱：qingpu@nowogen.com"""

COMPANY_PRODUCT_LIST = """**燃料电池电堆系列**：
- 氢璞第三代碳复合板电堆（ST100G2）
- 氢璞第四代碳复合板电堆（ST200G3）
- 氢璞第五代碳复合板电堆
- 氢璞第六代碳复合板电堆
- 氢璞第七代碳复合板电堆
- 氢璞阴极封闭式空冷电堆
- 氢璞金属电堆

**燃料电池系统**：
- 氢璞E200氢燃料电池系统
- 氢璞船用燃料电池系统（OCEAN-200）

**制氢设备**：
- 氢璞撬装式PEM制氢系统（CESP250 / CESP500 / CESP1000）"""


def _clean_web_sources(sources):
    """清理联网搜索结果中的 null 字符"""
    if not sources:
        return sources
    cleaned = []
    for s in sources:
        if isinstance(s, dict):
            s = {k: (v.replace('\u0000', '') if isinstance(v, str) else v) for k, v in s.items()}
        cleaned.append(s)
    return cleaned


@router.post("/rag/chat")
async def chat(request: ChatRequest, user=Depends(current_user)):
    """RAG 问答（检索 + LLM 生成）"""
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty")

    # 销售线索评分
    lead = {"score": 0, "level": "low", "signals": {}}
    if request.role == "sales" and request.session_id:
        with db().connect() as conn:
            rows = conn.execute(text("SELECT content FROM chat_messages WHERE session_id=:s ORDER BY created_at"), {"s": request.session_id}).mappings().all()
        lead = score_lead("\n".join(r["content"] for r in rows) + "\n" + request.query)
        with db().begin() as conn:
            conn.execute(text("UPDATE chat_sessions SET lead_score=:score, lead_level=:level, lead_signals=CAST(:signals AS JSONB) WHERE id=:s AND user_id=:u"), {"score":lead["score"],"level":lead["level"],"signals":json.dumps(lead["signals"]),"s":request.session_id,"u":user["id"]})
    
    # ========== LLM 意图理解（在检索之前） ==========
    intent_result = await classify_intent(request.query, request.role)
    intent = intent_result.get("intent", "other")
    intent_keywords = intent_result.get("keywords", [])
    intent_need_web = intent_result.get("need_web", False)
    logger.info(f"Intent: {intent}, keywords: {intent_keywords}, need_web: {intent_need_web}")

    # 1. 联系方式问题 → 直接返回
    if intent == "contact":
        answer = f"以下是氢璞创能的官方联系方式：\n\n{COMPANY_CONTACT_INFO}\n\n请问您还有其他需要了解的吗？"
        return {"query": request.query, "answer": answer, "results": [], "count": 0, "followups": ["你们有哪些产品", "PEM制氢系统介绍", "如何洽谈合作"], "web_sources": [], "mode": "contact", "lead": lead, "no_result": False, "web_available": False}

    # 2. 产品列表问题 → 直接返回产品列表
    if intent == "product_list":
        answer = f"目前可查询到以下产品：\n\n{COMPANY_PRODUCT_LIST}\n\n请问您想详细了解哪一款产品的参数和特性？"
        return {"query": request.query, "answer": answer, "results": [], "count": 0, "followups": ["CESP250参数", "ST电堆介绍", "合作方式"], "web_sources": [], "mode": "product_list", "lead": lead, "no_result": False, "web_available": False}

    # 3. 合作问题 → 返回公司信息+联系方式
    if intent == "cooperation":
        answer = f"""北京氢璞创能科技有限公司成立于2010年，是国内燃料电池行业头部企业，国家专精特新"小巨人"、国家高新技术企业。

公司专注于氢燃料电池研发与制造，产品已应用于重卡、叉车、物流车、船舶、发电等多个领域，累计运营里程超过2000万公里。

{COMPANY_CONTACT_INFO}

欢迎来电或邮件咨询，我们的团队会尽快与您对接。"""
        return {"query": request.query, "answer": answer, "results": [], "count": 0, "followups": ["产品列表", "PEM制氢系统", "燃料电池电堆"], "web_sources": [], "mode": "cooperation", "lead": lead, "no_result": False, "web_available": False}

    # 4. 对比/竞品问题 → 先查知识库，再补联网
    if intent == "comparison" or intent_need_web:
        # 先搜索知识库
        comparison_query = request.query
        if intent_keywords:
            comparison_query = f"{request.query} {' '.join(intent_keywords)}"
        comparison_query = comparison_query + " 燃料电池电堆 参数"
        
        kb_results = await rag_service.search(
            query=comparison_query,
            top_k=10,
            doc_filter=request.doc,
        )
        
        # 再联网搜索补充
        web_query = request.query + (" 氢能 竞品" if intent == "comparison" else " 氢能 行业动态")
        web_sources = await search_web(web_query)
        web_sources = _clean_web_sources(web_sources)
        
        # 如果有知识库结果，用 LLM 综合生成对比
        max_score = max((float(r.get("score", 0) or 0) for r in kb_results), default=0)
        if kb_results and max_score >= 0.3:
            answer = await llm_service.generate_comparison_answer(
                query=request.query,
                search_results=kb_results,
                web_sources=web_sources,
                history=request.history,
                role=request.role,
            )
            followups = await llm_service.generate_followups(request.query, kb_results)
            if request.session_id:
                with db().connect() as conn:
                    msg_count = conn.execute(text("SELECT COUNT(*) FROM chat_messages WHERE session_id=:s"), {"s": request.session_id}).scalar() or 0
                if msg_count <= 1:
                    title = await llm_service.generate_title(request.query, answer)
                    with db().begin() as conn:
                        conn.execute(text("UPDATE chat_sessions SET session_name=:n WHERE id=:s AND user_id=:u"), {"n": title, "s": request.session_id, "u": user["id"]})
            return {
                "query": request.query,
                "answer": answer,
                "results": kb_results,
                "count": len(kb_results),
                "followups": followups,
                "web_sources": web_sources,
                "mode": "comparison",
                "lead": lead,
                "no_result": False,
                "web_available": bool(web_sources),
            }
        
        # 知识库无结果，纯联网
        if web_sources:
            answer = await llm_service.generate_web_answer(request.query, web_sources, "competitor" if intent == "comparison" else "industry", request.role)
            return {"query": request.query, "answer": answer, "results": [], "count": 0, "followups": [], "web_sources": web_sources, "mode": "competitor" if intent == "comparison" else "industry", "lead": lead, "no_result": False, "web_available": True}
        
        # 都没有
        answer = f"暂未查询到与「{request.query}」相关的产品信息。请确认产品型号是否正确，或提供更多信息。"
        return {"query": request.query, "answer": answer, "results": [], "count": 0, "followups": [], "web_sources": [], "mode": "comparison", "lead": lead, "no_result": True, "web_available": False}

    # ========== 产品详情/技术问题 → 走知识库检索 ==========
    if request.role == "sales":
        lead_instruction = {"high":"当前客户为高意向（>=70）：主动推荐匹配产品，明确下一步方案、技术交流或商务推进。", "medium":"当前客户为中意向：主动给出初步匹配，并优先补齐一个关键选型条件。", "low":"当前客户为低意向：以需求探索和价值教育为主，不强推产品。"}[lead["level"]]
        request.history = (request.history or []) + [{"role":"system","content":lead_instruction}]

    q_lower = request.query.lower()

    # 检测产品型号
    model_patterns = re.findall(r'(?:ST\d+[A-Z0-9]*|CESP\d+|E\d+|OCEAN\d+)', request.query, re.IGNORECASE)
    if model_patterns:
        if any(m.upper().startswith('CESP') for m in model_patterns):
            intent_keywords += ["PEM", "制氢系统", "撬装式", "电解水"]
        elif any(m.upper().startswith('ST') for m in model_patterns):
            intent_keywords += ["燃料电池电堆", "氢璞"]
        elif any(m.upper().startswith('E') for m in model_patterns):
            intent_keywords += ["燃料电池系统"]

    effective_query = request.query
    if intent_keywords:
        effective_query = f"{request.query} {' '.join(intent_keywords)}"

    is_pem = any(term in q_lower for term in ("pem", "质子交换膜", "制氢系统", "制氢设备", "cesp"))
    if is_pem:
        search_top_k = max(request.top_k, 20)
        effective_query = effective_query + " CESP250 CESP500 CESP1000"
    elif request.role == "sales":
        search_top_k = max(request.top_k, 10)
    else:
        search_top_k = request.top_k

    results = await rag_service.search(
        query=effective_query,
        top_k=search_top_k,
        doc_filter=request.doc,
    )

    # PEM 过滤
    pem_terms = ("pem", "质子交换膜", "制氢系统", "制氢设备", "cesp")
    is_product_intro = any(kw in request.query for kw in ("是什么", "介绍", "什么是"))
    requested_non_pem_model = any(m.upper().startswith(('ST', 'E', 'OCEAN')) for m in model_patterns)
    if not is_product_intro and not requested_non_pem_model and not request.doc and any(term in q_lower for term in pem_terms):
        pem_results = [r for r in results if r.get("doc", "").startswith("01 氢璞2025产品单页") and r.get("page") in (17, 18)]
        if pem_results:
            results = pem_results

    # 无可靠结果 → 降级
    max_score = max((float(r.get("score", 0) or 0) for r in results), default=0)
    no_reliable_result = not results or max_score < 0.15
    if no_reliable_result:
        sources = await search_web(request.query + " 氢能")
        if sources:
            answer = await llm_service.generate_web_answer(request.query, sources, "industry", request.role)
            if request.session_id:
                title = await llm_service.generate_title(request.query, answer)
                with db().begin() as conn:
                    conn.execute(text("UPDATE chat_sessions SET session_name=:n WHERE id=:s AND user_id=:u"), {"n": title, "s": request.session_id, "u": user["id"]})
            return {"query": request.query, "answer": answer, "results": [], "count": 0, "followups": [], "web_sources": _clean_web_sources(sources), "mode": "industry", "lead": lead, "no_result": False, "web_available": True}
        answer = f"暂未在当前企业资料中找到「{request.query}」的可靠信息。你可以换一种说法，或补充产品型号、应用场景和关键参数。"
        return {"query": request.query, "answer": answer, "results": [], "count": 0, "followups": [], "web_sources": [], "mode": "knowledge", "lead": lead, "no_result": True, "web_available": False}

    # LLM 生成回答
    answer = await llm_service.generate_answer(
        query=effective_query,
        search_results=results,
        history=request.history,
        role=request.role,
    )
    followups = await llm_service.generate_followups(request.query, results)

    # 首轮问答后自动生成会话标题
    if request.session_id:
        with db().connect() as conn:
            msg_count = conn.execute(text("SELECT COUNT(*) FROM chat_messages WHERE session_id=:s"), {"s": request.session_id}).scalar() or 0
        if msg_count <= 1:
            title = await llm_service.generate_title(request.query, answer)
            with db().begin() as conn:
                conn.execute(text("UPDATE chat_sessions SET session_name=:n WHERE id=:s AND user_id=:u"), {"n": title, "s": request.session_id, "u": user["id"]})

    return {
        "query": request.query,
        "answer": answer,
        "results": results,
        "count": len(results),
        "followups": followups,
        "web_sources": [],
        "mode": "knowledge",
        "lead": lead,
        "no_result": False,
        "web_available": False,
    }


@router.post("/rag/chat/stream")
async def chat_stream(request: ChatRequest, user=Depends(current_user)):
    """RAG 问答（流式输出）"""
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty")
    
    # 1. 搜索相关文档
    effective_query = request.query
    if request.context_query:
        effective_query = f"{request.context_query} {request.query}"
    is_pem = any(term in effective_query.lower() for term in ("pem", "质子交换膜", "制氢系统", "制氢设备", "cesp"))
    results = await rag_service.search(
        query=(effective_query + " CESP250 CESP500 CESP1000") if is_pem else effective_query,
        top_k=max(request.top_k, 20) if is_pem else (max(request.top_k, 10) if request.role == "sales" else request.top_k),
        doc_filter=request.doc,
    )
    
    pem_terms = ("pem", "质子交换膜", "制氢系统", "制氢设备", "cesp")
    if not request.doc and any(term in effective_query.lower() for term in pem_terms):
        pem_results = [r for r in results if r.get("doc", "").startswith("01 氢璞2025产品单页") and r.get("page") in (17, 18)]
        if pem_results:
            results = pem_results

    # 2. 流式生成
    async def generate():
        async for chunk in llm_service.generate_answer_stream(
            query=request.query,
            search_results=results,
            history=request.history,
        ):
            yield f"data: {json.dumps({'content': chunk}, ensure_ascii=False)}\n\n"
        yield f"data: {json.dumps({'done': True}, ensure_ascii=False)}\n\n"
    
    return StreamingResponse(generate(), media_type="text/event-stream")


@router.post("/rag/index/{filename}")
async def index_document(filename: str):
    """索引文档到 Qdrant"""
    if rag_service.is_indexed(filename):
        return IndexResponse(doc=filename, chunks_indexed=0, status="already_indexed")
    analysis = get_gpt_analysis(filename)
    if not analysis:
        raise HTTPException(status_code=404, detail="Analysis not found. Run analysis first.")
    
    crops_meta = {}
    crops_path = os.path.join(ANALYSIS_BASE, filename, "crops_metadata.json")
    if os.path.exists(crops_path):
        with open(crops_path, "r", encoding="utf-8") as f:
            crops_meta = json.load(f)
    
    chunks = await rag_service.index_document(filename, analysis, crops_meta)
    return IndexResponse(doc=filename, chunks_indexed=chunks, status="success")


@router.delete("/rag/index/{filename}")
async def delete_index(filename: str):
    """删除文档索引"""
    rag_service.delete_document(filename)
    return {"doc": filename, "status": "deleted"}


@router.get("/rag/stats")
def get_stats():
    """获取索引统计"""
    return rag_service.get_stats()

"""
企业 AI 客服 - 后端主应用
"""

import asyncio
from contextlib import suppress
import os
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# 路由
from app.api.documents import router as documents_router
from app.api.rag import router as rag_router
from app.api.auth import router as auth_router
from app.api.admin import router as admin_router
from app.api.databases import router as databases_router
from app.api import inventory
from app.api.auth import ensure_chat_tables
from app.api import douyin
from app.api.workspace import router as workspace_router
from app.services.support import BUSINESS_NAME

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)

# 创建 FastAPI 应用
app = FastAPI(
    title="企业 AI 客服 API",
    description="企业知识库与智能服务助手 - 基于 RAG 的企业知识与智能服务系统",
    version="1.0.0",
)

# CORS 配置
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip() for origin in os.getenv("WEB_ORIGINS", "http://localhost:3000,http://localhost:3001").split(",")
        if origin.strip()
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============================================================
# 注册路由
# ============================================================
app.include_router(documents_router, prefix="/api/v1/documents", tags=["documents"])
app.include_router(rag_router, prefix="/api/v1", tags=["rag"])
app.include_router(auth_router, prefix="/api/v1/auth", tags=["auth"])
app.include_router(admin_router, prefix="/api/v1/admin", tags=["admin"])
app.include_router(databases_router)
app.include_router(inventory.router)
app.include_router(douyin.router)
app.include_router(workspace_router)


@app.on_event("startup")
async def start_douyin():
    if douyin.configured():
        await asyncio.to_thread(douyin.prepare_queue)
        app.state.douyin_worker = asyncio.create_task(douyin.run_worker())


@app.on_event("shutdown")
async def stop_douyin():
    worker = getattr(app.state, "douyin_worker", None)
    if worker:
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker

@app.on_event("startup")
def migrate_chat_tables():
    try:
        ensure_chat_tables()
        logger.info("Chat memory schema ready")
    except Exception as exc:
        logger.error("Chat memory migration failed: %s", exc)


@app.on_event("startup")
def migrate_inventory_tables():
    try:
        inventory.ensure_tables()
    except Exception:
        logger.exception("Inventory schema migration failed")


# ============================================================
# 基础接口
# ============================================================

@app.get("/")
async def root():
    """根路径 - 健康检查"""
    return {
        "status": "ok",
        "message": "企业 AI 客服 API 运行正常",
        "version": "1.0.0",
        "environment": os.getenv("ENV", "development"),
    }


@app.get("/health")
def health_check():
    """健康检查接口"""
    # 检查各服务连接状态
    checks = {}

    # 数据库
    try:
        import sqlalchemy
        db_url = os.getenv("DATABASE_URL", "")
        if db_url:
            engine = sqlalchemy.create_engine(db_url)
            with engine.connect() as conn:
                conn.execute(sqlalchemy.text("SELECT 1"))
            checks["database"] = "connected"
        else:
            checks["database"] = "not_configured"
    except Exception as e:
        checks["database"] = f"error: {str(e)[:100]}"

    # Qdrant
    try:
        from qdrant_client import QdrantClient
        qdrant_host = os.getenv("QDRANT_HOST", "localhost")
        qdrant_port = int(os.getenv("QDRANT_PORT", "6333"))
        client = QdrantClient(host=qdrant_host, port=qdrant_port)
        client.get_collections()
        checks["qdrant"] = "connected"
    except Exception as e:
        checks["qdrant"] = f"error: {str(e)[:100]}"

    # Redis
    try:
        import redis
        redis_url = os.getenv("REDIS_URL", "redis://localhost:6379")
        r = redis.from_url(redis_url)
        r.ping()
        checks["redis"] = "connected"
    except Exception as e:
        checks["redis"] = f"error: {str(e)[:100]}"

    # MinerU
    import shutil
    checks["mineru"] = "installed" if shutil.which("magic-pdf") else "not_installed"

    all_healthy = all(checks[name] == "connected" for name in ("database", "qdrant", "redis"))

    return {
        "status": "healthy" if all_healthy else "degraded",
        "services": checks,
    }


@app.get("/api/v1/info")
async def get_info():
    """获取系统信息"""
    return {
        "app_name": BUSINESS_NAME,
        "company": BUSINESS_NAME,
        "description": "基于 RAG 的企业知识库与智能客服系统",
        "features": [
            "多模态内容理解（文本、表格、图片、图表、地图）",
            "智能对话与问答",
            "抖音企业号私信",
            "知识库管理",
            "人工审核与修正",
            "MinerU PDF 解析（OCR + 版面分析）",
        ],
        "endpoints": {
            "documents_upload": "/api/v1/documents/upload",
            "documents_parse": "/api/v1/documents/parse",
            "documents_result": "/api/v1/documents/result/{filename}",
            "documents_list": "/api/v1/documents/list",
            "mineru_health": "/api/v1/documents/health/mineru",
        },
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

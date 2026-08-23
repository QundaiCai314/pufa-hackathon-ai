# 浦发·IGNITE 黑客松 - 氢璞智能助手

基于 AI 的企业知识与智能服务助手，为氢璞创能打造智能客服系统。

## 功能特性

- **智能问答（RAG）**：基于企业知识库（PDF 文档）的语义检索与生成，支持多轮对话
- **多角色客服**：客服、销售、技术支持三种角色，各有不同的回答风格与策略
- **产品对比**：识别对比意图，自动查询知识库生成参数对比表格
- **联网搜索**：集成 Tavily 搜索，知识库无结果时自动降级到联网检索
- **客户意向分析**：基于对话内容自动评分（高/中/低意向），辅助销售跟进
- **知识库管理**：PDF 上传、视觉分析、向量化索引、来源展示
- **管理后台**：用户管理、会话查看、线索列表、统计看板
- **方案导出**：销售方案 DOCX 生成与下载

## 技术栈

| 层级 | 技术 |
|------|------|
| 后端 | Python 3.11 + FastAPI + SQLAlchemy |
| 前端 | React 18 + TypeScript + Ant Design |
| 数据库 | PostgreSQL 15（关系数据）+ Qdrant（向量检索） |
| 缓存 | Redis |
| AI | GPT-5.6 Luna（对话）+ 嵌入模型（向量检索） |
| 搜索 | Tavily（联网搜索） |
| 部署 | Docker Compose（一键启动） |

## 快速开始

### 前置要求

- Docker Desktop（Windows/Mac）或 Docker Engine + Docker Compose（Linux）

### 启动步骤

1. **配置 API Key**

   复制 `.env.example` 为 `.env`，填入 OpenAI API Key：
   ```bash
   cp .env.example .env
   # 编辑 .env，设置 OPENAI_API_KEY=sk-xxx
   ```

2. **一键启动**
   ```bash
   docker-compose up -d
   ```

3. **访问应用**
   - 前端：http://localhost:3000
   - API 文档：http://localhost:8000/docs
   - Qdrant 管理：http://localhost:6333/dashboard

### 默认账号

- 管理员：`admin` / `admin123`
- 普通用户：自行注册（需设置 `ADMIN_REGISTRATION_CODE` 注册管理员）

## 项目结构

```
.
├── backend/                  # FastAPI 后端
│   ├── app/
│   │   ├── api/              # REST 路由（auth, rag, admin, documents）
│   │   ├── services/         # 业务逻辑（LLM, RAG, 搜索, 视觉分析）
│   │   └── main.py           # 应用入口
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/                 # React 前端
│   ├── src/
│   │   ├── pages/            # 页面（Chat, Documents, Admin, Login）
│   │   └── App.tsx
│   ├── package.json
│   └── Dockerfile
├── docker-compose.yml        # 服务编排
├── .env.example              # 环境变量模板
└── scripts/                  # 数据库初始化脚本
```

## 核心能力说明

### RAG 问答流程

1. 用户提问 → LLM 意图分类（产品列表/对比/详情/联系方式/合作/技术）
2. 根据意图选择策略：
   - 产品列表/联系方式/合作 → 直接返回预设内容
   - 产品对比 → 先查知识库，再补联网，生成对比表格
   - 产品详情/技术问题 → 知识库语义检索 → LLM 生成回答
3. 知识库无结果时自动降级到联网搜索

### 销售线索评分

基于对话中的关键词（预算、采购、合作、型号、交付等）动态评分，分为高/中/低三级，辅助销售优先跟进高意向客户。

## 安全提示

- `.env` 文件含敏感信息，已被 `.gitignore` 排除，请勿提交
- 生产环境必须更换 `JWT_SECRET_KEY`、`ADMIN_REGISTRATION_CODE`
- 建议定期轮换 OpenAI API Key

## 团队信息

- 参赛队伍：QundaiCai314
- 赛事：浦发·IGNITE 黑客松

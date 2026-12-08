# ============================================================
# 企业 AI 客服后端 Dockerfile
# 基于 Python 3.11，集成 MinerU PDF 解析能力
# ============================================================

FROM python:3.11-slim AS base

# 设置工作目录
WORKDIR /app

# 安装系统依赖
RUN apt-get update && apt-get install -y \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    libgomp1 \
    libgl1 \
    git \
    curl \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# ---- 阶段1: 安装基础 Python 依赖 ----
COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

ARG INSTALL_MINERU=0
RUN if [ "$INSTALL_MINERU" = "1" ]; then pip install --no-cache-dir 'magic-pdf==1.3.12'; fi

# 复制项目文件
COPY . .

# 创建必要的目录
RUN mkdir -p data/raw data/processed data/images data/mineru_output /root/.cache/mineru

# 暴露端口
EXPOSE 8000

# 启动命令（由 docker-compose 覆盖）
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

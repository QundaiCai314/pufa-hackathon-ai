# 氢璞智能助手 — 使用说明

## 系统要求

- Windows 10/11 或 macOS 或 Linux
- 安装 Docker Desktop：https://www.docker.com/products/docker-docker/

## 快速启动

### 第一步：解压并进入目录

解压 `release-v1.0.zip`，进入解压后的目录。

### 第二步：配置 API Key

复制 `.env.example` 为 `.env`，用记事本打开 `.env`，填入你的 OpenAI API Key：

```
OPENAI_API_KEY=sk-你的真实API密钥
```

> 没有 OpenAI API Key？可以在 https://platform.openai.com/api-keys 注册获取。

### 第三步：启动服务

**Windows 用户**：双击 `start.bat`

**Mac/Linux 用户**：打开终端，执行：
```bash
docker-compose up -d
```

### 第四步：等待启动

首次启动需要下载镜像和安装依赖，大约 **3-5 分钟**。

看到以下输出表示启动成功：
```
✅ 所有服务已启动
```

### 第五步：访问应用

打开浏览器访问：

| 服务 | 地址 |
|------|------|
| 前端（用户界面） | http://localhost:3000 |
| API 文档 | http://localhost:8000/docs |
| Qdrant 管理 | http://localhost:6333/dashboard |

### 默认账号

| 角色 | 用户名 | 密码 |
|------|--------|------|
| 管理员 | admin | admin123 |
| 普通用户 | 自行注册 | - |

## 核心功能演示

### 1. 智能问答

1. 登录后选择「客服」角色
2. 输入："ST200G3 的额定功率是多少？"
3. 系统会从知识库检索并回答

### 2. 产品对比

1. 输入："请对比 CESP250 和 CESP500"
2. 系统自动生成参数对比表格

### 3. 销售角色

1. 选择「销售」角色
2. 输入："我想采购一批燃料电池，预算 500 万"
3. 系统会主动推荐产品并评估意向等级

### 4. 知识库管理

1. 进入「文档管理」页面
2. 上传 PDF 产品文档
3. 系统自动解析并建立索引

## 停止服务

**Windows 用户**：双击 `stop.bat`

**Mac/Linux 用户**：
```bash
docker-compose down
```

## 常见问题

**Q: 启动时报错 "port already in use"？**
A: 说明端口被占用，关闭占用 3000/8000 端口的程序后重试。

**Q: 后端启动失败？**
A: 检查 `.env` 文件中的 `OPENAI_API_KEY` 是否正确配置。

**Q: 前端无法连接后端？**
A: 确保 Docker 服务正常运行，访问 http://localhost:8000/docs 验证后端状态。

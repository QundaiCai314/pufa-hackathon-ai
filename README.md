# 企业 AI 助手

网页客服、抖音企业号私信和直播助手共用一套答复逻辑。企业自行配置名称、知识资料、业务记忆和人工客服指引。每套部署服务一家企业，可用独立的数据卷和配置部署多家企业。

## 本地启动

1. 安装 Docker Desktop 或 Docker Engine with Compose，将 `.env.example` 复制为 `.env`。
2. 设置 `OPENAI_API_KEY`、模型地址、模型名和 `SUPPORT_BUSINESS_NAME`。模型接口需要兼容 OpenAI Chat Completions。使用 PDF 向量索引时，还需要支持 3072 维 `text-embedding-3-large` 的嵌入接口。
3. 设置随机的 `JWT_SECRET_KEY` 和 `ADMIN_REGISTRATION_CODE`，运行 `docker compose up -d --build`。
4. 打开 http://localhost:3000，在注册页选择管理员并输入注册口令。管理员注册完成后可清空该口令并重建后端容器。已有数据库请检查原有的预置账号和授权，再启用抖音收件箱。

### 配置企业知识

| 资料 | 配置 |
| --- | --- |
| 常见问题、营业时间、公开售后政策 | 在「企业资料 → 知识库」导入 UTF-8 TXT、Markdown 或 JSON。原有的 `SUPPORT_FAQ_PATH` 可继续使用。 |
| 品牌用语、活动背景、交接备注 | 在「企业资料 → 记忆库」导入，可指定客服专用、直播专用或共用。业务记忆用于背景和表达偏好，客户对话仍按各自会话存储。 |
| 企业手册和产品资料 | 在「企业资料 → 管理 PDF 知识库」上传可选中文字的 PDF，解析后点「索引」。保持 `SUPPORT_FAQ_PATH` 为空，客服会检索 PDF 索引。需要扫描件 OCR 时，通过 `INSTALL_MINERU=1` 安装并按 MinerU 要求提供模型与运行配置。 |
| 人工客服联系方式 | 将面向客户的完整指引填写到 `SUPPORT_HUMAN_GUIDANCE`，例如「请在工作日 09:00–18:00 通过官网在线客服联系我们」。系统会在咨询需要人工处理时使用这段话，并在抖音收件箱标记人工跟进。工作人员通过自己的抖音客服工具跟进。 |

新部署使用独立的 `support_knowledge` 索引。需要沿用某个已审核的索引时，显式设置 `QDRANT_COLLECTION`。在同一台主机上服务多家企业时，将源码放在不同目录，分别设置 Compose 项目名和前后端端口，并同步修改 `REACT_APP_API_URL` 与 `WEB_ORIGINS`。从旧版本升级时可在新项目中启动，再按需迁移已审核的知识和会话。若沿用原有 PostgreSQL 数据卷，需将 `POSTGRES_DB`、`POSTGRES_PASSWORD` 和 `DATABASE_URL` 配置为已有库的值。

JSON 格式如下。TXT 或 Markdown 的文件名作为标题，正文作为一条记录。每次最多 30 条，逐条校验后提交，重复资料自动跳过。导入库保存在 `data/support_library.sqlite`。

```json
[
  { "title": "周末营业", "content": "周六、周日 10:00 至 19:00 对外营业。" }
]
```

## 直播助手

管理员打开「直播助手」，输入或粘贴公屏问题，生成并核对口播草稿。可直接修改、复制、在浏览器中播报，或把字幕显示在独立窗口。用 OBS 或抖音直播伴侣采集这个窗口即可，系统音频需按直播工具单独选择。语音由浏览器和设备提供，选择能播放中文语音的浏览器。

本版本采用运营人员选题及确认播报的方式。抖音企业号私信用原有渠道，直播间公屏权限另行申请。

## 抖音企业号私信

对接范围为企业号收到的文字私信。需要已有企业号授权及 `enterprise.im` 能力。抖音官方发送接口页面当前标注暂停新增申请，请以应用控制台显示的权限为准。

1. 将开放平台应用的 Client Key、Client Secret 填入 `DOUYIN_CLIENT_KEY`、`DOUYIN_CLIENT_SECRET`。通过企业号 OAuth 授权获取企业号的 Open ID，填写 `DOUYIN_OPEN_ID`。
2. 将公网 HTTPS 入口的 `POST /api/v1/channels/douyin/webhook` 反向代理到后端同一路径。原样转发请求体，以及 `X-Douyin-Signature`、`Msg-Id` 等请求头。Compose 的服务端口默认绑定本机，公网入口单独暴露这个回调路径。
3. 在开放平台 Webhooks 保存回调地址，开启 `receive_msg` 订阅。保持 `DOUYIN_REPLY_MODE=preview`，让测试用户发送文字私信，在「管理后台 → 抖音私信」检查草稿和人工跟进标签。
4. 确认具备发送权限后，将该企业号的用户授权令牌配置到 `DOUYIN_ACCESS_TOKEN`，将模式改为 `live`，执行 `docker compose up -d backend`。当前版本通过环境变量管理令牌，续期后更新配置并重建后端容器。

回调按 `Msg-Id` 去重，同一客户的上下文只使用最近三轮对话。预览模式的消息不会在切换到自动发送后补发。私信队列保存在 `data/douyin.sqlite`。保留该目录，后端运行一个工作进程。发送超时或进程在发送期间重启时，在后台查看待确认状态，再到抖音核对是否已发送。请根据企业的数据保留政策管理私信数据库。

- [抖音企业私信接入方案](https://open.douyin.com/platform/resource/docs/ability/enterprise-account-open-ability/message-solution/)
- [接收私信事件](https://open.douyin.com/platform/resource/docs/openapi/enterprise-open-ability/message-management-enterprise/accept-message-event/)
- [发送私信与权限说明](https://open.douyin.com/platform/resource/docs/openapi/enterprise-open-ability/message-management-enterprise/message-to-user)
- [Webhook 验证与重试](https://open.douyin.com/platform/resource/docs/develop/webhooks/summarize/)
- [企业号 OAuth 授权](https://open.douyin.com/platform/resource/docs/develop/permission/web/permission)

## 数据库管理

### 库存管理

管理员从侧栏「库存管理」或数据库管理入口进入。先新增商品并录入编码、单位和预警线，再开期初入库单登记已有库存。支持多商品采购入库、客户退货、销售出库、领用、供应商退货、报损和实物盘点。库存台账支持检索和低库存筛选，库存流水保留关联单号、操作人和每一项入账后库存。

库存模块按单一库存池管理。出入库单和库存更新在 PostgreSQL 的同一事务中提交。库存不足或盘点时账面库存已变化，整张单据不入账。入账后的流水可在界面查询。功能流程参考 [喜养车库房管理](https://www.xiyangche.com/main/main_showProduct)。

### 数据库概览

「数据库管理」仅对管理员显示，列出 PostgreSQL 的业务表、估算行数与占用空间，以及 Qdrant 索引、SQLite 知识与记忆、抖音私信队列的状态。工作台保留原来的数据位置。

需要维护 PostgreSQL 时，在部署主机运行 `docker compose --profile db-tools up -d adminer`。打开工作台中的 Adminer 链接，系统选择 PostgreSQL，服务器填写 `postgres`，使用部署时的数据库账号、密码和库名登录。控制台默认仅绑定主机的回环地址。如果改动 `ADMINER_PORT`，同步修改 `REACT_APP_ADMINER_URL`。

数据库和工具的源码。 [PostgreSQL](https://github.com/postgres/postgres) · [SQLite](https://github.com/sqlite/sqlite) · [Qdrant](https://github.com/qdrant/qdrant) · [Adminer](https://github.com/vrana/adminer) · [Adminer 官方镜像配置](https://github.com/docker-library/official-images/blob/master/library/adminer)

## 本地测试

```shell
cd backend
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

测试使用临时 SQLite 与模拟的模型、私信发送接口。

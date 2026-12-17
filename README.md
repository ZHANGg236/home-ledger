# 家和账房 · HomeLedger

> 家庭财务 AI 管家 MVP。给中国双职工小家庭的「无感记账 + 双人协同 + 主动提醒 + 一句话查账」。
>
> **账单自动进来，全家一眼看懂，AI 主动帮你盯着。**

依据文档：
- `家庭财务AI管家_MVP_PRD_v1.0.md`
- `家庭财务AI管家_MVP_技术详设_v2.0_Python.md`

本仓库是可直接运行的产品级 MVP 演示：**Python FastAPI + 单页 H5/PWA + SQLite**，零外部密钥、零配置启动。金额计算、隐私过滤、去重与查账聚合全部由确定性代码完成。

![家庭看板](docs/screenshots/home.png)

---

## 1. 快速开始

### 当前工作区（已启动）

- 地址：<http://127.0.0.1:8765>
- 演示账本 A（管账人）：`13800138000`，验证码 `123456`
- 演示账本 B（伴侣）：`13900139000`，验证码 `123456`
- 快速体验：<http://127.0.0.1:8765/?demo=a> 或 <http://127.0.0.1:8765/?demo=b>
- API 文档：<http://127.0.0.1:8765/api/docs>

### 本地启动

```powershell
cd home-ledger
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\run.cmd
```

面试演示用独立演示库，不读取真实账单：

```powershell
.\run-demo.cmd
# 打开 http://127.0.0.1:8766/?demo=a
```

演示脚本与 5 分钟讲解顺序见 [面试演示指南](docs/面试演示指南.md)。

可选接入大模型：复制 `.env.llm.example` 为 `.env.llm`，填入 Key 后重新运行 `run-demo.cmd`；不填则自动使用规则引擎。

macOS / Linux：

```bash
cd home-ledger
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
./run.sh
```

首次启动自动建表并写入 6 个月演示数据（184+ 笔账目、10 类预算、2 张信用卡、订阅候选与提醒）。删除 `data/home_ledger.db` 后重启即可重置演示数据。

---

## 2. 已实现的核心闭环

| 模块 | 已实现 | 说明 |
| --- | --- | --- |
| 账号与家庭 | 手机号+验证码登录、首次注册、创建/加入两人家庭、72h 一次性邀请、成员角色、退出家庭 | 演示环境验证码固定 `123456`；生产接短信 webhook |
| 账单导入 | 微信/支付宝/银行 CSV、Excel（内置 zip+xml 解析，支持多 sheet）、ZIP 自动解包、PDF 文本（可选 `pypdf`）、截图（可选视觉模型） | 单文件 100MB；表头自适应、金额/日期强校验、失败行统计、批量确认；原始文件不落盘 |
| 自动记账 | 手动记一笔、语音草稿、导入确认、批量去重、分类纠错、个人商家规则、个人码指纹基础能力 | 金额一律按「分」存整数；低置信/缺金额不静默入账 |
| 语音记一笔 | 浏览器语音识别 → 文本 → LLM/规则槽位 → 可编辑草稿 → 用户确认入账 | **金额、费用用途、费用类型为必填三要素**；模型失败/格式错误自动回退规则；自动补全原话；缺字段聚焦补录；不存录音 |
| 家庭看板 | 收支结余、预算进度、按人拆分、类目占比、近 6 月趋势、AI 洞察、最近入账 | 伴侣私密在总额中计入，在分类/明细中匿名化 |
| 账目隐私 | 账目级 `visible_to_partner`、默认规则（smart/shared/private）、服务端强制行级过滤 | 查询/列表/导出都在 SQL 层过滤；越权 id 返回 404 |
| 预算 | 月度总预算 + 10 个类目预算、80%/100% 提醒、剩余与日均可用 | 分类预算明细按查看者可见范围计算，避免泄露伴侣私密分类 |
| 主动提醒 | 还款日、预算超支、订阅侦查、**首月 VIP 自动续费风险**、月度洞察；已读/已处理/忽略/不再提醒 | 站内提醒中心；H5 外部推送通道留作生产接入 |
| 一句话查账 | 类目金额、成员对比、类目排行、月度环比、预算剩余、订阅、还款、商家查询 | 意图白名单 + 参数化 SQL + 模板化文案；数值不经 LLM |
| L3 财务 Agent | 目标识别 → 多步工具计划 → 账本聚合 → 结果自检 → 人在回路；本月复盘、超支定位、省钱测算、订阅审计 | 只读分析；意图可接 LLM，失败回退规则；不自动改账/取消订阅/付款；支持长期关注点记忆和周一复盘提醒 |
| 设置与数据 | 预算、负债账户、默认隐私、免打扰、通知开关、CSV 导出、注销匿名化 | 不接支付、不代扣、不代还 |

### 隐私设计（重点）

- 每笔账有 `owner_user_id` 与 `visible_to_partner`。
- 默认规则：
  - `smart`（推荐）：共同类目共享，购物/娱乐/其他默认私密；
  - `shared`：全部共享；
  - `private`：全部默认私密。
- 全家总额：包含所有账目。
- 分类分析：伴侣私密只作为一个匿名分组「伴侣私密」出现，不暴露商家、商品或具体分类明细。
- 账目列表 / 查账明细 / 导出：只返回 `owner = 自己 OR visible_to_partner = 1` 的行。
- 伴侣私密汇总注明「包含在总额中，但明细不展示」，不假装不存在，也不泄露构成。

越权测试见 `tests/test_app.py::test_privacy_partner_cannot_see_private_merchant` 与 `test_partner_cannot_modify_other_transaction`。

---

## 3. 页面与截图

| 登录 | 账目流水 |
| --- | --- |
| ![登录](docs/screenshots/login.png) | ![账目](docs/screenshots/ledger.png) |

| AI 查账 | 提醒中心 |
| --- | --- |
| ![查账](docs/screenshots/ask.png) | ![提醒](docs/screenshots/reminders.png) |

| 家庭空间 | 移动端 |
| --- | --- |
| ![家庭](docs/screenshots/family.png) | ![移动端](docs/screenshots/mobile.png) |

语音草稿会把口语里的金额、地点、商品和原因拆成可编辑字段，确认后才入账：

![语音草稿](docs/screenshots/voice-draft.png)

---

## 4. 技术结构

```text
home-ledger/
  app/
    main.py                # FastAPI 路由、鉴权、静态资源、安全头
    config.py              # 环境变量与路径
    db.py                  # SQLite schema、连接与事务
    security.py            # HMAC Bearer Token、登录限频、家庭上下文
    schemas/               # Pydantic 请求模型 + record.py
    services/
      seed.py              # 6 个月演示数据
      text.py              # 金额/日期归一、分类词典、去重指纹
      brands.py            # 主流应用/会员品牌知识库
      categories.py        # 个人规则 > 指纹 > 品牌 > 关键词
      ledger.py            # 账目仓储与可见性过滤
      importer.py          # CSV/XLSX/PDF/图片解析 + 批次确认
      voice.py             # 规则版语音槽位
      llm_parser.py        # LLM 严格 JSON + corrections + legacy 兜底
      legacy_parser.py     # 大模型失败时的既有解析器
      query.py             # 意图白名单 + 确定性聚合 + 解读
      reminders.py         # 还款/预算/订阅 + 频控去重
      dashboard.py         # 看板聚合与隐私匿名化
    static/                # H5/PWA（无构建步骤）
  tests/test_app.py        # 21 项后端关键路径测试
  docs/                    # 截图与实现映射
  data/                    # 运行时 SQLite（不入库）
```

- **金额**：全部 `BIGINT` / SQLite `INTEGER` 存「分」，解析用 `Decimal`，无浮点累加。
- **鉴权**：HMAC-SHA256 签名 Bearer Token（7 天），登录验证码限频。
- **导入**：CSV 编码自动探测（UTF-8/GB18030）；Excel 用标准库 `zipfile + ElementTree` 解析，减少依赖。
- **前端**：原生 HTML/CSS/JS，响应式，PWA manifest + Service Worker；无 Node 构建链。
- **安全头**：CSP、`X-Content-Type-Options`、`X-Frame-Options`、Referrer-Policy、Permissions-Policy。

### 与 PRD/技术详设的生产差异

本仓库为了「一个人、零依赖、当场跑通」做了单机化取舍：

| 技术详设 | 本 MVP 演示 | 生产替换 |
| --- | --- | --- |
| PostgreSQL + RLS | SQLite + 服务端行级过滤 | 迁移到 PostgreSQL，叠加 RLS 兜底 |
| Celery + Redis | 同步解析、请求内提醒增量计算 | 引入 Celery 队列与 Beat |
| 对象存储预签名直传 | 文件在内存解析、不落盘 | S3 兼容私有桶 + 生命周期 |
| 微信服务号/短信推送 | 站内提醒中心 | notify worker + 模板消息/短信 |
| 托管 LLM 意图抽取 | 离线规则/槽位解析 + 确定性查询 | 用 function-calling 替换意图层，数值仍走原查询 |
| 托管 OCR/多模态 | 配置视觉模型可启用；未配置时明确报错 | 接合规 OCR/多模态供应商 |
| 真实短信验证码 | 通用 webhook + 限频 + 验证码哈希存储 | 生产配置阿里云/腾讯云桥接服务 |

**没有做的部分**：原生 App、小程序、银行/支付直连、真实推送、OCR 默认在线识别、多币种、>2 人家庭、投资/保险/税务/房贷、任何资金代操作。这些与 PRD 的 V1.0 Out of Scope 一致。

---

## 5. 测试

```powershell
python -m pip install -r requirements-dev.txt   # 额外安装 httpx（TestClient 需要）
$env:PYTHONPATH = (Get-Location).Path
python -m unittest discover -s tests -v
```

当前覆盖 21 项：
- 演示家庭初始化 / 看板聚合
- 伴侣私密商家不可见
- 伴侣不能修改对方账目
- 手动入账 + `client_txn_id` 幂等 + 去重 409
- 语音草稿、多笔澄清、缺金额、地点/原因抽取
- 口语短句补全 + 包子/早餐分类
- 会员品牌分类、推测原因与个人纠错学习
- LLM 主路径、金额核对与规则兜底
- 查账结果与确定性 SQL 对拍、隐私提示
- 示例账单预览与确认入账
- 真实微信账单前导说明行 + 中文金额 + ZIP 自动解包
- 微信 XLSX 的 Excel 日期序列号与交易单号区分
- 同日同商家同金额的两笔真实交易可分别入账
- 跨微信/支付宝渠道、且续费价格变化的订阅识别
- 首月 VIP 消费的自动续费风险提醒
- 导入单笔优酷/芒果TV会员后自动生成首月提醒
- 演示验证码申请与 demo/meta 开关
- Agent 多步复盘、长期记忆、只读自检
- 预算写入
- 创建家庭 / 邀请 / 加入 / 满员拒绝

端到端浏览器验证脚本（需先启动服务与 Edge CDP）：
- `scripts/cdp.mjs`：指定视口截图 + 布局宽度检查
- `scripts/browser_test.mjs`：登录、记一笔、查账、导入、语音草稿、伴侣视角隐私检查
- `scripts/ui_settings_test.mjs`：隐私保存、账户新增、预算保存、还款查询、移动端输入框可见性
- `scripts/voice_ui_test.mjs`：长口语句子的金额/地点/商品/原因/分类字段验收

---

## 6. 环境变量

| 变量 | 默认 | 用途 |
| --- | --- | --- |
| `HOMELEDGER_ENV` | `development` | 设为 `production` 开启生产守卫 |
| `TZ` | 系统时区 | 建议 `Asia/Shanghai`，避免月初/提醒日期偏移 |
| `HOMELEDGER_DB` | `data/home_ledger.db` | SQLite 路径 |
| `HOMELEDGER_SECRET` | 本地演示密钥 | Token 签名；生产必须替换，否则拒绝启动 |
| `HOMELEDGER_DEMO_MODE` | 开发 1 / 生产 0 | 是否允许固定验证码和 `/auth/demo` |
| `HOMELEDGER_SEED_DEMO` | 开发 1 / 生产 0 | 是否写入演示家庭与账目 |
| `HOMELEDGER_SMS_WEBHOOK_URL` | 空 | 生产短信桥接 webhook |
| `HOMELEDGER_SMS_WEBHOOK_SECRET` | 空 | 短信 webhook HMAC 签名密钥 |
| `HOMELEDGER_SMS_CODE_TTL_MINUTES` | `5` | 验证码有效期 |
| `HOMELEDGER_SMS_RESEND_SECONDS` | `60` | 重发间隔 |
| `HOMELEDGER_SMS_DAILY_LIMIT` | `10` | 单手机号每日上限 |
| `HOMELEDGER_AGENT_SCHEDULER` | `1` | 是否启用轻量 Agent 定时扫描/周一复盘 |
| `HOMELEDGER_AGENT_SCHEDULER_INTERVAL_HOURS` | `6` | 后台扫描间隔 |
| `HOMELEDGER_LLM_API_KEY` | 空 | OpenAI 兼容大模型 key；为空自动走规则 |
| `HOMELEDGER_LLM_BASE_URL` | `https://api.deepseek.com` | 模型 Base URL |
| `HOMELEDGER_LLM_MODEL` | `deepseek-chat` | 模型名 |
| `HOMELEDGER_VISION_API_KEY` | 空 | 可选，OpenAI 兼容视觉模型 |
| `HOMELEDGER_VISION_BASE_URL` | `https://api.openai.com/v1` | 视觉模型 Base URL |
| `HOMELEDGER_VISION_MODEL` | `gpt-4o-mini` | 视觉模型名 |

> 生产部署请直接阅读 **[DEPLOYMENT.md](DEPLOYMENT.md)**，其中包含 Docker Compose、Caddy HTTPS、短信 webhook 契约、备份恢复与上线检查清单。阿里云买哪款见 **[阿里云采购清单](docs/阿里云采购清单.md)**。功能速查见 **[功能速查手册](docs/功能速查手册.md)**，技术实现见 **[功能模块与技术实现](docs/功能模块与技术实现.md)**。

---

## 7. 关键接口

`/api/v1` 下自动生成 OpenAPI，核心接口：

- `POST /auth/request-code`、`POST /auth/login`、`POST /auth/demo`（仅演示模式）
- `GET/POST/PATCH /families`、`POST /families/invite`、`/join`、`/leave`
- `GET /dashboard/summary?month=YYYY-MM`
- `GET/POST/PATCH/DELETE /transactions`
- `POST /transactions/voice-parse`、`POST /transactions/voice-corrections`
- `GET /transactions/review-queue`、`POST /transactions/review`
- `POST /imports/upload`、`/imports/sample`、`GET /imports/{id}`、`POST /imports/{id}/confirm`
- `GET /budgets`、`PUT /budgets`
- `GET /reminders`、`POST /reminders/scan`、`POST /reminders/{id}/action`
- `POST /query/ask`
- `POST /agent/run`、`GET/POST/DELETE /agent/memories`
- `GET /transactions/export`、`DELETE /me`

---

## 8. 已知限制

- 站内提醒是 MVP 降级方案；H5/iOS PWA 的系统推送不可靠，生产需要微信服务号、小程序订阅消息或短信兜底。
- 图片账单需要配置视觉模型；未配置时会明确提示，不会伪造识别结果。
- PDF 解析依赖可选包 `pypdf`，且只适合带文本层的账单；扫描版 PDF 请走截图/OCR 通道。
- 语音识别使用浏览器 Web Speech API，国内部分浏览器/微信内置浏览器不支持，已提供文本输入兜底。
- 当前使用同步请求；月末大批量导入应迁移到 Celery worker。
- 演示验证码固定，不可用于生产。

---

## 9. 产品边界

本产品全程**只读**：不接入支付、扣款、转账通道；不存储银行卡密码、支付密码或短信验证码；不提供投资建议、荐股荐基或保障推荐。所有账目以用户提供的账单为准，不与银行/支付机构直连对账。

如需继续演进，建议顺序：真实通知触达 → PostgreSQL/RLS 与 Celery → OCR 供应商 → 语音 ASR → 原生/小程序轻客户端。

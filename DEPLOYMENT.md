# 生产部署指南（HomeLedger v1.1）

> 阿里云具体买哪款、买多少配置，见 **[阿里云采购清单](docs/阿里云采购清单.md)**。一句话：首选 ECS 通用算力型 u1，2 核 4G，60GB ESSD，5Mbps，Ubuntu 24.04。

这份指南面向**第一批真实家庭用户 / 私域内测**。当前代码是单机 FastAPI + SQLite，适合 1 台 2C4G 云服务器、几十到几百个家庭的小规模验证。

> 不建议直接把它当作大规模 SaaS：SQLite 只允许单 worker，外部推送、PostgreSQL、Celery 和多副本扩容是下一阶段工作。具体边界见文末。

---

## 1. 部署架构

```text
Internet
   │ HTTPS 443
   ▼
 Caddy（自动证书 / HSTS / 反代）
   │ http://app:8000
   ▼
 FastAPI（1 worker）── /data/home_ledger.db（持久卷）
   │
   ├── 短信 Webhook → 你的短信桥接服务 → 阿里云/腾讯云短信
   └── 可选视觉模型（截图 OCR）
```

- Docker Compose 管理 app + Caddy。
- SQLite 数据放在 Docker 命名卷 `ledger_data`。
- 生产环境关闭演示登录和演示种子数据。
- 短信采用通用 webhook，核心代码不绑定具体云厂商。

---

## 2. 准备清单

| 项目 | 要求 |
| --- | --- |
| 云服务器 | Ubuntu 22.04/24.04，2C2G 起，系统盘 40GB+ |
| 域名 | 已备案（中国大陆服务器必须），A 记录指向服务器 |
| 端口 | 放行 22、80、443 |
| 短信 | 阿里云/腾讯云短信签名与模板，或已有短信网关 |
| 备份 | 至少每日一次，最好异地保存 |
| 合规 | 隐私政策、用户协议、ICP备案、个人信息保护影响评估 |

> 如果暂时没有短信通道，可以先在内网/本机演示，但**不要开放公网注册**。

---

## 3. 服务器初始化

```bash
# Ubuntu
sudo apt update && sudo apt upgrade -y
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"
newgrp docker

sudo ufw allow 22/tcp
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```

把项目放到服务器，例如：

```bash
sudo mkdir -p /opt/home-ledger
sudo chown "$USER":"$USER" /opt/home-ledger
# 用 scp / rsync / git 把 home-ledger 目录放进去
cd /opt/home-ledger
```

---

## 4. 生成生产配置

```bash
cp .env.production.example .env.production
chmod 600 .env.production
openssl rand -hex 48   # 填入 HOMELEDGER_SECRET
openssl rand -hex 48   # 填入 HOMELEDGER_SMS_WEBHOOK_SECRET
```

编辑 `.env.production`：

```dotenv
DOMAIN=ledger.yourdomain.com

HOMELEDGER_ENV=production
HOMELEDGER_DEMO_MODE=0
HOMELEDGER_SEED_DEMO=0
HOMELEDGER_SECRET=<第一串随机值>

HOMELEDGER_SMS_WEBHOOK_URL=https://sms-bridge.yourdomain.com/send
HOMELEDGER_SMS_WEBHOOK_SECRET=<第二串随机值>
```

必须确认：

- `HOMELEDGER_DEMO_MODE=0`：关闭 `123456` 演示登录；
- `HOMELEDGER_SEED_DEMO=0`：不写入演示家庭和演示账单；
- `HOMELEDGER_SECRET` 不是默认值，否则生产模式会拒绝启动；
- 不要提交 `.env.production` 到 Git。

### 可选：接入 OpenAI 兼容大模型

不配置也能运行；所有 AI 能力会自动使用规则引擎。

```dotenv
HOMELEDGER_LLM_ENABLED=1
HOMELEDGER_LLM_API_KEY=sk-...
HOMELEDGER_LLM_BASE_URL=https://api.deepseek.com
HOMELEDGER_LLM_MODEL=deepseek-chat
HOMELEDGER_LLM_TIMEOUT_SECONDS=15
```

也可以用 OpenAI / 通义千问兼容端点：

```dotenv
# OpenAI
HOMELEDGER_LLM_BASE_URL=https://api.openai.com/v1
HOMELEDGER_LLM_MODEL=gpt-4o-mini

# 通义千问兼容模式
HOMELEDGER_LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
HOMELEDGER_LLM_MODEL=qwen-plus
```

模型只负责：

- 语音文本 → JSON 槽位；
- Agent 目标 → 意图/月份/关注分类。

模型不负责：

- 金额计算；
- SQL 聚合；
- 改账本；
- 自动付款。

模型超时、HTTP 错误、非 JSON、字段缺失、金额与原话不一致时，自动回退到原有规则引擎。响应会带 `engine=llm|rules`。

> 隐私提示：启用模型后，语音原话和 Agent 目标会发送给模型供应商；账本明细不会随请求发送。上线前需在隐私政策中披露，并选择合规供应商。

---

## 5. 短信 Webhook 契约

`POST /api/v1/auth/request-code` 会调用你配置的 `HOMELEDGER_SMS_WEBHOOK_URL`。

请求体：

```json
{
  "mobile": "13800138000",
  "code": "482913",
  "scene": "login",
  "expires_minutes": 5
}
```

请求头：

```text
Content-Type: application/json; charset=utf-8
X-HomeLedger-Signature: <hex hmac-sha256>
```

签名校验示例（Node.js）：

```js
const crypto = require('crypto');
const expected = crypto
  .createHmac('sha256', process.env.HOMELEDGER_SMS_WEBHOOK_SECRET)
  .update(rawBody) // 原始请求体 Buffer，不要先 JSON.parse 再 stringify
  .digest('hex');
if (!crypto.timingSafeEqual(Buffer.from(expected), Buffer.from(signature))) {
  return res.status(401).end();
}
```

桥接服务负责：

1. 校验签名；
2. 校验手机号；
3. 调用阿里云/腾讯云短信发送模板；
4. 返回 2xx。

应用侧行为：

- webhook 失败：验证码记录会删除，接口返回 502；
- 60 秒内重复请求：429；
- 同一手机号每天最多 10 次（可配）；
- 验证码 5 分钟过期，最多尝试 5 次。

> 不要把验证码写进日志。生产环境必须使用已审核的短信模板。

---

## 6. 启动

```bash
cd /opt/home-ledger
docker compose --env-file .env.production config   # 检查变量是否解析
docker compose --env-file .env.production up -d --build
docker compose ps
docker compose logs -f app
```

Caddy 会自动申请 Let's Encrypt 证书。DNS 未生效或 80/443 未放行时，Caddy 会失败，先检查：

```bash
curl -I http://ledger.yourdomain.com
docker compose logs caddy
```

---

## 7. 上线验收

- [ ] `https://你的域名/api/health` 返回 200
- [ ] 登录页不再显示演示账号
- [ ] 获取验证码 → 手机收到短信 → 登录成功
- [ ] 新用户进入创建家庭引导
- [ ] 创建两人家庭 → 邀请伴侣 → 双方看到同一本账
- [ ] 导入一份真实账单 → 确认入账 → 看板更新
- [ ] 伴侣私密账目在对方视角不可见
- [ ] 提醒中心可查看、处理、忽略
- [ ] 数据导出 CSV 正常
- [ ] `docker compose restart` 后数据仍在
- [ ] 备份脚本可执行
- [ ] HTTPS 证书有效，HTTP 自动跳转 HTTPS

---

## 8. 备份与恢复

### 每日备份

```bash
docker compose exec -T app python deploy/backup_sqlite.py
```

备份文件位于容器 `/data/backups`，保留 14 天。建议宿主机 cron：

```cron
17 3 * * * cd /opt/home-ledger && docker compose exec -T app python deploy/backup_sqlite.py >> /var/log/home-ledger-backup.log 2>&1
```

再同步到对象存储/另一台机器：

```bash
# 示例：rclone / ossutil / restic，按你的云厂商配置
```

### 恢复

```bash
docker compose stop app
# 把选定的备份复制回卷内（或临时容器 cp）
docker compose run --rm -v ledger_data:/data app \
  sh -c 'cp /data/backups/home_ledger-YYYYMMDD-HHMMSS.db /data/home_ledger.db'
docker compose start app
```

恢复前先备份当前数据库，避免二次覆盖。

---

## 9. 更新与回滚

```bash
cd /opt/home-ledger
docker compose exec -T app python deploy/backup_sqlite.py
docker tag home-ledger-app:latest home-ledger-app:previous
docker compose --env-file .env.production build app
docker compose --env-file .env.production up -d app
curl -fsS https://你的域名/api/health
```

回滚：

```bash
docker tag home-ledger-app:previous home-ledger-app:latest
docker compose --env-file .env.production up -d app
```

> 当前项目还没有 Alembic 迁移；涉及表结构变更前必须备份，后续应补 Alembic。

---

## 10. 2C2G 低内存部署（不使用 Docker）

如果买的是 2 核 2G 轻量服务器，不要在这台机器上 `docker compose build`，改用 systemd 直接跑 Python + Caddy。

```bash
# 1. 2GB swap，降低导入峰值 OOM 风险
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab

# 2. 系统依赖
sudo apt update
sudo apt install -y python3.12 python3.12-venv python3-pip caddy
sudo timedatectl set-timezone Asia/Shanghai

# 3. 放代码并安装
sudo useradd --system --home /opt/home-ledger --shell /usr/sbin/nologin ledger
sudo mkdir -p /opt/home-ledger/data
sudo chown -R ledger:ledger /opt/home-ledger
# 把项目文件放到 /opt/home-ledger
cd /opt/home-ledger
sudo -u ledger python3.12 -m venv .venv
sudo -u ledger .venv/bin/pip install -r requirements.txt

# 4. 环境变量
sudo cp .env.production.example .env.production
sudo chmod 600 .env.production
sudo chown ledger:ledger .env.production

# 5. systemd
sudo cp deploy/home-ledger.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now home-ledger
sudo systemctl status home-ledger

# 6. Caddy（自动 HTTPS）
sudo cp deploy/Caddyfile.host /etc/caddy/Caddyfile
sudo sed -i "s/{\$DOMAIN}/ledger.yourdomain.com/" /etc/caddy/Caddyfile
sudo systemctl reload caddy
```

说明：

- 只跑 1 个 uvicorn worker；SQLite 不能多实例；
- Agent 定时任务随应用进程启动，不需要 Celery；
- 2GB 下 `uvicorn` + SQLite + Caddy 通常够用，但大账单导入会更慢；
- 升级代码后执行 `sudo systemctl restart home-ledger`。

---

## 11. 生产环境必须补的项

| 项 | 当前状态 | 上线要求 |
| --- | --- | --- |
| 登录 | 已接通用短信 webhook | 配置真实短信模板，关闭演示模式 |
| HTTPS | Caddy 自动签发 | 域名解析 + 80/443 |
| 数据 | SQLite 持久卷 | 每日备份 + 异地副本 |
| 推送 | 站内提醒中心 | 接微信服务号/订阅消息或短信，否则用户可能漏提醒 |
| OCR/LLM | 可选，未配置则图片提示 | 接合规供应商，签 DPA，去标识化 |
| 数据库 | SQLite 单 worker | 上量前迁 PostgreSQL + RLS |
| 异步任务 | 同步解析 + 单进程内 Agent 定时扫描 | 大批量导入/多副本前引入 Celery + Redis |
| 监控 | 日志 + `/api/health` | 接 Sentry/UptimeRobot/Prometheus |
| 合规 | 导出/注销已有 | ICP备案、隐私政策、PIPL/数据安全评估 |
| 账号安全 | 短信 + 限频 | 增加异常登录提醒、设备管理、风控 |

### 关于 SQLite 的硬限制

- 只能跑 **1 个 uvicorn worker**，不要开多副本写同一 SQLite；
- 月末大量账单导入会占用请求线程；
- 数据库文件损坏时恢复粒度是最近一次备份；
- 家庭数超过几百或需要多实例时，必须迁移到 PostgreSQL。

---

## 12. 最小上线路径建议

1. 先买域名 + 1 台 2C2G VPS；
2. 先接短信 webhook，完成一条真实短信闭环；
3. 用 3–5 个亲友家庭灰度，观察导入成功率、提醒打开率、错误日志；
4. 每天备份，至少保留 14 天；
5. 验证稳定后再考虑 ICP、正式隐私政策、微信触达和 PostgreSQL。

---

## 13. 常见问题

**Q：能不能不用 Docker？**  
可以：Python 3.12 + `pip install -r requirements.txt` + systemd + Nginx/Caddy。Docker 只是让环境一致、回滚简单。

**Q：能不能部署到 Railway / Render / Fly.io？**  
可以，但必须挂持久卷到 `/data`，并设置全部生产环境变量；SQLite 只允许单实例。国内访问和短信合规需单独评估。

**Q：为什么登录页没有演示账号了？**  
生产配置 `HOMELEDGER_DEMO_MODE=0` 会隐藏演示入口并禁用 `/auth/demo`。开发环境默认仍可使用演示账号。

**Q：为什么提醒只出现在网站里？**  
当前是站内提醒。H5/PWA 在国内 iOS 和微信内推送不可靠，正式上线需要微信服务号/小程序订阅消息或短信兜底。

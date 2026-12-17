"""应用配置。所有配置均可通过环境变量覆盖，默认值适合本机零配置体验。"""
from __future__ import annotations

import os
from pathlib import Path


def _bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("HOMELEDGER_DATA_DIR", BASE_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = Path(os.getenv("HOMELEDGER_DB", DATA_DIR / "home_ledger.db"))
APP_ENV = os.getenv("HOMELEDGER_ENV", "development")
IS_PRODUCTION = APP_ENV.lower() == "production"
SECRET_KEY = os.getenv("HOMELEDGER_SECRET", "home-ledger-local-demo-secret-change-in-production")
TOKEN_TTL_HOURS = int(os.getenv("HOMELEDGER_TOKEN_TTL_HOURS", "168"))
DEMO_SMS_CODE = os.getenv("HOMELEDGER_DEMO_CODE", "123456")
DEMO_MODE = _bool(os.getenv("HOMELEDGER_DEMO_MODE"), not IS_PRODUCTION)
SEED_DEMO_DATA = _bool(os.getenv("HOMELEDGER_SEED_DEMO"), not IS_PRODUCTION)
VISION_API_KEY = os.getenv("HOMELEDGER_VISION_API_KEY", "")
VISION_BASE_URL = os.getenv("HOMELEDGER_VISION_BASE_URL", "https://api.openai.com/v1")
VISION_MODEL = os.getenv("HOMELEDGER_VISION_MODEL", "gpt-4o-mini")

# OpenAI 兼容大模型：默认不启用；配置 key 后才启用。
LLM_API_KEY = os.getenv("HOMELEDGER_LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("HOMELEDGER_LLM_BASE_URL", "https://api.deepseek.com")
LLM_MODEL = os.getenv("HOMELEDGER_LLM_MODEL", "deepseek-chat")
LLM_ENABLED = _bool(os.getenv("HOMELEDGER_LLM_ENABLED"), bool(LLM_API_KEY))
LLM_TIMEOUT_SECONDS = int(os.getenv("HOMELEDGER_LLM_TIMEOUT_SECONDS", "15"))
LLM_MAX_TOKENS = int(os.getenv("HOMELEDGER_LLM_MAX_TOKENS", "1200"))

# 生产短信：POST 到自建/供应商桥接 webhook，由桥接服务调用阿里云/腾讯云短信。
SMS_WEBHOOK_URL = os.getenv("HOMELEDGER_SMS_WEBHOOK_URL", "")
SMS_WEBHOOK_SECRET = os.getenv("HOMELEDGER_SMS_WEBHOOK_SECRET", "")
SMS_CODE_TTL_MINUTES = int(os.getenv("HOMELEDGER_SMS_CODE_TTL_MINUTES", "5"))
SMS_RESEND_SECONDS = int(os.getenv("HOMELEDGER_SMS_RESEND_SECONDS", "60"))
SMS_DAILY_LIMIT = int(os.getenv("HOMELEDGER_SMS_DAILY_LIMIT", "10"))

# 轻量后台 Agent：定期扫描提醒并在周一生成复盘提醒。
AGENT_SCHEDULER_ENABLED = _bool(os.getenv("HOMELEDGER_AGENT_SCHEDULER"), True)
AGENT_SCHEDULER_INTERVAL_HOURS = int(os.getenv("HOMELEDGER_AGENT_SCHEDULER_INTERVAL_HOURS", "6"))


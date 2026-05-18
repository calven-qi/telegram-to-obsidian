#!/usr/bin/env python3
"""Telegram 收件箱机器人 - 将消息保存到 Obsidian vault"""

import os
import sys
from functools import wraps
from pathlib import Path

from dotenv import load_dotenv
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
)
from telegram.request import HTTPXRequest

# ============ 1. 配置加载 ============

load_dotenv(Path(__file__).parent / ".env")

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_ALLOWED_USER_IDS = {
    int(uid.strip())
    for uid in os.environ.get("TELEGRAM_ALLOWED_USER_IDS", "").split(",")
    if uid.strip()
}
VAULT_ROOT = Path(os.environ.get("VAULT_ROOT", "")).expanduser()
INBOX_DIR = os.environ.get("INBOX_DIR", "每日感悟")
ATTACHMENTS_DIR = os.environ.get("ATTACHMENTS_DIR", "每日感悟/attachments")
TIMEZONE = os.environ.get("TIMEZONE", "Asia/Shanghai")
TELEGRAM_PROXY_URL = os.environ.get("TELEGRAM_PROXY_URL", "").strip() or None

if not TELEGRAM_BOT_TOKEN:
    print("ERROR: TELEGRAM_BOT_TOKEN 未在 .env 中配置", file=sys.stderr)
    sys.exit(1)
if not VAULT_ROOT.exists():
    print(f"ERROR: VAULT_ROOT 不存在: {VAULT_ROOT}", file=sys.stderr)
    sys.exit(1)


# ============ 6. 鉴权中间件 ============

def require_auth(handler):
    """装饰器: 不在白名单的用户只收到 user_id 提示,不触发写入。"""
    @wraps(handler)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id
        if user_id not in TELEGRAM_ALLOWED_USER_IDS:
            await update.message.reply_text(
                f"Your Telegram user_id is: {user_id}\n"
                f"Add it to TELEGRAM_ALLOWED_USER_IDS in .env to enable inbox."
            )
            return
        return await handler(update, context)
    return wrapper


# ============ 5. Handlers ============

async def handle_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/start 命令: 始终回 user_id,方便首次启用。"""
    user_id = update.effective_user.id
    in_allowlist = user_id in TELEGRAM_ALLOWED_USER_IDS
    status = "✅ enabled" if in_allowlist else "⚠️ NOT in allowlist"
    await update.message.reply_text(
        f"Your Telegram user_id is: {user_id}\n"
        f"Inbox status: {status}\n"
        f"Vault: {VAULT_ROOT.name}"
    )


# ============ 7. main ============

def make_request(read_timeout: float = 30.0) -> HTTPXRequest:
    """构造 HTTPX 请求对象,显式指定 proxy 与较大 timeout,绕开 system proxy 默认超时。"""
    kwargs = dict(
        connect_timeout=10.0,
        read_timeout=read_timeout,
        write_timeout=30.0,
        pool_timeout=10.0,
    )
    if TELEGRAM_PROXY_URL:
        kwargs["proxy"] = TELEGRAM_PROXY_URL
    return HTTPXRequest(**kwargs)


def main():
    print(f"[bot] starting, vault={VAULT_ROOT}, allowed_users={TELEGRAM_ALLOWED_USER_IDS or 'NONE'}, proxy={TELEGRAM_PROXY_URL or 'env-default'}")
    app = (
        Application.builder()
        .token(TELEGRAM_BOT_TOKEN)
        .request(make_request())
        .get_updates_request(make_request(read_timeout=60.0))  # long polling 需要更长 read timeout
        .build()
    )
    app.add_handler(CommandHandler("start", handle_start))
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()

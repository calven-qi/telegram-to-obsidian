#!/usr/bin/env python3
"""Telegram 收件箱机器人 - 将消息保存到 Obsidian vault"""

import json
import logging
import os
import re
import sys
import traceback
from datetime import datetime
from functools import wraps
from logging.handlers import RotatingFileHandler
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from openai import OpenAI
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)
from telegram.request import HTTPXRequest

# ============ 0. 日志配置 ============

LOG_DIR = Path(__file__).parent / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_FILE = LOG_DIR / "bot.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s | %(message)s",
    handlers=[
        RotatingFileHandler(LOG_FILE, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8"),
        logging.StreamHandler(sys.stderr),
    ],
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("telegram").setLevel(logging.WARNING)
logger = logging.getLogger("inbox-bot")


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
URL_FETCH_TIMEOUT = int(os.environ.get("URL_FETCH_TIMEOUT", "5"))
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
OPENAI_WHISPER_MODEL = os.environ.get("OPENAI_WHISPER_MODEL", "whisper-1")
WHISPER_LANGUAGE = os.environ.get("WHISPER_LANGUAGE", "zh")
WHISPER_TIMEOUT = int(os.environ.get("WHISPER_TIMEOUT", "60"))

if not TELEGRAM_BOT_TOKEN:
    logger.error("TELEGRAM_BOT_TOKEN 未在 .env 中配置")
    sys.exit(1)
if not VAULT_ROOT.exists():
    logger.error(f"VAULT_ROOT 不存在: {VAULT_ROOT}")
    sys.exit(1)


# ============ 2. 辅助函数 ============

def now_local():
    return datetime.now(ZoneInfo(TIMEZONE))

def today_inbox_path() -> Path:
    """返回当天的 inbox 文件路径,若父目录缺失则创建。"""
    today = now_local().strftime("%Y-%m-%d")
    inbox_dir = VAULT_ROOT / INBOX_DIR
    inbox_dir.mkdir(parents=True, exist_ok=True)
    return inbox_dir / f"{today}-telegram-inbox.md"

def attachments_dir() -> Path:
    d = VAULT_ROOT / ATTACHMENTS_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d

def frontmatter_for_today() -> str:
    today = now_local().strftime("%Y-%m-%d")
    return (
        "---\n"
        f"title: \"{today} Telegram 收件箱\"\n"
        f"date: {today}\n"
        "tags:\n"
        "  - telegram\n"
        "  - inbox\n"
        "  - 每日感悟\n"
        "source: telegram-bot\n"
        "---\n\n"
    )

def append_section(kind_label: str, body: str):
    """把一条消息以 `## HH:MM · 类型` 块追加到当天 inbox 文件。"""
    path = today_inbox_path()
    hhmm = now_local().strftime("%H:%M")

    if not path.exists():
        path.write_text(frontmatter_for_today(), encoding="utf-8")

    section = f"## {hhmm} · {kind_label}\n{body}\n\n---\n\n"
    with path.open("a", encoding="utf-8") as f:
        f.write(section)


async def download_telegram_file(file_id: str, dest: Path, context: ContextTypes.DEFAULT_TYPE):
    """下载 Telegram 文件到指定路径。"""
    tg_file = await context.bot.get_file(file_id)
    await tg_file.download_to_drive(custom_path=str(dest))


def attachment_filename(extension: str) -> str:
    """返回时间戳风格的附件文件名。"""
    return now_local().strftime("%Y-%m-%d-%H%M%S") + "." + extension.lstrip(".")


DEAD_LETTER_FILE = Path(__file__).parent / "dead_letter.jsonl"

def write_dead_letter(update: Update, error: Exception):
    """把出错的消息以 JSON 一行追加到 dead_letter.jsonl。"""
    record = {
        "timestamp": now_local().isoformat(),
        "user_id": update.effective_user.id if update.effective_user else None,
        "message_id": update.message.message_id if update.message else None,
        "text": update.message.text if update.message else None,
        "caption": update.message.caption if update.message else None,
        "has_voice": bool(update.message and update.message.voice),
        "has_photo": bool(update.message and update.message.photo),
        "error": f"{type(error).__name__}: {error}",
        "traceback": traceback.format_exc(),
    }
    try:
        with DEAD_LETTER_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception as e:
        logger.error(f"dead_letter write FAILED: {e}")


# ============ 3. 转写适配器 ============

_openai_client = OpenAI(api_key=OPENAI_API_KEY, timeout=WHISPER_TIMEOUT) if OPENAI_API_KEY else None

def transcribe_voice(audio_path: Path) -> str | None:
    """调用 Whisper 转写,未配 Key 或失败返回 None。"""
    if _openai_client is None:
        return None
    try:
        with audio_path.open("rb") as f:
            resp = _openai_client.audio.transcriptions.create(
                model=OPENAI_WHISPER_MODEL,
                file=f,
                language=WHISPER_LANGUAGE,
            )
        return (resp.text or "").strip() or None
    except Exception as e:
        logger.warning(f"whisper failed: {e}")
        return None


# ============ 4. URL 标题抓取 ============

URL_REGEX = re.compile(r"https?://[^\s]+")

def extract_urls(text: str) -> list[str]:
    return URL_REGEX.findall(text or "")

def fetch_url_title(url: str) -> str | None:
    """抓取 URL 的 <title>,失败/超时/非 HTML 返回 None。"""
    proxies = None
    if TELEGRAM_PROXY_URL:
        proxies = {"http": TELEGRAM_PROXY_URL, "https": TELEGRAM_PROXY_URL}
    try:
        resp = requests.get(
            url,
            timeout=URL_FETCH_TIMEOUT,
            headers={"User-Agent": "Mozilla/5.0 (telegram-inbox-bot)"},
            allow_redirects=True,
            proxies=proxies,
        )
        if "text/html" not in resp.headers.get("Content-Type", ""):
            return None
        soup = BeautifulSoup(resp.text, "html.parser")
        if soup.title and soup.title.string:
            return soup.title.string.strip()
    except Exception:
        return None
    return None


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


@require_auth
async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        logger.info(f"text msg from {update.effective_user.id}, len={len(update.message.text or '')}")
        text = update.message.text or ""
        urls = extract_urls(text)
        is_forward = bool(update.message.forward_origin)

        if urls or is_forward:
            lines = []
            for url in urls:
                title = fetch_url_title(url)
                lines.append(f"🔗 {url}")
                if title:
                    lines.append(f"> 标题: {title}")
            if is_forward:
                origin = update.message.forward_origin
                origin_name = getattr(origin, "sender_user_name", None) \
                    or getattr(getattr(origin, "chat", None), "title", None) \
                    or "未知来源"
                lines.append(f"> 转发自: {origin_name}")
            lines.append("")
            lines.append("转发原文:" if is_forward else "正文:")
            lines.append(text)
            kind = "链接" if urls else "转发"
            append_section(kind, "\n".join(lines))
        else:
            append_section("文字", text)

        await update.message.reply_text("✓ 已收")
    except Exception as e:
        write_dead_letter(update, e)
        await update.message.reply_text("⚠️ 处理出错但消息已暂存(见 dead_letter.jsonl)")


@require_auth
async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        logger.info(f"photo msg from {update.effective_user.id}, has_caption={bool(update.message.caption)}")
        photo = update.message.photo[-1]  # 最大分辨率版本
        fname = attachment_filename("jpg")
        dest = attachments_dir() / fname
        await download_telegram_file(photo.file_id, dest, context)

        caption = update.message.caption
        body = f"![[{fname}]]"
        if caption:
            body += f"\n> 配文: {caption}"

        append_section("图片", body)
        await update.message.reply_text("✓ 已收")
    except Exception as e:
        write_dead_letter(update, e)
        await update.message.reply_text("⚠️ 处理出错但消息已暂存(见 dead_letter.jsonl)")


@require_auth
async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        logger.info(f"voice msg from {update.effective_user.id}, duration={update.message.voice.duration}s")
        voice = update.message.voice
        fname = attachment_filename("ogg")
        dest = attachments_dir() / fname
        await download_telegram_file(voice.file_id, dest, context)

        transcript = transcribe_voice(dest)

        if transcript:
            body = (
                f"> 原音: ![[{fname}]]\n"
                f"> 转写引擎: {OPENAI_WHISPER_MODEL}\n\n"
                f"{transcript}"
            )
            append_section("语音转写", body)
            reply = "✓ 已收 + 转写完成"
        elif _openai_client is None:
            body = (
                f"> 原音: ![[{fname}]]\n"
                f"> ⚠️ 转写未配置,只留原音"
            )
            append_section("语音", body)
            reply = "✓ 已收(暂无转写)"
        else:
            body = (
                f"> 原音: ![[{fname}]]\n"
                f"> ⚠️ 转写失败,见原音"
            )
            append_section("语音", body)
            reply = "✓ 已收(转写失败,见原音)"

        await update.message.reply_text(reply)
    except Exception as e:
        write_dead_letter(update, e)
        await update.message.reply_text("⚠️ 处理出错但消息已暂存(见 dead_letter.jsonl)")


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
    logger.info(f"starting, vault={VAULT_ROOT}, allowed_users={TELEGRAM_ALLOWED_USER_IDS or 'NONE'}, proxy={TELEGRAM_PROXY_URL or 'env-default'}")
    app = (
        Application.builder()
        .token(TELEGRAM_BOT_TOKEN)
        .request(make_request())
        .get_updates_request(make_request(read_timeout=60.0))  # long polling 需要更长 read timeout
        .build()
    )
    app.add_handler(CommandHandler("start", handle_start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.VOICE, handle_voice))
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()

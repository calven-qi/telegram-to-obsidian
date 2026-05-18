# telegram-inbox-bot

Telegram → Obsidian vault 快速捕获机器人。

## 启停

```bash
# 启动
launchctl load ~/Library/LaunchAgents/com.caoqi.telegram-inbox-bot.plist

# 停止
launchctl unload ~/Library/LaunchAgents/com.caoqi.telegram-inbox-bot.plist

# 重启(改了代码后)
launchctl unload ~/Library/LaunchAgents/com.caoqi.telegram-inbox-bot.plist
launchctl load ~/Library/LaunchAgents/com.caoqi.telegram-inbox-bot.plist

# 状态
launchctl list | grep telegram

# 日志
tail -f ~/telegram-inbox-bot/logs/bot.log
```

## 排错

- bot 不响应 → 看 `logs/stderr.log`
- 写盘失败 → 看 `dead_letter.jsonl` 是否有积压

## 已实现功能

- [x] 文字消息 → vault 当天 inbox(`每日感悟/YYYY-MM-DD-telegram-inbox.md`)
- [x] 语音消息 → 仅存原音 `.ogg` 到 `每日感悟/attachments/`,vault 嵌 wikilink(不转写;语音转文字在手机端 Telegram 输入框直接实现)
- [x] 图片消息(含 caption)→ 嵌入 vault
- [x] 转发消息 / 链接 → 抓 `<title>`,失败降级
- [x] 鉴权白名单(陌生人发消息只回 user_id,不污染 vault)
- [x] 失败兜底 `dead_letter.jsonl`,消息绝不丢
- [x] 日志切片 `RotatingFileHandler`(10MB × 5 份)
- [x] launchd 开机自启 + 崩溃 30 秒内自动重启
- [x] HTTP 代理支持(`TELEGRAM_PROXY_URL`)

## 安全建议

- `.env` 含 bot token,已 `chmod 600`,不要 commit
- bot token 如曾出现在截图/聊天里,建议用 BotFather `/revoke` 重新生成
- `.env` 与 `~/Library/LaunchAgents/com.caoqi.telegram-inbox-bot.plist` 建议手动备份到 1Password 或其他密码管理器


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
- 转写不工作 → 检查 `.env` 的 `OPENAI_API_KEY`
- 写盘失败 → 看 `dead_letter.jsonl` 是否有积压

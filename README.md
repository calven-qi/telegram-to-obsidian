# telegram-inbox-bot

Telegram → Obsidian vault 快速捕获机器人。给 bot 发消息(文字 / 图片 / 语音 / 转发),自动落到 Obsidian vault 当天的笔记。

## 工作原理

```
你 ──发消息──▶ Telegram bot ──long polling──▶ Mac 后台 Python 进程 ──写文件──▶ Obsidian vault
                                                       │
                                                       └─ launchd 守护:开机自启 + 崩溃 30 秒内自动重启
```

落地结构(以 2026-05-18 为例):

```
<vault>/每日感悟/
  ├── 2026-05-18-telegram-inbox.md     # 按天聚合,frontmatter + 每条 `## HH:MM · 类型` section
  └── attachments/
      ├── 2026-05-18-110205.jpg
      └── 2026-05-18-104511.ogg
```

## 已实现功能

- [x] 文字消息 → vault 当天 inbox(`<vault>/每日感悟/YYYY-MM-DD-telegram-inbox.md`)
- [x] 图片消息(含 caption)→ 嵌入 vault,原图存 `attachments/`
- [x] 语音消息 → 仅存原音 `.ogg` 到 `attachments/`,vault 嵌 wikilink(不转写)
- [x] 转发消息 / 链接 → 抓 `<title>`,失败降级
- [x] 鉴权白名单(陌生人发消息只回 user_id,不污染 vault)
- [x] 失败兜底 `dead_letter.jsonl`,消息绝不丢
- [x] 日志切片 `RotatingFileHandler`(10MB × 5 份)
- [x] launchd 开机自启 + 崩溃 30 秒内自动重启
- [x] HTTP 代理支持(`TELEGRAM_PROXY_URL`,Telegram 在大陆需翻墙)

## 初次安装

需要 Python 3.10+ 和 macOS。

```bash
# 1. 克隆
git clone https://github.com/calven-qi/telegram-to-obsidian.git ~/telegram-inbox-bot
cd ~/telegram-inbox-bot

# 2. 装依赖
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 3. 配置 .env
cp .env.example .env
chmod 600 .env
# 编辑 .env,填入:
#   TELEGRAM_BOT_TOKEN=<BotFather 拿到的 token>
#   VAULT_ROOT=<你的 Obsidian vault 绝对路径>
#   TELEGRAM_PROXY_URL=<可选,翻墙代理>
$EDITOR .env

# 4. 拿你的 Telegram numeric user_id
#    先前台启动 bot
.venv/bin/python bot.py
#    在 Telegram 中给 bot 发 /start,bot 回复 "Your Telegram user_id is: XXXXX"
#    Ctrl+C 停止,把 user_id 填进 .env 的 TELEGRAM_ALLOWED_USER_IDS

# 5. 部署 launchd(开机自启 + 崩溃重启)
#    把 plist 模板里的 YOUR_USERNAME 替换成你的 Mac 用户名:
sed "s/YOUR_USERNAME/$(whoami)/g" com.example.telegram-inbox-bot.plist > ~/Library/LaunchAgents/com.example.telegram-inbox-bot.plist
launchctl load ~/Library/LaunchAgents/com.example.telegram-inbox-bot.plist
```

## 启停

```bash
# 启动
launchctl load ~/Library/LaunchAgents/com.example.telegram-inbox-bot.plist

# 停止
launchctl unload ~/Library/LaunchAgents/com.example.telegram-inbox-bot.plist

# 重启(改了代码后)
launchctl unload ~/Library/LaunchAgents/com.example.telegram-inbox-bot.plist
launchctl load   ~/Library/LaunchAgents/com.example.telegram-inbox-bot.plist

# 状态(看 PID 即在跑)
launchctl list | grep telegram-inbox-bot

# 实时日志
tail -f ~/telegram-inbox-bot/logs/bot.log
```

## 排错

- bot 不响应 → 看 `~/telegram-inbox-bot/logs/stderr.log`(launchd 启动失败常见原因:路径不对、依赖没装)
- 启动报 `TimedOut` → 检查 `.env` 的 `TELEGRAM_PROXY_URL`,确认代理在跑且能访问 `api.telegram.org`
- 写盘失败 → 看 `~/telegram-inbox-bot/dead_letter.jsonl` 是否有积压

## 安全建议

- `.env` 含 bot token,已 `chmod 600`,**不要 commit**(已在 `.gitignore`)
- bot token 如曾出现在截图/聊天里,建议用 BotFather `/revoke` 重新生成
- 建议把 `.env` 和你部署后的 `~/Library/LaunchAgents/com.example.telegram-inbox-bot.plist` 手动备份到 1Password 或类似工具

## 技术栈

- Python 3.10+
- [python-telegram-bot](https://github.com/python-telegram-bot/python-telegram-bot) 21.6 — Bot 框架,long polling
- requests + beautifulsoup4 — URL 标题抓取
- macOS launchd — 进程守护

## License

MIT

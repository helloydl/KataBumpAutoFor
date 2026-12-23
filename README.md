# KataBump 自动续期（SeleniumBase CDP Mode + sing-box）

与 `bot-hosting` / `Enzonic` 保持完全一致的架构：
- 使用 `SeleniumBase` `activate_cdp_mode` 处理 Cloudflare Turnstile，杜绝「找不到按钮却返回绿灯」的假成功。
- 内置 `sing-box` 代理（`NODE_LINK`），强制 `katabump.com` 与 Cloudflare 挑战走代理出口。
- 支持 Gmail / Telegram 通知、定时随机延迟、失败自动脱敏日志并上传截图产物。

## Secrets 配置

| Secret | 必填 | 说明 |
| :--- | :--- | :--- |
| `EMAIL` | 是 | KataBump 登录邮箱（替换原 `USERS_JSON`，彻底清理假账号） |
| `PASSWORD` | 是 | KataBump 登录密码 |
| `NODE_LINK` | 推荐 | `sing-box` 代理节点链接（如 `hysteria2://...` / `vless://...`） |
| `GMAIL_USER` | 可选 | 发件 Gmail 邮箱 |
| `GMAIL_APP_PASSWORD` | 可选 | 16 位 Gmail 应用专用密码 |
| `MAIL_TO` | 可选 | 收件邮箱（默认同 `GMAIL_USER`） |
| `TG_BOT_TOKEN` | 可选 | Telegram Bot Token |
| `TG_CHAT_ID` | 可选 | Telegram Chat ID |

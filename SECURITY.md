# 安全与隐私说明

- 插件不读取、不保存聊天内容或用户信息；命令只解析当前消息中的 `/超表` 参数。
- 插件不访问外部网络。目录优先通过 AstrBot 的 OneBot bot action `fetch_sys_faces`（本地 WebSocket）刷新；失败时使用内置 `super_faces.json`。
- 插件不会读取或保存 OneBot / SnowLuma 的 access token；所有协议调用由 AstrBot 的 aiocqhttp 适配器完成。
- 发送内容仅为 QQ 系统表情的 `Face(id=数字编号)` 组件，不包含用户文本或链接。
- 可通过 `admin_only` 限制只允许 AstrBot 管理员使用，通过 `cooldown_seconds` 限制发送频率（默认 3 秒）。
- 日志只记录发送的超级表情编号与名称，不记录用户消息正文。
- 本插件面向 OneBot v11 / aiocqhttp；请确认你使用的协议端实现可信，且遵守 QQ 平台与所在群组规则。

# 安全与隐私说明

- 插件不读取、不保存聊天内容或用户信息；命令只解析当前消息中的 `/超表` 参数。
- 插件不访问外部网络。目录优先通过 AstrBot 的 OneBot bot action `fetch_sys_faces`（本地 WebSocket）刷新；失败时使用内置 `super_faces.json`。
- 插件不会读取或保存 OneBot / SnowLuma 的 access token；所有协议调用由 AstrBot 的 aiocqhttp 适配器完成。
- 发送内容仅为 QQ 系统表情的 `Face(id=数字编号)` 组件，不包含用户文本或链接。
- LLM 情绪功能开启时：
  - `on_llm_request` 会在 system prompt 末尾追加约 150 字的排版提示（不读取、不修改用户消息正文），要求模型在回复末尾输出 `[情绪:关键词]`；
  - `on_decorating_result` 在发送前移除该标记并匹配超级表情；标记不展示给用户；
  - 最终回复发送后按 `emotion_trigger_probability` 概率发送一个超级表情；关闭功能或概率为 0 时不注入提示词；
  - 另注册可选 `send_super_face(emotion)` 工具（模型仅传递一个情绪关键词/编号，不发送额外用户数据）；自动流程不再要求每轮调用该工具，以避免工具循环造成重复回复；
  - 提示词要求模型“不要向用户解释标记、不要调用工具”；但模型仍可能不遵守，这属于模型行为。
- 可通过 `admin_only` 限制只允许 AstrBot 管理员使用手动命令，通过 `cooldown_seconds` 限制手动发送频率（默认 3 秒）；情绪自动发送由概率控制。
- 日志只记录发送的超级表情编号与名称，不记录用户消息正文。
- 本插件面向 OneBot v11 / aiocqhttp；请确认你使用的协议端实现可信，且遵守 QQ 平台与所在群组规则。

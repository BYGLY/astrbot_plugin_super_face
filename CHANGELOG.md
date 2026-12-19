# Changelog

## 1.1.0 — 2026-12-20

- 替换为新 Logo（来自用户提供的 QQ 表情图片，PNG 160×160）。
- 新增 LLM 情绪超级表情：
  - 注册 `send_super_face` LLM 工具：模型传入最符合当前回复情绪的关键词；
  - `on_llm_request` 注入约 130 字的简短系统提示，要求每次回复最后调用一次工具；
  - 情绪关键词按“编号 → 精确名称/别名 → 搜索 → 同义词 → 包含词”匹配超级表情；
  - 工具只记录待发送表情；`after_message_sent` 在最终回复发送完成后按 `emotion_trigger_probability`（默认 50%）发送单独的 Face 消息；
  - 新增配置 `emotion_enabled`（默认开）、`emotion_trigger_probability`（0–100，默认 50）；
  - 非 OneBot 平台、关闭情绪功能或概率为 0 时不注入提示词；发送失败兜底不抛出；
  - 情绪表情也打印 `Prepare to send` 日志。
- 新增 13 项情绪工具/概率/提示词测试，测试总数 39 项。

## 1.0.0 — 2026-12-19

- 初始版本：通过 OneBot v11 发送 QQ 超级表情。
- 支持 `/超表`（别名 `/超级表情`）：
  - 按编号或名称/别名发送；
  - `/超表 搜索 <关键词>`、`/超表 列表 [页码]`、`/超表 随机 [关键词]`、`/超表 帮助`；
- 支持 SnowLuma `fetch_sys_faces` 动态刷新目录，失败回退内置 `super_faces.json`（146 个数字 ID 超级表情）；
- 支持管理员开关与用户冷却配置；
- 返回 `Face` 组件走 AstrBot 正常回复流程，SnowLuma 自动编码为 super 表情格式（`commonElem` serviceType=37）；
- 26 项测试覆盖目录解析、搜索、命令、权限、冷却、动态刷新与回退。

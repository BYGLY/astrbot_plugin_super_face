# AstrBot QQ 超级表情

`astrbot_plugin_super_face` 让 AstrBot 通过 OneBot v11 发送 **QQ 超级表情**（大号动态系统表情，super 格式）。

> 当前版本：1.1.0
>
> 适用 AstrBot：`>=4.30.0,<5`
>
> 已在 **SnowLuma + aiocqhttp** 环境验证协议支持。

## OneBot 能发超级表情吗？

可以，但取决于 OneBot 实现：

- **QQ 超级表情**是 QQ 系统表情的 super 格式（`aniStickerType > 0`）。在 **SnowLuma** 中，发送标准 OneBot `face` 段（`type=face, data.id=系统表情编号`）时，SnowLuma 会查询表情目录，把带 super 元数据的编号编码成 `commonElem`（`serviceType=37`）发送；未指定 `large` 时默认按 `large=true` 处理。
- 因此插件只需要返回 AstrBot 的 `Face(id=编号)` 组件，由 AstrBot 正常回复流程发送；SnowLuma 自动把它变成超级表情。
- **不是所有 OneBot 实现都支持**：如果协议端只是把 `face` 当普通小表情发送，就不会变成超级表情。请使用 SnowLuma 或确认你的协议端支持 super face 格式。
- **`mface` 是另一回事**：`mface` 是 QQ 商城表情/收藏大表情，需要 `emoji_id`、`emoji_package_id`、`key` 等字段（SnowLuma 还有 `send_custom_face` 扩展）；和本插件的系统“超级表情”不同。

本目录的 `super_faces.json` 是从 SnowLuma 的 `fetch_sys_faces` 目录导出的 **可发送数字编号超级表情**（当前 146 个，含“超级表情”“QQ黄脸”等包）。Unicode emoji 条目不能通过 `face` 编号发送，未收录。

## 命令

主命令：`/超表`，别名：`/超级表情`。

```text
/超表 311             发送编号 311 的超级表情（打call）
/超表 打call           按名称发送（前导 / 也可：/超表 /打call）
/超表 随机             随机发送一个超级表情
/超表 随机 打           在名称包含“打”的超级表情中随机
/超表 搜索 打           搜索编号/名称/别名
/超表 列表             浏览目录（每页 20 个）
/超表 列表 2           第 2 页
/超表 帮助             显示帮助
```

同义写法：`/超级表情 311`、`/超表 id 311`、`/超表 #311`。

例子：

```text
/超表 311        → 直接发送 311 打call 超级表情
/超表 比心        → 精确匹配 319 比心 并发送
/超表 搜索 庆祝    → 返回匹配的编号/名称，不发送
```

## 配置

进入 AstrBot WebUI → 插件 → **QQ 超级表情** → 配置。

| 配置 | 默认 | 说明 |
|---|---|---|
| `emotion_enabled` | 开 | 启用 LLM 情绪超级表情：注入简短提示词，并注册 `send_super_face` 工具 |
| `emotion_trigger_probability` | `50` | 最终回复发送后，实际发送匹配超级表情的概率（%）；0 不发送，100 必定发送 |
| `enabled` | 开 | 插件总开关（手动 `/超表` 命令） |
| `admin_only` | 关 | 开启后仅 AstrBot 管理员可使用 `/超表` |
| `cooldown_seconds` | `3` | 同一用户两次手动发送的最短间隔（秒）；`0` 不限制 |

## LLM 情绪超级表情

本插件注册了 LLM 工具 **`send_super_face`**，并会在每次 LLM 请求的系统提示词末尾追加一段简短指令（约 130 字）：

```text
【超级表情】每次回复的最后，调用一次 send_super_face 工具，
emotion 填最符合当前回复情绪的一个简短关键词，例如：开心、比心、庆祝、
打call、超级赞、流泪、生气、惊吓、害羞、崇拜、贴贴、敲敲、晚安、emo、无语。
只调用一次；不要向用户提及该工具或关键词；如果回复不适合表达情绪可以不调用。
```

完整流程：

```text
用户消息 → LLM 生成回复（最后调用 send_super_face(emotion="开心")）
         → 工具匹配超级表情并记录，不立即发送
         → LLM 最终回复正常发出
         → after_message_sent 按 emotion_trigger_probability 概率发送匹配的超级表情
```

匹配规则：

1. 数字编号（`"311"`）→ 对应编号的超级表情；
2. 精确名称或别名（`"开心"`、`"比心"`、`"打call"`…）；
3. 名称/别名/编号/表情包包含关键词（如 `"非常开心"` → 开心）；
4. 常见情绪同义词：`高兴/兴奋`→开心、`加油/鼓励`→打call、`伤心/难过`→流泪、`感谢/喜欢`→比心、`点赞/厉害`→超级赞、`生气/愤怒`→生气、`惊讶/震惊`→惊吓、`晚安/困`→晚安、`emo/低落`→emo 等；
5. 都不匹配时，工具会返回可选关键词提示，模型可换一个词再试（不会乱发）。

配置要点：

- `emotion_enabled` 关闭或 `emotion_trigger_probability=0` 时：**不注入提示词**、工具直接返回 disabled，不产生额外 token 消耗；
- 概率只影响**最终是否发送**，模型仍会输出情绪关键词并调用工具；设置 50 表示约一半的回复会得到一张超级表情，设为 100 则每次都发；
- 情绪表情在**最终回复发送完成后**作为单独一条 Face 消息发送（不混入原回复正文）；也会打印 `Prepare to send` 日志；
- 手动 `/超表` 命令的 `cooldown_seconds` 只限制手动命令，不影响情绪表情的触发概率；
- 只有 OneBot / aiocqhttp 平台会注入提示词与发送；其它平台自动跳过；
- 该功能不会修改 LLM 回复正文，不把用户消息额外发送到外部网络；提示词只增加约 130 字 system prompt 和一次工具调用。
- 想完全关闭：设 `emotion_enabled=false`，或把概率设为 0。

## 目录刷新

- 插件启动时加载内置 `super_faces.json`；
- 每次使用前（缓存 6 小时内）会尝试通过 OneBot 调用 SnowLuma 扩展 action `fetch_sys_faces`，自动刷新超级表情目录；
- 如果协议端没有该 action（例如非 SnowLuma 的 OneBot 实现）或调用失败，则静默回退内置目录；
- 刷新失败后 10 分钟内不再重试，避免拖慢命令。

目录条目只保留数字 ID 且 `is_super=true` 的 QQ 系统表情，与 `face` 段可发送范围一致。

## 发送与兼容性

- 只支持 **OneBot v11 / aiocqhttp** 平台；其它平台（QQ 官方、Telegram 等）会提示不支持，也不会注入情绪提示词；
- 手动命令直接返回 `Face(id=...)`，由 AstrBot 的 RespondStage 正常发送（因此会打印 `Prepare to send` 日志）；情绪表情在最终回复发送后通过 `event.send` / context 发送，同样打印 `Prepare to send`；
- 不修改 LLM 回复正文；只注册 `send_super_face` 工具并追加简短系统提示词；
- 只使用 AstrBot 的 bot action（本地 WS）和内置 JSON，不访问外部网络。

## 安装

将整个 `astrbot_plugin_super_face` 目录放入 AstrBot 的 `data/plugins/`，在 WebUI 重载插件；或在 WebUI 上传 ZIP。

## 开发与测试

```bash
python -m unittest discover -s tests -v
```

无需安装 AstrBot；测试内使用 AstrBot 接口桩。

测试覆盖：

- 内置目录加载（146 个数字 ID 超级表情，含 311 打call、319 比心、5 流泪）；
- SnowLuma `fetch_sys_faces` 返回解析（只保留数字 ID + `is_super=true`，兼容 `data` 包装）；
- 搜索/精确名称/别名/分页/帮助文本；
- `/超表 311`、`/超表 打call`、`/超表 随机`、`/超表 搜索`、`/超表 列表`、未知编号；
- 管理员开关、冷却、关闭开关、非 OneBot 平台提示；
- SnowLuma 目录动态刷新失败时回退内置目录；
- LLM 情绪超级表情：提示词注入/不重复注入/关闭或概率 0 跳过；情绪同义词与包含词匹配；工具记录待发送表情；概率 0/50/100 门控；最终回复后发送；非 OneBot 跳过；发送失败兜底；`Prepare to send` 日志。

当前共 39 项测试。

## 免责声明

本插件仅通过 OneBot 协议发送 QQ 系统表情；超级表情的实际渲染由 QQ 客户端与协议端决定，不同协议端/QQ 版本的表现可能不同。使用请遵守 QQ 与所在群组的规则。

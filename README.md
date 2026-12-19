# AstrBot QQ 超级表情

`astrbot_plugin_super_face` 让 AstrBot 通过 OneBot v11 发送 **QQ 超级表情**（大号动态系统表情，super 格式）。

> 当前版本：1.0.0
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
| `enabled` | 开 | 插件总开关 |
| `admin_only` | 关 | 开启后仅 AstrBot 管理员可使用 `/超表` |
| `cooldown_seconds` | `3` | 同一用户两次发送的最短间隔（秒）；`0` 不限制 |

## 目录刷新

- 插件启动时加载内置 `super_faces.json`；
- 每次使用前（缓存 6 小时内）会尝试通过 OneBot 调用 SnowLuma 扩展 action `fetch_sys_faces`，自动刷新超级表情目录；
- 如果协议端没有该 action（例如非 SnowLuma 的 OneBot 实现）或调用失败，则静默回退内置目录；
- 刷新失败后 10 分钟内不再重试，避免拖慢命令。

目录条目只保留数字 ID 且 `is_super=true` 的 QQ 系统表情，与 `face` 段可发送范围一致。

## 发送与兼容性

- 只支持 **OneBot v11 / aiocqhttp** 平台；其它平台（QQ 官方、Telegram 等）会提示不支持；
- 命令直接返回 `Face(id=...)`，由 AstrBot 的 RespondStage 正常发送（因此会打印 `Prepare to send` 日志）；
- 不会修改 LLM 输出，不注册 LLM 工具，不主动在无关会话发消息；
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
- SnowLuma 目录动态刷新失败时回退内置目录。

## 免责声明

本插件仅通过 OneBot 协议发送 QQ 系统表情；超级表情的实际渲染由 QQ 客户端与协议端决定，不同协议端/QQ 版本的表现可能不同。使用请遵守 QQ 与所在群组的规则。

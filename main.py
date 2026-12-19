# -*- coding: utf-8 -*-
"""astrbot_plugin_super_face — 通过 OneBot 发送 QQ 超级表情（作者 BYGLY）

命令：
  /超表 <编号或名称>   发送对应的 QQ 超级表情
  /超表 随机 [关键词]   随机发送一个超级表情
  /超表 搜索 <关键词>   搜索编号/名称/别名
  /超表 列表 [页码]     浏览全部超级表情
  /超表 帮助           显示帮助
  /超级表情 为同义命令。

原理：
- QQ 的“超级表情”对应 QQ 系统表情的 super 格式（aniStickerType > 0）。
- SnowLuma 会在 OneBot `face` 段（id=系统表情编号，large 默认 true）发送时
  自动查询目录并编码成 super 格式（commonElem serviceType=37）；
  因此本插件只返回 AstrBot 的 Face 组件，由 AstrBot 走正常回复流程发送。
- SnowLuma 的 fetch_sys_faces 扩展 action 可用于刷新目录；不可用时回退到
  插件内置的 super_faces.json（只包含可用 face 段发送的数字 ID）。
"""

from __future__ import annotations

import asyncio
import random
import re
import time
from typing import Any

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.message_components import Face, Plain
from astrbot.api.star import Context, Star

try:  # AstrBot 命令解析器的贪婪参数
    from astrbot.core.star.filter.command import GreedyStr
except Exception:  # pragma: no cover - 仅用于没有 AstrBot 的独立测试
    GreedyStr = str  # type: ignore[assignment,misc]

try:  # AstrBot 以包形式加载插件
    from .catalog import (
        apply_face_replacements,
        find_by_name,
        load_bundled_catalog,
        match_emotion,
        parse_command,
        parse_snowluma_catalog,
        render_help,
        render_list,
        render_search,
        search_faces,
    )
except ImportError:  # 方便直接作为脚本/测试模块加载
    from catalog import (
        apply_face_replacements,
        find_by_name,
        load_bundled_catalog,
        match_emotion,
        parse_command,
        parse_snowluma_catalog,
        render_help,
        render_list,
        render_search,
        search_faces,
    )

PLUGIN_VERSION = "1.1.2"

# 情绪标记：模型在最终回复末尾输出 [情绪:开心]，插件在发送前移除并匹配表情。
# 不使用工具调用来做每轮自动情绪，避免 AstrBot 工具循环/流式输出造成两次回复。
EMOTION_TAG_RE = re.compile(
    r"[\[【（(]\s*(?:情绪|心情|表情|super[_\s-]?face)\s*[:：]\s*([^\[\]【】()（）\n]{1,20})\s*[\]】）)]",
    re.IGNORECASE,
)

EMOTION_INSTRUCTION = (
    "\n【超级表情】每次回复的最后，另起一行只输出一个情绪标记，格式严格为 [情绪:关键词]，"
    "例如 [情绪:开心]。关键词填最符合当前回复情绪的一个简短词，例如：开心、比心、庆祝、"
    "打call、超级赞、流泪、生气、惊吓、害羞、崇拜、贴贴、敲敲、晚安、emo、无语。"
    "系统会自动移除标记并匹配发送超级表情；不要向用户解释标记，不要调用 send_super_face 工具；"
    "不适合表达情绪时可以不加标记。"
)

CATALOG_TTL_SECONDS = 6 * 60 * 60
CATALOG_RETRY_SECONDS = 10 * 60
CATALOG_FETCH_TIMEOUT_SECONDS = 8


class SuperFacePlugin(Star):
    """QQ 超级表情命令插件。"""

    def __init__(self, context: Context, config: AstrBotConfig | None = None):
        super().__init__(context)
        self.config = config if config is not None else {}
        self._bundled_catalog = load_bundled_catalog()
        self._catalog: list[dict[str, Any]] = list(self._bundled_catalog)
        self._catalog_updated_at = 0.0
        self._catalog_retry_at = 0.0
        self._cooldowns: dict[tuple[str, str], float] = {}

    # ------------------------------------------------------------------ config
    def _cfg(self, key: str, default: Any = None) -> Any:
        try:
            value = self.config.get(key, default)
            return default if value is None else value
        except Exception:  # noqa: BLE001
            return default

    def _cfg_bool(self, key: str, default: bool) -> bool:
        value = self._cfg(key, default)
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on", "是", "开", "启用"}
        return bool(value)

    def _cfg_int(self, key: str, default: int) -> int:
        try:
            return int(self._cfg(key, default))
        except (TypeError, ValueError):
            return default

    # ------------------------------------------------------------- event helpers
    @staticmethod
    def _sender_id(event: AstrMessageEvent) -> str:
        try:
            return str(event.get_sender_id() or "")
        except Exception:  # noqa: BLE001
            return ""

    @staticmethod
    def _is_onebot_event(event: AstrMessageEvent) -> bool:
        """判断是否为 aiocqhttp/OneBot 事件（Face 段可由其渲染）。"""
        try:
            if hasattr(event, "bot"):
                return True
            return str(event.get_platform_name() or "").lower() == "aiocqhttp"
        except Exception:  # noqa: BLE001
            return False

    # ------------------------------------------------------------------- catalog
    async def _get_catalog(self, event: AstrMessageEvent) -> list[dict[str, Any]]:
        """优先从 SnowLuma 扩展 action 刷新目录，失败时使用内置目录。"""
        now = time.monotonic()
        if (
            self._catalog
            and self._catalog_updated_at
            and now - self._catalog_updated_at < CATALOG_TTL_SECONDS
        ):
            return self._catalog
        if now < self._catalog_retry_at:
            return self._catalog or self._bundled_catalog

        bot = getattr(event, "bot", None)
        if bot is not None and hasattr(bot, "call_action"):
            try:
                data = await asyncio.wait_for(
                    bot.call_action("fetch_sys_faces", refresh=False),
                    timeout=CATALOG_FETCH_TIMEOUT_SECONDS,
                )
                faces = parse_snowluma_catalog(data)
                if faces:
                    self._catalog = faces
                    self._catalog_updated_at = now
                    logger.debug(
                        "[super_face] 已从 SnowLuma 刷新超级表情目录: %s 个",
                        len(faces),
                    )
                    return faces
            except Exception as exc:  # noqa: BLE001
                # 协议端没有该扩展 action 或暂时失败：静默回退内置目录。
                logger.debug(
                    "[super_face] SnowLuma 目录刷新失败，使用内置目录: %s",
                    type(exc).__name__,
                )

        self._catalog_retry_at = now + CATALOG_RETRY_SECONDS
        if not self._catalog:
            self._catalog = list(self._bundled_catalog)
        return self._catalog

    # ------------------------------------------------------------------ cooldown
    def _cooldown_key(self, event: AstrMessageEvent) -> tuple[str, str]:
        return (
            str(getattr(event, "unified_msg_origin", "") or ""),
            self._sender_id(event),
        )

    def _cooldown_remaining(self, event: AstrMessageEvent) -> float:
        seconds = max(0, min(60, self._cfg_int("cooldown_seconds", 3)))
        if seconds <= 0:
            return 0.0
        last = self._cooldowns.get(self._cooldown_key(event), 0.0)
        return max(0.0, last + seconds - time.monotonic())

    def _mark_cooldown(self, event: AstrMessageEvent) -> None:
        if max(0, min(60, self._cfg_int("cooldown_seconds", 3))) <= 0:
            return
        if len(self._cooldowns) > 2048:
            self._cooldowns.clear()
        self._cooldowns[self._cooldown_key(event)] = time.monotonic()

    def _emotion_probability(self) -> int:
        return max(0, min(100, self._cfg_int("emotion_trigger_probability", 50)))

    def _replace_rules(self) -> list[dict[str, Any]]:
        value = self._cfg("face_replace_rules", [])
        if not isinstance(value, list):
            return []
        return [rule for rule in value if isinstance(rule, dict)]

    def _apply_replacements(
        self, catalog: list[dict[str, Any]], face: dict[str, Any]
    ) -> dict[str, Any]:
        replaced = apply_face_replacements(catalog, face, self._replace_rules())
        if replaced["id"] != face["id"]:
            logger.debug(
                "[super_face] 表情替换: %s %s -> %s %s",
                face["id"],
                face.get("name", ""),
                replaced["id"],
                replaced.get("name", ""),
            )
        return replaced

    def _log_prepare_to_send(
        self, event: AstrMessageEvent, chain: MessageChain
    ) -> None:
        """主动发送情绪表情时补打与 AstrBot 相同格式的发送日志。"""
        outline = ""
        try:
            outline_fn = getattr(event, "_outline_chain", None)
            if callable(outline_fn):
                outline = outline_fn(chain.chain)
            else:
                outline = "".join(
                    getattr(component, "text", "") or "[表情]"
                    for component in chain.chain
                )
        except Exception:  # noqa: BLE001
            outline = "[表情]"
        try:
            sender_name = event.get_sender_name()
            sender_id = event.get_sender_id()
        except Exception:  # noqa: BLE001
            sender_name = ""
            sender_id = ""
        logger.info(
            f"Prepare to send - {sender_name}/{sender_id}: {outline}",
            extra={"category": "user_chat"},
        )

    # --------------------------------------------------------------------- send
    async def _send_face(self, event: AstrMessageEvent, face: dict[str, Any]):
        """通过 AstrBot 正常回复流程发送一个 Face 组件（SnowLuma 会渲染为超级表情）。"""
        if not self._is_onebot_event(event):
            yield event.plain_result(
                "当前平台不是 OneBot（aiocqhttp），无法发送 QQ 超级表情。\n"
                "请在 SnowLuma/OneBot v11 平台使用。"
            )
            return

        remaining = self._cooldown_remaining(event)
        if remaining > 0:
            yield event.plain_result(f"太快啦，请 {remaining:.1f} 秒后再试。")
            return

        face_id = int(face["id"])
        self._mark_cooldown(event)
        try:
            yield event.chain_result([Face(id=face_id)])
            logger.info(
                "[super_face] 发送超级表情: id=%s name=%s",
                face_id,
                face.get("name", ""),
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "[super_face] 发送超级表情失败: id=%s %s",
                face_id,
                type(exc).__name__,
            )
            yield event.plain_result("发送超级表情失败，请稍后再试。")

    # ------------------------------------------------------------------- command
    @filter.command("超表", alias={"超级表情"})
    async def cmd_super_face(
        self,
        event: AstrMessageEvent,
        query: GreedyStr = GreedyStr,
    ):
        """QQ 超级表情：/超表 <编号或名称>、/超表 随机、/超表 搜索 <词>、/超表 列表 [页]。"""
        if not self._cfg_bool("enabled", True):
            return

        if self._cfg_bool("admin_only", False):
            try:
                is_admin = bool(event.is_admin())
            except Exception:  # noqa: BLE001
                is_admin = False
            if not is_admin:
                yield event.plain_result("该命令仅管理员可用。")
                return

        raw = "" if query is GreedyStr or query is None else str(query).strip()
        action, arg = parse_command(raw)
        catalog = await self._get_catalog(event)

        if action == "help":
            yield event.plain_result(render_help(len(catalog)))
            return
        if not catalog:
            yield event.plain_result("超级表情目录为空，请稍后再试。")
            return

        if action == "list":
            yield event.plain_result(render_list(catalog, arg or 1))
            return

        if action == "search":
            if not arg:
                yield event.plain_result("用法：/超表 搜索 <关键词>")
                return
            yield event.plain_result(render_search(catalog, arg))
            return

        if action == "random":
            if arg:
                candidates, _total = search_faces(catalog, arg, limit=len(catalog))
                if not candidates:
                    yield event.plain_result(
                        f"没有找到包含“{arg}”的超级表情。\n可用：/超表 列表"
                    )
                    return
            else:
                candidates = catalog
            face = random.choice(candidates)
            face = self._apply_replacements(catalog, face)
            async for result in self._send_face(event, face):
                yield result
            return

        if action == "send":
            try:
                face_id = int(arg)
            except (TypeError, ValueError):
                yield event.plain_result("编号必须是数字。")
                return
            face = next((item for item in catalog if item["id"] == face_id), None)
            if face is None:
                yield event.plain_result(
                    f"编号 {face_id} 不在超级表情目录中。\n"
                    "可用 /超表 搜索 <关键词> 或 /超表 列表 查看。"
                )
                return
            face = self._apply_replacements(catalog, face)
            async for result in self._send_face(event, face):
                yield result
            return

        # lookup：精确名称/别名 → 多个候选 → 相关搜索
        matches = find_by_name(catalog, arg)
        if len(matches) == 1:
            face = self._apply_replacements(catalog, matches[0])
            async for result in self._send_face(event, face):
                yield result
            return
        if len(matches) > 1:
            lines = [f"“{arg}”匹配到多个超级表情："]
            lines.extend(f"{item['id']}  {item['name']}" for item in matches[:20])
            lines.extend(["", "请用编号发送：/超表 <编号>"])
            yield event.plain_result("\n".join(lines))
            return

        related, total = search_faces(catalog, arg, limit=10)
        if related:
            lines = [f"没有找到名称“{arg}”，相关超级表情（共 {total} 个）："]
            lines.extend(f"{item['id']}  {item['name']}" for item in related)
            lines.extend(["", "发送：/超表 <编号>"])
            yield event.plain_result("\n".join(lines))
            return
        yield event.plain_result(
            f"没有找到“{arg}”对应的超级表情。\n"
            "可用 /超表 列表 或 /超表 搜索 <关键词>。"
        )

    # ------------------------------------------------------- LLM 情绪超级表情
    @filter.on_llm_request()
    async def on_llm_request(self, event: AstrMessageEvent, req: Any) -> None:
        """在 LLM 请求里注入“每轮回复后输出情绪关键词”的简短提示。"""
        try:
            if not self._cfg_bool("emotion_enabled", True):
                return
            if self._emotion_probability() <= 0:
                return
            if not self._is_onebot_event(event):
                return
            current = str(getattr(req, "system_prompt", "") or "")
            if "【超级表情】" in current:
                return
            req.system_prompt = current + EMOTION_INSTRUCTION
        except Exception as exc:  # noqa: BLE001
            logger.debug(
                "[super_face] 注入情绪提示词失败: %s", type(exc).__name__
            )

    @filter.llm_tool(name="send_super_face")
    async def send_super_face(self, event: AstrMessageEvent, emotion: str) -> str:
        """直接记录一个指定情绪/编号的 QQ 超级表情（可选工具）。

        日常每轮回复的情绪由回复末尾的 [情绪:关键词] 标记自动处理，通常不需要调用本工具。
        仅当用户明确要求直接发送某个超级表情时，可单独调用一次；不要在同一轮同时输出正文，
        避免工具循环造成重复回复。插件会在最终回复发送后按配置概率发送匹配的超级表情。

        Args:
            emotion(string): 情绪关键词或超级表情编号，例如 开心、比心、庆祝、打call、超级赞、流泪、生气、惊吓、害羞、崇拜、贴贴、敲敲、晚安、emo、无语，或 311。
        """
        if not self._cfg_bool("emotion_enabled", True):
            return "情绪超级表情功能未开启，无需调用。"
        if self._emotion_probability() <= 0:
            return "情绪超级表情当前触发概率为 0，无需调用。"
        if not self._is_onebot_event(event):
            return "当前平台不是 OneBot，无法发送超级表情。"
        keyword = str(emotion or "").strip()
        if not keyword:
            return "emotion 不能为空，请传入一个情绪关键词。"
        catalog = await self._get_catalog(event)
        face = match_emotion(catalog, keyword)
        if face is None:
            return (
                f"没有找到与“{keyword}”匹配的超级表情；请换成更常见的情绪词，"
                "例如 开心、比心、庆祝、打call、超级赞、流泪、生气、惊吓、"
                "害羞、崇拜、贴贴、敲敲、晚安、emo、无语。"
            )
        face = self._apply_replacements(catalog, face)
        try:
            event.set_extra("_super_face_emotion_face", face)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "[super_face] 记录情绪表情失败: %s", type(exc).__name__
            )
            return "记录情绪表情失败。"
        logger.debug(
            "[super_face] LLM 情绪关键词: %s -> %s %s",
            keyword,
            face["id"],
            face["name"],
        )
        return (
            f"已记录情绪“{keyword}”对应的超级表情 {face['id']} {face['name']}；"
            "它会在最终回复发送后按概率决定是否发送。现在请直接输出最终回复，"
            "不要再次调用工具，也不要在回复中提及本工具或关键词。"
        )

    @filter.on_decorating_result(priority=10)
    async def on_decorating_result(self, event: AstrMessageEvent) -> None:
        """在发送前移除 LLM 回复末尾的 [情绪:关键词] 标记并记录匹配结果。

        标记不通过工具调用产生，因此不会触发 AstrBot 的二次 LLM 请求，可避免
        “先发送流式正文 + 工具返回后再生成一遍”的重复回复。优先级 10 高于
        输出美化插件（5）与分段插件，确保标记先被清理。
        """
        try:
            if not self._cfg_bool("emotion_enabled", True):
                return
            result = event.get_result()
            if not result or not getattr(result, "chain", None):
                return
            if getattr(result, "_super_face_tag_processed", False):
                return
            setattr(result, "_super_face_tag_processed", True)

            keyword: str | None = None
            changed = False
            new_chain = []
            for component in result.chain:
                if isinstance(component, Plain):
                    text = getattr(component, "text", "") or ""
                    matches = list(EMOTION_TAG_RE.finditer(text))
                    if matches:
                        changed = True
                        if keyword is None:
                            keyword = matches[0].group(1).strip()
                        text = EMOTION_TAG_RE.sub("", text)
                        component.text = text.rstrip()
                    if not (component.text or "").strip():
                        continue
                new_chain.append(component)

            if not changed:
                return
            if new_chain:
                result.chain = new_chain
            if not keyword:
                return
            catalog = await self._get_catalog(event)
            face = match_emotion(catalog, keyword)
            if face is None:
                logger.debug(
                    "[super_face] 情绪标记未匹配到超级表情: %s", keyword
                )
                return
            face = self._apply_replacements(catalog, face)
            event.set_extra("_super_face_emotion_face", face)
            logger.debug(
                "[super_face] 回复情绪标记: %s -> %s %s",
                keyword,
                face["id"],
                face["name"],
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "[super_face] 处理回复情绪标记失败: %s", type(exc).__name__
            )

    @filter.after_message_sent()
    async def after_message_sent(self, event: AstrMessageEvent) -> None:
        """最终回复发送完成后，按配置概率发送 LLM 记录的情绪超级表情。"""
        try:
            face = event.get_extra("_super_face_emotion_face")
            if not face:
                return
            event.set_extra("_super_face_emotion_face", None)
            if not self._cfg_bool("emotion_enabled", True):
                return
            if not self._is_onebot_event(event):
                return
            probability = self._emotion_probability()
            if probability <= 0:
                return
            if probability < 100 and random.random() * 100 >= probability:
                logger.debug(
                    "[super_face] 情绪表情未命中概率（%s%%）: id=%s",
                    probability,
                    face.get("id"),
                )
                return

            face_id = int(face["id"])
            chain = MessageChain(chain=[Face(id=face_id)])
            self._log_prepare_to_send(event, chain)
            try:
                send_fn = getattr(event, "send", None)
                if callable(send_fn):
                    await send_fn(chain)
                elif self.context is not None and hasattr(
                    self.context, "send_message"
                ):
                    await self.context.send_message(
                        event.unified_msg_origin, chain
                    )
                else:
                    logger.warning(
                        "[super_face] 情绪超级表情发送失败: 无可用发送通道"
                    )
                    return
                logger.info(
                    "[super_face] 情绪超级表情已发送: id=%s name=%s（概率 %s%%）",
                    face_id,
                    face.get("name", ""),
                    probability,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "[super_face] 发送情绪超级表情失败: id=%s %s",
                    face_id,
                    type(exc).__name__,
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "[super_face] 情绪表情后处理失败: %s", type(exc).__name__
            )

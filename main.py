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
import time
from typing import Any

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.message_components import Face
from astrbot.api.star import Context, Star

try:  # AstrBot 命令解析器的贪婪参数
    from astrbot.core.star.filter.command import GreedyStr
except Exception:  # pragma: no cover - 仅用于没有 AstrBot 的独立测试
    GreedyStr = str  # type: ignore[assignment,misc]

try:  # AstrBot 以包形式加载插件
    from .catalog import (
        find_by_name,
        load_bundled_catalog,
        parse_command,
        parse_snowluma_catalog,
        render_help,
        render_list,
        render_search,
        search_faces,
    )
except ImportError:  # 方便直接作为脚本/测试模块加载
    from catalog import (
        find_by_name,
        load_bundled_catalog,
        parse_command,
        parse_snowluma_catalog,
        render_help,
        render_list,
        render_search,
        search_faces,
    )

PLUGIN_VERSION = "1.0.0"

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
            async for result in self._send_face(event, face):
                yield result
            return

        # lookup：精确名称/别名 → 多个候选 → 相关搜索
        matches = find_by_name(catalog, arg)
        if len(matches) == 1:
            async for result in self._send_face(event, matches[0]):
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

# -*- coding: utf-8 -*-
"""QQ 超级表情目录的加载、解析、搜索与文本渲染（纯函数，无 AstrBot 依赖）。"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

CATALOG_PATH = Path(__file__).with_name("super_faces.json")
PAGE_SIZE = 20
SEARCH_LIMIT = 20

FOOTER_LIST = "发送：/超表 <编号>；搜索：/超表 搜索 <关键词>；随机：/超表 随机"
FOOTER_SEARCH = "发送：/超表 <编号>"

# LLM 输出的情绪词往往不是表情目录里的精确名称；这里把常见说法映射到
# 目录里真实存在的超级表情名称。未列出的词会先按名称/别名/编号搜索。
EMOTION_SYNONYMS: dict[str, str] = {
    "开心": "开心",
    "高兴": "开心",
    "快乐": "快乐",
    "喜悦": "开心",
    "兴奋": "开心",
    "激动": "庆祝",
    "喜欢": "比心",
    "爱": "比心",
    "感谢": "比心",
    "谢谢": "比心",
    "谢谢啦": "比心",
    "爱你": "比爱心",
    "爱心": "比爱心",
    "加油": "打call",
    "鼓励": "打call",
    "支持": "打call",
    "点赞": "超级赞",
    "厉害": "超级赞",
    "牛": "超级赞",
    "棒": "真棒",
    "太棒了": "真棒",
    "优秀": "超级赞",
    "难过": "流泪",
    "伤心": "流泪",
    "委屈": "流泪",
    "想哭": "流泪",
    "痛苦": "呜呜呜",
    "崩溃": "呜呜呜",
    "愤怒": "生气",
    "气死了": "气呼呼",
    "不爽": "生气",
    "惊讶": "惊吓",
    "震惊": "惊吓",
    "吃惊": "惊吓",
    "害怕": "惊吓",
    "羞涩": "害羞",
    "不好意思": "害羞",
    "睡觉": "晚安",
    "困": "晚安",
    "累了": "睡",
    "低落": "emo",
    "郁闷": "emo",
    "丧": "emo",
    "尴尬": "无语",
    "汗": "无语",
    "期待": "崇拜",
    "佩服": "崇拜",
    "抱抱": "贴贴",
    "亲近": "贴贴",
    "提醒": "敲敲",
    "花": "送你花花",
    "玫瑰": "送你花花",
    "么么": "亲亲",
    "亲": "亲亲",
    "糖": "吃糖",
    "零食": "吃糖",
    "好的": "超级ok",
    "没问题": "超级ok",
    "思考": "仔细分析",
    "分析": "仔细分析",
    "疑惑": "仔细分析",
    "恭喜": "庆祝",
    "祝贺": "祝贺",
    "恭喜恭喜": "庆祝",
    "吃饭": "干饭",
    "开学": "开学大吉",
    "比心": "比心",
    "庆祝": "庆祝",
    "打call": "打call",
    "流泪": "流泪",
    "生气": "生气",
    "惊吓": "惊吓",
    "害羞": "害羞",
    "崇拜": "崇拜",
    "贴贴": "贴贴",
    "敲敲": "敲敲",
    "晚安": "晚安",
    "无语": "无语",
    "emo": "emo",
}


def _clean_name(value: Any) -> str:
    return str(value or "").strip().lstrip("/#").strip()


def _normalize_record(record: Any) -> dict[str, Any] | None:
    if not isinstance(record, dict):
        return None
    try:
        face_id = int(record.get("id"))
    except (TypeError, ValueError):
        return None
    if face_id < 0:
        return None
    name = _clean_name(record.get("name")) or str(face_id)
    aliases: list[str] = []
    for alias in record.get("aliases") or []:
        cleaned = _clean_name(alias)
        if cleaned and cleaned not in aliases:
            aliases.append(cleaned)
    packs: list[str] = []
    for pack in record.get("packs") or []:
        cleaned = _clean_name(pack)
        if cleaned and cleaned not in packs:
            packs.append(cleaned)
    return {
        "id": face_id,
        "name": name,
        "aliases": aliases,
        "packs": packs,
    }


def _normalize_faces(records: Any) -> list[dict[str, Any]]:
    merged: dict[int, dict[str, Any]] = {}
    if not isinstance(records, list):
        return []
    for record in records:
        normalized = _normalize_record(record)
        if not normalized:
            continue
        face_id = normalized["id"]
        existing = merged.get(face_id)
        if existing is None:
            merged[face_id] = normalized
            continue
        # 同一 ID 出现在多个表情包时合并别名/包名
        if existing["name"] == str(face_id) and normalized["name"] != str(face_id):
            existing["name"] = normalized["name"]
        for alias in normalized["aliases"]:
            if alias not in existing["aliases"]:
                existing["aliases"].append(alias)
        for pack in normalized["packs"]:
            if pack not in existing["packs"]:
                existing["packs"].append(pack)
    return [merged[key] for key in sorted(merged)]


def load_bundled_catalog(path: str | Path | None = None) -> list[dict[str, Any]]:
    """加载插件自带的超级表情目录；读取失败时返回空列表。"""
    target = Path(path) if path is not None else CATALOG_PATH
    try:
        raw = json.loads(target.read_text(encoding="utf-8-sig"))
    except Exception:  # noqa: BLE001
        return []
    if isinstance(raw, dict):
        raw = raw.get("faces")
    return _normalize_faces(raw)


def parse_snowluma_catalog(payload: Any) -> list[dict[str, Any]]:
    """解析 SnowLuma 扩展 action fetch_sys_faces 的返回值。

    只保留可地址化的数字 ID，且 is_super 为真的条目；Unicode emoji 条目不是
    OneBot face 段可发送的编号，忽略。兼容 aiocqhttp 返回 data 或完整响应。
    """
    data = payload
    for _ in range(3):
        if (
            isinstance(data, dict)
            and "packs" not in data
            and isinstance(data.get("data"), dict)
        ):
            data = data["data"]
        else:
            break
    if not isinstance(data, dict) or not isinstance(data.get("packs"), list):
        return []

    raw_faces: list[dict[str, Any]] = []
    for pack in data["packs"]:
        if not isinstance(pack, dict):
            continue
        pack_name = _clean_name(pack.get("pack_name"))
        emojis = pack.get("emojis")
        if not isinstance(emojis, list):
            continue
        for emoji in emojis:
            if not isinstance(emoji, dict) or not emoji.get("is_super"):
                continue
            qsid = str(emoji.get("q_sid") or "").strip()
            if not re.fullmatch(r"\d+", qsid):
                continue
            raw_faces.append(
                {
                    "id": int(qsid),
                    "name": _clean_name(emoji.get("q_des")) or qsid,
                    "aliases": [
                        _clean_name(alias)
                        for alias in (emoji.get("emoji_name_alias") or [])
                        if _clean_name(alias)
                    ],
                    "packs": [pack_name] if pack_name else [],
                }
            )
    return _normalize_faces(raw_faces)


def normalize_keyword(value: Any) -> str:
    return _clean_name(value).casefold()


def find_by_name(faces: list[dict[str, Any]], query: Any) -> list[dict[str, Any]]:
    """按精确名称/别名查找（忽略大小写、前导 /）。"""
    keyword = normalize_keyword(query)
    if not keyword:
        return []
    matches: list[dict[str, Any]] = []
    for face in faces:
        names = [normalize_keyword(face["name"])]
        names.extend(normalize_keyword(alias) for alias in face["aliases"])
        if keyword in names:
            matches.append(face)
    return matches


def search_faces(
    faces: list[dict[str, Any]],
    keyword: Any,
    limit: int = SEARCH_LIMIT,
) -> tuple[list[dict[str, Any]], int]:
    """按编号/名称/别名/包名搜索，返回 (截断结果, 命中总数)。"""
    query = normalize_keyword(keyword)
    if not query:
        return [], 0
    scored: list[tuple[int, int, dict[str, Any]]] = []
    for face in faces:
        names = [normalize_keyword(face["name"])]
        names.extend(normalize_keyword(alias) for alias in face["aliases"])
        if any(name == query for name in names):
            score = 0
        elif any(name.startswith(query) for name in names):
            score = 1
        elif query.isdigit() and str(face["id"]).startswith(query):
            score = 2
        elif any(query in name for name in names):
            score = 3
        elif any(query in normalize_keyword(pack) for pack in face["packs"]):
            score = 4
        else:
            continue
        scored.append((score, face["id"], face))
    scored.sort(key=lambda item: (item[0], item[1]))
    total = len(scored)
    return [item[2] for item in scored[: max(1, int(limit))]], total


def match_emotion(
    faces: list[dict[str, Any]], keyword: Any
) -> dict[str, Any] | None:
    """为 LLM 输出的情绪关键词匹配一个超级表情。

    顺序：数字编号 → 精确名称/别名 → 搜索（名称/别名/编号/包）→
    常见情绪同义词 → 包含同义词（如“非常开心”）。
    """
    query = normalize_keyword(keyword)
    if not query:
        return None
    if query.isdigit():
        face_id = int(query)
        return next((face for face in faces if face["id"] == face_id), None)

    exact = find_by_name(faces, query)
    if exact:
        return exact[0]

    matches, _total = search_faces(faces, query, limit=3)
    if matches:
        return matches[0]

    synonym = EMOTION_SYNONYMS.get(query)
    if synonym:
        target = find_by_name(faces, synonym) or search_faces(
            faces, synonym, limit=1
        )[0]
        if target:
            return target[0]

    for word, target_name in EMOTION_SYNONYMS.items():
        if word in query:
            target = find_by_name(faces, target_name) or search_faces(
                faces, target_name, limit=1
            )[0]
            if target:
                return target[0]
    return None


def apply_face_replacements(
    faces: list[dict[str, Any]],
    face: dict[str, Any],
    rules: Any,
) -> dict[str, Any]:
    """按顺序应用表情替换规则；源/目标均可填编号或关键词。

    每条规则只检查当前表情：源命中则替换为目标，然后继续检查下一条规则
    （因此可链式替换，但每条规则只执行一次，不存在死循环）。
    源或目标无法解析时跳过该规则。
    """
    current = face
    if not isinstance(rules, list):
        return current
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        source_value = rule.get("from", rule.get("source", ""))
        target_value = rule.get("to", rule.get("target", ""))
        if not str(source_value or "").strip() or not str(target_value or "").strip():
            continue
        source_face = match_emotion(faces, source_value)
        if source_face is None or source_face["id"] != current["id"]:
            continue
        target_face = match_emotion(faces, target_value)
        if target_face is None:
            continue
        current = target_face
    return current


def parse_page(value: Any, total_pages: int) -> int:
    try:
        page = int(str(value or "1").strip())
    except (TypeError, ValueError):
        page = 1
    total_pages = max(1, int(total_pages))
    return max(1, min(total_pages, page))


def render_help(total: int) -> str:
    lines = [
        "QQ 超级表情",
        "用法：",
        "/超表 <编号或名称>  发送超级表情，如 /超表 311、/超表 打call",
        "/超表 随机 [关键词]  随机发送一个超级表情",
        "/超表 搜索 <关键词>  搜索编号/名称/别名",
        "/超表 列表 [页码]    浏览全部超级表情",
        "/超表 帮助           显示本帮助",
        "",
        "也可用 /超级表情 代替 /超表。",
        f"当前目录共 {total} 个超级表情。",
        "需要 OneBot 协议端支持超级表情（SnowLuma 已验证）。",
    ]
    return "\n".join(lines)


def render_list(
    faces: list[dict[str, Any]],
    page: Any = 1,
    page_size: int = PAGE_SIZE,
) -> str:
    if not faces:
        return "超级表情目录为空。"
    page_size = max(1, int(page_size))
    total = len(faces)
    total_pages = max(1, math.ceil(total / page_size))
    current = parse_page(page, total_pages)
    start = (current - 1) * page_size
    subset = faces[start : start + page_size]
    lines = [f"QQ 超级表情（第 {current}/{total_pages} 页，共 {total} 个）："]
    lines.extend(f"{face['id']}  {face['name']}" for face in subset)
    lines.extend(["", FOOTER_LIST])
    return "\n".join(lines)


def render_search(
    faces: list[dict[str, Any]],
    keyword: Any,
    limit: int = SEARCH_LIMIT,
) -> str:
    keyword_text = _clean_name(keyword)
    matches, total = search_faces(faces, keyword_text, limit=limit)
    if not matches:
        return f"没有找到包含“{keyword_text}”的超级表情。\n可用：/超表 列表"
    lines = [f"包含“{keyword_text}”的超级表情（共 {total} 个）："]
    lines.extend(f"{face['id']}  {face['name']}" for face in matches)
    if total > len(matches):
        lines.append(f"… 只显示前 {len(matches)} 个")
    lines.extend(["", FOOTER_SEARCH])
    return "\n".join(lines)


def parse_command(raw: Any) -> tuple[str, str]:
    """解析 /超表 后的文本，返回 (动作, 参数)。

    动作：help / search / list / random / send / lookup。
    """
    text = str(raw or "").strip()
    if text in {"", "帮助", "help", "?", "？"}:
        return "help", ""
    low = text.casefold()

    for prefix in ("搜索", "search"):
        if low == prefix:
            return "search", ""
        if low.startswith(prefix + " "):
            return "search", text[len(prefix) :].strip()

    for prefix in ("列表", "list"):
        if low == prefix:
            return "list", "1"
        if low.startswith(prefix + " "):
            return "list", text[len(prefix) :].strip()

    for prefix in ("随机", "random"):
        if low == prefix:
            return "random", ""
        if low.startswith(prefix + " "):
            return "random", text[len(prefix) :].strip()

    for prefix in ("id", "编号"):
        if low.startswith(prefix + " "):
            return "send", text[len(prefix) :].strip()

    if text.startswith("#"):
        return "send", text.lstrip("#").strip()
    if re.fullmatch(r"\d+", text):
        return "send", text
    return "lookup", text

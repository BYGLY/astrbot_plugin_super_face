# -*- coding: utf-8 -*-
"""QQ 超级表情命令测试（使用 AstrBot 接口桩，不需要安装 AstrBot）。"""

import asyncio
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _install_astrbot_stubs():
    class Face:
        type = "face"

        def __init__(self, id=None, **kwargs):
            self.id = id

        def __repr__(self):
            return f"Face(id={self.id!r})"

    class Plain:
        type = "plain"

        def __init__(self, text="", **kwargs):
            self.text = text

        def __repr__(self):
            return f"Plain(text={self.text!r})"

    class MessageChain:
        def __init__(self, chain=None):
            self.chain = list(chain or [])

    class Star:
        def __init__(self, context=None):
            self.context = context

    def decorator_factory(*args, **kwargs):
        def decorator(func):
            return func

        return decorator

    logger = types.SimpleNamespace(
        error=lambda *a, **k: None,
        warning=lambda *a, **k: None,
        info=lambda *a, **k: None,
        debug=lambda *a, **k: None,
    )

    astrbot = types.ModuleType("astrbot")
    astrbot.__path__ = []
    api = types.ModuleType("astrbot.api")
    api.AstrBotConfig = dict
    api.logger = logger
    event_mod = types.ModuleType("astrbot.api.event")
    event_mod.AstrMessageEvent = object
    event_mod.MessageChain = MessageChain
    event_mod.filter = types.SimpleNamespace(
        command=decorator_factory,
        llm_tool=decorator_factory,
        on_llm_request=decorator_factory,
        on_decorating_result=decorator_factory,
        after_message_sent=decorator_factory,
    )
    components = types.ModuleType("astrbot.api.message_components")
    components.Face = Face
    components.Plain = Plain
    star_mod = types.ModuleType("astrbot.api.star")
    star_mod.Context = type("Context", (), {})
    star_mod.Star = Star

    sys.modules["astrbot"] = astrbot
    sys.modules["astrbot.api"] = api
    sys.modules["astrbot.api.event"] = event_mod
    sys.modules["astrbot.api.message_components"] = components
    sys.modules["astrbot.api.star"] = star_mod


_install_astrbot_stubs()

_spec = importlib.util.spec_from_file_location(
    "super_face_under_test", ROOT / "main.py"
)
mod = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = mod
_spec.loader.exec_module(mod)


class FakeBot:
    def __init__(self, payload=None, fail=False):
        self.payload = payload
        self.fail = fail
        self.calls = []

    async def call_action(self, action, **params):
        self.calls.append((action, params))
        if self.fail:
            raise RuntimeError("action failed")
        return self.payload


class FakeEvent:
    def __init__(
        self,
        *,
        admin=False,
        platform="aiocqhttp",
        bot=None,
        sender_id="123",
        umo="bot:GroupMessage:123",
    ):
        self.admin = admin
        self.platform = platform
        self.sender_id = sender_id
        self.unified_msg_origin = umo
        self.extras = {}
        self.sent = []
        self.result = None
        if bot is not None:
            self.bot = bot

    def get_result(self):
        return self.result

    def get_sender_id(self):
        return self.sender_id

    def get_sender_name(self):
        return "测试用户"

    def _outline_chain(self, chain):
        parts = []
        for component in chain:
            if hasattr(component, "id"):
                parts.append(f"[表情:{component.id}]")
            else:
                parts.append(str(component))
        return "".join(parts)

    def set_extra(self, key, value):
        self.extras[key] = value

    def get_extra(self, key=None, default=None):
        if key is None:
            return self.extras
        return self.extras.get(key, default)

    async def send(self, chain):
        self.sent.append(chain)

    def is_admin(self):
        return self.admin

    def get_platform_name(self):
        return self.platform

    def plain_result(self, text):
        return ("plain", text)

    def chain_result(self, chain):
        return ("chain", list(chain))


def make_plugin(**overrides):
    config = {
        "enabled": True,
        "admin_only": False,
        "cooldown_seconds": 0,
        "face_replace_rules": [],
    }
    config.update(overrides)
    return mod.SuperFacePlugin(None, config)


def run_cmd(plugin, event, query):
    async def collect():
        results = []
        async for result in plugin.cmd_super_face(event, query):
            results.append(result)
        return results

    return asyncio.run(collect())


def chain_ids(results):
    ids = []
    for kind, payload in results:
        if kind == "chain":
            ids.extend(face.id for face in payload)
    return ids


def plain_texts(results):
    return [payload for kind, payload in results if kind == "plain"]


class TestSuperFaceCommands(unittest.TestCase):
    def test_help(self):
        results = run_cmd(make_plugin(), FakeEvent(), "")
        text = "\n".join(plain_texts(results))
        self.assertIn("QQ 超级表情", text)
        self.assertIn("/超表 <编号或名称>", text)
        self.assertIn("146", text)

    def test_send_by_id(self):
        results = run_cmd(make_plugin(), FakeEvent(), "311")
        self.assertEqual(chain_ids(results), [311])
        self.assertTrue(all(kind == "chain" for kind, _ in results))

    def test_send_by_name_and_slash_prefix(self):
        self.assertEqual(
            chain_ids(run_cmd(make_plugin(), FakeEvent(), "打call")), [311]
        )
        self.assertEqual(
            chain_ids(run_cmd(make_plugin(), FakeEvent(), "/比心")), [319]
        )

    def test_send_by_id_subcommand(self):
        self.assertEqual(
            chain_ids(run_cmd(make_plugin(), FakeEvent(), "id 320")), [320]
        )
        self.assertEqual(
            chain_ids(run_cmd(make_plugin(), FakeEvent(), "#5")), [5]
        )

    def test_unknown_id(self):
        results = run_cmd(make_plugin(), FakeEvent(), "99999")
        self.assertEqual(chain_ids(results), [])
        self.assertIn("不在超级表情目录中", "\n".join(plain_texts(results)))

    def test_search(self):
        results = run_cmd(make_plugin(), FakeEvent(), "搜索 打")
        self.assertEqual(chain_ids(results), [])
        text = "\n".join(plain_texts(results))
        self.assertIn("311  打call", text)
        self.assertIn("发送：/超表 <编号>", text)

    def test_list_and_page(self):
        results = run_cmd(make_plugin(), FakeEvent(), "列表 1")
        text = "\n".join(plain_texts(results))
        self.assertIn("第 1/8 页", text)
        self.assertIn("311  打call", text)
        results = run_cmd(make_plugin(), FakeEvent(), "列表 999")
        self.assertIn("第 8/8 页", "\n".join(plain_texts(results)))

    def test_random(self):
        plugin = make_plugin()
        with mock.patch.object(
            mod.random, "choice", return_value={"id": 5, "name": "流泪"}
        ) as chooser:
            results = run_cmd(plugin, FakeEvent(), "随机")
        self.assertEqual(chain_ids(results), [5])
        self.assertEqual(len(chooser.call_args.args[0]), 146)
        with mock.patch.object(
            mod.random, "choice", return_value={"id": 311, "name": "打call"}
        ):
            results = run_cmd(plugin, FakeEvent(), "随机 打")
        self.assertEqual(chain_ids(results), [311])

    def test_lookup_related(self):
        results = run_cmd(make_plugin(), FakeEvent(), "打")
        self.assertEqual(chain_ids(results), [])
        text = "\n".join(plain_texts(results))
        self.assertIn("相关超级表情", text)
        self.assertIn("311  打call", text)

    def test_admin_only(self):
        plugin = make_plugin(admin_only=True)
        denied = run_cmd(plugin, FakeEvent(admin=False), "311")
        self.assertEqual(chain_ids(denied), [])
        self.assertIn("仅管理员", "\n".join(plain_texts(denied)))
        allowed = run_cmd(plugin, FakeEvent(admin=True), "311")
        self.assertEqual(chain_ids(allowed), [311])

    def test_cooldown(self):
        plugin = make_plugin(cooldown_seconds=30)
        event = FakeEvent()
        first = run_cmd(plugin, event, "311")
        self.assertEqual(chain_ids(first), [311])
        second = run_cmd(plugin, event, "319")
        self.assertEqual(chain_ids(second), [])
        self.assertIn("太快啦", "\n".join(plain_texts(second)))
        # 另一个用户不受影响
        other = run_cmd(plugin, FakeEvent(sender_id="456"), "319")
        self.assertEqual(chain_ids(other), [319])

    def test_disabled(self):
        results = run_cmd(make_plugin(enabled=False), FakeEvent(), "311")
        self.assertEqual(results, [])

    def test_non_onebot_platform(self):
        results = run_cmd(
            make_plugin(), FakeEvent(platform="telegram"), "311"
        )
        self.assertEqual(chain_ids(results), [])
        self.assertIn("不是 OneBot", "\n".join(plain_texts(results)))


class TestCatalogRefresh(unittest.TestCase):
    def test_refresh_from_snowluma_action(self):
        payload = {
            "status": "ok",
            "retcode": 0,
            "data": {
                "packs": [
                    {
                        "pack_name": "超级表情",
                        "emojis": [
                            {
                                "q_sid": "9999",
                                "q_des": "/新表情",
                                "emoji_name_alias": ["测试"],
                                "is_super": True,
                            }
                        ],
                    }
                ]
            },
        }
        bot = FakeBot(payload=payload)
        results = run_cmd(make_plugin(), FakeEvent(bot=bot), "9999")
        self.assertEqual(chain_ids(results), [9999])
        self.assertEqual(bot.calls[0][0], "fetch_sys_faces")
        self.assertFalse(bot.calls[0][1].get("refresh", False))

    def test_refresh_failure_falls_back_to_bundled(self):
        bot = FakeBot(fail=True)
        results = run_cmd(make_plugin(), FakeEvent(bot=bot), "311")
        self.assertEqual(chain_ids(results), [311])
        self.assertEqual(len(bot.calls), 1)
        self.assertEqual(bot.calls[0][0], "fetch_sys_faces")

    def test_refresh_empty_falls_back_to_bundled(self):
        bot = FakeBot(payload={"packs": []})
        results = run_cmd(make_plugin(), FakeEvent(bot=bot), "319")
        self.assertEqual(chain_ids(results), [319])


class TestEmotionSuperFace(unittest.TestCase):
    def test_tool_matches_emotion_and_stores_pending(self):
        event = FakeEvent()
        plugin = make_plugin()
        result = asyncio.run(plugin.send_super_face(event, "开心"))
        self.assertIn("412", result)
        self.assertEqual(event.get_extra("_super_face_emotion_face")["id"], 412)
        self.assertEqual(event.sent, [])

    def test_tool_synonyms(self):
        cases = {
            "高兴": 412,
            "伤心": 5,
            "加油": 311,
            "谢谢": 319,
            "惊讶": 325,
            "生气": 326,
            "晚安": 384,
            "超级赞": 364,
            "非常开心": 412,
            "311": 311,
        }
        for keyword, expected in cases.items():
            with self.subTest(keyword=keyword):
                event = FakeEvent()
                plugin = make_plugin()
                asyncio.run(plugin.send_super_face(event, keyword))
                self.assertEqual(
                    event.get_extra("_super_face_emotion_face")["id"], expected
                )

    def test_tool_unknown_emotion(self):
        event = FakeEvent()
        plugin = make_plugin()
        result = asyncio.run(plugin.send_super_face(event, "完全不存在情绪"))
        self.assertIn("没有找到", result)
        self.assertIsNone(event.get_extra("_super_face_emotion_face"))

    def test_tool_disabled(self):
        event = FakeEvent()
        plugin = make_plugin(emotion_enabled=False)
        result = asyncio.run(plugin.send_super_face(event, "开心"))
        self.assertIn("未开启", result)
        self.assertIsNone(event.get_extra("_super_face_emotion_face"))

    def test_on_llm_request_injects_prompt(self):
        req = types.SimpleNamespace(system_prompt="原有提示。")
        event = FakeEvent()
        plugin = make_plugin(emotion_trigger_probability=50)
        asyncio.run(plugin.on_llm_request(event, req))
        self.assertTrue(req.system_prompt.startswith("原有提示。"))
        self.assertIn("send_super_face", req.system_prompt)
        self.assertIn("情绪", req.system_prompt)
        # 重复触发不重复拼接
        asyncio.run(plugin.on_llm_request(event, req))
        self.assertEqual(req.system_prompt.count("send_super_face"), 1)

    def test_on_llm_request_skips_when_disabled_or_zero(self):
        req = types.SimpleNamespace(system_prompt="原有提示。")
        asyncio.run(
            make_plugin(emotion_enabled=False).on_llm_request(FakeEvent(), req)
        )
        self.assertEqual(req.system_prompt, "原有提示。")
        req = types.SimpleNamespace(system_prompt="原有提示。")
        asyncio.run(
            make_plugin(emotion_trigger_probability=0).on_llm_request(
                FakeEvent(), req
            )
        )
        self.assertEqual(req.system_prompt, "原有提示。")
        req = types.SimpleNamespace(system_prompt="原有提示。")
        asyncio.run(
            make_plugin().on_llm_request(FakeEvent(platform="telegram"), req)
        )
        self.assertEqual(req.system_prompt, "原有提示。")

    def test_prompt_uses_tag_instead_of_auto_tool_call(self):
        req = types.SimpleNamespace(system_prompt="原有提示。")
        asyncio.run(make_plugin().on_llm_request(FakeEvent(), req))
        self.assertIn("[情绪:关键词]", req.system_prompt)
        self.assertIn("不要调用 send_super_face 工具", req.system_prompt)
        self.assertNotIn("调用一次 send_super_face", req.system_prompt)

    def test_reply_tag_stripped_and_queued(self):
        event = FakeEvent()
        plain = mod.Plain("主人晚上好喵。[情绪:开心]")
        event.result = types.SimpleNamespace(chain=[plain])
        plugin = make_plugin()
        asyncio.run(plugin.on_decorating_result(event))
        self.assertEqual(plain.text, "主人晚上好喵。")
        self.assertEqual(event.get_extra("_super_face_emotion_face")["id"], 412)
        self.assertEqual(event.sent, [])

    def test_reply_tag_fullwidth_colon_and_newline(self):
        event = FakeEvent()
        plain = mod.Plain("晚安喵\n\n[情绪：晚安]")
        event.result = types.SimpleNamespace(chain=[plain])
        asyncio.run(make_plugin().on_decorating_result(event))
        self.assertEqual(plain.text, "晚安喵")
        self.assertEqual(event.get_extra("_super_face_emotion_face")["id"], 384)

    def test_reply_tag_unknown_and_no_marker(self):
        event = FakeEvent()
        plain = mod.Plain("测试完全不存在。[情绪:完全不存在情绪]")
        event.result = types.SimpleNamespace(chain=[plain])
        plugin = make_plugin()
        asyncio.run(plugin.on_decorating_result(event))
        self.assertEqual(plain.text, "测试完全不存在。")
        self.assertIsNone(event.get_extra("_super_face_emotion_face"))

        event2 = FakeEvent()
        plain2 = mod.Plain("普通回复，没有标记。")
        event2.result = types.SimpleNamespace(chain=[plain2])
        asyncio.run(plugin.on_decorating_result(event2))
        self.assertEqual(plain2.text, "普通回复，没有标记。")
        self.assertIsNone(event2.get_extra("_super_face_emotion_face"))

    def test_reply_tag_processed_once(self):
        event = FakeEvent()
        plain = mod.Plain("你好。[情绪:开心]")
        event.result = types.SimpleNamespace(chain=[plain])
        plugin = make_plugin()
        asyncio.run(plugin.on_decorating_result(event))
        self.assertEqual(event.get_extra("_super_face_emotion_face")["id"], 412)
        event.set_extra("_super_face_emotion_face", None)
        asyncio.run(plugin.on_decorating_result(event))
        self.assertIsNone(event.get_extra("_super_face_emotion_face"))
        self.assertEqual(plain.text, "你好。")

    def test_reply_tag_then_one_face_after_send(self):
        event = FakeEvent()
        plain = mod.Plain("早上好呀。[情绪:太阳]")
        event.result = types.SimpleNamespace(chain=[plain])
        plugin = make_plugin(emotion_trigger_probability=100)
        asyncio.run(plugin.on_decorating_result(event))
        self.assertEqual(plain.text, "早上好呀。")
        asyncio.run(plugin.after_message_sent(event))
        self.assertEqual(len(event.sent), 1)
        self.assertEqual(event.sent[0].chain[0].id, 74)

    def test_reply_tag_disabled_left_untouched(self):
        event = FakeEvent()
        plain = mod.Plain("你好。[情绪:开心]")
        event.result = types.SimpleNamespace(chain=[plain])
        asyncio.run(
            make_plugin(emotion_enabled=False).on_decorating_result(event)
        )
        self.assertEqual(plain.text, "你好。[情绪:开心]")
        self.assertIsNone(event.get_extra("_super_face_emotion_face"))

    def test_after_message_sent_sends_when_probability_100(self):
        event = FakeEvent()
        plugin = make_plugin(emotion_trigger_probability=100)
        event.set_extra(
            "_super_face_emotion_face", {"id": 311, "name": "打call"}
        )
        asyncio.run(plugin.after_message_sent(event))
        self.assertEqual(len(event.sent), 1)
        self.assertEqual(event.sent[0].chain[0].id, 311)
        self.assertIsNone(event.get_extra("_super_face_emotion_face"))

    def test_after_message_sent_probability_gate(self):
        plugin = make_plugin(emotion_trigger_probability=50)
        event = FakeEvent()
        event.set_extra("_super_face_emotion_face", {"id": 311, "name": "打call"})
        with mock.patch.object(mod.random, "random", return_value=0.49):
            asyncio.run(plugin.after_message_sent(event))
        self.assertEqual(len(event.sent), 1)

        event2 = FakeEvent()
        event2.set_extra("_super_face_emotion_face", {"id": 311, "name": "打call"})
        with mock.patch.object(mod.random, "random", return_value=0.51):
            asyncio.run(plugin.after_message_sent(event2))
        self.assertEqual(event2.sent, [])
        self.assertIsNone(event2.get_extra("_super_face_emotion_face"))

    def test_after_message_sent_without_pending(self):
        event = FakeEvent()
        asyncio.run(make_plugin(emotion_trigger_probability=100).after_message_sent(event))
        self.assertEqual(event.sent, [])

    def test_after_message_sent_skips_non_onebot(self):
        event = FakeEvent(platform="telegram")
        event.set_extra("_super_face_emotion_face", {"id": 311, "name": "打call"})
        plugin = make_plugin(emotion_trigger_probability=100)
        asyncio.run(plugin.after_message_sent(event))
        self.assertEqual(event.sent, [])

    def test_after_message_sent_logs_prepare_to_send(self):
        event = FakeEvent()
        plugin = make_plugin(emotion_trigger_probability=100)
        event.set_extra("_super_face_emotion_face", {"id": 311, "name": "打call"})
        with mock.patch.object(mod.logger, "info") as info:
            asyncio.run(plugin.after_message_sent(event))
        joined = " ".join(
            " ".join(str(arg) for arg in call.args) for call in info.call_args_list
        )
        self.assertIn("Prepare to send", joined)
        self.assertIn("[表情:311]", joined)
        self.assertIn("情绪超级表情已发送", joined)

    def test_after_message_sent_send_failure_is_swallowed(self):
        class FailingEvent(FakeEvent):
            async def send(self, chain):
                raise RuntimeError("send failed")

        event = FailingEvent()
        plugin = make_plugin(emotion_trigger_probability=100)
        event.set_extra("_super_face_emotion_face", {"id": 311, "name": "打call"})
        asyncio.run(plugin.after_message_sent(event))  # 不应抛出异常
        self.assertEqual(event.sent, [])


class TestFaceReplacements(unittest.TestCase):
    RULE = [{"from": "开心", "to": "318"}]

    def test_command_keyword_not_replaced(self):
        plugin = make_plugin(face_replace_rules=self.RULE)
        results = run_cmd(plugin, FakeEvent(), "开心")
        self.assertEqual(chain_ids(results), [412])

    def test_command_id_not_replaced(self):
        plugin = make_plugin(face_replace_rules=self.RULE)
        self.assertEqual(chain_ids(run_cmd(plugin, FakeEvent(), "412")), [412])
        self.assertEqual(chain_ids(run_cmd(plugin, FakeEvent(), "318")), [318])
        self.assertEqual(chain_ids(run_cmd(plugin, FakeEvent(), "崇拜")), [318])

    def test_command_random_not_replaced(self):
        plugin = make_plugin(face_replace_rules=self.RULE)
        with mock.patch.object(
            mod.random, "choice", return_value={"id": 412, "name": "开心"}
        ):
            results = run_cmd(plugin, FakeEvent(), "随机")
        self.assertEqual(chain_ids(results), [412])

    def test_search_and_list_keep_original_catalog(self):
        plugin = make_plugin(face_replace_rules=self.RULE)
        search = run_cmd(plugin, FakeEvent(), "搜索 开心")
        self.assertEqual(chain_ids(search), [])
        self.assertIn("412  开心", "\n".join(plain_texts(search)))
        listing = run_cmd(plugin, FakeEvent(), "列表 5")
        self.assertIn("412  开心", "\n".join(plain_texts(listing)))

    def test_tool_keyword_replaced(self):
        event = FakeEvent()
        plugin = make_plugin(face_replace_rules=self.RULE)
        result = asyncio.run(plugin.send_super_face(event, "开心"))
        self.assertIn("318", result)
        self.assertEqual(event.get_extra("_super_face_emotion_face")["id"], 318)

    def test_tool_id_replaced(self):
        event = FakeEvent()
        plugin = make_plugin(face_replace_rules=self.RULE)
        asyncio.run(plugin.send_super_face(event, "412"))
        self.assertEqual(event.get_extra("_super_face_emotion_face")["id"], 318)

    def test_tool_source_id_to_target_keyword(self):
        event = FakeEvent()
        plugin = make_plugin(face_replace_rules=[{"from": "412", "to": "比心"}])
        asyncio.run(plugin.send_super_face(event, "开心"))
        self.assertEqual(event.get_extra("_super_face_emotion_face")["id"], 319)

    def test_tool_rule_chain_in_order(self):
        plugin = make_plugin(
            face_replace_rules=[
                {"from": "开心", "to": "318"},
                {"from": "318", "to": "319"},
            ]
        )
        event = FakeEvent()
        asyncio.run(plugin.send_super_face(event, "开心"))
        self.assertEqual(event.get_extra("_super_face_emotion_face")["id"], 319)

    def test_tool_invalid_rules_ignored(self):
        plugin = make_plugin(
            face_replace_rules=[
                {"from": "不存在", "to": "318"},
                {"from": "开心", "to": "不存在"},
                {"from": "", "to": "318"},
            ]
        )
        event = FakeEvent()
        asyncio.run(plugin.send_super_face(event, "开心"))
        self.assertEqual(event.get_extra("_super_face_emotion_face")["id"], 412)

    def test_emotion_marker_is_replaced(self):
        event = FakeEvent()
        plain = mod.Plain("好开心呀。[情绪:开心]")
        event.result = types.SimpleNamespace(chain=[plain])
        plugin = make_plugin(
            face_replace_rules=self.RULE, emotion_trigger_probability=100
        )
        asyncio.run(plugin.on_decorating_result(event))
        self.assertEqual(plain.text, "好开心呀。")
        self.assertEqual(event.get_extra("_super_face_emotion_face")["id"], 318)
        asyncio.run(plugin.after_message_sent(event))
        self.assertEqual(event.sent[0].chain[0].id, 318)

    def test_marker_synonym_source_rule(self):
        event = FakeEvent()
        plain = mod.Plain("好开心呀。[情绪:高兴]")
        event.result = types.SimpleNamespace(chain=[plain])
        plugin = make_plugin(face_replace_rules=[{"from": "高兴", "to": "318"}])
        asyncio.run(plugin.on_decorating_result(event))
        self.assertEqual(event.get_extra("_super_face_emotion_face")["id"], 318)

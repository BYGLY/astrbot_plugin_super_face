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

    class Star:
        def __init__(self, context=None):
            self.context = context

    def command(*args, **kwargs):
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
    event_mod.filter = types.SimpleNamespace(command=command)
    components = types.ModuleType("astrbot.api.message_components")
    components.Face = Face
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
        if bot is not None:
            self.bot = bot

    def get_sender_id(self):
        return self.sender_id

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

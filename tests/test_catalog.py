# -*- coding: utf-8 -*-
"""超级表情目录纯函数测试（不需要安装 AstrBot）。"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from catalog import (  # noqa: E402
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


class TestBundledCatalog(unittest.TestCase):
    def setUp(self):
        self.faces = load_bundled_catalog()

    def test_bundled_catalog(self):
        self.assertEqual(len(self.faces), 146)
        ids = {face["id"] for face in self.faces}
        self.assertTrue({5, 311, 319, 320, 351}.issubset(ids))
        self.assertTrue(all(isinstance(face["id"], int) for face in self.faces))
        by_id = {face["id"]: face for face in self.faces}
        self.assertEqual(by_id[311]["name"], "打call")
        self.assertEqual(by_id[319]["name"], "比心")
        self.assertEqual(by_id[5]["name"], "流泪")

    def test_missing_catalog_file(self):
        self.assertEqual(load_bundled_catalog(ROOT / "missing.json"), [])

    def test_search(self):
        matches, total = search_faces(self.faces, "打call")
        self.assertGreaterEqual(total, 1)
        self.assertEqual(matches[0]["id"], 311)
        matches, total = search_faces(self.faces, "打")
        self.assertGreaterEqual(total, 1)
        self.assertIn(311, [face["id"] for face in matches])
        matches, total = search_faces(self.faces, "31")
        self.assertGreaterEqual(total, 1)
        self.assertIn(311, [face["id"] for face in matches])
        matches, total = search_faces(self.faces, "不存在的词")
        self.assertEqual((matches, total), ([], 0))
        matches, total = search_faces(self.faces, "打", limit=1)
        self.assertEqual(len(matches), 1)
        self.assertGreaterEqual(total, 1)

    def test_match_emotion(self):
        self.assertEqual(match_emotion(self.faces, "开心")["id"], 412)
        self.assertEqual(match_emotion(self.faces, "高兴")["id"], 412)
        self.assertEqual(match_emotion(self.faces, "非常开心")["id"], 412)
        self.assertEqual(match_emotion(self.faces, "伤心")["id"], 5)
        self.assertEqual(match_emotion(self.faces, "加油")["id"], 311)
        self.assertEqual(match_emotion(self.faces, "谢谢")["id"], 319)
        self.assertEqual(match_emotion(self.faces, "惊讶")["id"], 325)
        self.assertEqual(match_emotion(self.faces, "睡觉")["id"], 384)
        self.assertEqual(match_emotion(self.faces, "311")["id"], 311)
        self.assertIsNone(match_emotion(self.faces, "完全不存在的情绪"))
        self.assertIsNone(match_emotion(self.faces, ""))

    def test_apply_face_replacements(self):
        happy = match_emotion(self.faces, "开心")
        self.assertEqual(happy["id"], 412)

        for source in ("开心", "412", "高兴"):
            with self.subTest(source=source):
                out = apply_face_replacements(
                    self.faces, happy, [{"from": source, "to": "318"}]
                )
                self.assertEqual(out["id"], 318)
                out = apply_face_replacements(
                    self.faces, happy, [{"from": source, "to": "崇拜"}]
                )
                self.assertEqual(out["id"], 318)

        out = apply_face_replacements(
            self.faces, happy, [{"from": "412", "to": "比心"}]
        )
        self.assertEqual(out["id"], 319)

        # 按顺序链式替换
        out = apply_face_replacements(
            self.faces,
            happy,
            [{"from": "开心", "to": "318"}, {"from": "318", "to": "319"}],
        )
        self.assertEqual(out["id"], 319)

        # 未知源/目标/空规则不改变当前表情
        for rules in (
            [],
            [{"from": "不存在", "to": "318"}],
            [{"from": "开心", "to": "不存在"}],
            [{"from": "", "to": "318"}],
            [{"from": "开心", "to": ""}],
            ["bad"],
        ):
            out = apply_face_replacements(self.faces, happy, rules)
            self.assertEqual(out["id"], 412)

    def test_find_by_name(self):
        self.assertEqual([f["id"] for f in find_by_name(self.faces, "打call")], [311])
        self.assertEqual([f["id"] for f in find_by_name(self.faces, "/比心")], [319])
        self.assertEqual(find_by_name(self.faces, "不存在"), [])

    def test_parse_command(self):
        self.assertEqual(parse_command(""), ("help", ""))
        self.assertEqual(parse_command("帮助"), ("help", ""))
        self.assertEqual(parse_command("搜索 打"), ("search", "打"))
        self.assertEqual(parse_command("search 打"), ("search", "打"))
        self.assertEqual(parse_command("列表"), ("list", "1"))
        self.assertEqual(parse_command("列表 2"), ("list", "2"))
        self.assertEqual(parse_command("随机"), ("random", ""))
        self.assertEqual(parse_command("随机 打"), ("random", "打"))
        self.assertEqual(parse_command("id 311"), ("send", "311"))
        self.assertEqual(parse_command("#311"), ("send", "311"))
        self.assertEqual(parse_command("311"), ("send", "311"))
        self.assertEqual(parse_command("打call"), ("lookup", "打call"))

    def test_render_help(self):
        text = render_help(146)
        self.assertIn("/超表 <编号或名称>", text)
        self.assertIn("146", text)
        self.assertIn("/超表 随机", text)

    def test_render_list(self):
        text = render_list(self.faces, 1)
        self.assertIn("第 1/8 页", text)
        self.assertIn("共 146 个", text)
        self.assertIn("311  打call", text)
        self.assertIn("发送：/超表 <编号>", text)
        page2 = render_list(self.faces, 2)
        self.assertIn("第 2/8 页", page2)
        self.assertNotIn("5  流泪", page2)
        clamped = render_list(self.faces, 999)
        self.assertIn("第 8/8 页", clamped)

    def test_render_search(self):
        text = render_search(self.faces, "打call")
        self.assertIn("311  打call", text)
        self.assertIn("发送：/超表 <编号>", text)
        none = render_search(self.faces, "绝对没有的关键词")
        self.assertIn("没有找到", none)


class TestSnowLumaCatalog(unittest.TestCase):
    def test_parse_payload_and_filter(self):
        payload = {
            "status": "ok",
            "retcode": 0,
            "data": {
                "packs": [
                    {
                        "pack_name": "超级表情",
                        "emojis": [
                            {
                                "q_sid": "311",
                                "q_des": "/打call",
                                "emoji_name_alias": ["加油"],
                                "is_super": True,
                            },
                            {
                                "q_sid": "14",
                                "q_des": "/微笑",
                                "emoji_name_alias": [],
                                "is_super": False,
                            },
                        ],
                    },
                    {
                        "pack_name": "QQ黄脸",
                        "emojis": [
                            {
                                "q_sid": "311",
                                "q_des": "/打call",
                                "emoji_name_alias": [],
                                "is_super": True,
                            },
                            {
                                "q_sid": "😊",
                                "q_des": "/嘿嘿",
                                "emoji_name_alias": [],
                                "is_super": True,
                            },
                        ],
                    },
                ]
            },
        }
        faces = parse_snowluma_catalog(payload)
        self.assertEqual(len(faces), 1)
        self.assertEqual(faces[0]["id"], 311)
        self.assertEqual(faces[0]["name"], "打call")
        self.assertIn("加油", faces[0]["aliases"])
        self.assertEqual(set(faces[0]["packs"]), {"超级表情", "QQ黄脸"})

    def test_parse_invalid_payload(self):
        self.assertEqual(parse_snowluma_catalog(None), [])
        self.assertEqual(parse_snowluma_catalog({}), [])
        self.assertEqual(parse_snowluma_catalog({"packs": "x"}), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)

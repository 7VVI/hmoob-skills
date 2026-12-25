# -*- coding: utf-8 -*-
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from release_docs import textutil  # noqa: E402


class MaskingTest(unittest.TestCase):
    def test_sensitive_key(self):
        self.assertTrue(textutil.is_sensitive_key("bdh.platform.aes-key"))
        self.assertTrue(textutil.is_sensitive_key("spring.datasource.password"))
        self.assertTrue(textutil.is_sensitive_key("inner-api.token"))
        self.assertFalse(textutil.is_sensitive_key("bdh.platform.username"))
        self.assertFalse(textutil.is_sensitive_key("token-path"))
        self.assertFalse(textutil.is_sensitive_key("password-file"))

    def test_mask_value_keeps_env_variable_name(self):
        self.assertEqual(textutil.mask_value("app.token", "${APP_TOKEN:s3cr3t-token-value}"), "${APP_TOKEN:******}")
        self.assertEqual(textutil.mask_value("app.page-size", "50"), "50")
        self.assertEqual(textutil.placeholder_env("${INNER_API_TOKEN:}"), "INNER_API_TOKEN")

    def test_yaml_diff(self):
        old = "app:\n  name: demo\n  page-size: 20\n  removed: 1\n"
        new = "app:\n  name: demo\n  page-size: 50\n  token: ${APP_TOKEN:abcd1234}\n"
        changes = textutil.diff_key_values(old, new, "app/src/main/resources/application.yml")
        by = {c["key"]: c for c in changes}
        self.assertEqual(by["app.page-size"]["change"], "modified")
        self.assertEqual(by["app.page-size"]["old"], "20")
        self.assertEqual(by["app.page-size"]["new"], "50")
        self.assertEqual(by["app.token"]["change"], "added")
        self.assertEqual(by["app.token"]["new"], "${APP_TOKEN:******}")
        self.assertEqual(by["app.removed"]["change"], "removed")

    def test_yaml_list_items(self):
        text = "ag:\n  role-ids:\n    - 1\n    - 2\n"
        self.assertEqual(sorted(textutil.yaml_entries(text.split("\n"))), ["ag.role-ids[0]", "ag.role-ids[1]"])


class SubjectTest(unittest.TestCase):
    def test_conventional(self):
        p = textutil.parse_subject("feat(bdh): 完成北大荒补推后台")
        self.assertEqual((p["type"], p["scope"], p["title"]), ("feat", "bdh", "完成北大荒补推后台"))

    def test_plain(self):
        p = textutil.parse_subject("修改获取当前时间方法，去掉固定时区")
        self.assertIsNone(p["type"])
        self.assertEqual(p["title"], "修改获取当前时间方法，去掉固定时区")

    def test_version_helpers(self):
        self.assertEqual(textutil.normalize_version("1.7.0"), "V1.7.0")
        self.assertEqual(textutil.version_number("V1.7.0"), "1.7.0")
        self.assertEqual(textutil.normalize_rc("rc2"), "RC2")


class DisplayListTest(unittest.TestCase):
    def test_numbered(self):
        self.assertEqual(textutil.to_display_list(["a", "b"]), "1、a\n2、b")
        self.assertEqual(textutil.to_display_list(["a", "b"], start=7), "7、a\n8、b")
        self.assertEqual(textutil.to_display_list(["a", " ", None]), "1、a")
        self.assertEqual(textutil.to_display_list(["a", "b"], numbered=False), "· a\n· b")

    def test_truncate_keeps_tail_marker(self):
        self.assertLessEqual(len(textutil.truncate("x" * 300, 40)), 44)


if __name__ == "__main__":
    unittest.main()

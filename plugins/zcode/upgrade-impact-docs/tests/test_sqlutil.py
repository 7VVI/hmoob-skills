# -*- coding: utf-8 -*-
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from release_docs import sqlutil  # noqa: E402


def seed_sql(lines=2500):
    body = ["-- 译文种子（16 个 locale）", "-- 目标表：sys_translation"]
    body += ["INSERT INTO sys_translation (id, locale, text) VALUES (%d, 'pl', '文案%d') ON DUPLICATE KEY UPDATE text = VALUES(text);"
             % (i, i) for i in range(lines)]
    return "\n".join(body) + "\n"


class ClassifyTest(unittest.TestCase):
    def test_mysql_ddl(self):
        r = sqlutil.analyze_script("-- t_user 表新增状态字段\n-- 数据库：MySQL (demo)\nALTER TABLE t_user\n"
                                   "    ADD COLUMN status TINYINT NOT NULL DEFAULT 0 COMMENT '状态';\n",
                                   "sql/V20260201.01__alter_user_add_status.sql")
        self.assertEqual(r["kind"], "ddl")
        self.assertEqual(r["databases"], ["mysql"])
        self.assertEqual(r["tables"], ["t_user"])
        self.assertIn("t_user", r["title"])
        self.assertEqual(len(sqlutil.scan_statements(r["sqlBody"])), 1)

    def test_clickhouse_detected(self):
        r = sqlutil.analyze_script("ALTER TABLE hi_Agriculture.version\n    ADD COLUMN `imu_type` String DEFAULT '' COMMENT 'IMU类型';\n",
                                   "sql/V20260201.02__alter_ck_version.sql",
                                   extra_signals={"clickhouse": [r"\bhi_Agriculture\."]})
        self.assertEqual(r["databases"], ["clickhouse"])

    def test_big_seed_is_not_init(self):
        r = sqlutil.analyze_script(seed_sql(2500), "sql/V20260201.02__translation_seed.sql")
        self.assertEqual(r["kind"], "seed")
        self.assertEqual(r["databases"], ["mysql"])
        self.assertNotIn("init", [r["kind"]])
        self.assertTrue(r["sqlBody"])

    def test_init_detected_by_structure(self):
        sql = "CREATE DATABASE IF NOT EXISTS demo;\n" + "".join(
            "CREATE TABLE `t_table_%d` (`id` BIGINT NOT NULL);\n" % i for i in range(12))
        r = sqlutil.analyze_script(sql, "sql/schema_dump.sql")
        self.assertEqual(r["kind"], "init")
        self.assertEqual(r["sqlBody"], "")
        self.assertEqual(r["byDatabase"], {})

    def test_init_detected_by_name(self):
        r = sqlutil.analyze_script("CREATE TABLE a (id INT);\nINSERT INTO sys_menu VALUES (1, 'x');\n", "sql/hi_ag_init_20261020.sql")
        self.assertEqual(r["kind"], "init")
        self.assertEqual(r["flags"], [])

    def test_menu_flag(self):
        r = sqlutil.analyze_script(
            "INSERT INTO `sys_menu` (`menu_name`, `menu_type`, `perms`) VALUES ('联合作业', 'F', 'mqtt:joint-operation:use');\n",
            "sql/V20260201.03__permission.sql")
        menus = [f for f in r["flags"] if f["kind"] == "menu"]
        self.assertEqual(len(menus), 1)
        self.assertEqual(menus[0]["perms"], "mqtt:joint-operation:use")
        self.assertEqual(r["kind"], "dml")

    def test_mixed_file_split_by_database(self):
        sql = ("-- MySQL 部分\nALTER TABLE app_device ADD COLUMN imu_type varchar(64);\n"
               "-- ClickHouse 部分\nALTER TABLE hi_Agriculture.version ADD COLUMN `imu_type` String DEFAULT '';")
        r = sqlutil.analyze_script(sql, "sql/V20260201.04__mixed.sql", extra_signals={"clickhouse": [r"\bhi_Agriculture\."]})
        self.assertEqual(set(r["databases"]), {"mysql", "clickhouse"})
        self.assertIn("app_device", r["byDatabase"]["mysql"])
        self.assertIn("hi_Agriculture.version", r["byDatabase"]["clickhouse"])


class StatementScanTest(unittest.TestCase):
    def test_semicolon_inside_string_and_comment(self):
        sql = "-- 说明; 不是语句\nINSERT INTO t (a) VALUES ('x;y');\n/* 块注释 ; */\nUPDATE t SET a = 1;\n"
        stmts = sqlutil.scan_statements(sql)
        self.assertEqual(len(stmts), 2)
        self.assertTrue(stmts[0].text.startswith("INSERT"))
        self.assertIn("说明", stmts[0].lead)

    def test_strips_comments(self):
        self.assertEqual(sqlutil.strip_comments("-- a\nSELECT 1; /* b */").strip(), "SELECT 1;")


if __name__ == "__main__":
    unittest.main()

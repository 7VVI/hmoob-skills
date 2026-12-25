# -*- coding: utf-8 -*-
"""端到端：合成仓库 → collect → 草稿 → 润色 → 校验 → 渲染（升级文档 + 影响域 xlsx）。"""
import json
import os
import sys
import unittest
import zipfile
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import helpers  # noqa: E402
from release_docs import collect as collect_mod, curate, drafts, ooxml, render_impact, render_upgrade, summary, validate  # noqa: E402

TEMPLATE = os.path.join(helpers.PLUGIN_ROOT, "assets", "impact-template.xlsx")


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo, cfg, cls.shas = helpers.make_repo()
        cls.cfg_path = helpers.write_config(cfg)
        cls.out_dir = os.path.join(os.path.dirname(cls.repo), "out")
        os.makedirs(cls.out_dir, exist_ok=True)
        cls.collect = collect_mod.collect(cls.repo, "1.0.0", "1.1.0", config_path=cls.cfg_path)

    @classmethod
    def tearDownClass(cls):
        helpers.cleanup(cls.repo, cls.out_dir, cls.cfg_path)


class CollectTest(Base):
    def test_refs_resolved_from_versions_and_tags(self):
        meta = self.collect["meta"]
        self.assertEqual(meta["base"]["ref"], "demo_v1.0.0_Release_20260101")
        self.assertEqual(meta["base"]["version"], "V1.0.0")
        self.assertIn("demo_v1.0.0_Release_20260101", meta["base"]["tags"])
        self.assertEqual(meta["target"]["ref"], "feature/1.1.0")
        self.assertEqual(meta["target"]["version"], "V1.1.0")
        self.assertEqual(meta["ahead"], 7)

    def test_version_and_rc_lookup(self):
        git = collect_mod.Git(self.repo)
        from release_docs import config as cfgmod
        cfg = json.load(open(self.cfg_path, encoding="utf-8"))
        self.assertEqual(cfgmod.resolve_version(git, cfg, "1.0.0")[0], "demo_v1.0.0_Release_20260101")
        self.assertEqual(cfgmod.resolve_version(git, cfg, "feature/1.1.0")[0], "feature/1.1.0")
        self.assertEqual(cfgmod.version_label(cfg, "demo_v1.0.0_Release_20260101"), "V1.0.0")
        self.assertEqual(cfgmod.version_label(cfg, "feature/1.1.0"), "V1.1.0")

    def test_modules_and_files(self):
        self.assertEqual([m["name"] for m in self.collect["modules"]], ["demo-app"])
        self.assertEqual(self.collect["unmappedFiles"], [])
        by = {f["path"]: f for f in self.collect["files"]}
        self.assertNotIn("doc/README.md", [f["path"] for f in self.collect["files"] if not f["ignored"]])
        report = by["app/src/main/java/demo/service/impl/ReportService.java"]
        self.assertEqual(report["status"], "A")
        # 版本中途改过名的文件：旧路径上的提交也要归到最终路径
        self.assertEqual(report["commits"], [self.shas["report_add"], self.shas["report_rename"]])

    def test_sql(self):
        sql = {s["path"]: s for s in self.collect["sql"]}
        self.assertEqual(set(sql), {"sql/V20260201.01__alter_user_add_status.sql", "sql/V20260201.02__translation_seed.sql",
                                    "sql/V20260101.01__init.sql"})
        alter = sql["sql/V20260201.01__alter_user_add_status.sql"]
        self.assertEqual((alter["kind"], alter["databases"], alter["tables"]), ("ddl", ["mysql"], ["t_user"]))
        seed = sql["sql/V20260201.02__translation_seed.sql"]
        self.assertEqual(seed["kind"], "seed")
        self.assertFalse(seed["inline"])
        init = sql["sql/V20260101.01__init.sql"]
        self.assertEqual((init["kind"], init["status"]), ("init", "M"))

    def test_config_masked(self):
        changes = {c["key"]: c for e in self.collect["configChanges"] for c in e["changes"]}
        self.assertEqual(changes["app.page-size"]["change"], "modified")
        self.assertEqual(changes["app.token"]["new"], "${APP_TOKEN:******}")
        self.assertNotIn("s3cr3t-token-value", json.dumps(self.collect, ensure_ascii=False))

    def test_impacted_endpoints(self):
        eps = {("%s %s" % (e["http"], e["path"])): e for e in self.collect["impactedEndpoints"]}
        self.assertEqual(set(eps), {"GET /user/list", "POST /user/export"})
        self.assertEqual(eps["GET /user/list"]["kind"], "call")
        self.assertEqual(eps["GET /user/list"]["commits"], [self.shas["filter"]])
        self.assertEqual(eps["GET /user/list"]["handler"], "list")
        self.assertEqual(eps["POST /user/export"]["kind"], "direct")
        self.assertIn(self.shas["export"], eps["POST /user/export"]["commits"])
        added = {"%s %s" % (e["http"], e["path"]) for e in self.collect["endpoints"]["added"]}
        self.assertEqual(added, {"POST /user/export"})

    def test_non_http_and_untraced(self):
        non_http = {"%s.%s" % (e["class"], e["member"]): e for e in self.collect["nonHttpImpacts"]}
        self.assertIn("SyncTask.run", non_http)
        self.assertEqual(non_http["SyncTask.run"]["entry"], "Scheduled")
        self.assertEqual(non_http["SyncTask.run"]["commits"], [self.shas["filter"]])
        self.assertEqual(self.collect["untraced"], [])

    def test_summary_text(self):
        text = summary.build_summary(self.collect)
        self.assertIn("demo_v1.0.0_Release_20260101", text)
        self.assertIn("GET /user/list", text)
        self.assertIn("SyncTask.run", text)
        self.assertNotIn("s3cr3t-token-value", text)


class ImpactFlowTest(Base):
    def setUp(self):
        self.draft = drafts.build_impact_draft(self.collect)
        self.row = self.draft["rows"][0]

    def test_draft_shape(self):
        self.assertEqual(self.row["module"], "demo-app")
        self.assertEqual(self.row["owner"], "@研发")
        self.assertEqual(self.draft["sheetName"], "V1.1.0 > RC1")
        self.assertEqual([c["commits"][0] for c in self.row["changes"]], [
            self.shas["filter"], self.shas["export"], self.shas["sql"], self.shas["report_add"],
            self.shas["report_rename"], self.shas["seed"]])           # chore 类型不在修改内容里
        titles = {i["feature"]: i for i in self.row["impacts"]}
        self.assertEqual(set(titles), {"用户列表", "导出用户"})
        self.assertIn("SyncTask.run @Scheduled", [e["item"] for e in self.draft["_review"]["nonHttp"]])

    def _spec(self, with_export=True):
        list_ids = [i["id"] for i in self.row["impacts"] if "GET /user/list" in i["endpoints"]]
        impacts = [{"check": "检查用户列表按状态筛选", "from": list_ids}]
        if with_export:
            impacts.append({"check": "检查导出用户", "endpoints": ["POST /user/export"], "nonhttp": ["SyncTask.run"]})
        return {"rc": "RC1", "applicant": "测试经理", "date": "2026-01-02", "sheetName": "V1.1.0 > RC1", "rows": [{
            "module": "demo-app", "advice": "1、准备一个带状态的用户",
            "changes": [{"title": "用户列表支持按状态筛选，并新增导出用户", "commits": "*"}],
            "impacts": impacts}]}

    def test_curate_then_validate_passes(self):
        impact, notes = curate.apply_impact_spec(self.draft, self._spec(), self.collect)
        self.assertEqual(notes, [])
        self.assertEqual(impact["rows"][0]["changes"][0]["commits"], [c["commits"][0] for c in self.row["changes"]])
        self.assertEqual([i["check"] for i in impact["rows"][0]["impacts"]], ["检查用户列表按状态筛选", "检查导出用户"])
        self.assertEqual(impact["rows"][0]["impacts"][1]["kind"], "nonhttp")
        report = validate.validate_impact(self.collect, impact)
        self.assertFalse(report.failed, report.text())

    def test_validate_fails_when_endpoint_uncovered(self):
        impact, _notes = curate.apply_impact_spec(self.draft, self._spec(with_export=False), self.collect)
        report = validate.validate_impact(self.collect, impact)
        self.assertTrue(report.failed)
        self.assertIn("POST /user/export", report.text())
        impact["dismissed"] = [{"endpoint": "POST /user/export", "reason": "新接口由开发自测"},
                               {"kind": "nonhttp", "reason": "同步任务随用户列表一起回归"}]
        self.assertFalse(validate.validate_impact(self.collect, impact).failed)

    def test_render_xlsx(self):
        impact, _notes = curate.apply_impact_spec(self.draft, self._spec(), self.collect)
        out = os.path.join(self.out_dir, "impact-render.xlsx")
        info = render_impact.render(impact, self.collect, out, TEMPLATE, appendix=True)
        self.assertEqual(info["sheet"], "V1.1.0 > RC1")
        self.assertEqual(info["rows"], 1)
        self.assertEqual(info["sheets"], ["V1.1.0 > RC1", "接口影响明细"])
        z = zipfile.ZipFile(out)
        self.assertIsNone(z.testzip())
        for name in z.namelist():
            if name.endswith(".xml") or name.endswith(".rels"):
                ET.fromstring(z.read(name))                      # 每个部件都是合法 XML
        pkg = ooxml.Package(out)
        sheet = ooxml.parse_sheet(pkg.read("xl/worksheets/sheet1.xml"), pkg.shared_strings())
        texts = {c.col: c.text for c in sheet["rows"][10].cells}
        self.assertEqual(texts[1], "demo-app")
        self.assertEqual(texts[3], "demo-app")
        self.assertEqual(texts[4], "1、检查用户列表按状态筛选（对应修改 1）\n2、检查导出用户（对应修改 1）")
        self.assertEqual(texts[13], "@研发")
        self.assertIn("准备一个带状态的用户", texts[5])
        self.assertIn("pageSetup", z.read("xl/worksheets/sheet1.xml").decode("utf-8"))
        append = ooxml.parse_sheet(pkg.read("xl/worksheets/sheet2.xml"), pkg.shared_strings())
        self.assertEqual(append["rows"][1].cells[3].text, "接口路径")
        paths = [append["rows"][r].cells[3].text for r in sorted(append["rows"]) if r > 1]
        self.assertEqual(paths, ["/user/list", "/user/export"])

    def test_append_mode_keeps_other_sheets(self):
        impact, _notes = curate.apply_impact_spec(self.draft, self._spec(), self.collect)
        first = os.path.join(self.out_dir, "impact.xlsx")
        render_impact.render(impact, self.collect, first, TEMPLATE, appendix=True)
        rc2 = dict(impact, rc="RC2", sheetName="V1.1.0 > RC2")
        second = os.path.join(self.out_dir, "impact-rc2.xlsx")
        info = render_impact.render(rc2, self.collect, second, TEMPLATE, append_to=first, clone_sheet="V1.1.0 > RC1",
                                    position="last", force=True)
        self.assertEqual(info["sheets"], ["V1.1.0 > RC1", "接口影响明细", "V1.1.0 > RC2"])
        a, b = zipfile.ZipFile(first), zipfile.ZipFile(second)
        for name in ("xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml", "xl/styles.xml", "xl/drawings/drawing1.xml"):
            self.assertEqual(a.read(name), b.read(name), name)
        with self.assertRaises(ooxml.TemplateError):
            render_impact.render(impact, self.collect, os.path.join(self.out_dir, "dup.xlsx"), TEMPLATE,
                                 append_to=first, clone_sheet="V1.1.0 > RC1", appendix=True, force=True)
        with self.assertRaises(ooxml.TemplateError):
            render_impact.render(impact, self.collect, first, TEMPLATE, append_to=first, force=True)  # 输出不能与源相同
        with self.assertRaises(ooxml.TemplateError):
            render_impact.render(dict(impact, sheetName="bad[name]"), self.collect, os.path.join(self.out_dir, "x.xlsx"),
                                 TEMPLATE, force=True)

    def test_long_row_is_split(self):
        impacts = [{"check": "检查功能%02d：" % i + "很长的说明文字" * 12, "commits": [self.shas["filter"]]} for i in range(12)]
        impact = {"sheetName": "V1.1.0 > RC1", "rows": [{"module": "demo-app", "owner": "@研发", "advice": "建议",
                                                         "changes": [{"id": 1, "text": "修改内容", "commits": [self.shas["filter"]]}],
                                                         "impacts": impacts}]}
        out = os.path.join(self.out_dir, "split.xlsx")
        info = render_impact.render(impact, self.collect, out, TEMPLATE, force=True)
        self.assertGreater(info["rows"], 1)
        pkg = ooxml.Package(out)
        sheet = ooxml.parse_sheet(pkg.read("xl/worksheets/sheet1.xml"), pkg.shared_strings())
        texts = [sheet["rows"][10 + i].cells[3].text for i in range(info["rows"])]
        self.assertTrue(texts[0].startswith("1、检查功能00"))
        self.assertTrue(texts[-1].startswith("%d、" % (info["rows"] * 0 + sum(t.count("、检查功能") for t in texts[:-1]) + 1)))
        for r in range(10, 10 + info["rows"]):
            self.assertLessEqual(sheet["rows"][r].attrs.get("ht", "0") and float(sheet["rows"][r].attrs["ht"]), 409.0)


class UpgradeFlowTest(Base):
    def test_curate_validate_render(self):
        draft = drafts.build_upgrade_draft(self.collect)
        self.assertEqual(draft["database"]["excluded"][0]["file"], "sql/V20260101.01__init.sql")
        self.assertEqual(sorted(d["name"] for d in draft["database"]["databases"]), ["mysql"])
        spec = {
            "date": "2026-01-02",
            "features": [{"title": "用户列表支持按状态筛选", "detail": "可按状态过滤", "commits": [self.shas["filter"]]},
                         {"title": "新增导出用户", "commits": [self.shas["export"]]},
                         {"title": "用户表新增状态字段", "commits": [self.shas["sql"]]},
                         {"title": "报表服务", "commits": [self.shas["report_add"], self.shas["report_rename"]]},
                         {"title": "新增译文种子", "commits": [self.shas["seed"]]}],
            "config": {"descriptions": {"app.page-size": "分页大小", "app.token": "访问令牌"},
                       "required": {"app.token": "必填"}},
            "database": {"intro": {"mysql": ["用户表新增状态字段", "新增译文种子"]},
                         "notes": {"mysql": ["大脚本请按路径执行"]}},
        }
        upgrade, notes = curate.apply_upgrade_spec(draft, spec)
        self.assertEqual(notes, [])
        self.assertEqual(upgrade["config"]["changes"][0]["required"], "必填")   # app.token 排在新增的最前面
        report = validate.validate_upgrade(self.collect, upgrade)
        self.assertFalse(report.failed, report.text())
        text = render_upgrade.render(upgrade, self.collect)
        for needle in ("## 一、升级内容", "## 二、配置升级", "## 三、数据库升级", "## 四、升级的模块", "## 五、升级步骤",
                       "ALTER TABLE t_user", "INSERT INTO sys_translation", "--   1. 用户表新增状态字段",
                       "application.yml：", "```yaml", "app:"):
            self.assertIn(needle, text)
        self.assertNotIn("接口变更清单", text)
        self.assertNotIn("随包脚本", text)
        self.assertNotIn("sql/V20260201.02__translation_seed.sql", text)
        self.assertNotIn("来源：", text)
        self.assertNotIn("sql/V20260101.01__init.sql", text)
        self.assertNotIn("| 配置项 |", text)
        self.assertNotIn("s3cr3t-token-value", text)
        self.assertIn("${APP_TOKEN:******}", text)

    def test_validate_flags_missing_coverage_and_secrets(self):
        draft = drafts.build_upgrade_draft(self.collect)
        broken = json.loads(json.dumps(draft))
        broken["database"]["databases"][0]["scripts"] = []
        broken["modules"] = []
        report = validate.validate_upgrade(self.collect, broken)
        self.assertTrue(report.failed)
        self.assertIn("V20260201.01__alter_user_add_status.sql", report.text())
        self.assertIn("demo-app", report.text())
        leak = json.loads(json.dumps(draft))
        leak["config"]["notes"] = ["password=Abcdef123456ghijklmnopqrstuvwxyz"]
        self.assertTrue(validate.validate_upgrade(self.collect, leak).failed)


if __name__ == "__main__":
    unittest.main()

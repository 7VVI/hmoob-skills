# -*- coding: utf-8 -*-
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import helpers  # noqa: E402
from release_docs import gitutil, javascan  # noqa: E402

CTRL = "app/src/main/java/demo/controller/UserController.java"
IMPL = "app/src/main/java/demo/service/impl/UserServiceImpl.java"


class ControllerTest(unittest.TestCase):
    def setUp(self):
        self.info = javascan.JavaInfo(CTRL, helpers.CONTROLLER_WITH_EXPORT)

    def test_parse_ok_and_is_controller(self):
        self.assertTrue(self.info.ok, self.info.error)
        self.assertTrue(self.info.is_controller)
        self.assertEqual(self.info.class_name, "UserController")
        self.assertEqual(self.info.package, "demo.controller")
        self.assertEqual(self.info.class_doc, "用户管理")

    def test_endpoints(self):
        eps = {(e["http"], e["path"]): e["method"].name for e in self.info.endpoints}
        self.assertEqual(eps, {("GET", "/user/list"): "list", ("POST", "/user/export"): "export"})

    def test_calls_resolved_to_receiver_type(self):
        m = next(x for x in self.info.methods if x.name == "list")
        call = next(c for c in m.calls if c.name == "list")
        self.assertEqual(call.recv, "userService")
        self.assertEqual(call.type, "UserService")
        self.assertEqual(m.doc, "用户列表")


class ServiceTest(unittest.TestCase):
    def test_calls_and_fqn(self):
        info = javascan.JavaInfo(IMPL, helpers.SERVICE_IMPL_HEAD + "}\n")
        self.assertEqual(info.fqn, "demo.service.impl.UserServiceImpl")
        self.assertIn("UserService", info.supertypes_simple)
        m = next(x for x in info.methods if x.name == "list")
        self.assertIn("selectUsers", [c.name for c in m.calls])
        self.assertFalse(info.is_controller)

    def test_changed_methods(self):
        base = javascan.JavaInfo(IMPL, helpers.SERVICE_IMPL_HEAD + "}\n")
        target = javascan.JavaInfo(IMPL, helpers.SERVICE_IMPL_HEAD.replace(
            "        return userMapper.selectUsers(status);",
            "        if (status != null) {\n            return userMapper.selectUsers(status);\n        }\n        return null;") + "}\n")
        diff = ("diff --git a/%s b/%s\n--- a/%s\n+++ b/%s\n@@ -15,0 +16,2 @@\n+        if (status != null) {\n"
                "+            return userMapper.selectUsers(status);\n" % (IMPL, IMPL, IMPL, IMPL))
        hunks = gitutil.parse_unified(diff)
        self.assertEqual(list(hunks), [IMPL])
        result = javascan.changed_methods(hunks[IMPL], target, base)
        self.assertEqual(result["modified"], ["list"])
        self.assertEqual(result["added"], [])

    def test_model_class(self):
        dto = javascan.JavaInfo("app/src/main/java/demo/domain/dto/UserDTO.java",
                                "package demo.domain.dto;\n\npublic class UserDTO {\n    private String name;\n}\n")
        self.assertTrue(javascan.is_model_class(dto))
        self.assertEqual(dto.fields, {"name": "String"})


class MapperXmlTest(unittest.TestCase):
    def test_statements(self):
        parsed = javascan.parse_mapper_xml(helpers.MAPPER_XML)
        self.assertEqual(parsed["namespace"], "demo.mapper.UserMapper")
        self.assertEqual([s["id"] for s in parsed["statements"]], ["selectUsers"])


class GitUtilTest(unittest.TestCase):
    def test_parse_unified_rename(self):
        diff = ("diff --git a/a.txt b/b.txt\n--- a/a.txt\n+++ b/b.txt\n@@ -1 +1 @@\n-old\n+new\n")
        hunks = gitutil.parse_unified(diff)
        self.assertEqual(hunks["b.txt"][0]["plus"], [(1, "new")])
        self.assertEqual(hunks["b.txt"][0]["minus"], [(1, "old")])


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
"""测试辅助：在临时目录里造一个小型 Java / Spring Boot 仓库（两个版本），供各测试复用。"""
import json
import os
import shutil
import subprocess
import tempfile

PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(PLUGIN_ROOT, "scripts")

CONTROLLER = '''package demo.controller;

import demo.service.UserService;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * 用户管理
 */
@RestController
@RequestMapping("/user")
public class UserController {
    private final UserService userService;

    public UserController(UserService userService) {
        this.userService = userService;
    }

    /** 用户列表 */
    @GetMapping("/list")
    public Object list(String status) {
        return userService.list(status);
    }
'''

CONTROLLER_WITH_EXPORT = CONTROLLER + '''
    /** 导出用户 */
    @PostMapping("/export")
    public Object export(String status) {
        return userService.export(status);
    }
}
'''

SERVICE = '''package demo.service;

public interface UserService {
    Object list(String status);
%s}
'''

SERVICE_EXPORT = '''
    Object export(String status);
'''

SERVICE_IMPL_HEAD = '''package demo.service.impl;

import demo.mapper.UserMapper;
import demo.service.UserService;
import org.springframework.stereotype.Service;

@Service
public class UserServiceImpl implements UserService {
    private final UserMapper userMapper;

    public UserServiceImpl(UserMapper userMapper) {
        this.userMapper = userMapper;
    }

    @Override
    public Object list(String status) {
        return userMapper.selectUsers(status);
    }
'''

MAPPER = '''package demo.mapper;

public interface UserMapper {
    java.util.List<Object> selectUsers(String status);
}
'''

MAPPER_XML = '''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE mapper PUBLIC "-//mybatis.org//DTD Mapper 3.0//EN" "http://mybatis.org/dtd/mybatis-3-mapper.dtd">
<mapper namespace="demo.mapper.UserMapper">
    <select id="selectUsers" resultType="map">
        SELECT id, name FROM t_user
    </select>
</mapper>
'''

TASK = '''package demo.task;

import demo.service.UserService;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

@Component
public class SyncTask {
    private final UserService userService;

    public SyncTask(UserService userService) {
        this.userService = userService;
    }

    @Scheduled(cron = "0 0 * * * ?")
    public void run() {
        userService.list(null);
    }
}
'''

APPLICATION_YML = """app:
  name: demo
  page-size: 20
spring:
  datasource:
    url: jdbc:mysql://127.0.0.1:3306/demo
"""

INIT_SQL = "-- demo 数据库初始化脚本\nCREATE DATABASE IF NOT EXISTS demo;\n" + "".join(
    "CREATE TABLE `t_table_%d` (`id` BIGINT NOT NULL, PRIMARY KEY (`id`));\n" % i for i in range(12))


def _git(repo, *args):
    proc = subprocess.run(["git", "-C", repo, "-c", "user.name=tester", "-c", "user.email=tester@example.com",
                           "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false"] + list(args),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        raise AssertionError("git %s 失败：%s" % (" ".join(args), proc.stderr.decode("utf-8", "replace")))
    return proc.stdout.decode("utf-8", "replace")


def _write(repo, path, text):
    full = os.path.join(repo, *path.split("/"))
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _commit(repo, message):
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "--short", "HEAD").strip()


def make_repo():
    """返回 (仓库目录, 配置 dict, 提交号 dict)。用完后调用 shutil.rmtree 删除仓库目录。"""
    repo = os.path.join(tempfile.mkdtemp(prefix="rd-test-"), "repo")
    os.makedirs(repo)
    _git(repo, "init", "-q", "-b", "main")
    java = "app/src/main/java/demo"
    _write(repo, "pom.xml", "<project></project>\n")
    _write(repo, "Dockerfile", "FROM openjdk\n")
    _write(repo, "app/src/main/resources/application.yml", APPLICATION_YML)
    _write(repo, java + "/controller/UserController.java", CONTROLLER + "}\n")
    _write(repo, java + "/service/UserService.java", SERVICE % "")
    _write(repo, java + "/service/impl/UserServiceImpl.java", SERVICE_IMPL_HEAD + "}\n")
    _write(repo, java + "/mapper/UserMapper.java", MAPPER)
    _write(repo, "app/src/main/resources/mapper/UserMapper.xml", MAPPER_XML)
    _write(repo, java + "/task/SyncTask.java", TASK)
    _write(repo, "sql/V20260101.01__init.sql", INIT_SQL)
    _write(repo, "doc/README.md", "# demo\n")
    _commit(repo, "chore: 初始版本")
    _git(repo, "tag", "demo_v1.0.0_Release_20260101")
    _git(repo, "checkout", "-q", "-b", "feature/1.1.0")

    shas = {}
    impl = SERVICE_IMPL_HEAD.replace("        return userMapper.selectUsers(status);",
                                     "        if (status != null) {\n            return userMapper.selectUsers(status);\n        }\n"
                                     "        return userMapper.selectUsers(null);")
    _write(repo, java + "/service/impl/UserServiceImpl.java", impl + "}\n")
    _write(repo, "app/src/main/resources/mapper/UserMapper.xml", MAPPER_XML.replace(
        "SELECT id, name FROM t_user", "SELECT id, name FROM t_user\n        <if test=\"status != null\">WHERE status = #{status}</if>"))
    shas["filter"] = _commit(repo, "feat(user): 用户列表支持按状态筛选")

    _write(repo, java + "/controller/UserController.java", CONTROLLER_WITH_EXPORT)
    _write(repo, java + "/service/UserService.java", SERVICE % SERVICE_EXPORT)
    _write(repo, java + "/service/impl/UserServiceImpl.java", impl + (
        "\n    @Override\n    public Object export(String status) {\n        return userMapper.selectUsers(status);\n    }\n}\n"))
    shas["export"] = _commit(repo, "feat(user): 新增导出用户接口")

    _write(repo, "sql/V20260201.01__alter_user_add_status.sql",
           "-- t_user 表新增状态字段\n-- 数据库：MySQL (demo)\nALTER TABLE t_user\n"
           "    ADD COLUMN status TINYINT NOT NULL DEFAULT 0 COMMENT '状态';\n")
    shas["sql"] = _commit(repo, "feat(sql): 用户表新增状态字段")

    _write(repo, "app/src/main/resources/application.yml",
           "app:\n  name: demo\n  page-size: 50\n  token: ${APP_TOKEN:s3cr3t-token-value}\n"
           "spring:\n  datasource:\n    url: jdbc:mysql://127.0.0.1:3306/demo\n")
    shas["config"] = _commit(repo, "chore(config): 调整分页与令牌配置")

    _write(repo, java + "/service/impl/ReportServiceImpl.java",
           "package demo.service.impl;\n\npublic class ReportServiceImpl {\n    public String report() {\n        return \"ok\";\n    }\n}\n")
    shas["report_add"] = _commit(repo, "feat(report): 新增报表服务")
    _git(repo, "mv", java + "/service/impl/ReportServiceImpl.java", java + "/service/impl/ReportService.java")
    shas["report_rename"] = _commit(repo, "refactor(report): 报表服务改名为 ReportService")

    seed = ["-- 译文种子（16 个 locale）", "-- 目标表：sys_translation"]
    seed += ["INSERT INTO sys_translation (id, locale, text) VALUES (%d, 'pl', '文案%d') ON DUPLICATE KEY UPDATE text = VALUES(text);"
             % (i, i) for i in range(2500)]
    _write(repo, "sql/V20260201.02__translation_seed.sql", "\n".join(seed) + "\n")
    _write(repo, "sql/V20260101.01__init.sql", INIT_SQL + "-- 更新于 1.1.0\n")
    shas["seed"] = _commit(repo, "feat(i18n): 新增译文种子")

    cfg = {
        "project": {"name": "demo", "product": "演示产品", "defaultBranch": "main"},
        "tagPattern": "demo_v{version}",
        "versions": {"1.0.0": "demo_v1.0.0_Release_20260101", "1.1.0": "feature/1.1.0"},
        "dockerModules": [{"name": "demo-app", "artifact": "app.jar", "dockerfile": "Dockerfile",
                           "paths": ["app/", "pom.xml", "sql/"]}],
        "codeModules": {"app": "应用"},
        "impact": {"applicant": "测试经理", "owners": {"demo-app": "@研发"}, "rc": "RC1", "extraRows": [], "appendix": False},
    }
    return repo, cfg, shas


def write_config(cfg):
    fd, path = tempfile.mkstemp(prefix="rd-cfg-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False)
    return path


def cleanup(*paths):
    for path in paths:
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.isfile(path):
            os.remove(path)

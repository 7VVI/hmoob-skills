# -*- coding: utf-8 -*-
"""命令行：collect → validate → render-upgrade / render-impact（另有 init、make-template 辅助命令）。

所有命令只依赖标准库；路径一律按「仓库根目录」解析，输出文件已存在时必须加 --force 才覆盖。
"""
import argparse
import json
import os
import sys

from . import collect as collect_mod
from . import config as config_mod
from . import curate
from . import drafts
from . import ooxml
from . import render_impact
from . import render_upgrade
from . import summary as summary_mod
from . import validate as validate_mod
from .gitutil import GitError


class CommandError(Exception):
    pass


# ---------------------------------------------------------------- 公共小工具

def _abs(path):
    return os.path.abspath(path)


def _repo_dir(path):
    repo = _abs(path or ".")
    if not os.path.isdir(os.path.join(repo, ".git")) and not os.path.isfile(os.path.join(repo, ".git")):
        raise CommandError("不是 git 仓库根目录：%s（请用 --repo 指定仓库根目录）" % repo)
    return repo


def _load_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except OSError as exc:
        raise CommandError("读不到文件：%s（%s）" % (path, exc.strerror or exc))
    except ValueError as exc:
        raise CommandError("不是合法的 JSON：%s（%s）" % (path, exc))


def _dump_json(path, data):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def _dump_text(path, text):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _template(text, **values):
    try:
        return (text or "").format(**values)
    except (KeyError, IndexError, ValueError):
        return text


def _say(msg):
    sys.stderr.write(msg + "\n")
    sys.stderr.flush()


def _work_files(work_dir):
    """工作目录里的四个文件；润色稿（upgrade.json / impact.json）优先于草稿。"""
    if not os.path.isdir(work_dir):
        raise CommandError("工作目录不存在：%s（先执行 collect）" % work_dir)
    files = {"collect": os.path.join(work_dir, "collect.json"),
             "summary": os.path.join(work_dir, "collect-summary.md")}
    for key, name in (("upgrade", "upgrade"), ("impact", "impact")):
        curated = os.path.join(work_dir, name + ".json")
        files[key] = curated if os.path.isfile(curated) else os.path.join(work_dir, name + "-draft.json")
        files[key + "IsDraft"] = not os.path.isfile(curated)
    if not os.path.isfile(files["collect"]):
        raise CommandError("工作目录里没有 collect.json：%s（先执行 collect）" % work_dir)
    return files


def default_work_dir(repo_dir, base_version, target_version):
    return os.path.join(repo_dir, ".zcode", "release-docs", "%s_to_%s" % (base_version, target_version))


# ---------------------------------------------------------------- collect

def _version_tuple(text):
    m = config_mod.VERSION_RE.match(str(text or "").strip().lstrip("Vv"))
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def _previous_version(cfg, target):
    """配置 versions 里比 target 小一号的版本；没有则返回 None。"""
    current = _version_tuple(config_mod.version_label(cfg, target))
    if current is None:
        return None
    older = [v for v in (_version_tuple(k) for k in (cfg.get("versions") or {})) if v is not None and v < current]
    return ".".join(str(x) for x in max(older)) if older else None


def cmd_collect(args):
    repo = _repo_dir(args.repo)
    cfg = config_mod.load_config(repo, args.config)
    git = collect_mod.Git(repo)
    target = (args.target or "").strip()
    if not target:
        current = (git.current_branch() or "").rsplit("/", 1)[-1]
        target = next((k for k, ref in (cfg.get("versions") or {}).items()
                       if (ref or "").rsplit("/", 1)[-1] == current), "") or current
    base = (args.base or "").strip() or _previous_version(cfg, target)
    if not base:
        raise CommandError("无法确定基线：请用 --base 指定上一版本（如 --base 1.6.0）")
    result = collect_mod.collect(repo, base, target, diff_scope=args.diff_scope, config_path=args.config,
                                 progress=_say)
    meta = result["meta"]
    work_dir = _abs(args.out) if args.out else default_work_dir(repo, meta["base"]["version"], meta["target"]["version"])
    _dump_json(os.path.join(work_dir, "collect.json"), result)
    _dump_text(os.path.join(work_dir, "collect-summary.md"), summary_mod.build_summary(result))
    _dump_json(os.path.join(work_dir, "upgrade-draft.json"), drafts.build_upgrade_draft(result))
    _dump_json(os.path.join(work_dir, "impact-draft.json"), drafts.build_impact_draft(result))

    def describe(side):
        tags = "（标签 %s）" % "、".join(side["tags"]) if side.get("tags") else ""
        return "`%s`@%s%s" % (side["ref"], side["sha"][:7], tags)

    sql = result.get("sql") or []
    sql_inline = [s for s in sql if s.get("inline")]
    eps = result.get("impactedEndpoints") or []
    kinds = {}
    for e in eps:
        kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
    lines = [
        "对比范围：%s → %s" % (describe(meta["base"]), describe(meta["target"])),
        "  %d 个提交（其中合并提交 %d 个）；变更文件 %d 个" % (
            len(result.get("commits") or []), sum(1 for c in result.get("commits") or [] if c.get("isMerge")),
            len(result.get("files") or [])),
    ]
    vs = meta.get("targetVsDefault")
    if meta.get("behind"):
        lines.append("  ⚠ 基线有 %d 个提交不在目标里（目标还没合入基线的最新改动，两分支对比会把它们显示成「被撤销」）" % meta["behind"])
    if vs and vs.get("behind"):
        lines.append("  ⚠ 目标比默认分支 %s 少 %d 个提交：如果实际发布的是合并后的 %s，请把 --target 指向它，否则会漏掉这部分改动" % (
            meta.get("defaultBranch"), vs["behind"], meta.get("defaultBranch")))
    lines += [
        "  docker 模块：%s" % ("、".join(m["name"] for m in result.get("modules") or []) or "无"),
        "  SQL 脚本：%d 个（可内联 %d 个，%s）" % (
            len(sql), len(sql_inline),
            "、".join("%s %d 个" % (db, sum(1 for s in sql if db in (s.get("databases") or [])))
                      for db in (cfg.get("sql") or {}).get("databaseOrder") or [] if any(db in (s.get("databases") or []) for s in sql)) or "无"),
        "  配置文件：%d 个，变更配置项 %d 个" % (len(result.get("configChanges") or []),
                                        sum(len(e.get("changes") or []) for e in result.get("configChanges") or [])),
        "  接口：新增 %d / 删除 %d / 修改 %d；受影响接口 %d 个（%s）" % (
            len(result["endpoints"]["added"]), len(result["endpoints"]["removed"]), len(result["endpoints"]["modified"]),
            len(eps), "、".join("%s %d" % kv for kv in sorted(kinds.items())) or "无"),
        "  非 HTTP 入口 %d 个，未追踪到调用方的变更 %d 个" % (len(result.get("nonHttpImpacts") or []), len(result.get("untraced") or [])),
        "事实库：%s" % os.path.join(work_dir, "collect.json"),
        "阅读摘要：%s" % os.path.join(work_dir, "collect-summary.md"),
        "升级文档草稿：%s" % os.path.join(work_dir, "upgrade-draft.json"),
        "影响域草稿：%s" % os.path.join(work_dir, "impact-draft.json"),
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- validate

def cmd_validate(args):
    files = _work_files(_abs(args.work))
    collect_data = _load_json(files["collect"])
    reports = []
    if not args.only or args.only in ("upgrade", "both"):
        reports.append(("升级文档数据  %s%s" % (os.path.basename(files["upgrade"]), "（草稿，尚未润色）" if files["upgradeIsDraft"] else ""),
                        validate_mod.validate_upgrade(collect_data, _load_json(files["upgrade"]))))
    if not args.only or args.only in ("impact", "both"):
        reports.append(("影响域数据      %s%s" % (os.path.basename(files["impact"]), "（草稿，尚未润色）" if files["impactIsDraft"] else ""),
                        validate_mod.validate_impact(collect_data, _load_json(files["impact"]))))
    out, failed = [], False
    for title, rep in reports:
        out.append("== %s ==" % title)
        out.append(rep.text() or "（没有任何检查项）")
        failed = failed or rep.failed
    out.append("结论：%s" % ("存在必须修正的问题（FAIL）" if failed else "全部通过"))
    return "\n".join(out), (1 if failed else 0)


# ---------------------------------------------------------------- render-upgrade

def cmd_render_upgrade(args):
    files = _work_files(_abs(args.work))
    collect_data = _load_json(files["collect"])
    upgrade = _load_json(files["upgrade"])
    repo = (collect_data.get("meta") or {}).get("repo") or _abs(args.repo or ".")
    cfg = collect_data.get("config") or {}
    project = upgrade.get("project") or (cfg.get("project") or {}).get("name") or ""
    out_path = _abs(args.out) if args.out else os.path.join(
        repo, _template((cfg.get("upgradeDoc") or {}).get("output") or "doc/升级文档-{version}.md",
                        project=project, version=upgrade.get("version") or "", base=upgrade.get("baseVersion") or ""))
    if os.path.exists(out_path) and not args.force:
        raise CommandError("输出文件已存在：%s（确认要覆盖请加 --force）" % out_path)
    text = render_upgrade.render(upgrade, collect_data)
    _dump_text(out_path, text)
    return "升级文档已生成：%s（%d 行，数据来源 %s）" % (out_path, text.count("\n"), os.path.basename(files["upgrade"])), 0


# ---------------------------------------------------------------- render-impact

def cmd_render_impact(args):
    files = _work_files(_abs(args.work))
    collect_data = _load_json(files["collect"])
    impact = _load_json(files["impact"])
    cfg = collect_data.get("config") or {}
    icfg = cfg.get("impact") or {}
    repo = (collect_data.get("meta") or {}).get("repo") or _abs(args.repo or ".")
    if args.appendix is None:
        args.appendix = bool(icfg.get("appendix", False))
    template = _abs(args.template) if args.template else os.path.join(config_mod.plugin_root(), "assets", "impact-template.xlsx")
    append_to = _abs(args.append_to) if args.append_to else None
    if append_to:
        if not os.path.isfile(append_to):
            raise CommandError("要追加的工作簿不存在：%s" % append_to)
        if args.out is None:
            raise CommandError("--append-to 必须同时用 --out 指定新文件：插件从不改动源工作簿")
        source = append_to
    else:
        source = template
        if not os.path.isfile(template):
            raise CommandError("找不到版式模板：%s（可用 make-template 从参考表重新提取，或用 --template 指定）" % template)
    out_path = _abs(args.out) if args.out else _abs(render_impact.default_output(icfg, impact, repo))
    if os.path.abspath(out_path) == os.path.abspath(source):
        raise CommandError("输出文件不能与源工作簿是同一个文件（源文件永不覆盖）：%s" % out_path)
    info = render_impact.render(impact, collect_data, out_path, template, append_to=append_to, clone_sheet=args.clone_sheet,
                                position=args.position, appendix=args.appendix, force=args.force)
    lines = ["影响域分析表已生成：%s" % info["out"],
             "  sheet：%s（%d 行，%s）" % (info["sheet"], info["rows"], "追加到现有工作簿的新文件" if append_to else "版式取自模板")]
    if info.get("appendix"):
        lines.append("  附表：%s（%d 条接口明细）" % (info["appendix"], info["appendixRows"]))
    return "\n".join(lines), 0


# ---------------------------------------------------------------- curate（润色说明 → 最终数据）

def _draft_file(work_dir, name):
    """润色永远从 collect 生成的草稿出发（而不是上一次的润色结果），这样反复执行结果一致。"""
    path = os.path.join(work_dir, name + "-draft.json")
    if not os.path.isfile(path):
        raise CommandError("工作目录里没有 %s：%s（先执行 collect）" % (name + "-draft.json", work_dir))
    return path


def cmd_curate_impact(args):
    files = _work_files(_abs(args.work))
    work_dir = os.path.dirname(files["collect"])
    spec = _load_json(_abs(args.spec))
    if not isinstance(spec, dict) or not spec.get("rows"):
        raise CommandError("润色说明里没有 rows：%s" % args.spec)
    impact, notes = curate.apply_impact_spec(_load_json(_draft_file(work_dir, "impact")), spec, _load_json(files["collect"]))
    out = os.path.join(work_dir, "impact.json")
    _dump_json(out, impact)
    lines = ["已生成 %s：%d 个模块行" % (out, len(impact["rows"]))] + [
        "  %s：修改内容 %d 条，影响域 %d 条" % (r.get("module"), len(r.get("changes") or []), len(r.get("impacts") or []))
        for r in impact["rows"]]
    if notes:
        lines.append("需要核对：")
        lines.extend("  - %s" % n for n in _dedupe(notes))
    lines.append("下一步：validate --work %s" % os.path.dirname(files["collect"]))
    return "\n".join(lines), 0


def cmd_curate_upgrade(args):
    files = _work_files(_abs(args.work))
    work_dir = os.path.dirname(files["collect"])
    spec = _load_json(_abs(args.spec))
    if not isinstance(spec, dict):
        raise CommandError("润色说明必须是 JSON 对象：%s" % args.spec)
    upgrade, notes = curate.apply_upgrade_spec(_load_json(_draft_file(work_dir, "upgrade")), spec)
    out = os.path.join(work_dir, "upgrade.json")
    _dump_json(out, upgrade)
    lines = ["已生成 %s：升级内容 %d 条" % (out, len(upgrade.get("features") or []))]
    if notes:
        lines.append("需要核对：")
        lines.extend("  - %s" % n for n in _dedupe(notes))
    lines.append("下一步：validate --work %s" % os.path.dirname(files["collect"]))
    return "\n".join(lines), 0


def _dedupe(items):
    return list(dict.fromkeys(items))


# ---------------------------------------------------------------- make-template / init

def cmd_make_template(args):
    out = _abs(args.out)
    if os.path.abspath(out) == _abs(args.reference):
        raise CommandError("输出文件不能与参考工作簿是同一个文件（源文件永不覆盖）")
    if os.path.exists(out) and not args.force:
        raise CommandError("输出文件已存在：%s（确认要覆盖请加 --force）" % out)
    ooxml.make_template(_abs(args.reference), out, sheet_name=args.sheet)
    return "模板已提取：%s（版式来自 %s）" % (out, args.reference), 0


INIT_TEMPLATE = {
    "_说明": "release-docs 项目配置。优先级：--config 指定文件 > 本文件 > 插件内置 config/project.json > 内置默认值。"
             "把下面的示例改成你的项目后保存即可；不知道的字段可以先删掉。",
    "project": {"name": "my-project", "product": "产品名称", "defaultBranch": "master"},
    "versions": {"1.6.0": "feature/dev_v1.6.0", "1.7.0": "feature/dev_v1.7.0"},
    "dockerModules": [
        {"name": "my-service", "artifact": "app.jar", "dockerfile": "Dockerfile", "paths": ["pom.xml", "Dockerfile", "sql/", "module-a/"]}
    ],
    "codeModules": {"module-a": "模块说明"},
    "sql": {
        "defaultDatabase": "mysql",
        "databases": {"mysql": {"label": "MySQL", "hint": "业务库名"}},
        "extraSignals": {"clickhouse": ["\\bmy_ck_db\\."]},
    },
    "impact": {"applicant": "申请人", "owners": {"my-service": "@研发对接人"}, "rc": "RC1", "appendix": False},
    "upgradeDoc": {"output": "doc/升级文档-{version}.md"},
}


def cmd_init(args):
    repo = _repo_dir(args.repo)
    path = _abs(args.out) if args.out else os.path.join(repo, ".zcode", "release-docs.json")
    if os.path.exists(path) and not args.force:
        raise CommandError("配置文件已存在：%s（确认要覆盖请加 --force）" % path)
    _dump_json(path, INIT_TEMPLATE)
    return "已写入项目配置示例：%s（改为你的项目信息后，collect 会自动读取它）" % path, 0


# ---------------------------------------------------------------- 入口

def build_parser():
    p = argparse.ArgumentParser(
        prog="release-docs", description="分支对比 → 升级文档 / 影响域分析表。流程：collect → 润色草稿 → validate → render-*。")
    sub = p.add_subparsers(dest="command")

    c = sub.add_parser("init", help="生成 <仓库>/.zcode/release-docs.json 项目配置示例")
    c.add_argument("--repo", default=".", help="仓库根目录（默认当前目录）")
    c.add_argument("--out", help="配置文件路径（默认 <repo>/.zcode/release-docs.json）")
    c.add_argument("--force", action="store_true", help="覆盖已存在的文件")
    c.set_defaults(func=cmd_init)

    c = sub.add_parser("collect", help="对比两个分支，生成事实库 / 阅读摘要 / 两份草稿")
    c.add_argument("--repo", default=".", help="仓库根目录（默认当前目录）")
    c.add_argument("--base", "--from", dest="base",
                   help="基线：上一版本号（按配置 versions / 发布标签解析，如 1.6.0）或任意 git 引用；默认取配置里目标版本的前一个版本")
    c.add_argument("--target", "--to", dest="target",
                   help="目标：版本号（如 1.7.0）或任意 git 引用；默认当前分支（合并后发布建议直接用 master）")
    c.add_argument("--config", help="项目配置文件（默认读 <repo>/.zcode/release-docs.json）")
    c.add_argument("--out", help="工作目录（默认 <repo>/.zcode/release-docs/<基线>_to_<目标>）")
    c.add_argument("--diff-scope", choices=["base", "merge-base"], default="base",
                   help="base：比较两个分支各自最新提交（默认）；merge-base：只看目标分支相对共同祖先的改动")
    c.set_defaults(func=cmd_collect)

    c = sub.add_parser("validate", help="校验润色后的数据是否覆盖了全部关键事实")
    c.add_argument("--work", default=".", help="collect 的工作目录（默认当前目录）")
    c.add_argument("--only", choices=["upgrade", "impact", "both"], help="只校验其中一份")
    c.set_defaults(func=cmd_validate)

    c = sub.add_parser("render-upgrade", help="生成升级文档 Markdown")
    c.add_argument("--work", default=".", help="collect 的工作目录（默认当前目录）")
    c.add_argument("--repo", help="仓库根目录（用于解析默认输出路径；默认取事实库里记录的路径）")
    c.add_argument("--out", help="输出文件（默认取配置 upgradeDoc.output）")
    c.add_argument("--force", action="store_true", help="覆盖已存在的输出文件")
    c.set_defaults(func=cmd_render_upgrade)

    c = sub.add_parser("render-impact", help="生成影响域分析表 xlsx")
    c.add_argument("--work", default=".", help="collect 的工作目录（默认当前目录）")
    c.add_argument("--repo", help="仓库根目录（用于解析默认输出路径；默认取事实库里记录的路径）")
    c.add_argument("--out", help="输出文件（默认取配置 impact.fileName；--append-to 时必填）")
    c.add_argument("--template", help="版式模板 xlsx（默认插件自带 assets/impact-template.xlsx）")
    c.add_argument("--append-to", help="现有分析表：克隆其版式新增一个 sheet，输出到 --out 指定的新文件，源文件不变")
    c.add_argument("--clone-sheet", help="作为版式来源的 sheet 名（默认第一个 sheet）")
    c.add_argument("--position", choices=["first", "last"], default="first", help="--append-to 时新 sheet 插在工作簿的最前还是最后（默认最前）")
    c.add_argument("--appendix", dest="appendix", action="store_true", default=None,
                   help="附上「接口影响明细」sheet（默认取配置 impact.appendix）")
    c.add_argument("--no-appendix", dest="appendix", action="store_false", help="不生成附表")
    c.add_argument("--force", action="store_true", help="覆盖已存在的输出文件")
    c.set_defaults(func=cmd_render_impact)

    c = sub.add_parser("curate-impact", help="按润色说明（spec）把影响域草稿整理成 impact.json")
    c.add_argument("--work", default=".", help="collect 的工作目录（默认当前目录）")
    c.add_argument("--spec", required=True, help="润色说明 JSON（见 references/impact-schema.md）")
    c.set_defaults(func=cmd_curate_impact)

    c = sub.add_parser("curate-upgrade", help="按润色说明（spec）把升级文档草稿整理成 upgrade.json")
    c.add_argument("--work", default=".", help="collect 的工作目录（默认当前目录）")
    c.add_argument("--spec", required=True, help="润色说明 JSON（见 references/upgrade-schema.md）")
    c.set_defaults(func=cmd_curate_upgrade)

    c = sub.add_parser("make-template", help="从一份现有的影响域分析表提取版式模板")
    c.add_argument("--reference", required=True, help="参考工作簿（只会读取，不会被改动）")
    c.add_argument("--out", required=True, help="模板输出路径")
    c.add_argument("--sheet", help="作为版式来源的 sheet 名（默认第一个 sheet）")
    c.add_argument("--force", action="store_true", help="覆盖已存在的输出文件")
    c.set_defaults(func=cmd_make_template)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = args.func(args)
    except (CommandError, ooxml.TemplateError, GitError, OSError) as exc:
        sys.stderr.write("错误：%s\n" % exc)
        return 2
    text, code = result if isinstance(result, tuple) else (result, 0)
    if text:
        sys.stdout.write(text + "\n")
    return code

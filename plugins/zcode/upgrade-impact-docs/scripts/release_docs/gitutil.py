# -*- coding: utf-8 -*-
"""git 只读封装：解析引用、提交列表、文件变更、hunk 级 diff、按引用导出源码。

所有操作均为只读（log / diff / show / archive），不会 checkout 或改动工作区。
"""
import io
import os
import re
import subprocess
import tarfile
import tempfile


class GitError(Exception):
    pass


def _decode(data):
    return data.decode("utf-8", errors="replace") if isinstance(data, bytes) else (data or "")


def norm_path(path):
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


class Git(object):
    LOG_FMT = "%H%x1f%h%x1f%an%x1f%ae%x1f%ad%x1f%P%x1f%s%x1f%b%x1e"
    _SHA_RE = re.compile(r"^[0-9a-f]{40}$")
    _STATUS_RE = re.compile(r"^[ADRMTCU]\d*$")

    def __init__(self, repo_dir):
        self.dir = os.path.abspath(repo_dir)
        proc = subprocess.run(["git", "-C", self.dir, "rev-parse", "--show-toplevel"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if proc.returncode != 0:
            raise GitError("不是 git 仓库：%s" % self.dir)
        self.toplevel = _decode(proc.stdout).strip()
        if not norm_path(self.dir).startswith(norm_path(self.toplevel)):
            raise GitError("目录不在仓库内：%s" % self.dir)

    # ------------------------------------------------------------ 基础执行
    def _raw(self, *args, input_bytes=None, literal_pathspecs=False):
        """literal_pathspecs=True 时把传入路径当字面量（用于真实文件名，避免 [ * 被当通配符）。"""
        cmd = ["git", "-C", self.dir, "-c", "core.quotepath=false", "--no-pager"]
        if literal_pathspecs:
            cmd.append("--literal-pathspecs")
        cmd += list(args)
        proc = subprocess.run(cmd, input=input_bytes, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if proc.returncode != 0:
            raise GitError(_decode(proc.stderr).strip() or ("git %s 失败" % args[0]))
        return proc.stdout

    def text(self, *args, **kwargs):
        return _decode(self._raw(*args, **kwargs))

    def try_text(self, *args, **kwargs):
        try:
            return self.text(*args, **kwargs)
        except GitError:
            return None

    # ------------------------------------------------------------ 引用解析
    def rev_parse(self, ref):
        if not ref:
            raise GitError("引用不能为空")
        out = self.try_text("rev-parse", "--verify", "--quiet", ref + "^{commit}")
        if out is None:
            raise GitError("无法解析 git 引用：%s（请确认分支/标签已在本地）" % ref)
        return out.strip()

    def merge_base(self, a, b):
        out = self.try_text("merge-base", a, b)
        return out.strip() if out else None

    def count(self, spec):
        return int(self.text("rev-list", "--count", spec).strip() or 0)

    def current_branch(self):
        return (self.try_text("rev-parse", "--abbrev-ref", "HEAD") or "").strip()

    def head(self):
        return self.rev_parse("HEAD")

    def is_ancestor(self, maybe_ancestor, descendant):
        proc = subprocess.run(["git", "-C", self.dir, "merge-base", "--is-ancestor", maybe_ancestor, descendant],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return proc.returncode == 0

    def ahead_behind(self, a, b):
        """(a 比 b 多的提交数, a 比 b 少的提交数)。"""
        out = self.try_text("rev-list", "--left-right", "--count", "%s...%s" % (a, b))
        try:
            left, right = (out or "0 0").split()[:2]
            return int(left), int(right)
        except ValueError:
            return 0, 0

    def tags_at(self, sha):
        """直接指向某个提交的 tag 名列表。"""
        return [t for t in (self.try_text("tag", "--points-at", sha) or "").split("\n") if t.strip()]

    def latest_tag(self, pattern):
        """匹配通配符的 tag 里创建时间最新的那个（没有则返回 None）。"""
        out = self.try_text("for-each-ref", "--sort=-creatordate", "--count=1", "--format=%(refname:short)",
                            "refs/tags/" + pattern)
        first = (out or "").strip().split("\n")[0] if (out or "").strip() else ""
        return first or None

    def has_ref(self, ref):
        return self.try_text("rev-parse", "--verify", "--quiet", ref + "^{commit}") is not None

    # ------------------------------------------------------------ 提交
    def log(self, spec, with_files=False, status=False):
        """提交列表（新→旧）。

        with_files=True 时附带每个提交触及的文件路径（files）。
        status=True 时改用 --name-status -M：files 为触及的文件，fileStatus 为 [(状态, 旧路径, 新路径)]，
        重命名 / 复制形如 R100 / C75，这样版本中途被改过名的文件也能追溯到它的提交。
        """
        args = ["log", "-z", "--date=short", "--no-color", "--format=" + self.LOG_FMT]
        if status:
            args += ["--name-status", "-M"]
        elif with_files:
            args.append("--name-only")
        args.append(spec)
        raw = self._raw(*args)
        commits, current = [], None
        pending, paths, need = None, [], 0
        for token in raw.split(b"\x00"):
            if not token:
                continue
            text = _decode(token).lstrip("\x1e")
            if need:
                paths.append(text)
                need -= 1
                if not need:
                    current["fileStatus"].append((pending[:1], paths[0], paths[-1]))
                continue
            # --name-status 下表头与文件列表之间还有一个换行，状态字母落在下一个 token 的开头（形如 "\nA"）；
            # 普通状态后面跟 1 个路径，重命名 / 复制后面跟 旧路径、新路径 2 个
            if current is not None and status and self._STATUS_RE.match(text.strip()):
                pending, paths, need = text.strip(), [], 2 if text.strip()[0] in "RC" else 1
                continue
            parts = text.split("\x1f")
            if len(parts) >= 8 and self._SHA_RE.match(parts[0]):
                current = {
                    "sha": parts[0], "short": parts[1], "author": parts[2], "email": parts[3], "date": parts[4],
                    "parents": parts[5].split(), "subject": parts[6].strip(), "body": parts[7].strip(),
                    "isMerge": len(parts[5].split()) > 1, "files": [],
                }
                if status:
                    current["fileStatus"] = []
                commits.append(current)
            elif current is not None and with_files and not status:
                current["files"].append(text.strip())
        if status:
            for commit in commits:
                commit["files"] = [new if code != "D" else old for code, old, new in commit["fileStatus"]]
        return commits

    # ------------------------------------------------------------ 变更文件
    def name_status(self, a, b, paths=None):
        """[(status, old_path, new_path)]；重命名/复制形如 R100/C75，取前缀 R/C。"""
        args = ["diff", "--name-status", "-z", "-M", a, b, "--"]
        if paths:
            args.extend(paths)
        toks = [t for t in _decode(self._raw(*args, literal_pathspecs=True)).split("\x00") if t != ""]
        out, i = [], 0
        while i < len(toks):
            status = toks[i]
            if status[:1] in ("R", "C"):
                out.append((status, toks[i + 1], toks[i + 2]))
                i += 3
            else:
                out.append((status, toks[i + 1], toks[i + 1]))
                i += 2
        return out

    def diff_unified(self, a, b, pathspecs=(), context=0, literal=False):
        """{path: [hunk]}，hunk 含 old/new 起止行号与增删行内容。

        pathspecs 是 git pathspec（可用通配，如 '*.java'）；literal=True 时按字面量匹配真实文件名。
        注意 git diff 不支持 --pathspec-from-file，所以这里直接走命令行。
        """
        args = ["diff", "--no-color", "--no-ext-diff", "--no-textconv", "--unified=%d" % context, a, b, "--"]
        args += list(pathspecs)
        return parse_unified(self.text(*args, literal_pathspecs=literal))

    # ------------------------------------------------------------ 读取文件
    def show(self, ref, path):
        """某个引用下的文本文件内容；不存在返回 None。"""
        try:
            return self.text("show", "%s:%s" % (ref, path))
        except GitError:
            return None

    def blame_lines(self, ref, path):
        """{行号: 完整 sha}——该版本里每一行最后一次是被哪个提交改动的（git blame --line-porcelain）。

        用于把「文件级」的提交归属细化到方法级；文件不存在时抛 GitError。
        """
        text = self.text("blame", "--line-porcelain", ref, "--", path, literal_pathspecs=True)
        out, sha, line = {}, None, None
        header = re.compile(r"^([0-9a-f]{40}) (\d+) (\d+)(?: (\d+))?$")
        for row in text.split("\n"):
            m = header.match(row)
            if m:
                sha, line = m.group(1), int(m.group(3))
            elif row.startswith("\t") and sha:
                out[line] = sha
        return out

    # ------------------------------------------------------------ 导出源码
    def archive(self, ref, pathspecs, dest_dir):
        """git archive 到 dest_dir（安全解包，仅普通文件）。返回导出的相对路径列表。"""
        raw = self._raw("archive", "--format=tar", ref, "--", *list(pathspecs))
        exported = []
        root = os.path.abspath(dest_dir)
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tar:
            for member in tar.getmembers():
                if not member.isfile():
                    continue
                name = member.name.replace("\\", "/")
                if name.startswith("/") or ".." in name.split("/"):
                    continue
                target = os.path.join(root, *name.split("/"))
                if not os.path.abspath(target).startswith(root + os.sep):
                    continue
                src = tar.extractfile(member)
                if src is None:
                    continue
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with open(target, "wb") as out:
                    out.write(src.read())
                exported.append(name)
        return exported

    @staticmethod
    def temp_workdir(prefix="release-docs-"):
        return tempfile.mkdtemp(prefix=prefix)


HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def _strip_name(line):
    name = line.strip()
    if name.startswith('"') and name.endswith('"'):
        name = name[1:-1]
    return name[2:] if name[:2] in ("a/", "b/") else name


def parse_unified(text):
    """解析 unified diff 文本。

    返回 {path: [hunk]}，hunk = {old_start, old_count, new_start, new_count,
                                plus: [(新文件行号, 文本)], minus: [(旧文件行号, 文本)]}。
    """
    result, path, hunk, seen_hunk = {}, None, None, False
    old_line = new_line = 0
    for line in text.split("\n"):
        if line.startswith("diff --git "):
            path, hunk, seen_hunk = None, None, False
            continue
        if not seen_hunk and line.startswith("--- ") and path is None:
            name = _strip_name(line[4:])
            path = None if name == "/dev/null" else name
            continue
        if not seen_hunk and line.startswith("+++ "):
            name = _strip_name(line[4:])
            if name != "/dev/null":
                path = name
            continue
        m = HUNK_RE.match(line)
        if m:
            hunk = {
                "old_start": int(m.group(1)), "old_count": int(m.group(2)) if m.group(2) is not None else 1,
                "new_start": int(m.group(3)), "new_count": int(m.group(4)) if m.group(4) is not None else 1,
                "plus": [], "minus": [],
            }
            old_line, new_line = hunk["old_start"], hunk["new_start"]
            seen_hunk = True
            result.setdefault(path or "_unknown_", []).append(hunk)
            continue
        if hunk is None:
            continue
        if line.startswith("+"):
            hunk["plus"].append((new_line, line[1:]))
            new_line += 1
        elif line.startswith("-"):
            hunk["minus"].append((old_line, line[1:]))
            old_line += 1
        elif line.startswith(" "):
            old_line += 1
            new_line += 1
    return result

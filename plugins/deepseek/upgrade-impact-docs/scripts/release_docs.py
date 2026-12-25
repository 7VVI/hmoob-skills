#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""upgrade-impact-docs 插件的命令行入口（只依赖标准库，可在 python -I 下运行）。

用法：
  python -I -B <插件>/scripts/release_docs.py collect        --repo <仓库> --base 1.6.0 --target 1.7.0
  python -I -B <插件>/scripts/release_docs.py curate-upgrade --work <工作目录> --spec <润色说明.json>
  python -I -B <插件>/scripts/release_docs.py curate-impact  --work <工作目录> --spec <润色说明.json>
  python -I -B <插件>/scripts/release_docs.py validate        --work <工作目录>
  python -I -B <插件>/scripts/release_docs.py render-upgrade  --work <工作目录>
  python -I -B <插件>/scripts/release_docs.py render-impact   --work <工作目录>
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _utf8_stdio():
    # Windows 控制台 / 管道默认可能是 GBK，而输出里有中文和 emoji：统一成 UTF-8
    for name, stream in (("stdout", sys.stdout), ("stderr", sys.stderr)):
        if isinstance(stream, io.TextIOWrapper):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


def main(argv):
    # -I（隔离模式）不会把脚本目录加进 sys.path，这里手动加入
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    from release_docs.cli import main as cli_main
    return cli_main(argv)


if __name__ == "__main__":
    _utf8_stdio()
    sys.exit(main(sys.argv[1:]))

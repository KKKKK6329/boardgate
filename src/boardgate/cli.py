"""BoardGate CLI 入口。

当前可跑：boardgate check --board board.json [--library lib.json]
board.json 为采集层输出的 BoardData；library.json 为 C 编号->库真身
（eda 层查询结果缓存，离线/测试用）。EDA 直连采集待探针定版后接入。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core.models import BoardData
from .report import render_markdown
from .rules.bom_l1 import LibraryPart, check_board_l1
from .rules.silkscreen import check_board_silkscreen


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="boardgate", description="投板守门员")
    sub = parser.add_subparsers(dest="cmd", required=True)
    chk = sub.add_parser("check", help="对板数据 JSON 跑检查并出报告")
    chk.add_argument("--board", required=True, help="BoardData JSON 文件")
    chk.add_argument("--library", help="C 编号->库真身 JSON（L1 检查用）")
    chk.add_argument("--out", help="报告输出路径，缺省打印到 stdout")
    args = parser.parse_args(argv)

    if args.cmd == "check":
        board = BoardData.from_dict(json.loads(Path(args.board).read_text("utf-8")))
        findings = check_board_silkscreen(board)
        if args.library:
            raw = json.loads(Path(args.library).read_text("utf-8"))
            library = {k: LibraryPart(supplier_part=k, **v) for k, v in raw.items()}
            findings += check_board_l1(board.components, library)
        report = render_markdown(board, findings)
        if args.out:
            Path(args.out).write_text(report, "utf-8")
            print(f"报告已写入 {args.out}，共 {len(findings)} 项发现")
        else:
            print(report)
        return 1 if any(f.severity.value == "must_fix" for f in findings) else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())

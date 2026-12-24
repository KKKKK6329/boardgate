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
from .rules.bom_l2_l3 import check_board_l2, check_board_l3
from .rules.impedance import build_impedance
from .rules.polarity import check_board_polarity
from .rules.silkscreen import check_board_silkscreen
from .rules.spec_pack import check_board_spec_r1_r3


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="boardgate", description="投板守门员")
    sub = parser.add_subparsers(dest="cmd", required=True)
    chk = sub.add_parser("check", help="对板数据 JSON 跑检查并出报告")
    chk.add_argument("--board", required=False, default="", help="BoardData JSON 文件")
    chk.add_argument("--library", help="C 编号->库真身 JSON（L1 检查用）")
    chk.add_argument("--out", help="报告输出路径，缺省打印到 stdout")
    chk.add_argument("--session", help="lceda-pro 会话 id：直连采集当前 PCB 并查库")
    chk.add_argument("--lceda", default="lceda-pro", help="lceda-pro 可执行路径")
    chk.add_argument("--board-out", help="采集到的板数据 JSON 落盘路径")
    chk.add_argument("--search-cache",
                     help="L2 查库缓存 JSON（keyword->候选列表，离线用）")
    args = parser.parse_args(argv)

    if args.cmd == "check":
        if args.session:
            from .eda.collect import collect_board, collect_library, collect_search
            raw = collect_board(args.session, args.lceda)
            if args.board_out:
                Path(args.board_out).write_text(
                    json.dumps(raw, ensure_ascii=False, indent=1), "utf-8")
            board = BoardData.from_dict(raw)
            library = {k: LibraryPart(supplier_part=k, **v) for k, v in
                       collect_library(args.session, args.lceda,
                                       [c.supplier_part for c in board.components]).items()}
            imp = build_impedance(board)
            search_cache = collect_search(
                args.session, args.lceda,
                [c.value.strip() for c in board.components
                 if not c.supplier_part and c.value.strip()])
            findings = (check_board_silkscreen(board)
                        + check_board_polarity(board) + imp["findings"]
                        + check_board_spec_r1_r3(board)
                        + check_board_l1(board.components, library)
                        + check_board_l2(board.components,
                                         lambda kw: search_cache.get(kw))
                        + check_board_l3(board.components))
            report = render_markdown(board, findings, impedance=imp)
            if args.out:
                Path(args.out).write_text(report, "utf-8")
                print(f"报告已写入 {args.out}，共 {len(findings)} 项发现")
            else:
                print(report)
            return 1 if any(f.severity.value == "must_fix" for f in findings) else 0
        board = BoardData.from_dict(json.loads(Path(args.board).read_text("utf-8")))
        imp = build_impedance(board)
        findings = (check_board_silkscreen(board) + check_board_polarity(board)
                    + imp["findings"] + check_board_spec_r1_r3(board)
                    + check_board_l3(board.components))
        if args.search_cache:
            cache = json.loads(Path(args.search_cache).read_text("utf-8"))
            findings += check_board_l2(board.components,
                                       lambda kw: cache.get(kw))
        if args.library:
            raw = json.loads(Path(args.library).read_text("utf-8"))
            library = {k: LibraryPart(supplier_part=k, **v) for k, v in raw.items()}
            findings += check_board_l1(board.components, library)
        report = render_markdown(board, findings, impedance=imp)
        if args.out:
            Path(args.out).write_text(report, "utf-8")
            print(f"报告已写入 {args.out}，共 {len(findings)} 项发现")
        else:
            print(report)
        return 1 if any(f.severity.value == "must_fix" for f in findings) else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())

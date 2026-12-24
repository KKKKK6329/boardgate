"""模块② 阻抗表 + 投板工艺说明。

目标表（老大 2026-12-24 审定）：USB 差分 90Ω、以太网差分 100Ω、
射频单端 50Ω。不做射频/电源仿真背书；官方无阻抗计算 API
（探针 P1 实测搜索结果 0），自算数值一律标「公式估算，
以板厂叠层为准」，只作量级参考、不作合格判定。

识别口径（宁缺毋滥）：
- 已建差分对（pcb_Drc.getAllDifferentialPairs 采集）直接采用。
- 未建对但命名成对（_P/_N、_DP/_DM、TXP/TXN、+/- 后缀等，且
  正负两端都在网络表里）判疑似差分对，出提示。RESET_N 这类
  低有效命名：无 RESET_P 对应端天然不成对，另有复位类黑名单
  双保险，绝不误判成差分负端。
- 语义分类只认明确关键词（USB/ETH/RF/ANT 等）；命名无语义的
  成对线（如 SIG_A/SIG_B）进未识别清单，不硬套目标值，等 AI 层
  或人工确认。普通信号（CLK/RESET 等）不套阻抗目标。
- 叠层缺失或疑似默认两层叠层时出确认提示，不拿默认值冒充设定。
"""
from __future__ import annotations

import math
import re
from typing import Optional

from ..core.models import BoardData, Finding, Severity, Track

TARGET_IMPEDANCE = {"usb": 90, "ethernet": 100, "rf": 50}  # Ω，老大审定
_KIND_LABEL = {"usb": "USB 差分", "ethernet": "以太网差分", "rf": "射频单端",
               "unknown": "未识别"}
ESTIMATE_NOTE = "公式估算，以板厂叠层为准"

_LOW_ACTIVE_BASES = {"RESET", "RST", "NRST", "IRQ", "INT", "CS", "OE",
                     "WE", "CE", "EN", "SHDN", "FAULT", "ALERT"}
_PAIR_SUFFIXES = [("_DP", "_DM"), ("_POS", "_NEG"), ("_P", "_N"),
                  ("DP", "DM"), ("P", "N"), ("+", "-"), ("_A", "_B")]


def _pair_base(name: str) -> Optional[tuple[str, bool, str]]:
    up = name.upper()
    for pos, neg in _PAIR_SUFFIXES:
        for suffix, is_pos in ((pos, True), (neg, False)):
            if up.endswith(suffix) and len(up) > len(suffix):
                base = up[: -len(suffix)].rstrip("_")
                if not base or base in _LOW_ACTIVE_BASES:
                    return None
                if suffix in ("P", "N") and (len(base) < 2
                                             or not base[-1].isalpha()):
                    continue
                return base, is_pos, f"{pos}/{neg}"
    return None


def classify_kind(names: list[str]) -> str:
    joined = " ".join(n.upper() for n in names)
    if re.search(r"USB|D\+|D-", joined):
        return "usb"
    if re.search(r"ETH|LAN|MDI|RJ45|PHY", joined):
        return "ethernet"
    if re.search(r"(^|[_-])RF([_-]|$)|ANT|射频|天线", joined):
        return "rf"
    return "unknown"


def _seg_dist(a: Track, b: Track) -> float:
    def pt_seg(px, py, s: Track) -> float:
        dx, dy = s.end_x - s.start_x, s.end_y - s.start_y
        L2 = dx * dx + dy * dy
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, (
            (px - s.start_x) * dx + (py - s.start_y) * dy) / L2))
        return math.hypot(px - (s.start_x + t * dx), py - (s.start_y + t * dy))
    return min(pt_seg(a.start_x, a.start_y, b), pt_seg(a.end_x, a.end_y, b),
               pt_seg(b.start_x, b.start_y, a), pt_seg(b.end_x, b.end_y, a))


def _track_stats(board: BoardData, nets: list[str]) -> dict:
    tracks = [t for t in board.tracks if t.net in nets]
    widths = sorted({round(t.width, 2) for t in tracks if t.width})
    layers = sorted({t.layer for t in tracks})
    gap = None
    if len(nets) == 2:
        pos = [t for t in tracks if t.net == nets[0]]
        neg = [t for t in tracks if t.net == nets[1]]
        best = None
        for a in pos:
            for b in neg:
                if a.layer != b.layer:
                    continue
                edge = _seg_dist(a, b) - (a.width + b.width) / 2
                if best is None or edge < best:
                    best = edge
        gap = None if best is None else round(best, 1)
    return {"widths_mil": widths, "layers": layers, "gap_mil": gap,
            "track_count": len(tracks)}


def parse_stackup(stackup: Optional[dict]) -> dict:
    if not stackup or not stackup.get("layers"):
        return {"parsed": False, "copper_layers": 0, "is_default_like": True,
                "dielectric": [], "copper": [], "summary": "未采集到叠层"}
    layers = stackup["layers"]
    copper = [l for l in layers if l.get("kind") == "copper"]
    diel = [l for l in layers if l.get("kind") == "dielectric"]
    total = stackup.get("totalThickness")
    # 默认两层特征（探针 P10/P15 实测）：2 铜层、FR4 介质约 59.45mil、
    # 总厚约 62.99mil。只是「疑似默认」，措辞是请确认、不是断言没设。
    default_like = (len(copper) == 2 and total is not None
                    and abs(total - 62.99) < 1.0
                    and any(abs((d.get("thickness") or 0) - 59.45) < 1.0
                            for d in diel))
    diel_txt = "、".join(
        f"{d.get('material') or '介质'} {d.get('thickness', 0):.1f}mil"
        f"(εr={d.get('permittivity')})" for d in diel)
    summary = (f"{len(copper)} 层铜，{diel_txt}，总厚 {total:.1f}mil"
               if total else f"{len(copper)} 层铜")
    return {"parsed": True, "copper_layers": len(copper),
            "is_default_like": default_like,
            "total_mil": round(total, 1) if total else None,
            "dielectric": diel, "copper": copper, "summary": summary}


def _estimate_ohm(board: BoardData, stats: dict, kind: str) -> Optional[float]:
    """微带线粗估（IPC-2141 近似式）。仅量级参考，见 ESTIMATE_NOTE。"""
    su = parse_stackup(board.stackup)
    if not su["parsed"] or not stats["widths_mil"] or not su["dielectric"]:
        return None
    if stats["layers"] and not set(stats["layers"]) <= {1, 2}:
        return None
    d = su["dielectric"][0]
    h, er = d.get("thickness") or 0, d.get("permittivity") or 0
    if h <= 0 or er <= 0:
        return None
    w = stats["widths_mil"][0]
    t = 1.38  # 1oz 铜厚 mil（探针实测 1.379）
    z0 = 87.0 / math.sqrt(er + 1.41) * math.log(5.98 * h / (0.8 * w + t))
    if kind == "rf":
        return round(z0)
    gap = stats["gap_mil"]
    if gap is None or gap < 0:
        return None
    return round(2 * z0 * (1 - 0.48 * math.exp(-0.96 * gap / h)))


def build_impedance(board: BoardData) -> dict:
    """返回 {rows, findings, fab_notes, stackup}。普通信号不进表；
    未识别成对线进表但目标为空。"""
    net_names = [n.name for n in board.nets]
    name_set = set(net_names)
    for t in board.tracks:
        if t.net and t.net not in name_set:
            name_set.add(t.net)
            net_names.append(t.net)
    rows, findings, claimed = [], [], set()

    def add_row(nets, status, pair_name=""):
        kind = classify_kind(nets)
        stats = _track_stats(board, nets)
        row = {"nets": nets, "pair_name": pair_name, "kind": kind,
               "kind_label": _KIND_LABEL[kind],
               "target_ohm": TARGET_IMPEDANCE.get(kind),
               "status": status, **stats,
               "estimate_ohm": _estimate_ohm(board, stats, kind)
               if kind != "unknown" else None}
        rows.append(row)
        claimed.update(nets)
        return row

    for dp in board.differential_pairs:
        pos, neg = dp.get("positiveNet", ""), dp.get("negativeNet", "")
        if pos and neg:
            add_row([pos, neg], "已建差分对", dp.get("name", ""))

    by_base: dict[str, dict[bool, str]] = {}
    for name in net_names:
        if name in claimed:
            continue
        parsed = _pair_base(name)
        if parsed:
            base, is_pos, _ = parsed
            by_base.setdefault(base, {})[is_pos] = name
    for base, ends in sorted(by_base.items()):
        if True not in ends or False not in ends:
            continue
        row = add_row([ends[True], ends[False]], "疑似差分对（未建对）", base)
        if row["kind"] == "unknown":
            findings.append(Finding(
                rule_id="IMP-PAIR-UNIDENTIFIED", severity=Severity.NOTE,
                title=f"{ends[True]}/{ends[False]} 命名成对但语义未识别，需人工确认",
                detail="命名像差分对，但看不出是 USB/以太网等哪类接口，"
                       "未套用任何目标阻抗值。",
                suggestion="确认接口类型后在 EDA 里建差分对，并告知目标阻抗。",
                evidence={"nets": row["nets"]}))
        else:
            findings.append(Finding(
                rule_id="IMP-DIFF-NOT-CREATED", severity=Severity.SHOULD_FIX,
                title=f"{ends[True]}/{ends[False]} 疑似{_KIND_LABEL[row['kind']]}"
                      f"但未建差分对",
                detail=f"目标差分阻抗 {row['target_ohm']}Ω（参赛者定表口径）。"
                       "未建差分对时 EDA 不会按差分规则约束线宽线距，"
                       "投板说明里也容易漏写。",
                suggestion="在 EDA 设计规则里建差分对，或确认这不是差分信号后忽略。",
                evidence={"nets": row["nets"], "target_ohm": row["target_ohm"],
                          **{k: row[k] for k in
                             ("widths_mil", "gap_mil", "layers")}}))

    for name in net_names:
        if name not in claimed and classify_kind([name]) == "rf":
            add_row([name], "单端")

    su = parse_stackup(board.stackup)
    if rows and su["is_default_like"]:
        findings.append(Finding(
            rule_id="IMP-STACKUP-DEFAULT", severity=Severity.NOTE,
            title="叠层疑似默认值，请确认板厚与层数",
            detail=f"当前叠层：{su['summary']}。这与 EDA 默认两层叠层"
                   "特征一致，可能是没设过叠层；阻抗线宽线距按叠层算，"
                   "叠层不对，投板说明里的数值就对不上。",
            suggestion="确认实际层数/板厚/叠层后再投板；若确实就用这个"
                       "叠层，忽略本提示即可。",
            evidence={"stackup_summary": su["summary"]}))

    return {"rows": rows, "findings": findings,
            "fab_notes": _fab_notes(rows, su), "stackup": su}


def _fab_notes(rows: list[dict], su: dict) -> str:
    lines = ["投板工艺说明（阻抗）："]
    if su["parsed"]:
        lines.append(f"叠层：{su['summary']}（请按贵厂实际叠层复核）")
    else:
        lines.append("叠层：未定，请先确认层数与板厚再算阻抗线宽线距")
    target_rows = [r for r in rows if r["target_ohm"]]
    if not target_rows:
        lines.append("无已识别的阻抗控制网络。")
    for r in target_rows:
        nets = "/".join(r["nets"])
        kind_txt = "差分阻抗" if len(r["nets"]) == 2 else "单端阻抗"
        cur = []
        if r["widths_mil"]:
            cur.append("当前线宽 " + "/".join(f"{w:g}" for w in r["widths_mil"])
                       + "mil")
        if r["gap_mil"] is not None:
            cur.append(f"当前间距（边到边）{r['gap_mil']:g}mil")
        if r["estimate_ohm"]:
            cur.append(f"当前估算约 {r['estimate_ohm']}Ω（{ESTIMATE_NOTE}）")
        lines.append(
            f"- {nets}：{kind_txt} {r['target_ohm']}Ω，请按贵厂叠层"
            f"调整线宽线距" + (f"（{'，'.join(cur)}）" if cur else ""))
    lines.append(f"注：以上估算数值均为{ESTIMATE_NOTE}，不作阻抗合格判定。")
    return "\n".join(lines)


def check_board_impedance(board: BoardData) -> list[Finding]:
    return build_impedance(board)["findings"]

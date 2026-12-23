"""模块③ 极性可疑清单（降级承诺：只出可疑清单+理由，不判对错）。

口径（宁缺毋滥，老大最反感误报）：
- 只识别能确定的有极性器件：二极管/LED（位号 D/LED，或描述含
  二极管/LED/diode）、钽电容/电解电容（描述含钽/电解/tantalum/
  electrolytic，或封装为 CASE-A/B/C/D/E 钽电容壳号）。
  普通陶瓷电容、电阻、IC 不报；描述关键词只在位号前缀不冲突时
  才算数（如 U1 的「LED 驱动」描述不把 IC 当 LED）。
- 检查同面丝印层（顶层器件 layer1↔丝印 layer3，底层 2↔4）附近
  有无 + / - / 1 / 圆点等自由文本极性标记；无标记才出一条
  POLARITY-NO-MARK。附近标记也可能属于邻件——宁可漏报，不误报。
- severity 用 NOTE 不用 SHOULD_FIX：封装自带的极性横杠/缺口没有
  语义字段、目前识别不了（封装内嵌丝印几何通道待探针 P9 定版），
  「附近无自由文本标记」不等于板上没有极性标识，更不等于极性
  反了。刷成建议改会把大量正常板染黄，所以只作可疑清单提示、
  需人工确认，绝不断言极性反了。
"""
from __future__ import annotations

import math
import re
from typing import Optional

from ..core.models import BoardData, Component, Finding, Severity, SilkText

# 标记搜索半径（mil）：以最近焊盘中心为原点（无焊盘数据时用器件
# 中心）。CASE-D 钽电容本体约 287×169mil，标记通常贴在本体/焊盘
# 旁 100mil 内；取 200mil 是为少误报留的余量，代价是可能把邻件
# 的标记算到这颗头上（漏报），与宁缺毋滥口径一致。
SEARCH_RADIUS_MIL = 200.0

_SILK_LAYER_OF_COMP = {1: 3, 2: 4}
_SIDE_LABEL = {1: "顶层", 2: "底层"}

# 通用极性文本标记（精确匹配，避免把 +5V 之类电源标当极性标）
_GENERIC_MARKS = {"+", "＋", "-", "－", "−", "1",
                  "●", "•", "○", "◦", "(+)", "（+）"}
# 二极管/LED 额外认阳极/阴极字母标
_DIODE_MARKS = {"A", "K"}

_DIODE_KEYWORDS = ("二极管", "led", "diode")
_TANTALUM_KEYWORDS = ("钽", "电解", "tantalum", "electrolytic")
_CASE_FOOTPRINT = re.compile(r"CASE[-_ ]?[A-E](?![A-Z])", re.IGNORECASE)
# 位号前缀与极性器件明显冲突时，描述关键词不算数（防 IC 误报）
_NON_POLAR_PREFIXES = {"R", "U", "Q", "L", "IC", "TP", "J", "P", "SW",
                       "Y", "X", "F", "FB", "T", "K", "M", "H", "ANT"}


def _designator_prefix(designator: str) -> str:
    m = re.match(r"[A-Za-z]+", designator or "")
    return m.group(0).upper() if m else ""


def classify_polarized(comp: Component) -> Optional[dict]:
    """识别能确定的有极性器件。返回 {"kind", "basis"} 或 None。

    basis 是识别依据列表，进 Finding.evidence 供人工复核。
    """
    # 本体两脚（桥堆四脚）；>4 脚更像 IC/模块，不报
    if len(comp.pads) > 4:
        return None
    prefix = _designator_prefix(comp.designator)
    blob = " ".join([comp.description, comp.manufacturer_part,
                     comp.name]).lower()
    basis: list[str] = []

    # 二极管 / LED
    if re.match(r"(LED|D)\d", comp.designator or "", re.IGNORECASE):
        basis.append(f"位号 {comp.designator} 为二极管/LED 前缀")
        return {"kind": "二极管/LED", "basis": basis}
    if prefix not in _NON_POLAR_PREFIXES and prefix != "C":
        hits = [k for k in _DIODE_KEYWORDS if k in blob]
        if hits:
            basis.append(f"描述含 {hits[0]}")
            return {"kind": "二极管/LED", "basis": basis}

    # 钽电容 / 电解电容
    if prefix in ("C", ""):
        hits = [k for k in _TANTALUM_KEYWORDS if k in blob]
        if hits:
            basis.append(f"描述含 {hits[0]}")
        if comp.footprint and _CASE_FOOTPRINT.search(comp.footprint):
            basis.append(f"封装 {comp.footprint} 为钽电容 CASE 壳号")
        if basis:
            kind = "电解电容" if any(k in ("电解", "electrolytic")
                                     for k in hits) else "钽电容"
            return {"kind": kind, "basis": basis}
    return None


def _text_center(t: SilkText) -> tuple[float, float]:
    if t.bbox:
        b = t.bbox
        return ((b["minX"] + b["maxX"]) / 2, (b["minY"] + b["maxY"]) / 2)
    return (t.x, t.y)


def _mark_distance(comp: Component, t: SilkText) -> float:
    """标记到最近焊盘中心（无焊盘时到器件中心）的距离，mil。"""
    mx, my = _text_center(t)
    anchors = [(p.x, p.y) for p in comp.pads] or [(comp.x, comp.y)]
    return min(math.hypot(mx - ax, my - ay) for ax, ay in anchors)


def check_board_polarity(board: BoardData) -> list[Finding]:
    """有极性器件同面丝印附近无自由文本极性标记 -> 可疑清单一条。"""
    findings: list[Finding] = []
    for comp in board.components:
        info = classify_polarized(comp)
        if info is None:
            continue
        silk_layer = _SILK_LAYER_OF_COMP.get(comp.layer)
        if silk_layer is None:
            continue  # 面别不明，不判
        marks = _GENERIC_MARKS | (_DIODE_MARKS
                                  if info["kind"] == "二极管/LED"
                                  else set())
        nearest: Optional[tuple[float, SilkText]] = None
        for t in board.silk_texts:
            if (not t.visible or t.kind != "string"
                    or t.layer != silk_layer
                    or t.text.strip() not in marks):
                continue
            d = _mark_distance(comp, t)
            if nearest is None or d < nearest[0]:
                nearest = (d, t)
        if nearest is not None and nearest[0] <= SEARCH_RADIUS_MIL:
            continue  # 附近有标记（可能属于邻件，宁可漏报）
        pads = [{"number": p.number, "net": p.net} for p in comp.pads]
        findings.append(Finding(
            rule_id="POLARITY-NO-MARK",
            severity=Severity.NOTE,
            title=f"{comp.designator} 极性标记可疑（需人工确认）",
            detail=(
                f"{comp.designator} 识别为{info['kind']}"
                f"（依据：{'；'.join(info['basis'])}），"
                f"{_SIDE_LABEL[comp.layer]}丝印附近 "
                f"{SEARCH_RADIUS_MIL:.0f}mil 内未发现 + / - / 1 / "
                "圆点等自由文本极性标记。注意：封装自带的极性横杠/"
                "缺口等图形标记本工具目前识别不了（封装内嵌丝印几何"
                "通道待探针 P9 定版），所以这不代表板上没有极性"
                "标识，更不代表极性反了——请人工核对封装丝印与"
                "焊盘方向后再决定要不要补标记。"),
            designators=[comp.designator],
            location={"x": comp.x, "y": comp.y},
            suggestion=("人工确认封装自带标记是否够明显；不明显时在"
                        "正极/1 脚旁补 + 或圆点标记。"),
            evidence={
                "kind": info["kind"],
                "basis": info["basis"],
                "footprint": comp.footprint,
                "description": comp.description,
                "side": _SIDE_LABEL[comp.layer],
                "checked_silk_layer": silk_layer,
                "pads": pads,
                "search_radius_mil": SEARCH_RADIUS_MIL,
                "nearest_mark": (
                    {"text": nearest[1].text,
                     "distance_mil": round(nearest[0], 1)}
                    if nearest is not None else None),
            },
            source="经验规则：有极性器件应在丝印上标明极性"
                   "（立项方案模块③降级承诺：可疑清单+人工确认）",
        ))
    return findings
